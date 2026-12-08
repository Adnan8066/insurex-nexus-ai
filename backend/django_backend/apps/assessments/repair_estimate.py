"""Rule-based US repair-cost estimate, used when the US repair-cost model is not installed.

    estimate = share of the vehicle's actual cash value (ACV) for the reported severity

ACV comes from the same estimate the rating engine uses (MSRP reduced for age, with a floor;
apps/policies/services/rating.py). A repair costing more than 75% of ACV is settled as a total
loss at ACV.

Calibration (Lumora synthetic US book, claims that were not total losses, collision and
comprehensive lines with an ACV):
    minor     6% of ACV   25th percentile of repair cost / ACV
    moderate 15% of ACV   median
    major    35% of ACV   75th percentile
    glass    $725         median glass claim
These are rough figures from synthetic data. The trained model (ml_service.predict_repair_cost_lumora)
is more accurate; replace both with the carrier's own settled claims before relying on them.
"""
from datetime import date

from apps.claims.models import IncidentType, PartDamageSeverity, VehiclePart

ACV_SHARE_BY_SEVERITY = {'minor': 0.06, 'moderate': 0.15, 'major': 0.35}
GLASS_COST = 725.0
MINIMUM_REPAIR = 300.0
TOTAL_LOSS_SHARE = 0.75
# Working days in the shop per severity (assumption), for the repair-time figure.
REPAIR_DAYS = {'minor': 3, 'moderate': 7, 'major': 21, 'total_loss': None}

# Synthetic US base inputs from backend/data/us/motorsynth/refdata.py:
# replacement part price (USD), installation hours, and refinishing hours.
PART_REPLACEMENT = {
    VehiclePart.FRONT_BUMPER: (480, 2, 3),
    VehiclePart.REAR_BUMPER: (450, 2, 3),
    VehiclePart.BONNET: (720, 1.2, 3.6),
    VehiclePart.FRONT_GRILLE: (290, 0.6, 0),
    VehiclePart.LEFT_HEADLIGHT: (650, 0.8, 0),
    VehiclePart.RIGHT_HEADLIGHT: (650, 0.8, 0),
    VehiclePart.LEFT_TAIL_LIGHT: (310, 0.5, 0),
    VehiclePart.RIGHT_TAIL_LIGHT: (310, 0.5, 0),
    VehiclePart.LEFT_FRONT_DOOR: (960, 3.2, 3),
    VehiclePart.RIGHT_FRONT_DOOR: (960, 3.2, 3),
    VehiclePart.LEFT_REAR_DOOR: (910, 3, 3),
    VehiclePart.RIGHT_REAR_DOOR: (910, 3, 3),
    VehiclePart.WINDSHIELD: (520, 1.5, 0),
    VehiclePart.ROOF_PANEL: (880, 12, 4),
    VehiclePart.SIDE_MIRROR: (380, 0.5, 0.6),
    VehiclePart.FENDER: (390, 1.8, 2.8),
    VehiclePart.LEFT_REAR_QUARTER_PANEL: (620, 9, 3),
    VehiclePart.RIGHT_REAR_QUARTER_PANEL: (620, 9, 3),
    VehiclePart.TRUNK_LID: (950, 2, 3.5),
    VehiclePart.RADIATOR: (390, 2, 0),
}
BODY_RATE = 60
REFINISH_RATE_WITH_MATERIALS = 95
# Preliminary allowances for light repair, substantial repair, and replacement.
PART_DAMAGE_SHARE = {
    PartDamageSeverity.MINOR: 0.25,
    PartDamageSeverity.MODERATE: 0.60,
    PartDamageSeverity.SEVERE: 1.00,
}


class RepairEstimateUnavailable(ValueError):
    """The claim lacks what the estimate needs (vehicle MSRP or purchase price, and year)."""


def vehicle_acv(vehicle, on_date):
    """(ACV, vehicle age in years) from the vehicle's MSRP, or its purchase price when no MSRP is recorded."""
    from apps.policies.services.rating import estimated_acv

    price = (vehicle.msrp or vehicle.purchase_price) if vehicle else None
    if not price:
        raise RepairEstimateUnavailable('The vehicle has no MSRP or purchase price, so its value cannot be worked out.')
    if not vehicle.year:
        raise RepairEstimateUnavailable('The vehicle has no model year, so its value cannot be worked out.')
    acv, age = estimated_acv(price, vehicle.year, on_date)
    return float(acv), age


def estimate_reported_damage(claim):
    """Estimate visible collision damage. Unidentified components need an inspection."""
    if claim.incident_type != IncidentType.COLLISION or not claim.vehicle_damage:
        return None

    line_items = []
    for part in VehiclePart:
        severity = claim.vehicle_damage.get(part)
        if severity is None:
            continue
        cost = None
        if part in PART_REPLACEMENT:
            price, install_hours, refinish_hours = PART_REPLACEMENT[part]
            replacement_cost = price + install_hours * BODY_RATE + refinish_hours * REFINISH_RATE_WITH_MATERIALS
            cost = round(replacement_cost * PART_DAMAGE_SHARE[severity], 2)
        line_items.append({'part': part, 'severity': severity, 'cost': cost})

    priced_items = [item['cost'] for item in line_items if item['cost'] is not None]
    return {
        'total': round(sum(priced_items), 2) if priced_items else None,
        'line_items': line_items,
    }


def estimate_repair_cost(claim):
    """Return the same shape as the model result: cost, breakdown, time_estimate, comparable_count."""
    on_date = claim.incident_date or date.today()
    acv, age = vehicle_acv(claim.vehicle, on_date)
    severity = claim.incident_severity or 'moderate'
    glass = claim.incident_type == 'glass'

    if severity == 'total_loss':
        cost = acv
    elif glass:
        cost = GLASS_COST
    else:
        cost = max(MINIMUM_REPAIR, acv * ACV_SHARE_BY_SEVERITY.get(severity, ACV_SHARE_BY_SEVERITY['moderate']))
    total_loss = severity == 'total_loss' or cost > TOTAL_LOSS_SHARE * acv
    if total_loss:
        cost = acv
    return {
        'cost': round(cost, 2),
        'breakdown': {
            'method': 'Share of the vehicle value (ACV) for the reported severity (US rule of thumb)',
            'severity': severity,
            'actual_cash_value': round(acv, 2),
            'vehicle_age_years': age,
            'total_loss': total_loss,
        },
        'time_estimate': None if total_loss else (1 if glass else REPAIR_DAYS.get(severity)),
        'comparable_count': None,
    }
