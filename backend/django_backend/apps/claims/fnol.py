"""First notice of loss (FNOL) details for US claims.

The values match the Lumora data the fraud and repair-cost models were trained on, so a claim filed
in the app reaches the models with the same codes (common/fraud_features.py, common/repair_features.py).
"""

US_STATE_CODES = {
    'AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DE', 'DC', 'FL', 'GA', 'HI', 'ID', 'IL', 'IN', 'IA', 'KS',
    'KY', 'LA', 'ME', 'MD', 'MA', 'MI', 'MN', 'MS', 'MO', 'MT', 'NE', 'NV', 'NH', 'NJ', 'NM', 'NY', 'NC',
    'ND', 'OH', 'OK', 'OR', 'PA', 'RI', 'SC', 'SD', 'TN', 'TX', 'UT', 'VT', 'VA', 'WA', 'WV', 'WI', 'WY',
}

LOSS_LOCATION_TYPES = {
    'HIGHWAY', 'FREEWAY_ON_RAMP', 'ARTERIAL_ROAD', 'RESIDENTIAL_STREET', 'RURAL_ROAD', 'INTERSECTION',
    'PARKING_LOT', 'RESIDENCE', 'WORKPLACE', 'AIRPORT_PICKUP_ZONE', 'ENTERTAINMENT_VENUE',
}

# Claim.incident_type -> Lumora loss_cause for losses that are not collisions.
_NON_COLLISION_CAUSES = {
    'theft': 'THEFT', 'vandalism': 'VANDALISM', 'fire': 'FIRE', 'water_damage': 'FLOOD',
    'hail': 'WEATHER', 'animal': 'ANIMAL', 'glass': 'GLASS',
}


def default_fault(incident_type):
    """Losses other than collisions are no-fault events; a collision's fault must be asked."""
    return '' if incident_type == 'collision' else 'NO_FAULT_EVENT'


def derive_loss_cause(incident_type, number_of_vehicles, fault_indicator):
    """Lumora loss_cause for a claim filed in the app ('' when it cannot be told)."""
    if incident_type == 'collision':
        if fault_indicator == 'NOT_AT_FAULT':
            return 'NAF'
        return 'AF_MULTI' if (number_of_vehicles or 1) > 1 else 'AF_SINGLE'
    return _NON_COLLISION_CAUSES.get(incident_type, '')
