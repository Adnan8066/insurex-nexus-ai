"""US personal auto physical-damage payout, with an audit record of every input.

    repair:      payout = repair cost - deductible
    total loss:  payout = actual cash value (ACV) - deductible

The deductible is the one for the coverage that pays the loss: collision for a collision, comprehensive
for everything else (theft, fire, flood, hail, glass, animals, vandalism). A glass claim on a policy with
full glass cover has no deductible. When the policy does not carry that coverage, the payout is zero and
the record says why, for the adjuster to review.

A repair costing TOTAL_LOSS_SHARE or more of ACV (or a claim reported as a total loss) is settled at ACV.
US repairs are not depreciated. Sales tax and fees on a total loss, salvage retention and the exact
total-loss threshold vary by state and are left to the adjuster; the record notes this.
"""
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone

TOTAL_LOSS_SHARE = Decimal('0.75')
CENTS = Decimal('0.01')


def _money(value):
    return Decimal(str(value)).quantize(CENTS, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PayoutCalculation:
    gross_repair_cost: Decimal
    deductible: Decimal
    coverage: str
    covered: bool
    actual_cash_value: Decimal | None
    total_loss: bool
    payout_basis: Decimal
    payout: Decimal
    asset_age_years: int
    notes: list = field(default_factory=list)

    def as_dict(self):
        return {
            'method': 'us_auto_physical_damage_v1',
            'gross_repair_cost': str(self.gross_repair_cost),
            'coverage': self.coverage,
            'covered': self.covered,
            'deductible': str(self.deductible),
            'actual_cash_value': None if self.actual_cash_value is None else str(self.actual_cash_value),
            'total_loss': self.total_loss,
            'total_loss_threshold_share_of_acv': str(TOTAL_LOSS_SHARE),
            'payout_basis': str(self.payout_basis),
            'payout': str(self.payout),
            'asset_age_years': self.asset_age_years,
            'notes': list(self.notes),
        }


def calculate_claim_payout(*, repair_cost, deductible, actual_cash_value=None, covered=True,
                           coverage='COLL', reported_total_loss=False, asset_age_years=0, notes=None):
    """Pure calculation: see the module docstring."""
    cost = _money(repair_cost)
    excess = _money(deductible)
    if cost < 0 or excess < 0:
        raise ValueError('Repair cost and deductible must be non-negative.')
    acv = None if actual_cash_value is None else _money(actual_cash_value)
    notes = list(notes or [])
    total_loss = bool(acv is not None and (reported_total_loss or cost >= acv * TOTAL_LOSS_SHARE))
    basis = acv if total_loss else cost
    if total_loss:
        notes.append('Settled as a total loss at actual cash value. Check state rules for sales tax, '
                     'fees and salvage before approving.')
    payout = max(Decimal('0'), basis - excess) if covered else Decimal('0')
    return PayoutCalculation(
        gross_repair_cost=cost, deductible=excess, coverage=coverage, covered=covered,
        actual_cash_value=acv, total_loss=total_loss, payout_basis=_money(basis),
        payout=_money(payout), asset_age_years=int(asset_age_years), notes=notes,
    )


def _coverage_and_deductible(claim):
    """(coverage code, covered?, deductible, notes) from the policy's US coverage selections."""
    policy = claim.policy
    us_auto = (policy.coverage or {}).get('us_auto') if isinstance(policy.coverage, dict) else None
    collision = claim.incident_type == 'collision'
    code = 'COLL' if collision else 'COMP'
    if not us_auto:
        return code, True, Decimal(str(policy.deductible or 0)), [
            'The policy has no US coverage selections; the policy deductible was used.']
    deductible = us_auto.get('coll_deductible' if collision else 'comp_deductible')
    if deductible is None:
        name = 'collision' if collision else 'comprehensive'
        return code, False, Decimal('0'), [f'The policy does not include {name} coverage, so this loss is not covered '
                                           'for the vehicle. Review before deciding.']
    if claim.incident_type == 'glass' and us_auto.get('glass0'):
        return code, True, Decimal('0'), ['Full glass cover: no deductible on glass.']
    return code, True, Decimal(str(deductible)), []


def calculate_payout_for_claim(claim, repair_cost):
    """Apply the claim's coverage, deductible and vehicle value."""
    from apps.policies.services.rating import estimated_acv

    code, covered, deductible, notes = _coverage_and_deductible(claim)
    vehicle = claim.vehicle
    on_date = claim.incident_date or timezone.localdate()
    price = (vehicle.msrp or vehicle.purchase_price) if vehicle else None
    acv, age = None, 0
    if price and vehicle.year:
        acv, age = estimated_acv(price, vehicle.year, on_date)
    else:
        notes.append('The vehicle has no MSRP or purchase price, so its actual cash value and a total loss '
                     'could not be checked.')
    return calculate_claim_payout(
        repair_cost=repair_cost, deductible=deductible, actual_cash_value=acv, covered=covered, coverage=code,
        reported_total_loss=claim.incident_severity == 'total_loss' or bool(claim.total_loss_outcome),
        asset_age_years=age, notes=notes,
    )
