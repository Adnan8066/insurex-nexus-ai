"""Repair-cost model inputs for claims in the app database (see common/repair_features.py)."""
from datetime import datetime, time

import pandas as pd

from apps.claims.models import ClaimFeature
from common.repair_features import INJURY_COVERAGES, RAW_COLUMNS, build_features

from .fraud_input import _LOSS_CAUSES


def repair_features_for_claim(claim):
    """Model inputs for one claim. Claims filed in the app without coverage lines are treated as a
    collision claim when the incident is a collision, and comprehensive otherwise."""
    vehicle = claim.vehicle
    coverages = set(ClaimFeature.objects.filter(claim=claim).values_list('coverage', flat=True))
    if not coverages:
        coverages = {'COLL' if claim.incident_type == 'collision' else 'COMP'}
    row = {
        'claim_id': claim.pk,
        'loss_datetime': pd.Timestamp(datetime.combine(claim.incident_date, claim.incident_time or time(0, 0))),
        'loss_cause': claim.loss_cause or _LOSS_CAUSES.get(claim.incident_type),
        'has_coll': 'COLL' in coverages,
        'has_comp': 'COMP' in coverages,
        'has_umpd': 'UMPD' in coverages,
        'model_year': vehicle.year,
        'msrp': float(vehicle.msrp) if vehicle.msrp is not None else None,
        'segment': vehicle.segment or None,
        'adas_equipped': vehicle.adas_equipped,
        'odometer_at_loss': claim.odometer_at_loss,
        'loss_state': claim.loss_state or None,
        'loss_zip': claim.loss_zip or None,
        'loss_location_type': claim.loss_location_type or None,
        'fault_indicator': claim.fault_indicator or None,
        'vehicles_involved': claim.number_of_vehicles,
        'injuries': bool(claim.injuries or coverages & set(INJURY_COVERAGES)),
        'police_report_flag': claim.police_report,
        'catastrophe_code': claim.catastrophe_code or None,
    }
    return build_features(pd.DataFrame([row], columns=RAW_COLUMNS))
