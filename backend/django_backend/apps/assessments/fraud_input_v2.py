"""Fraud model v2 inputs for claims in the app database.

Builds the raw frames defined in common/fraud_features_v2.py from the app's tables, then calls the
same build_features() the training script uses (backend/ml/lumora/train_fraud_model_v2.py).

    claims, lines          as v1 (apps/assessments/fraud_input.py)
    links                  ClaimFeature attorney, repair shop, other vehicle and third-party claimant,
                           ClaimParty phone and address keys, MedicalBill provider
    history_links          the same parties on EARLIER claims, so their counts match training
    vendors                ServiceProvider rows for the claim's repair shops
    households             customers sharing the policyholder's address or phone, joined by the loss
    estimates, medical     EstimateLine and MedicalBill rows (documents stage)
"""
import pandas as pd
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.accounts.models import Role
from apps.claims.models import Claim, ClaimFeature, ClaimParty, EstimateLine, MedicalBill, ServiceProvider
from common import fraud_features as v1
from common import fraud_features_v2 as v2

from .fraud_input import _loss_datetime, _raw_claim, _raw_lines, earlier_claims

# Third-party claimants: Lumora's claimant ids. The insured and their drivers are left out, as in training.
THIRD_PARTY_PREFIX = 'CLT'
_LINE_KINDS = (('attorney', 'attorney_ref'), ('repair_vendor', 'repair_vendor_ref'), ('tp_vin', 'tp_vehicle_vin'))


def stage_for_claim(claim):
    """'documents' once the claim has an estimate or medical bills, 'early' before that."""
    has_documents = (EstimateLine.objects.filter(claim=claim).exists()
                     or MedicalBill.objects.filter(claim=claim).exists())
    return 'documents' if has_documents else 'early'


def _claim_links(claim, stage):
    """The parties on this claim, as (kind, entity) pairs."""
    pairs = set()
    lines = list(ClaimFeature.objects.filter(claim=claim).values_list(
        'attorney_ref', 'repair_vendor_ref', 'tp_vehicle_vin', 'claimant_ref'))
    for attorney, vendor, vin, claimant in lines:
        for kind, value in zip(('attorney', 'repair_vendor', 'tp_vin'), (attorney, vendor, vin)):
            if value:
                pairs.add((kind, value))
        if claimant and claimant.startswith(THIRD_PARTY_PREFIX):
            pairs.add(('claimant', claimant))
    claimants = [entity for kind, entity in pairs if kind == 'claimant']
    for phone_key, address_key in ClaimParty.objects.filter(external_ref__in=claimants).values_list(
            'phone_key', 'address_key'):
        if phone_key:
            pairs.add(('claimant_phone', phone_key))
        if address_key:
            pairs.add(('claimant_address', address_key))
    if stage == 'documents':
        for provider in MedicalBill.objects.filter(claim=claim).values_list('provider_ref', flat=True).distinct():
            if provider:
                pairs.add(('medical_provider', provider))
    return pairs


def _history_links(claim, pairs):
    """Earlier claims (by loss time) that share any of `pairs`, as link rows with their loss times."""
    by_kind = {}
    for kind, entity in pairs:
        by_kind.setdefault(kind, set()).add(entity)
    rows = []  # (claim_id, kind, entity)
    for kind, field in _LINE_KINDS:
        if by_kind.get(kind):
            rows += [(cid, kind, value) for cid, value in ClaimFeature.objects.filter(
                **{f'{field}__in': by_kind[kind]}).values_list('claim_id', field)]
    claimants = set(by_kind.get('claimant', ()))
    party_refs = {
        'claimant_phone': dict(ClaimParty.objects.filter(phone_key__in=by_kind.get('claimant_phone', ()))
                               .values_list('external_ref', 'phone_key')),
        'claimant_address': dict(ClaimParty.objects.filter(address_key__in=by_kind.get('claimant_address', ()))
                                 .values_list('external_ref', 'address_key')),
    }
    wanted = claimants | set(party_refs['claimant_phone']) | set(party_refs['claimant_address'])
    for cid, ref in ClaimFeature.objects.filter(claimant_ref__in=wanted).values_list('claim_id', 'claimant_ref'):
        if ref in claimants:
            rows.append((cid, 'claimant', ref))
        for kind, refs in party_refs.items():
            if ref in refs:
                rows.append((cid, kind, refs[ref]))
    if by_kind.get('medical_provider'):
        rows += [(cid, 'medical_provider', value) for cid, value in MedicalBill.objects.filter(
            provider_ref__in=by_kind['medical_provider']).values_list('claim_id', 'provider_ref')]

    frame = pd.DataFrame(rows, columns=v2.RAW_LINK_COLUMNS).drop_duplicates()
    others = Claim.objects.filter(pk__in=set(frame.claim_id) - {claim.pk}, incident_date__lte=claim.incident_date)
    loss = {other.pk: pd.Timestamp(_loss_datetime(other))
            for other in others.only('pk', 'incident_date', 'incident_time')}
    frame = frame[frame.claim_id.isin(loss)]
    return frame.assign(loss_datetime=frame.claim_id.map(loss))


def _households(claim, area_states):
    """The policyholder's household counts as of the loss, computed in the database."""
    user = claim.customer
    joined_by = _loss_datetime(claim)
    customers = get_user_model().objects.filter(role=Role.CUSTOMER)
    if timezone.is_naive(joined_by):
        joined_by = timezone.make_aware(joined_by)
    address = (user.address or '').strip()
    phone = (user.phone or '').strip()
    profile = getattr(user, 'customer_profile', None)
    return pd.DataFrame([{
        'claim_id': claim.pk,
        'address_households': (customers.filter(address=address, date_joined__lte=joined_by).count()
                               if address else None),
        'phone_households': customers.filter(phone=phone, date_joined__lte=joined_by).count() if phone else None,
        'phone_out_of_state': v2.phone_out_of_state(phone, profile.license_state if profile else '', area_states),
    }], columns=v2.RAW_HOUSEHOLD_COLUMNS)


def fraud_v2_features_for_claim(claim, area_states, stage=None):
    """Model inputs for one claim at `stage` (default: stage_for_claim), as a one-row frame."""
    stage = stage or stage_for_claim(claim)
    # v1 history: the customer's and vehicle's earlier claims, exactly as v1 builds them.
    claims = [*earlier_claims(claim), claim]
    raw = pd.DataFrame([_raw_claim(c) for c in claims], columns=v1.RAW_CLAIM_COLUMNS)
    lines = _raw_lines(claims)

    pairs = _claim_links(claim, stage)
    links = pd.DataFrame([(claim.pk, kind, entity) for kind, entity in pairs], columns=v2.RAW_LINK_COLUMNS)
    vendor_refs = [entity for kind, entity in pairs if kind == 'repair_vendor']
    vendors = pd.DataFrame([
        {'claim_id': claim.pk, 'established_date': p.established_date, 'drp_flag': p.drp_flag,
         'labor_rate': float(p.labor_rate) if p.labor_rate is not None else None}
        for p in ServiceProvider.objects.filter(external_ref__in=vendor_refs)
    ], columns=v2.RAW_VENDOR_COLUMNS)
    estimates = pd.DataFrame([
        {'claim_id': claim.pk, 'line_amount': float(e.line_amount), 'is_supplement': e.is_supplement,
         'operation': e.operation, 'body_labor_hours': float(e.body_labor_hours), 'zone': e.zone,
         'labor_rate': float(e.labor_rate) if e.labor_rate is not None else None}
        for e in EstimateLine.objects.filter(claim=claim)
    ], columns=v2.RAW_ESTIMATE_COLUMNS)
    medical = pd.DataFrame([
        {'claim_id': claim.pk, 'service_date': m.service_date, 'service_code': m.service_code,
         'billed_amount': float(m.billed_amount), 'provider_id': m.provider_ref}
        for m in MedicalBill.objects.filter(claim=claim)
    ], columns=v2.RAW_MEDICAL_COLUMNS)

    features = v2.build_features(raw, lines, links, vendors, _households(claim, area_states),
                                 estimates, medical, stage=stage, history_links=_history_links(claim, pairs))
    return features.loc[[claim.pk]], stage
