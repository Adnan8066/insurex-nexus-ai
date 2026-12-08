// Single source of truth for backend choice values. Keep in sync with the Django TextChoices.

// apps/claims/models.py ClaimStatus, in lifecycle order
export const CLAIM_STATUSES = [
  { value: 'submitted', label: 'Submitted' },
  { value: 'under_review', label: 'Under Review' },
  { value: 'ai_assessment', label: 'AI Assessment' },
  { value: 'investigation', label: 'Investigation' },
  { value: 'approved', label: 'Approved' },
  { value: 'rejected', label: 'Rejected' },
  { value: 'repair_settlement', label: 'Repair / Settlement' },
  { value: 'closed', label: 'Closed' },
]

// Statuses still waiting for a decision.
export const PENDING_CLAIM_STATUSES = ['submitted', 'under_review', 'ai_assessment', 'investigation']

// apps/claims/models.py IncidentType
export const INCIDENT_TYPES = [
  { value: 'collision', label: 'Collision', hint: 'Hit another vehicle or an object' },
  { value: 'comprehensive', label: 'Other damage (comprehensive)', hint: 'Damage not caused by a collision' },
  { value: 'theft', label: 'Theft', hint: 'Vehicle or parts stolen' },
  { value: 'vandalism', label: 'Vandalism', hint: 'Deliberate damage by someone else' },
  { value: 'fire', label: 'Fire', hint: 'Fire or explosion' },
  { value: 'water_damage', label: 'Flood / water damage', hint: 'Flooding or water entering the vehicle' },
  { value: 'hail', label: 'Hail / storm', hint: 'Hail, falling branches or storm damage' },
  { value: 'animal', label: 'Animal strike', hint: 'Hit an animal' },
  { value: 'glass', label: 'Glass breakage', hint: 'Windshield or windows only' },
  { value: 'other', label: 'Something else', hint: 'Describe it in your own words' },
]

// apps/claims/models.py IncidentSeverity
export const INCIDENT_SEVERITIES = [
  { value: 'minor', label: 'Minor', hint: 'Scratches or small dents; the car still drives normally' },
  { value: 'moderate', label: 'Moderate', hint: 'Body or bumper damage; the car may still drive' },
  { value: 'major', label: 'Major', hint: 'Serious damage, airbags deployed, or the car cannot be driven' },
  { value: 'total_loss', label: 'Total loss', hint: 'The car is likely beyond repair' },
]

// apps/claims/models.py VehiclePart and PartDamageSeverity
export const VEHICLE_PARTS = [
  { value: 'front_bumper', label: 'Front bumper' },
  { value: 'rear_bumper', label: 'Rear bumper' },
  { value: 'bonnet', label: 'Bonnet' },
  { value: 'front_grille', label: 'Front grille' },
  { value: 'left_headlight', label: 'Left headlight' },
  { value: 'right_headlight', label: 'Right headlight' },
  { value: 'left_tail_light', label: 'Left tail light' },
  { value: 'right_tail_light', label: 'Right tail light' },
  { value: 'left_front_door', label: 'Left front door' },
  { value: 'right_front_door', label: 'Right front door' },
  { value: 'left_rear_door', label: 'Left rear door' },
  { value: 'right_rear_door', label: 'Right rear door' },
  { value: 'windshield', label: 'Windshield' },
  { value: 'roof_panel', label: 'Roof panel' },
  { value: 'side_mirror', label: 'Side mirror' },
  { value: 'fender', label: 'Fender' },
  { value: 'left_rear_quarter_panel', label: 'Left rear quarter panel' },
  { value: 'right_rear_quarter_panel', label: 'Right rear quarter panel' },
  { value: 'trunk_lid', label: 'Trunk lid / liftgate' },
  { value: 'radiator', label: 'Radiator' },
  { value: 'other', label: 'Other components' },
]

export const PART_DAMAGE_SEVERITIES = [
  { value: 'minor', label: 'Minor' },
  { value: 'moderate', label: 'Moderate' },
  { value: 'severe', label: 'Severe' },
]

// US first notice of loss (apps/claims/fnol.py)
export const US_STATES = [
  ['AL', 'Alabama'], ['AK', 'Alaska'], ['AZ', 'Arizona'], ['AR', 'Arkansas'], ['CA', 'California'],
  ['CO', 'Colorado'], ['CT', 'Connecticut'], ['DE', 'Delaware'], ['DC', 'District of Columbia'], ['FL', 'Florida'],
  ['GA', 'Georgia'], ['HI', 'Hawaii'], ['ID', 'Idaho'], ['IL', 'Illinois'], ['IN', 'Indiana'], ['IA', 'Iowa'],
  ['KS', 'Kansas'], ['KY', 'Kentucky'], ['LA', 'Louisiana'], ['ME', 'Maine'], ['MD', 'Maryland'],
  ['MA', 'Massachusetts'], ['MI', 'Michigan'], ['MN', 'Minnesota'], ['MS', 'Mississippi'], ['MO', 'Missouri'],
  ['MT', 'Montana'], ['NE', 'Nebraska'], ['NV', 'Nevada'], ['NH', 'New Hampshire'], ['NJ', 'New Jersey'],
  ['NM', 'New Mexico'], ['NY', 'New York'], ['NC', 'North Carolina'], ['ND', 'North Dakota'], ['OH', 'Ohio'],
  ['OK', 'Oklahoma'], ['OR', 'Oregon'], ['PA', 'Pennsylvania'], ['RI', 'Rhode Island'], ['SC', 'South Carolina'],
  ['SD', 'South Dakota'], ['TN', 'Tennessee'], ['TX', 'Texas'], ['UT', 'Utah'], ['VT', 'Vermont'],
  ['VA', 'Virginia'], ['WA', 'Washington'], ['WV', 'West Virginia'], ['WI', 'Wisconsin'], ['WY', 'Wyoming'],
].map(([value, label]) => ({ value, label }))

export const LOSS_LOCATION_TYPES = [
  { value: 'HIGHWAY', label: 'Highway or interstate' },
  { value: 'FREEWAY_ON_RAMP', label: 'Freeway on- or off-ramp' },
  { value: 'ARTERIAL_ROAD', label: 'Main road' },
  { value: 'RESIDENTIAL_STREET', label: 'Residential street' },
  { value: 'RURAL_ROAD', label: 'Rural road' },
  { value: 'INTERSECTION', label: 'Intersection' },
  { value: 'PARKING_LOT', label: 'Parking lot or garage' },
  { value: 'RESIDENCE', label: 'At home (driveway or garage)' },
  { value: 'WORKPLACE', label: 'At work' },
  { value: 'AIRPORT_PICKUP_ZONE', label: 'Airport pick-up area' },
  { value: 'ENTERTAINMENT_VENUE', label: 'Stadium, mall or venue' },
]

export const FAULT_OPTIONS = [
  { value: 'AT_FAULT', label: 'Our driver caused it' },
  { value: 'NOT_AT_FAULT', label: 'The other driver caused it' },
  { value: 'NO_FAULT_EVENT', label: 'No one (weather, animal, theft, parked)' },
]

export const REPORTED_BY_OPTIONS = [
  { value: 'INSURED', label: 'Policyholder' },
  { value: 'AGENT', label: 'Agent' },
  { value: 'THIRD_PARTY', label: 'Other driver or their insurer' },
  { value: 'ATTORNEY', label: 'Attorney' },
  { value: 'VENDOR', label: 'Repair shop, tow or glass vendor' },
  { value: 'OTHER', label: 'Someone else' },
]

export const REPORT_CHANNELS = [
  { value: 'PHONE', label: 'Phone' },
  { value: 'AGENT', label: 'Through an agent' },
  { value: 'WEB', label: 'Website' },
  { value: 'APP', label: 'Mobile app' },
]

// apps/claims/models.py ClaimPriority
export const CLAIM_PRIORITIES = [
  { value: 'low', label: 'Low' },
  { value: 'medium', label: 'Medium' },
  { value: 'high', label: 'High' },
  { value: 'critical', label: 'Critical' },
]

// apps/vehicles/models.py VehicleStatus
export const VEHICLE_STATUSES = [
  { value: 'active', label: 'Active' },
  { value: 'sold', label: 'Sold' },
  { value: 'total_loss', label: 'Total Loss' },
  { value: 'salvage', label: 'Salvage' },
  { value: 'inactive', label: 'Inactive' },
]

// apps/policies/models.py PolicyType
export const POLICY_TYPES = [
  { value: 'auto_comprehensive', label: 'Comprehensive Auto' },
  { value: 'auto_collision', label: 'Collision Auto' },
  { value: 'auto_liability', label: 'Liability Auto' },
  { value: 'homeowners', label: 'Homeowners' },
  { value: 'renters', label: 'Renters' },
  { value: 'umbrella', label: 'Umbrella' },
]

// apps/policies/models.py PolicyStatus
export const POLICY_STATUSES = [
  { value: 'active', label: 'Active' },
  { value: 'pending', label: 'Pending' },
  { value: 'suspended', label: 'Suspended' },
  { value: 'expired', label: 'Expired' },
  { value: 'cancelled', label: 'Cancelled' },
]

// backend/django_backend/common/risk.py
export const FRAUD_MODERATE_THRESHOLD = 30
export const FRAUD_HIGH_THRESHOLD = 65

export function fraudRiskLevel(score) {
  const value = Number(score) || 0
  if (value > FRAUD_HIGH_THRESHOLD) return 'high'
  if (value >= FRAUD_MODERATE_THRESHOLD) return 'medium'
  return 'low'
}

export function labelFor(options, value, fallback = '—') {
  if (!value) return fallback
  return options.find((option) => option.value === value)?.label
    || String(value).replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}
