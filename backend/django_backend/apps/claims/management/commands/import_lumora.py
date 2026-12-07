"""Import a Lumora book (synthetic US personal auto data) into the app database.

Loads the tables a real carrier would have: customers, vehicles, policy terms, claims, the
coverage features of each claim, SIU investigation outcomes (as Claim.fraud_outcome), and the
inputs of fraud model v2: repair shops and other providers, third-party claimants' contact keys
(one-way hashes, never the phone or address), repair estimate lines and medical bills.
It never reads ground_truth/: that folder is the answer key for offline benchmarking only.

One Policy is created per policy term and vehicle (the app's Policy links one vehicle).
Every imported row carries its Lumora id in `external_ref` (customers: `customer_number`),
so running the command again skips what is already there.

Usage (from backend/django_backend):
    python manage.py import_lumora --dir ../data/us/sample --dry-run
    python manage.py import_lumora --dir ../data/us/sample
    python manage.py import_lumora --dir ../data/us/lumora_full --only-claimed
"""
import math
import time
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

import pandas as pd
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.accounts.models import Role
from apps.claims.models import Claim, ClaimFeature, ClaimParty, EstimateLine, MedicalBill, ServiceProvider
from common.fraud_features_v2 import contact_key, customer_address_text
from apps.customers.models import Customer
from apps.policies.models import Policy, PolicyCoverage
from apps.vehicles.models import Vehicle

BATCH = 1000
INJURY_COVERAGES = ClaimFeature.INJURY_COVERAGES
OWN_DAMAGE_COVERAGES = {'COLL', 'COMP', 'UMPD'}
# Lumora loss_cause -> Claim.incident_type (same mapping the total-loss model was trained with).
INCIDENT_TYPES = {
    'AF_SINGLE': 'collision', 'AF_MULTI': 'collision', 'NAF': 'collision', 'NAF_UNINSURED': 'collision',
    'ANIMAL': 'animal', 'FIRE': 'fire', 'FLOOD': 'water_damage', 'GLASS': 'glass',
    'THEFT': 'theft', 'VANDALISM': 'vandalism', 'WEATHER': 'hail',
}
CLAIM_STATUSES = {'OPEN': 'under_review', 'CLOSED': 'closed', 'DENIED': 'rejected'}
V2_TABLES = ('service_providers', 'claim_persons', 'estimate_lines', 'medical_bills')
SIU_OUTCOMES = {'CONFIRMED_FRAUD': 'fraud', 'CLEARED': 'genuine', 'INCONCLUSIVE': 'unclear'}


class _DryRun(Exception):
    pass


def clean(value):
    """None for NaN, NaT and empty strings; plain Python values otherwise."""
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if isinstance(value, str):
        return value.strip() or None
    if hasattr(value, 'item'):
        return value.item()
    return value


def money(value):
    value = clean(value)
    return None if value is None else Decimal(str(round(float(value), 2)))


def as_int(value):
    value = clean(value)
    return None if value is None else int(value)


def as_date(value):
    value = clean(value)
    return None if value is None else pd.Timestamp(value).date()


def as_datetime(value):
    value = clean(value)
    if value is None:
        return None
    moment = pd.Timestamp(value).to_pydatetime()
    return timezone.make_aware(moment) if timezone.is_naive(moment) else moment


def lookup(manager, field, values, *columns):
    """values_list() rows whose `field` is in `values`, queried in chunks (SQLite caps query variables)."""
    values = list(dict.fromkeys(value for value in values if value is not None))
    rows = []
    for start in range(0, len(values), 500):
        rows.extend(manager.filter(**{f'{field}__in': values[start:start + 500]}).values_list(*columns))
    return rows


def read_table(data_dir, name):
    parquet, csv = data_dir / f'{name}.parquet', data_dir / f'{name}.csv'
    if parquet.exists():
        return pd.read_parquet(parquet)
    if csv.exists():
        return pd.read_csv(csv, low_memory=False, dtype={'zip': str, 'garaging_zip': str, 'loss_zip': str,
                                                         'phone': str})
    raise CommandError(f'Missing table {name} (.parquet or .csv) in {data_dir}')


def per_accident(limit):
    """'50/100' -> 100000 (the per-accident bodily-injury limit in dollars)."""
    return Decimal(limit.split('/')[1]) * 1000 if limit and '/' in limit else Decimal('0')


def severity(features):
    """FNOL damage grade from the claimed amounts, as an adjuster would record it at intake."""
    own = sum(f['loss_amount'] or 0 for f in features if f['coverage'] in OWN_DAMAGE_COVERAGES)
    acv = max((f['acv'] or 0 for f in features), default=0)
    if own and acv:
        ratio = own / acv
        return 'minor' if ratio < 0.1 else 'moderate' if ratio < 0.3 else 'major' if ratio < 0.75 else 'total_loss'
    amount = own or sum(f['loss_amount'] or 0 for f in features)
    return 'minor' if amount < 2000 else 'moderate' if amount < 10000 else 'major'


class Command(BaseCommand):
    help = 'Import a Lumora book (customers, vehicles, policies, claims, SIU outcomes). Never reads ground_truth/.'

    def add_arguments(self, parser):
        parser.add_argument('--dir', required=True, type=Path, help='Folder with the Lumora tables')
        parser.add_argument('--dry-run', action='store_true', help='Import inside a transaction, report counts, then roll back')
        parser.add_argument('--only-claimed', action='store_true',
                            help='Import only customers, vehicles and terms that have a claim (quick demo load)')

    def handle(self, *args, **options):
        data_dir = options['dir'].resolve()
        if 'ground_truth' in data_dir.parts:
            raise CommandError('ground_truth/ is the offline answer key and must never be imported.')
        if not data_dir.is_dir():
            raise CommandError(f'{data_dir} is not a folder.')
        started = time.time()
        self.stdout.write(f'Reading {data_dir} ...')
        tables = {name: read_table(data_dir, name) for name in (
            'customers', 'vehicles', 'policy_terms', 'policy_vehicles', 'claims', 'claim_features',
            'siu_investigations',
        )}
        # Fraud model v2 inputs. Older books may lack them: v2 then has less to go on, v1 is unaffected.
        for name in V2_TABLES:
            try:
                tables[name] = read_table(data_dir, name)
            except CommandError:
                tables[name] = None
                self.stdout.write(self.style.WARNING(f'No {name} table: skipping it (fraud model v2 input).'))
        if options['only_claimed']:
            tables = self._only_claimed(tables)

        self.counts = {}
        try:
            with transaction.atomic():
                users = self._customers(tables['customers'])
                vehicles = self._vehicles(tables['vehicles'], tables['customers'], users)
                policies = self._policies(tables['policy_terms'], tables['policy_vehicles'], tables['vehicles'], users, vehicles)
                claims = self._claims(tables['claims'], tables['claim_features'], tables['siu_investigations'],
                                      users, vehicles, policies)
                self._features(tables['claim_features'], claims)
                if tables['service_providers'] is not None:
                    self._providers(tables['service_providers'])
                if tables['claim_persons'] is not None:
                    self._parties(tables['claim_persons'], tables['claim_features'])
                if tables['estimate_lines'] is not None:
                    self._estimate_lines(tables['estimate_lines'], claims)
                if tables['medical_bills'] is not None:
                    self._medical_bills(tables['medical_bills'], claims)
                if options['dry_run']:
                    raise _DryRun
        except _DryRun:
            self.stdout.write(self.style.WARNING('Dry run: nothing was saved.'))
        for name, count in self.counts.items():
            self.stdout.write(f'  {name:<16} {count:>8,} new')
        self.stdout.write(self.style.SUCCESS(f'Done in {time.time() - started:.1f}s'))

    # -- selection ------------------------------------------------------------------------------

    @staticmethod
    def _only_claimed(tables):
        claims = tables['claims']
        keys = set(zip(claims.term_id, claims.vehicle_id))
        pv = tables['policy_vehicles']
        tables['policy_vehicles'] = pv[[key in keys for key in zip(pv.term_id, pv.vehicle_id)]]
        tables['policy_terms'] = tables['policy_terms'][tables['policy_terms'].term_id.isin(claims.term_id)]
        tables['vehicles'] = tables['vehicles'][tables['vehicles'].vehicle_id.isin(claims.vehicle_id)]
        tables['customers'] = tables['customers'][tables['customers'].customer_id.isin(claims.customer_id)]
        return tables

    # -- customers ------------------------------------------------------------------------------

    def _customers(self, customers):
        """Create a customer User + Customer profile per Lumora customer. Returns customer_id -> user id."""
        User = get_user_model()
        ids = customers.customer_id.tolist()
        existing = dict(lookup(Customer.objects, 'customer_number', ids, 'customer_number', 'user_id'))
        new = customers[~customers.customer_id.isin(existing)]

        # Emails must be unique in the app; Lumora reuses some, so those get a per-customer address.
        duplicated = set(customers.email[customers.email.duplicated(keep=False)])
        taken = {row[0] for row in lookup(User.objects, 'email', new.email.tolist(), 'email')}
        password = make_password(None)  # unusable: imported customers sign in by one-time code
        users = []
        for row in new.itertuples(index=False):
            email = clean(row.email)
            if not email or email in duplicated or email in taken:
                email = f'{row.customer_id.lower()}@lumora.example'
            users.append(User(
                username=row.customer_id.lower(), email=email, password=password, role=Role.CUSTOMER,
                first_name=clean(row.first_name) or '', last_name=clean(row.last_name) or '',
                phone=clean(row.phone) or '',
                # Same text the fraud model v2 household counts are trained on.
                address=customer_address_text(clean(row.address), clean(row.city), row.state, clean(row.zip)),
                date_joined=as_datetime(row.customer_since) or timezone.now(),
            ))
        User.objects.bulk_create(users, batch_size=BATCH)
        created = dict(lookup(User.objects, 'username', [u.username for u in users], 'username', 'id'))
        Customer.objects.bulk_create([
            Customer(user_id=created[row.customer_id.lower()], customer_number=row.customer_id,
                     date_of_birth=as_date(row.date_of_birth), license_state=row.state)
            for row in new.itertuples(index=False)
        ], batch_size=BATCH)
        self.counts['customers'] = len(users)
        return {**existing, **{row.customer_id: created[row.customer_id.lower()] for row in new.itertuples(index=False)}}

    # -- vehicles -------------------------------------------------------------------------------

    def _vehicles(self, vehicles, customers, users):
        """Returns vehicle_id -> Vehicle pk."""
        existing = dict(lookup(Vehicle.objects, 'external_ref', vehicles.vehicle_id.tolist(), 'external_ref', 'id'))
        new = vehicles[~vehicles.vehicle_id.isin(existing)]
        state_of = dict(zip(customers.customer_id, customers.state))
        # VINs are unique in the app; the rare repeated Lumora VIN gets a placeholder built from its id.
        seen = {row[0] for row in lookup(Vehicle.objects, 'vin', new.vin.tolist(), 'vin')}
        rows = []
        for row in new.itertuples(index=False):
            vin = clean(row.vin)
            if not vin or vin in seen:
                vin = f'LUM{row.vehicle_id}'[:17]
            seen.add(vin)
            rows.append(Vehicle(
                external_ref=row.vehicle_id, customer_id=users[row.customer_id], make=row.make, model=row.model,
                year=int(row.model_year), vin=vin, color='', license_plate='',
                license_state=state_of.get(row.customer_id, ''), body_style=clean(row.body_type) or '',
                msrp=money(row.msrp), segment=clean(row.segment) or '', garaging_zip=clean(row.garaging_zip) or '',
                declared_annual_miles=as_int(row.declared_annual_miles),
                declared_usage=(clean(row.declared_usage) or 'COMMUTE').lower(),
                lienholder_flag=bool(clean(row.lienholder_flag)), adas_equipped=bool(clean(row.adas_equipped)),
            ))
        Vehicle.objects.bulk_create(rows, batch_size=BATCH)
        self.counts['vehicles'] = len(rows)
        return dict(lookup(Vehicle.objects, 'external_ref', vehicles.vehicle_id.tolist(), 'external_ref', 'id'))

    # -- policies -------------------------------------------------------------------------------

    def _policies(self, terms, policy_vehicles, vehicles, users, vehicle_ids):
        """One Policy per term x vehicle. Returns "<term_id>:<vehicle_id>" -> Policy pk."""
        from apps.policies.services.rating import estimated_acv

        rows = policy_vehicles.merge(terms, on='term_id', how='inner')
        rows = rows.sort_values(['term_id', 'vehicle_id'])
        rows['vehicle_no'] = rows.groupby('term_id').cumcount() + 1
        rows['ref'] = rows.term_id + ':' + rows.vehicle_id
        existing = {row[0] for row in lookup(Policy.objects, 'external_ref', rows.ref.tolist(), 'external_ref')}
        rows = rows[~rows.ref.isin(existing)]
        vehicle_info = vehicles.set_index('vehicle_id')[['msrp', 'model_year']].to_dict('index')
        today = timezone.now().date()

        policies, coverages = [], {}
        for row in rows.itertuples(index=False):
            start, end, cancelled = as_date(row.term_start), as_date(row.term_end), as_date(row.cancel_date)
            if cancelled:
                status = 'cancelled'
            elif end < today:
                status = 'expired'
            elif start > today:
                status = 'pending'
            else:
                status = 'active'
            coll, comp = money(row.coll_deductible), money(row.comp_deductible)
            bi = clean(row.bi_limit)
            us_auto = {
                'source': 'lumora', 'state': row.state, 'bi': bi, 'pd': as_int(row.pd_limit),
                'umbi': bi if clean(row.um_flag) else None, 'pip': as_int(row.pip_limit) or 0,
                'medpay': as_int(row.medpay_limit) or 0,
                'coll_deductible': None if coll is None else int(coll),
                'comp_deductible': None if comp is None else int(comp),
                'rental': bool(clean(row.rental_coverage)), 'towing': bool(clean(row.towing_coverage)),
            }
            policies.append(Policy(
                external_ref=row.ref, policy_number=f'{row.policy_number}-{row.renewal_seq}-{row.vehicle_no}',
                customer_id=users[row.customer_id], vehicle_id=vehicle_ids[row.vehicle_id],
                type='auto_comprehensive' if comp is not None else 'auto_collision' if coll is not None else 'auto_liability',
                status=status, start_date=start, end_date=end, premium=money(row.vehicle_premium) or Decimal('0'),
                deductible=coll if coll is not None else comp if comp is not None else Decimal('0'),
                payment_frequency='annual' if row.payment_plan == 'PAID_IN_FULL' else 'monthly',
                coverage={'us_auto': us_auto},
                rating_state=row.state, garaging_zip=clean(row.garaging_zip) or '',
                sales_channel=clean(row.channel) or '', payment_plan=clean(row.payment_plan) or '',
                bound_at=as_datetime(row.bind_datetime), renewal_seq=as_int(row.renewal_seq) or 0,
                new_business=bool(clean(row.new_business_flag)), prior_carrier=clean(row.prior_carrier) or '',
                prior_lapse_days=as_int(row.prior_lapse_days) or 0, nsf_payment_count=as_int(row.nsf_payment_count) or 0,
                vehicles_on_term=as_int(row.n_vehicles) or 1, cancel_date=cancelled,
                cancel_reason=clean(row.cancel_reason) or '',
            ))
            info = vehicle_info.get(row.vehicle_id, {})
            acv = Decimal('0')
            if clean(info.get('msrp')) and clean(info.get('model_year')):
                acv = Decimal(str(estimated_acv(info['msrp'], int(info['model_year']), start)[0]))
            coverages[row.ref] = dict(
                liability=per_accident(bi), uninsured_motorist=per_accident(us_auto['umbi']),
                collision=acv if coll is not None else Decimal('0'),
                comprehensive=acv if comp is not None else Decimal('0'),
                medical_payments=Decimal(us_auto['medpay']), personal_injury_protection=Decimal(us_auto['pip']),
                roadside_assistance=us_auto['towing'], rental_reimbursement=us_auto['rental'],
            )
        Policy.objects.bulk_create(policies, batch_size=BATCH)
        ids = dict(lookup(Policy.objects, 'external_ref', list(coverages), 'external_ref', 'id'))
        PolicyCoverage.objects.bulk_create(
            [PolicyCoverage(policy_id=ids[ref], **values) for ref, values in coverages.items()], batch_size=BATCH)
        self._link_latest_policy(rows, ids, vehicle_ids)
        self.counts['policies'] = len(policies)
        all_refs = policy_vehicles.term_id + ':' + policy_vehicles.vehicle_id
        return dict(lookup(Policy.objects, 'external_ref', all_refs.tolist(), 'external_ref', 'id'))

    @staticmethod
    def _link_latest_policy(rows, policy_ids, vehicle_ids):
        """Point each vehicle at its most recent imported term."""
        latest = rows.sort_values('term_start').groupby('vehicle_id').ref.last()
        to_update = []
        for vehicle_id, ref in latest.items():
            vehicle = Vehicle(pk=vehicle_ids[vehicle_id], policy_id=policy_ids[ref])
            to_update.append(vehicle)
        Vehicle.objects.bulk_update(to_update, ['policy'], batch_size=BATCH)

    # -- claims ---------------------------------------------------------------------------------

    def _claims(self, claims, features, siu, users, vehicle_ids, policy_ids):
        """Returns claim_id -> Claim pk."""
        existing = {row[0] for row in lookup(Claim.objects, 'external_ref', claims.claim_id.tolist(), 'external_ref')}
        new = claims[~claims.claim_id.isin(existing)]

        by_claim = defaultdict(list)
        for row in features[features.claim_id.isin(new.claim_id)].itertuples(index=False):
            by_claim[row.claim_id].append({
                'coverage': row.coverage, 'loss_amount': clean(row.loss_amount) or 0, 'acv': clean(row.acv),
                'subtype': clean(row.loss_subtype),
            })
        # SIU outcomes are the one label a real carrier has; ground truth is never imported.
        outcomes = {
            row.claim_id: (SIU_OUTCOMES[row.outcome], as_date(row.closed_date))
            for row in siu.itertuples(index=False) if row.outcome in SIU_OUTCOMES
        }

        rows = []
        for row in new.itertuples(index=False):
            claim_features = by_claim.get(row.claim_id, [])
            loss = pd.Timestamp(row.loss_datetime)
            status = CLAIM_STATUSES.get(row.claim_status, 'under_review')
            outcome, outcome_date = outcomes.get(row.claim_id, ('', None))
            place = ', '.join(part for part in (clean(row.loss_city), clean(row.loss_state)) if part)
            rows.append(Claim(
                external_ref=row.claim_id, claim_number=row.claim_number,
                customer_id=users[row.customer_id], vehicle_id=vehicle_ids[row.vehicle_id],
                policy_id=policy_ids[f'{row.term_id}:{row.vehicle_id}'],
                incident_date=loss.date(), incident_time=loss.time(),
                incident_type=INCIDENT_TYPES.get(row.loss_cause, 'other'), incident_severity=severity(claim_features),
                location=f'{place} {clean(row.loss_zip) or ""}'.strip(), loss_cause=row.loss_cause,
                number_of_vehicles=as_int(row.vehicles_involved) or 1,
                injuries=any(f['coverage'] in INJURY_COVERAGES for f in claim_features),
                property_damage=any(f['subtype'] == 'PROPERTY' for f in claim_features),
                police_report=bool(clean(row.police_report_flag)),
                police_report_number=clean(row.police_report_number) or '',
                claim_amount=money(sum(f['loss_amount'] for f in claim_features)) or Decimal('0'),
                description=clean(row.description) or '', status=status,
                closed_at=as_datetime(row.closed_date) if status in ('closed', 'rejected') else None,
                reported_at=as_datetime(row.report_datetime), reported_by=clean(row.reported_by) or '',
                report_channel=clean(row.report_channel) or '', loss_state=clean(row.loss_state) or '',
                loss_city=clean(row.loss_city) or '', loss_zip=clean(row.loss_zip) or '',
                loss_location_type=clean(row.loss_location_type) or '', fault_indicator=clean(row.fault_indicator) or '',
                occupants_in_vehicle=as_int(row.occupants_in_vehicle), operator_listed=clean(row.operator_listed),
                operator_age=as_int(row.operator_age), odometer_at_loss=as_int(row.odometer_at_loss),
                catastrophe_code=clean(row.catastrophe_code) or '',
                attorney_represented=bool(clean(row.attorney_represented)),
                paid_total=money(row.paid_total) or 0, reserve_total=money(row.reserve_total) or 0,
                recovery_total=money(row.recovery_total) or 0,
                total_loss_outcome=bool(clean(row.total_loss_flag)) if status == 'closed' else None,
                fraud_outcome=outcome, fraud_outcome_date=outcome_date,
            ))
        Claim.objects.bulk_create(rows, batch_size=BATCH)
        self.counts['claims'] = len(rows)
        self.counts['siu outcomes'] = sum(1 for claim in rows if claim.fraud_outcome)
        return dict(lookup(Claim.objects, 'external_ref', claims.claim_id.tolist(), 'external_ref', 'id'))

    def _features(self, features, claim_ids):
        existing = {row[0] for row in lookup(ClaimFeature.objects, 'external_ref', features.feature_id.tolist(), 'external_ref')}
        new = features[~features.feature_id.isin(existing) & features.claim_id.isin(claim_ids)]
        rows = [ClaimFeature(
            external_ref=row.feature_id, claim_id=claim_ids[row.claim_id], coverage=row.coverage,
            loss_subtype=clean(row.loss_subtype) or '', claimant_ref=clean(row.claimant_id) or '',
            claimant_role=clean(row.claimant_role) or '', injury_type=clean(row.injury_type) or '',
            attorney_ref=clean(row.attorney_id) or '', attorney_retained_date=as_date(row.attorney_retained_date),
            repair_vendor_ref=clean(row.repair_vendor_id) or '', tp_vehicle_vin=clean(row.tp_vehicle_vin) or '',
            acv=money(row.acv), loss_amount=money(row.loss_amount) or 0,
            deductible_applied=money(row.deductible_applied) or 0, limit_applied=money(row.limit_applied),
            tow_storage_amount=money(row.tow_storage_amount) or 0, rental_days=as_int(row.rental_days),
            paid_amount=money(row.paid_amount) or 0, reserve_amount=money(row.reserve_amount) or 0,
            total_loss=bool(clean(row.total_loss_flag)), status=clean(row.status) or '',
            open_date=as_date(row.open_date), close_date=as_date(row.close_date),
        ) for row in new.itertuples(index=False)]
        ClaimFeature.objects.bulk_create(rows, batch_size=BATCH)
        self.counts['claim features'] = len(rows)
        self._backfill_feature_parties(features[features.feature_id.isin(existing)])

    def _backfill_feature_parties(self, features):
        """Fill repair shop and other-vehicle VIN on lines imported before fraud model v2 needed them."""
        features = features[features.repair_vendor_id.notna() | features.tp_vehicle_vin.notna()]
        values = {row.feature_id: (clean(row.repair_vendor_id) or '', clean(row.tp_vehicle_vin) or '')
                  for row in features.itertuples(index=False)}
        refs, to_update = list(values), []
        for start in range(0, len(refs), 500):
            chunk = refs[start:start + 500]
            for line in ClaimFeature.objects.filter(external_ref__in=chunk, repair_vendor_ref='', tp_vehicle_vin=''):
                line.repair_vendor_ref, line.tp_vehicle_vin = values[line.external_ref]
                to_update.append(line)
        ClaimFeature.objects.bulk_update(to_update, ['repair_vendor_ref', 'tp_vehicle_vin'], batch_size=BATCH)
        self.counts['lines backfilled'] = len(to_update)

    # -- fraud model v2 inputs ------------------------------------------------------------------

    def _providers(self, providers):
        existing = {row[0] for row in lookup(ServiceProvider.objects, 'external_ref', providers.provider_id.tolist(), 'external_ref')}
        rows = [ServiceProvider(
            external_ref=row.provider_id, provider_type=clean(row.provider_type) or '', name=clean(row.name) or '',
            state=clean(row.state) or '', established_date=as_date(row.established_date),
            drp_flag=bool(clean(row.drp_flag)), labor_rate=money(row.labor_rate),
        ) for row in providers.itertuples(index=False) if row.provider_id not in existing]
        ServiceProvider.objects.bulk_create(rows, batch_size=BATCH)
        self.counts['providers'] = len(rows)

    def _parties(self, persons, features):
        """Contact keys of third-party claimants on the imported claim lines (hashes only)."""
        persons = persons[persons.person_id.isin(features.claimant_id)]
        existing = {row[0] for row in lookup(ClaimParty.objects, 'external_ref', persons.person_id.tolist(), 'external_ref')}
        rows = [ClaimParty(
            external_ref=row.person_id, phone_key=contact_key(clean(row.phone)) or '',
            address_key=contact_key(customer_address_text(clean(row.address), clean(row.city), clean(row.state),
                                                          clean(row.zip))) or '',
        ) for row in persons.itertuples(index=False) if row.person_id not in existing]
        ClaimParty.objects.bulk_create(rows, batch_size=BATCH)
        self.counts['claim parties'] = len(rows)

    def _estimate_lines(self, lines, claim_ids):
        lines = lines[lines.claim_id.isin(claim_ids)]
        existing = {row[0] for row in lookup(EstimateLine.objects, 'external_ref', lines.estimate_line_id.tolist(), 'external_ref')}
        rows = [EstimateLine(
            external_ref=row.estimate_line_id, claim_id=claim_ids[row.claim_id], zone=clean(row.zone) or '',
            operation=clean(row.operation) or '', part_name=(clean(row.part_name) or '')[:80],
            body_labor_hours=money(row.body_labor_hours) or 0, labor_rate=money(row.labor_rate),
            line_amount=money(row.line_amount) or 0, is_supplement=bool(clean(row.is_supplement)),
            written_date=as_date(row.written_date),
        ) for row in lines.itertuples(index=False) if row.estimate_line_id not in existing]
        EstimateLine.objects.bulk_create(rows, batch_size=BATCH)
        self.counts['estimate lines'] = len(rows)

    def _medical_bills(self, bills, claim_ids):
        bills = bills[bills.claim_id.isin(claim_ids)]
        existing = {row[0] for row in lookup(MedicalBill.objects, 'external_ref', bills.bill_id.tolist(), 'external_ref')}
        rows = [MedicalBill(
            external_ref=row.bill_id, claim_id=claim_ids[row.claim_id], claimant_ref=clean(row.claimant_id) or '',
            provider_ref=clean(row.provider_id) or '', service_date=as_date(row.service_date),
            service_code=clean(row.service_code) or '', billed_amount=money(row.billed_amount) or 0,
            allowed_amount=money(row.allowed_amount),
        ) for row in bills.itertuples(index=False) if row.bill_id not in existing]
        MedicalBill.objects.bulk_create(rows, batch_size=BATCH)
        self.counts['medical bills'] = len(rows)
