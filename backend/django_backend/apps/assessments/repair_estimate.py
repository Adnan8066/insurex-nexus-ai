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

ACV_SHARE_BY_SEVERITY = {'minor': 0.06, 'moderate': 0.15, 'major': 0.35}
GLASS_COST = 725.0
MINIMUM_REPAIR = 300.0
TOTAL_LOSS_SHARE = 0.75
# Working days in the shop per severity (assumption), for the repair-time figure.
REPAIR_DAYS = {'minor': 3, 'moderate': 7, 'major': 21, 'total_loss': None}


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
