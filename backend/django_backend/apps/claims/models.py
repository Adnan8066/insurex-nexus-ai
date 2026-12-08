from django.db import models
from django.conf import settings
from django.utils.translation import gettext_lazy as _

class IncidentType(models.TextChoices):
    COLLISION = 'collision', _('Collision')
    COMPREHENSIVE = 'comprehensive', _('Comprehensive')
    THEFT = 'theft', _('Theft')
    VANDALISM = 'vandalism', _('Vandalism')
    FIRE = 'fire', _('Fire')
    WATER_DAMAGE = 'water_damage', _('Water Damage')
    HAIL = 'hail', _('Hail')
    ANIMAL = 'animal', _('Animal Strike')
    GLASS = 'glass', _('Glass Breakage')
    OTHER = 'other', _('Other')

class IncidentSeverity(models.TextChoices):
    MINOR = 'minor', _('Minor')
    MODERATE = 'moderate', _('Moderate')
    MAJOR = 'major', _('Major')
    TOTAL_LOSS = 'total_loss', _('Total Loss')

class VehiclePart(models.TextChoices):
    FRONT_BUMPER = 'front_bumper', _('Front bumper')
    REAR_BUMPER = 'rear_bumper', _('Rear bumper')
    BONNET = 'bonnet', _('Bonnet')
    FRONT_GRILLE = 'front_grille', _('Front grille')
    LEFT_HEADLIGHT = 'left_headlight', _('Left headlight')
    RIGHT_HEADLIGHT = 'right_headlight', _('Right headlight')
    LEFT_TAIL_LIGHT = 'left_tail_light', _('Left tail light')
    RIGHT_TAIL_LIGHT = 'right_tail_light', _('Right tail light')
    LEFT_FRONT_DOOR = 'left_front_door', _('Left front door')
    RIGHT_FRONT_DOOR = 'right_front_door', _('Right front door')
    LEFT_REAR_DOOR = 'left_rear_door', _('Left rear door')
    RIGHT_REAR_DOOR = 'right_rear_door', _('Right rear door')
    WINDSHIELD = 'windshield', _('Windshield')
    ROOF_PANEL = 'roof_panel', _('Roof panel')
    SIDE_MIRROR = 'side_mirror', _('Side mirror')
    FENDER = 'fender', _('Fender')
    LEFT_REAR_QUARTER_PANEL = 'left_rear_quarter_panel', _('Left rear quarter panel')
    RIGHT_REAR_QUARTER_PANEL = 'right_rear_quarter_panel', _('Right rear quarter panel')
    TRUNK_LID = 'trunk_lid', _('Trunk lid / liftgate')
    RADIATOR = 'radiator', _('Radiator')
    OTHER = 'other', _('Other components')

class PartDamageSeverity(models.TextChoices):
    MINOR = 'minor', _('Minor')
    MODERATE = 'moderate', _('Moderate')
    SEVERE = 'severe', _('Severe')

class ClaimStatus(models.TextChoices):
    SUBMITTED = 'submitted', _('Submitted')
    UNDER_REVIEW = 'under_review', _('Under Review')
    AI_ASSESSMENT = 'ai_assessment', _('AI Assessment')
    INVESTIGATION = 'investigation', _('Investigation')
    APPROVED = 'approved', _('Approved')
    REJECTED = 'rejected', _('Rejected')
    REPAIR_SETTLEMENT = 'repair_settlement', _('Repair/Settlement')
    CLOSED = 'closed', _('Closed')

class ClaimPriority(models.TextChoices):
    LOW = 'low', _('Low')
    MEDIUM = 'medium', _('Medium')
    HIGH = 'high', _('High')
    CRITICAL = 'critical', _('Critical')

class Claim(models.Model):
    claim_number = models.CharField(_('claim number'), max_length=20, unique=True)
    submission_key = models.UUIDField(_('submission key'), unique=True, null=True, blank=True, editable=False)
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='claims'
    )
    policy = models.ForeignKey(
        'policies.Policy',
        on_delete=models.CASCADE,
        related_name='claims'
    )
    vehicle = models.ForeignKey(
        'vehicles.Vehicle',
        on_delete=models.CASCADE,
        related_name='claims'
    )
    incident_date = models.DateField(_('incident date'))
    incident_time = models.TimeField(_('incident time'), blank=True, null=True)
    incident_type = models.CharField(_('incident type'), max_length=20, choices=IncidentType.choices)
    incident_severity = models.CharField(_('incident severity'), max_length=20, choices=IncidentSeverity.choices)
    vehicle_damage = models.JSONField(_('reported vehicle damage'), default=dict, blank=True)
    location = models.TextField(_('location'))
    latitude = models.DecimalField(_('latitude'), max_digits=9, decimal_places=6, blank=True, null=True)
    longitude = models.DecimalField(_('longitude'), max_digits=9, decimal_places=6, blank=True, null=True)
    number_of_vehicles = models.PositiveIntegerField(_('number of vehicles'), default=1)
    injuries = models.BooleanField(_('injuries'), default=False)
    injury_details = models.TextField(_('injury details'), blank=True)
    property_damage = models.BooleanField(_('property damage'), default=False)
    property_damage_details = models.TextField(_('property damage details'), blank=True)
    witnesses = models.BooleanField(_('witnesses'), default=False)
    witness_details = models.TextField(_('witness details'), blank=True)
    police_report = models.BooleanField(_('police report'), default=False)
    police_report_number = models.CharField(_('police report number'), max_length=50, blank=True)
    claim_amount = models.DecimalField(_('claim amount'), max_digits=12, decimal_places=2)
    estimated_repair_cost = models.DecimalField(_('estimated repair cost'), max_digits=12, decimal_places=2, blank=True, null=True)
    complexity_score = models.DecimalField(_('routing complexity score'), max_digits=4, decimal_places=3, default=0)
    description = models.TextField(_('description'), blank=True)
    status = models.CharField(_('status'), max_length=20, choices=ClaimStatus.choices, default=ClaimStatus.SUBMITTED)
    priority = models.CharField(_('priority'), max_length=20, choices=ClaimPriority.choices, default=ClaimPriority.MEDIUM)
    assigned_adjuster = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_claims'
    )
    assignment_status = models.CharField(_('assignment status'), max_length=20, default='pending')
    assignment_updated_at = models.DateTimeField(_('assignment updated at'), null=True, blank=True)
    assigned_investigator = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='investigated_claims'
    )
    ai_assessment = models.JSONField(_('AI assessment'), default=dict, blank=True)
    fraud_risk_score = models.DecimalField(_('fraud risk score'), max_digits=5, decimal_places=2, default=0)
    total_loss_probability = models.DecimalField(_('total loss probability'), max_digits=5, decimal_places=2, default=0)
    submitted_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    closed_at = models.DateTimeField(_('closed at'), blank=True, null=True)
    # Final result of the investigation, used later as the label for training fraud models.
    fraud_outcome = models.CharField(_('fraud outcome'), max_length=10, blank=True, choices=[
        ('fraud', _('Fraud')),
        ('genuine', _('Genuine')),
        ('unclear', _('Unclear')),
    ])
    fraud_outcome_date = models.DateField(_('fraud outcome date'), blank=True, null=True)
    fraud_outcome_note = models.TextField(_('fraud outcome note'), blank=True, max_length=500)

    # First notice of loss details (US claims; docs/US_MIGRATION_PLAN.md Phase 2). The fraud and
    # total-loss models read these, so app claims and imported Lumora claims carry the same facts.
    reported_at = models.DateTimeField(_('reported at'), blank=True, null=True)
    reported_by = models.CharField(_('reported by'), max_length=12, blank=True, choices=[
        ('INSURED', _('Insured')), ('AGENT', _('Agent')), ('THIRD_PARTY', _('Third party')),
        ('ATTORNEY', _('Attorney')), ('VENDOR', _('Vendor')), ('OTHER', _('Other')),
    ])
    report_channel = models.CharField(_('report channel'), max_length=10, blank=True, choices=[
        ('PHONE', _('Phone')), ('APP', _('App')), ('WEB', _('Web')), ('AGENT', _('Agent')),
    ])
    loss_cause = models.CharField(_('loss cause'), max_length=20, blank=True)
    loss_state = models.CharField(_('loss state'), max_length=2, blank=True)
    loss_city = models.CharField(_('loss city'), max_length=60, blank=True)
    loss_zip = models.CharField(_('loss ZIP code'), max_length=5, blank=True)
    loss_location_type = models.CharField(_('loss location type'), max_length=30, blank=True)
    fault_indicator = models.CharField(_('fault'), max_length=20, blank=True, choices=[
        ('AT_FAULT', _('At fault')), ('NOT_AT_FAULT', _('Not at fault')), ('NO_FAULT_EVENT', _('No-fault event')),
    ])
    occupants_in_vehicle = models.PositiveSmallIntegerField(_('occupants in vehicle'), blank=True, null=True)
    operator_listed = models.BooleanField(_('operator listed on policy'), blank=True, null=True)
    operator_age = models.PositiveSmallIntegerField(_('operator age'), blank=True, null=True)
    odometer_at_loss = models.PositiveIntegerField(_('odometer at loss'), blank=True, null=True)
    catastrophe_code = models.CharField(_('catastrophe code'), max_length=20, blank=True)
    attorney_represented = models.BooleanField(_('attorney represented'), default=False)
    # Financial totals across the claim's coverage features.
    paid_total = models.DecimalField(_('paid total'), max_digits=12, decimal_places=2, default=0)
    reserve_total = models.DecimalField(_('reserve total'), max_digits=12, decimal_places=2, default=0)
    recovery_total = models.DecimalField(_('recovery total'), max_digits=12, decimal_places=2, default=0)
    # Outcome label for the total-loss model; empty until the claim is settled.
    total_loss_outcome = models.BooleanField(_('settled as total loss'), blank=True, null=True)
    # Identifier in the source system (e.g. a Lumora claim_id), so imports can be re-run safely.
    external_ref = models.CharField(_('external reference'), max_length=40, unique=True, blank=True, null=True)

    class Meta:
        db_table = 'claims'
        verbose_name = _('claim')
        verbose_name_plural = _('claims')
        indexes = [
            models.Index(fields=['claim_number']),
            models.Index(fields=['customer']),
            models.Index(fields=['policy']),
            models.Index(fields=['vehicle']),
            models.Index(fields=['status']),
            models.Index(fields=['incident_date']),
            models.Index(fields=['assigned_adjuster']),
            models.Index(fields=['assigned_investigator']),
        ]
        ordering = ['-submitted_at']
    
    def __str__(self):
        return f"{self.claim_number} - {self.customer.get_full_name() or self.customer.email}"


class ClaimFeature(models.Model):
    """One coverage on a claim for one claimant (US claims: reserves and payments live here)."""

    COVERAGES = [
        ('BI', _('Bodily injury liability')), ('PD', _('Property damage liability')),
        ('COLL', _('Collision')), ('COMP', _('Comprehensive')), ('PIP', _('Personal injury protection')),
        ('MEDPAY', _('Medical payments')), ('UMBI', _('Uninsured motorist BI')),
        ('UMPD', _('Uninsured motorist PD')), ('RENTAL', _('Rental reimbursement')),
    ]
    INJURY_COVERAGES = {'BI', 'PIP', 'MEDPAY', 'UMBI'}

    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='features')
    coverage = models.CharField(_('coverage'), max_length=8, choices=COVERAGES)
    loss_subtype = models.CharField(_('loss subtype'), max_length=30, blank=True)
    claimant_ref = models.CharField(_('claimant'), max_length=40, blank=True, db_index=True)
    claimant_role = models.CharField(_('claimant role'), max_length=30, blank=True)
    injury_type = models.CharField(_('injury type'), max_length=40, blank=True)
    attorney_ref = models.CharField(_('attorney'), max_length=40, blank=True, db_index=True)
    attorney_retained_date = models.DateField(_('attorney retained'), blank=True, null=True)
    # The shop repairing the vehicle on this line (ServiceProvider.external_ref), and the other
    # party's vehicle. Fraud model v2 counts earlier claims that share either.
    repair_vendor_ref = models.CharField(_('repair shop'), max_length=40, blank=True, db_index=True)
    tp_vehicle_vin = models.CharField(_('other vehicle VIN'), max_length=17, blank=True, db_index=True)
    acv = models.DecimalField(_('actual cash value'), max_digits=12, decimal_places=2, blank=True, null=True)
    loss_amount = models.DecimalField(_('loss amount'), max_digits=12, decimal_places=2, default=0)
    deductible_applied = models.DecimalField(_('deductible applied'), max_digits=10, decimal_places=2, default=0)
    limit_applied = models.DecimalField(_('limit applied'), max_digits=12, decimal_places=2, blank=True, null=True)
    tow_storage_amount = models.DecimalField(_('tow and storage'), max_digits=10, decimal_places=2, default=0)
    rental_days = models.PositiveSmallIntegerField(_('rental days'), blank=True, null=True)
    paid_amount = models.DecimalField(_('paid'), max_digits=12, decimal_places=2, default=0)
    reserve_amount = models.DecimalField(_('reserve'), max_digits=12, decimal_places=2, default=0)
    total_loss = models.BooleanField(_('total loss'), default=False)
    status = models.CharField(_('status'), max_length=20, blank=True)
    open_date = models.DateField(_('opened'), blank=True, null=True)
    close_date = models.DateField(_('closed'), blank=True, null=True)
    external_ref = models.CharField(_('external reference'), max_length=40, unique=True, blank=True, null=True)

    class Meta:
        db_table = 'claim_features'
        ordering = ['claim', 'pk']

    def __str__(self):
        return f"{self.claim.claim_number} - {self.coverage}"


class ServiceProvider(models.Model):
    """A repair shop, medical provider, attorney or other vendor that claims are paid to."""

    external_ref = models.CharField(_('external reference'), max_length=40, unique=True)
    provider_type = models.CharField(_('provider type'), max_length=20, blank=True)
    name = models.CharField(_('name'), max_length=120, blank=True)
    state = models.CharField(_('state'), max_length=2, blank=True)
    established_date = models.DateField(_('established'), blank=True, null=True)
    drp_flag = models.BooleanField(_('direct repair program'), default=False)
    labor_rate = models.DecimalField(_('labor rate'), max_digits=8, decimal_places=2, blank=True, null=True)

    class Meta:
        db_table = 'service_providers'

    def __str__(self):
        return self.name or self.external_ref


class ClaimParty(models.Model):
    """A third-party claimant's contact keys, for spotting the same phone or address across claims.

    Only one-way hashes are stored (common/fraud_features_v2.contact_key), never the phone or
    address themselves: matching needs equality, not the values.
    """

    external_ref = models.CharField(_('claimant reference'), max_length=40, unique=True)
    phone_key = models.CharField(_('phone key'), max_length=64, blank=True, db_index=True)
    address_key = models.CharField(_('address key'), max_length=64, blank=True, db_index=True)

    class Meta:
        db_table = 'claim_parties'


class EstimateLine(models.Model):
    """One line of a repair estimate for damage to the insured vehicle."""

    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='estimate_lines')
    external_ref = models.CharField(_('external reference'), max_length=40, unique=True, blank=True, null=True)
    zone = models.CharField(_('zone'), max_length=20, blank=True)
    operation = models.CharField(_('operation'), max_length=20, blank=True)
    part_name = models.CharField(_('part'), max_length=80, blank=True)
    body_labor_hours = models.DecimalField(_('body labor hours'), max_digits=6, decimal_places=2, default=0)
    labor_rate = models.DecimalField(_('labor rate'), max_digits=8, decimal_places=2, blank=True, null=True)
    line_amount = models.DecimalField(_('line amount'), max_digits=12, decimal_places=2, default=0)
    is_supplement = models.BooleanField(_('supplement'), default=False)
    written_date = models.DateField(_('written'), blank=True, null=True)

    class Meta:
        db_table = 'estimate_lines'
        ordering = ['claim', 'pk']


class MedicalBill(models.Model):
    """One medical bill on an injury claim."""

    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='medical_bills')
    external_ref = models.CharField(_('external reference'), max_length=40, unique=True, blank=True, null=True)
    claimant_ref = models.CharField(_('claimant'), max_length=40, blank=True, db_index=True)
    provider_ref = models.CharField(_('provider'), max_length=40, blank=True, db_index=True)
    service_date = models.DateField(_('service date'), blank=True, null=True)
    service_code = models.CharField(_('service code'), max_length=20, blank=True)
    billed_amount = models.DecimalField(_('billed amount'), max_digits=12, decimal_places=2, default=0)
    allowed_amount = models.DecimalField(_('allowed amount'), max_digits=12, decimal_places=2, blank=True, null=True)

    class Meta:
        db_table = 'medical_bills'
        ordering = ['claim', 'pk']


class ClaimAssignmentConfig(models.Model):
    enabled = models.BooleanField(default=True)
    prefer_qualified_ppo = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'claim_assignment_config'


class ClaimAssignmentEvent(models.Model):
    EVENT_CHOICES = [('assigned', 'Assigned'), ('reassigned', 'Reassigned'), ('unassigned', 'Unassigned'), ('pending', 'Pending'), ('failed', 'Failed')]
    STRATEGY_CHOICES = [('ppo', 'Qualified PPO'), ('expertise_least_workload', 'Expertise-aware least workload'), ('manual', 'Manual override')]
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='assignment_events')
    employee = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='claim_assignment_events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='claim_assignment_actions')
    event_type = models.CharField(max_length=20, choices=EVENT_CHOICES)
    strategy = models.CharField(max_length=40, choices=STRATEGY_CHOICES, default='expertise_least_workload')
    model_version = models.CharField(max_length=100, blank=True)
    reason = models.TextField(blank=True)
    eligibility_snapshot = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'claim_assignment_events'
        ordering = ['-created_at']

class ClaimDocument(models.Model):
    DOCUMENT_TYPES = [
        ('police_report', _('Police Report')),
        ('photos', _('Photos')),
        ('medical', _('Medical Records')),
        ('estimate', _('Repair Estimate')),
        ('invoice', _('Invoice')),
        ('receipt', _('Receipt')),
        ('total_loss', _('Total Loss Report')),
        ('settlement', _('Settlement Agreement')),
        ('weather', _('Weather Report')),
        ('correspondence', _('Correspondence')),
        ('other', _('Other')),
    ]
    
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='documents')
    document_type = models.CharField(_('document type'), max_length=20, choices=DOCUMENT_TYPES)
    file = models.FileField(_('file'), upload_to='claim_documents/')
    original_name = models.CharField(_('original name'), max_length=255)
    description = models.TextField(_('description'), blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='uploaded_claim_documents'
    )
    verified = models.BooleanField(_('verified'), default=False)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='verified_claim_documents'
    )
    verified_at = models.DateTimeField(_('verified at'), blank=True, null=True)
    
    class Meta:
        db_table = 'claim_documents'
        verbose_name = _('claim document')
        verbose_name_plural = _('claim documents')
        ordering = ['-uploaded_at']
    
    def __str__(self):
        return f"{self.claim} - {self.get_document_type_display()}"

class ClaimStatusHistory(models.Model):
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='status_history')
    from_status = models.CharField(_('from status'), max_length=20, choices=ClaimStatus.choices, blank=True)
    to_status = models.CharField(_('to status'), max_length=20, choices=ClaimStatus.choices)
    reason = models.TextField(_('reason'), blank=True)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='status_changes'
    )
    changed_at = models.DateTimeField(auto_now_add=True)
    metadata = models.JSONField(_('metadata'), default=dict, blank=True)
    
    class Meta:
        db_table = 'claim_status_histories'
        verbose_name = _('claim status history')
        verbose_name_plural = _('claim status histories')
        ordering = ['-changed_at']
    
    def __str__(self):
        return f"{self.claim} - {self.from_status} → {self.to_status}"

class ClaimTimeline(models.Model):
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='timeline')
    status = models.CharField(_('status'), max_length=20, choices=ClaimStatus.choices)
    title = models.CharField(_('title'), max_length=200)
    description = models.TextField(_('description'))
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='timeline_entries'
    )
    timestamp = models.DateTimeField(auto_now_add=True)
    is_system = models.BooleanField(_('system generated'), default=False)
    metadata = models.JSONField(_('metadata'), default=dict, blank=True)
    
    class Meta:
        db_table = 'claim_timelines'
        verbose_name = _('claim timeline')
        verbose_name_plural = _('claim timelines')
        ordering = ['timestamp']
    
    def __str__(self):
        return f"{self.claim} - {self.title}"

class ClaimNote(models.Model):
    claim = models.ForeignKey(Claim, on_delete=models.CASCADE, related_name='notes')
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='claim_notes'
    )
    content = models.TextField(_('content'))
    is_internal = models.BooleanField(_('internal note'), default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'claim_notes'
        verbose_name = _('claim note')
        verbose_name_plural = _('claim notes')
        ordering = ['-created_at']
    
    def __str__(self):
        return f"Note on {self.claim} by {self.author}"
