"""Fraud model inputs for claims in the app database.

Builds the raw frames defined in common/fraud_features.py from Claim, Policy, Vehicle and
ClaimFeature rows, then calls the same build_features() the training script uses.
"""
from datetime import datetime, time

import pandas as pd
from django.db.models import Q

from apps.claims.models import Claim, ClaimFeature
from common.fraud_features import RAW_CLAIM_COLUMNS, RAW_LINE_COLUMNS, build_features

# The app's own incident types, for claims filed in the app rather than imported from Lumora.
_LOSS_CAUSES = {
    'collision': 'AF_SINGLE', 'theft': 'THEFT', 'vandalism': 'VANDALISM', 'fire': 'FIRE',
    'water_damage': 'FLOOD', 'hail': 'WEATHER', 'animal': 'ANIMAL', 'glass': 'GLASS',
}


def _loss_datetime(claim):
    return datetime.combine(claim.incident_date, claim.incident_time or time(0, 0))


def _naive(moment):
    if moment is None:
        return None
    return pd.Timestamp(moment).tz_convert(None) if pd.Timestamp(moment).tzinfo else pd.Timestamp(moment)


def _raw_claim(claim):
    policy, vehicle = claim.policy, claim.vehicle
    us_auto = (policy.coverage or {}).get('us_auto') or {}
    return {
        'claim_id': claim.pk,
        'customer_id': claim.customer_id,
        'vehicle_id': claim.vehicle_id,
        'loss_datetime': pd.Timestamp(_loss_datetime(claim)),
        'report_datetime': _naive(claim.reported_at or claim.submitted_at),
        'bind_datetime': _naive(policy.bound_at) if policy.bound_at else pd.Timestamp(policy.start_date),
        'term_start': pd.Timestamp(policy.start_date),
        'term_end': pd.Timestamp(policy.end_date),
        'renewal_seq': policy.renewal_seq,
        'new_business_flag': policy.new_business,
        'prior_lapse_days': policy.prior_lapse_days,
        'nsf_payment_count': policy.nsf_payment_count,
        'n_vehicles': policy.vehicles_on_term,
        'pip_limit': us_auto.get('pip') or 0,
        'medpay_limit': us_auto.get('medpay') or 0,
        'um_flag': bool(us_auto.get('umbi')),
        'state': policy.rating_state or None,
        'channel': policy.sales_channel or None,
        'payment_plan': policy.payment_plan or None,
        'model_year': vehicle.year,
        'msrp': float(vehicle.msrp) if vehicle.msrp is not None else None,
        'segment': vehicle.segment or None,
        'adas_equipped': vehicle.adas_equipped,
        'lienholder_flag': vehicle.lienholder_flag,
        'declared_usage': (vehicle.declared_usage or '').upper() or None,
        'declared_annual_miles': vehicle.declared_annual_miles,
        'vehicle_garaging_zip': vehicle.garaging_zip or None,
        'reported_by': claim.reported_by or None,
        'report_channel': claim.report_channel or None,
        'loss_cause': claim.loss_cause or _LOSS_CAUSES.get(claim.incident_type),
        'loss_location_type': claim.loss_location_type or None,
        'fault_indicator': claim.fault_indicator or None,
        'loss_state': claim.loss_state or None,
        'loss_zip': claim.loss_zip or None,
        'vehicles_involved': claim.number_of_vehicles,
        'occupants_in_vehicle': claim.occupants_in_vehicle,
        'police_report_flag': claim.police_report,
        'operator_listed': claim.operator_listed,
        'operator_age': claim.operator_age,
        'odometer_at_loss': claim.odometer_at_loss,
        'catastrophe_code': claim.catastrophe_code or None,
    }


def _raw_lines(claims):
    rows = [
        {'claim_id': line.claim_id, 'coverage': line.coverage, 'claimant_id': line.claimant_ref or None,
         'loss_amount': float(line.loss_amount), 'acv': float(line.acv) if line.acv is not None else None,
         'rental_days': line.rental_days, 'attorney_retained_date': line.attorney_retained_date,
         'tow_storage_amount': float(line.tow_storage_amount or 0)}
        for line in ClaimFeature.objects.filter(claim__in=[c.pk for c in claims])
    ]
    with_lines = {row['claim_id'] for row in rows}
    # Claims filed in the app have no coverage lines yet: use the claimed amount as one own-damage line.
    for claim in claims:
        if claim.pk not in with_lines:
            rows.append({
                'claim_id': claim.pk, 'coverage': 'COLL' if claim.incident_type == 'collision' else 'COMP',
                'claimant_id': f'customer-{claim.customer_id}', 'loss_amount': float(claim.claim_amount or 0),
                'acv': None, 'rental_days': None, 'attorney_retained_date': None, 'tow_storage_amount': 0.0,
            })
    # Tow and storage is a fraud model v2 input; v1 ignores the extra column.
    return pd.DataFrame(rows, columns=[*RAW_LINE_COLUMNS, 'tow_storage_amount'])


def fraud_features_for_claims(claims):
    """Model inputs for the given claims (computed together, so history counts only these claims)."""
    claims = list(claims)
    raw = pd.DataFrame([_raw_claim(claim) for claim in claims], columns=RAW_CLAIM_COLUMNS)
    return build_features(raw, _raw_lines(claims))


def earlier_claims(claim):
    """The customer's and vehicle's claims with an earlier loss (ties broken by pk), as in training."""
    loss = _loss_datetime(claim)
    return [
        other for other in Claim.objects.filter(Q(customer_id=claim.customer_id) | Q(vehicle_id=claim.vehicle_id))
        .exclude(pk=claim.pk).filter(incident_date__lte=claim.incident_date)
        .select_related('policy', 'vehicle')
        if (_loss_datetime(other), other.pk) < (loss, claim.pk)
    ]


def fraud_features_for_claim(claim):
    """Model inputs for one claim, counting the customer's and vehicle's earlier claims as history."""
    return fraud_features_for_claims([*earlier_claims(claim), claim]).loc[[claim.pk]]
