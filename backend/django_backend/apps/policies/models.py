from django.db import models
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

class PolicyType(models.TextChoices):
    AUTO_COMPREHENSIVE = 'auto_comprehensive', _('Comprehensive Auto')
    AUTO_COLLISION = 'auto_collision', _('Collision Auto')
    AUTO_LIABILITY = 'auto_liability', _('Liability Auto')
    HOMEOWNERS = 'homeowners', _('Homeowners')
    RENTERS = 'renters', _('Renters')
    UMBRELLA = 'umbrella', _('Umbrella')

class PolicyStatus(models.TextChoices):
    ACTIVE = 'active', _('Active')
    EXPIRED = 'expired', _('Expired')
    CANCELLED = 'cancelled', _('Cancelled')
    PENDING = 'pending', _('Pending')
    SUSPENDED = 'suspended', _('Suspended')

class PaymentFrequency(models.TextChoices):
    MONTHLY = 'monthly', _('Monthly')
    QUARTERLY = 'quarterly', _('Quarterly')
    SEMI_ANNUAL = 'semi_annual', _('Semi-Annual')
    ANNUAL = 'annual', _('Annual')


class Policy(models.Model):
    policy_number = models.CharField(_('policy number'), max_length=20, unique=True)
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='policies'
    )
    agent = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_policies'
    )
    type = models.CharField(_('type'), max_length=30, choices=PolicyType.choices)
    status = models.CharField(_('status'), max_length=20, choices=PolicyStatus.choices, default=PolicyStatus.PENDING)
    start_date = models.DateField(_('start date'))
    end_date = models.DateField(_('end date'))
    premium = models.DecimalField(_('premium'), max_digits=10, decimal_places=2)
    deductible = models.DecimalField(_('deductible'), max_digits=10, decimal_places=2)
    payment_frequency = models.CharField(
        _('payment frequency'),
        max_length=20,
        choices=PaymentFrequency.choices,
        default=PaymentFrequency.ANNUAL
    )
    auto_renew = models.BooleanField(_('auto renew'), default=True)
    coverage = models.JSONField(_('coverage'), default=dict)
    vehicle = models.ForeignKey(
        'vehicles.Vehicle',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='policies'
    )
    property_address = models.TextField(_('property address'), blank=True)
    property_type = models.CharField(_('property type'), max_length=50, blank=True)
    property_year_built = models.IntegerField(_('year built'), blank=True, null=True)
    property_square_footage = models.IntegerField(_('square footage'), blank=True, null=True)
    # US term details (docs/US_MIGRATION_PLAN.md Phase 2), read by the fraud model.
    rating_state = models.CharField(_('rating state'), max_length=2, blank=True)
    garaging_zip = models.CharField(_('garaging ZIP code'), max_length=5, blank=True)
    sales_channel = models.CharField(_('sales channel'), max_length=20, blank=True, choices=[
        ('DIRECT_ONLINE', _('Direct online')), ('CALL_CENTER', _('Call center')),
        ('CAPTIVE_AGENT', _('Captive agent')), ('INDEPENDENT_AGENT', _('Independent agent')),
    ])
    payment_plan = models.CharField(_('payment plan'), max_length=20, blank=True, choices=[
        ('PAID_IN_FULL', _('Paid in full')), ('MONTHLY_EFT', _('Monthly EFT')), ('MONTHLY_CARD', _('Monthly card')),
    ])
    bound_at = models.DateTimeField(_('bound at'), blank=True, null=True)
    renewal_seq = models.PositiveSmallIntegerField(_('renewal number'), default=0)
    new_business = models.BooleanField(_('new business'), default=True)
    prior_carrier = models.CharField(_('prior carrier'), max_length=60, blank=True)
    prior_lapse_days = models.PositiveIntegerField(_('days without cover before this term'), default=0)
    nsf_payment_count = models.PositiveSmallIntegerField(_('returned payments'), default=0)
    vehicles_on_term = models.PositiveSmallIntegerField(_('vehicles on the term'), default=1)
    cancel_date = models.DateField(_('cancelled on'), blank=True, null=True)
    cancel_reason = models.CharField(_('cancellation reason'), max_length=40, blank=True)
    # Identifier in the source system (for Lumora: "<term_id>:<vehicle_id>").
    external_ref = models.CharField(_('external reference'), max_length=40, unique=True, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'policies'
        verbose_name = _('policy')
        verbose_name_plural = _('policies')
        indexes = [
            models.Index(fields=['policy_number']),
            models.Index(fields=['customer']),
            models.Index(fields=['status']),
            models.Index(fields=['start_date', 'end_date']),
        ]
    
    def __str__(self):
        return f"{self.policy_number} - {self.get_type_display()}"
    
    @property
    def is_active(self):
        today = timezone.now().date()
        return self.status == PolicyStatus.ACTIVE and self.start_date <= today <= self.end_date
    
    @property
    def days_remaining(self):
        if self.end_date:
            delta = self.end_date - timezone.now().date()
            return max(0, delta.days)
        return 0


class PolicyApplication(models.Model):
    """Underwriting intake and versioned premium quote before policy binding."""

    class Status(models.TextChoices):
        QUOTED = 'quoted', _('Quoted')
        BOUND = 'bound', _('Bound')
        DECLINED = 'declined', _('Declined')

    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='policy_applications')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='created_policy_applications')
    policy_type = models.CharField(_('policy type'), max_length=30, choices=PolicyType.choices)
    applicant_details = models.JSONField(_('applicant details'), default=dict)
    asset_details = models.JSONField(_('asset details'), default=dict)
    risk_factors = models.JSONField(_('risk factors'), default=dict)
    asset_value = models.DecimalField(_('asset value'), max_digits=12, decimal_places=2)
    coverage_limit = models.DecimalField(_('coverage limit'), max_digits=12, decimal_places=2)
    deductible = models.DecimalField(_('deductible'), max_digits=10, decimal_places=2)
    risk_score = models.DecimalField(_('risk score (0–100)'), max_digits=5, decimal_places=2)
    quoted_premium = models.DecimalField(_('quoted annual premium'), max_digits=12, decimal_places=2)
    rating_breakdown = models.JSONField(_('rating breakdown'), default=dict)
    policy_terms = models.JSONField(_('requested policy terms'), default=dict)
    status = models.CharField(_('status'), max_length=12, choices=Status.choices, default=Status.QUOTED)
    bound_policy = models.OneToOneField(Policy, on_delete=models.SET_NULL, null=True, blank=True, related_name='source_application')
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_policy_applications')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_policy_applications')
    reviewed_at = models.DateTimeField(_('reviewed at'), null=True, blank=True)
    review_note = models.TextField(_('review note'), blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'policy_applications'
        ordering = ['-created_at']


class PolicyEndorsement(models.Model):
    """Proposed policy changes with before/after audit snapshots."""

    class Status(models.TextChoices):
        PENDING = 'pending', _('Pending review')
        APPROVED = 'approved', _('Approved and applied')
        REJECTED = 'rejected', _('Rejected')

    policy = models.ForeignKey(Policy, on_delete=models.CASCADE, related_name='endorsements')
    change_type = models.CharField(_('change type'), max_length=40)
    proposed_changes = models.JSONField(_('proposed changes'), default=dict)
    premium_delta = models.DecimalField(_('annual premium change'), max_digits=12, decimal_places=2, default=0)
    before_snapshot = models.JSONField(_('before snapshot'), default=dict)
    after_snapshot = models.JSONField(_('after snapshot'), default=dict)
    status = models.CharField(_('status'), max_length=12, choices=Status.choices, default=Status.PENDING)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='created_policy_endorsements')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_policy_endorsements')
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = 'policy_endorsements'
        ordering = ['-created_at']

class PolicyCoverage(models.Model):
    policy = models.OneToOneField(Policy, on_delete=models.CASCADE, related_name='coverage_details')
    liability = models.DecimalField(_('liability'), max_digits=12, decimal_places=2, default=0)
    collision = models.DecimalField(_('collision'), max_digits=12, decimal_places=2, default=0)
    comprehensive = models.DecimalField(_('comprehensive'), max_digits=12, decimal_places=2, default=0)
    uninsured_motorist = models.DecimalField(_('uninsured motorist'), max_digits=12, decimal_places=2, default=0)
    medical_payments = models.DecimalField(_('medical payments'), max_digits=12, decimal_places=2, default=0)
    personal_injury_protection = models.DecimalField(_('PIP'), max_digits=12, decimal_places=2, default=0)
    roadside_assistance = models.BooleanField(_('roadside assistance'), default=False)
    rental_reimbursement = models.BooleanField(_('rental reimbursement'), default=False)
    glass_coverage = models.BooleanField(_('glass coverage'), default=False)
    dwelling = models.DecimalField(_('dwelling'), max_digits=12, decimal_places=2, default=0)
    personal_property = models.DecimalField(_('personal property'), max_digits=12, decimal_places=2, default=0)
    additional_living_expenses = models.DecimalField(_('additional living expenses'), max_digits=12, decimal_places=2, default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        db_table = 'policy_coverages'
        verbose_name = _('policy coverage')
        verbose_name_plural = _('policy coverages')

class PolicyDocument(models.Model):
    DOCUMENT_TYPES = [
        ('policy', _('Policy Document')),
        ('declaration', _('Declaration Page')),
        ('endorsement', _('Endorsement')),
        ('binder', _('Binder')),
        ('other', _('Other')),
    ]
    
    policy = models.ForeignKey(Policy, on_delete=models.CASCADE, related_name='documents')
    document_type = models.CharField(_('document type'), max_length=20, choices=DOCUMENT_TYPES)
    file = models.FileField(_('file'), upload_to='policy_documents/')
    original_name = models.CharField(_('original name'), max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='uploaded_policy_documents'
    )
    
    class Meta:
        db_table = 'policy_documents'
        verbose_name = _('policy document')
        verbose_name_plural = _('policy documents')
    
    def __str__(self):
        return f"{self.policy} - {self.get_document_type_display()}"

class PremiumHistory(models.Model):
    policy = models.ForeignKey(Policy, on_delete=models.CASCADE, related_name='premium_history')
    amount = models.DecimalField(_('amount'), max_digits=10, decimal_places=2)
    due_date = models.DateField(_('due date'))
    paid_date = models.DateField(_('paid date'), blank=True, null=True)
    status = models.CharField(_('status'), max_length=20, choices=[
        ('pending', _('Pending')),
        ('paid', _('Paid')),
        ('overdue', _('Overdue')),
        ('cancelled', _('Cancelled')),
    ], default='pending')
    payment_method = models.CharField(_('payment method'), max_length=50, blank=True)
    transaction_id = models.CharField(_('transaction ID'), max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'premium_history'
        verbose_name = _('premium history')
        verbose_name_plural = _('premium histories')
        ordering = ['-due_date']
    
    def __str__(self):
        return f"{self.policy} - {self.amount} ({self.status})"
