from django.utils import timezone
from rest_framework import serializers
from common.files import ProtectedFileFieldsMixin
from common.uploads import validate_upload
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from .models import (
    Claim, ClaimDocument, ClaimStatusHistory, ClaimTimeline, ClaimNote, ClaimStatus,
    IncidentType, PartDamageSeverity, VehiclePart,
)

class ClaimDocumentSerializer(ProtectedFileFieldsMixin, serializers.ModelSerializer):
    uploaded_by_name = serializers.CharField(source='uploaded_by.get_full_name', read_only=True)
    verified_by_name = serializers.CharField(source='verified_by.get_full_name', read_only=True)
    
    class Meta:
        model = ClaimDocument
        fields = [
            'id', 'document_type', 'file', 'original_name', 'description',
            'uploaded_at', 'uploaded_by', 'uploaded_by_name', 'verified',
            'verified_by', 'verified_by_name', 'verified_at'
        ]
        read_only_fields = ['id', 'uploaded_at', 'uploaded_by', 'verified', 'verified_by', 'verified_at']

    def validate_file(self, value):
        return validate_upload(value)

class ClaimStatusHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source='changed_by.get_full_name', read_only=True)
    
    class Meta:
        model = ClaimStatusHistory
        fields = ['id', 'from_status', 'to_status', 'reason', 'changed_by', 'changed_by_name', 'changed_at', 'metadata']
        read_only_fields = ['id', 'changed_at', 'changed_by']

class ClaimTimelineSerializer(serializers.ModelSerializer):
    user_name = serializers.CharField(source='user.get_full_name', read_only=True)
    
    class Meta:
        model = ClaimTimeline
        fields = ['id', 'status', 'title', 'description', 'user', 'user_name', 'timestamp', 'is_system', 'metadata']
        read_only_fields = ['id', 'timestamp', 'user']

class ClaimNoteSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source='author.get_full_name', read_only=True)
    
    class Meta:
        model = ClaimNote
        fields = ['id', 'content', 'is_internal', 'author', 'author_name', 'created_at', 'updated_at']
        read_only_fields = ['id', 'author', 'created_at', 'updated_at']

class ClaimSerializer(serializers.ModelSerializer):
    customer_email = serializers.EmailField(source='customer.email', read_only=True)
    customer_name = serializers.CharField(source='customer.get_full_name', read_only=True)
    policy_number = serializers.CharField(source='policy.policy_number', read_only=True)
    vehicle_info = serializers.SerializerMethodField()
    vehicle_damage = serializers.DictField(child=serializers.ChoiceField(choices=PartDamageSeverity.choices), read_only=True)
    reported_damage_estimate = serializers.SerializerMethodField()
    assigned_adjuster_name = serializers.CharField(source='assigned_adjuster.get_full_name', read_only=True)
    assigned_investigator_name = serializers.CharField(source='assigned_investigator.get_full_name', read_only=True)
    assignment_history = serializers.SerializerMethodField()
    documents = ClaimDocumentSerializer(many=True, read_only=True)
    status_history = ClaimStatusHistorySerializer(many=True, read_only=True)
    timeline = ClaimTimelineSerializer(many=True, read_only=True)
    notes = ClaimNoteSerializer(many=True, read_only=True)
    
    # Triage semantics for the same value as fraud_risk_score (kept for compatibility).
    triage_priority_score = serializers.SerializerMethodField()
    heuristic_version = serializers.SerializerMethodField()

    class Meta:
        model = Claim
        fields = [
            'id', 'claim_number', 'customer', 'customer_email', 'customer_name',
            'policy', 'policy_number', 'vehicle', 'vehicle_info',
            'incident_date', 'incident_time', 'incident_type', 'incident_severity',
            'vehicle_damage', 'reported_damage_estimate',
            'location', 'latitude', 'longitude', 'number_of_vehicles',
            'injuries', 'injury_details', 'property_damage', 'property_damage_details',
            'witnesses', 'witness_details', 'police_report', 'police_report_number',
            'claim_amount', 'description', 'status', 'priority',
            'estimated_repair_cost', 'complexity_score',
            'assigned_adjuster', 'assigned_adjuster_name',
            'assignment_status', 'assignment_updated_at', 'assignment_history',
            'assigned_investigator', 'assigned_investigator_name',
            'ai_assessment', 'fraud_risk_score', 'triage_priority_score', 'heuristic_version',
            'total_loss_probability',
            'fraud_outcome', 'fraud_outcome_date', 'fraud_outcome_note',
            'submitted_at', 'updated_at', 'closed_at',
            'documents', 'status_history', 'timeline', 'notes',
            'reported_at', 'reported_by', 'report_channel', 'loss_cause', 'loss_state', 'loss_city', 'loss_zip',
            'loss_location_type', 'fault_indicator', 'occupants_in_vehicle', 'operator_listed', 'operator_age',
            'odometer_at_loss', 'catastrophe_code', 'attorney_represented',
        ]
        read_only_fields = ['id', 'claim_number', 'submitted_at', 'updated_at', 'closed_at', 'complexity_score',
                            'fraud_outcome', 'fraud_outcome_date', 'fraud_outcome_note', 'assigned_adjuster',
                            'assignment_status', 'assignment_updated_at', 'assignment_history']

    def get_triage_priority_score(self, obj):
        # Same value as fraud_risk_score, under the name that matches what it means.
        return obj.fraud_risk_score

    def get_heuristic_version(self, obj):
        from apps.assessments.fraud_rules import TRIAGE_HEURISTIC_VERSION
        from apps.assessments.models import ClaimAssessment
        version = (
            ClaimAssessment.objects.filter(claim=obj).exclude(triage_heuristic_version='')
            .order_by('-assessed_at').values_list('triage_heuristic_version', flat=True).first()
        )
        return version or TRIAGE_HEURISTIC_VERSION

    def get_assignment_history(self, obj):
        if not obj.pk:
            return []
        return [{'event_type': event.event_type, 'employee_name': event.employee.get_full_name() if event.employee else None,
                 'strategy': event.strategy, 'model_version': event.model_version, 'reason': event.reason,
                 'created_at': event.created_at} for event in obj.assignment_events.select_related('employee')[:20]]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get('request')
        if request is None or request.user.role == 'customer':
            # Model outputs and internal staff notes are never shown to customers
            # (or when the caller did not supply a request context).
            data.pop('ai_assessment', None)
            data.pop('fraud_risk_score', None)
            data.pop('triage_priority_score', None)
            data.pop('heuristic_version', None)
            data.pop('total_loss_probability', None)
            data['notes'] = [note for note in data.get('notes', []) if not note.get('is_internal')]
        return data
    
    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_reported_damage_estimate(self, obj):
        from apps.assessments.repair_estimate import estimate_reported_damage

        return estimate_reported_damage(obj)

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_vehicle_info(self, obj):
        if obj.vehicle:
            return {
                'id': obj.vehicle.id,
                'make': obj.vehicle.make,
                'model': obj.vehicle.model,
                'year': obj.vehicle.year,
                'license_plate': obj.vehicle.license_plate,
                'vin': obj.vehicle.vin
            }
        return None

class ClaimCreateSerializer(serializers.ModelSerializer):
    vehicle_damage = serializers.DictField(child=serializers.ChoiceField(choices=PartDamageSeverity.choices), required=False)

    class Meta:
        model = Claim
        fields = [
            'policy', 'vehicle', 'incident_date', 'incident_time',
            'incident_type', 'incident_severity', 'location', 'latitude', 'longitude',
            'vehicle_damage',
            'number_of_vehicles', 'injuries', 'injury_details', 'property_damage',
            'property_damage_details', 'witnesses', 'witness_details', 'police_report',
            'police_report_number', 'claim_amount', 'estimated_repair_cost', 'description',
            # US first notice of loss (apps/claims/fnol.py); read by the fraud and repair-cost models.
            'loss_state', 'loss_zip', 'loss_city', 'loss_location_type', 'fault_indicator',
            'occupants_in_vehicle', 'operator_listed', 'operator_age', 'odometer_at_loss',
            'attorney_represented', 'reported_by', 'report_channel',
        ]
        extra_kwargs = {'reported_by': {'required': False}, 'report_channel': {'required': False}}

    def validate_loss_state(self, value):
        from .fnol import US_STATE_CODES
        value = (value or '').strip().upper()
        if value and value not in US_STATE_CODES:
            raise serializers.ValidationError('Enter a two-letter US state code, for example OH.')
        return value

    def validate_loss_zip(self, value):
        value = (value or '').strip()
        if value and not (len(value) == 5 and value.isdigit()):
            raise serializers.ValidationError('Enter a 5-digit ZIP code.')
        return value

    def validate_loss_location_type(self, value):
        from .fnol import LOSS_LOCATION_TYPES
        if value and value not in LOSS_LOCATION_TYPES:
            raise serializers.ValidationError('Choose a location type from the list.')
        return value

    def validate_operator_age(self, value):
        if value is not None and not 14 <= value <= 110:
            raise serializers.ValidationError('Enter the driver age in years (14 to 110).')
        return value

    def validate_occupants_in_vehicle(self, value):
        if value is not None and value > 60:
            raise serializers.ValidationError('Enter the number of people in the vehicle.')
        return value

    def validate_odometer_at_loss(self, value):
        if value is not None and value > 2_000_000:
            raise serializers.ValidationError('Enter the odometer reading in miles.')
        return value

    def validate(self, attrs):
        from .fnol import default_fault, derive_loss_cause
        request_user = self.context['request'].user
        if attrs.get('vehicle_damage') and attrs['incident_type'] != IncidentType.COLLISION:
            raise serializers.ValidationError({'vehicle_damage': 'Report affected vehicle parts on collision claims only.'})
        # Who reported the loss and how: customers file online themselves; staff record a report
        # taken by phone or through an agent.
        if request_user.role == 'customer':
            attrs['reported_by'], attrs['report_channel'] = 'INSURED', 'WEB'
        else:
            attrs.setdefault('reported_by', 'INSURED')
            attrs.setdefault('report_channel', 'PHONE')
        if not attrs.get('fault_indicator'):
            attrs['fault_indicator'] = default_fault(attrs.get('incident_type'))
        attrs['loss_cause'] = derive_loss_cause(
            attrs.get('incident_type'), attrs.get('number_of_vehicles'), attrs.get('fault_indicator'))
        attrs['reported_at'] = timezone.now()
        return self._validate_policy_and_vehicle(attrs)

    def validate_vehicle_damage(self, value):
        if value.keys() - set(VehiclePart.values):
            raise serializers.ValidationError('Choose affected vehicle parts from the list.')
        return value

    def _validate_policy_and_vehicle(self, attrs):
        policy = attrs.get('policy')
        vehicle = attrs.get('vehicle')
        request_user = self.context['request'].user
        customer = policy.customer if policy else request_user
        
        if request_user.role == 'customer' and policy.customer_id != request_user.id:
            raise serializers.ValidationError('Policy does not belong to the current user.')

        if vehicle.customer_id != customer.id or policy.customer_id != vehicle.customer_id:
            raise serializers.ValidationError('The selected vehicle and policy must belong to the same customer.')
        
        if vehicle.policy_id and vehicle.policy_id != policy.id:
            raise serializers.ValidationError('Vehicle is not covered by the selected policy.')

        if policy.vehicle_id and policy.vehicle_id != vehicle.id:
            raise serializers.ValidationError('The selected vehicle does not match the vehicle linked to this policy.')

        incident_date = attrs.get('incident_date')
        if incident_date and policy.start_date and policy.end_date and not (
            policy.start_date <= incident_date <= policy.end_date
        ):
            raise serializers.ValidationError({
                'incident_date': f'The incident date must fall within the policy term ({policy.start_date} to {policy.end_date}).'
            })
        return attrs

    def validate_incident_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError('The incident date cannot be in the future.')
        return value

    def validate_claim_amount(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('Claim amount must be greater than zero.')
        return value

    def validate_estimated_repair_cost(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('Estimated repair cost cannot be negative.')
        return value

class ClaimUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Claim
        fields = [
            'incident_type', 'incident_severity', 'location', 'latitude', 'longitude',
            'number_of_vehicles', 'injuries', 'injury_details', 'property_damage',
            'property_damage_details', 'witnesses', 'witness_details', 'police_report',
            'police_report_number', 'claim_amount', 'description',
            'estimated_repair_cost',
            'status', 'priority', 'assigned_investigator',
            'ai_assessment', 'fraud_risk_score', 'total_loss_probability',
            'loss_state', 'loss_zip', 'loss_city', 'loss_location_type', 'fault_indicator',
            'occupants_in_vehicle', 'operator_listed', 'operator_age', 'odometer_at_loss', 'attorney_represented',
        ]

    def validate_assigned_investigator(self, value):
        # Same rule as the assign-investigator endpoint: only an active investigator can be assigned.
        if value is not None and (value.role != 'investigator' or not value.is_active):
            raise serializers.ValidationError('Choose an active investigator.')
        return value

    # Same checks as when the claim is filed.
    validate_loss_state = ClaimCreateSerializer.validate_loss_state
    validate_loss_zip = ClaimCreateSerializer.validate_loss_zip
    validate_loss_location_type = ClaimCreateSerializer.validate_loss_location_type
    validate_operator_age = ClaimCreateSerializer.validate_operator_age
    validate_occupants_in_vehicle = ClaimCreateSerializer.validate_occupants_in_vehicle
    validate_odometer_at_loss = ClaimCreateSerializer.validate_odometer_at_loss

    MODEL_OUTPUT_FIELDS = {
        'ai_assessment', 'fraud_risk_score', 'triage_priority_score', 'heuristic_version', 'total_loss_probability',
    }

    def validate(self, attrs):
        request = self.context.get('request')
        submitted = set(getattr(self, 'initial_data', {}).keys())
        if 'status' in submitted:
            # Status changes must go through the update-status endpoint, which
            # enforces the workflow rules and records ClaimStatusHistory.
            raise serializers.ValidationError({
                'status': 'Use the update-status endpoint to change a claim status.'
            })
        if request and request.user.role == 'customer':
            protected_fields = {
                'priority', 'assigned_adjuster', 'assigned_investigator',
            } | self.MODEL_OUTPUT_FIELDS
            attempted = protected_fields.intersection(submitted)
            if attempted:
                raise serializers.ValidationError({
                    field: 'Only staff can update this field.' for field in sorted(attempted)
                })
        elif request and request.user.role != 'admin':
            # AI outputs drive the investigation rule; only admins may override them.
            attempted = self.MODEL_OUTPUT_FIELDS.intersection(submitted)
            if attempted:
                raise serializers.ValidationError({
                    field: 'AI model outputs can only be overridden by an administrator.' for field in sorted(attempted)
                })
        if self.instance and {'incident_type', 'number_of_vehicles', 'fault_indicator'} & set(attrs):
            from .fnol import derive_loss_cause
            current = lambda field: attrs.get(field, getattr(self.instance, field))  # noqa: E731
            attrs['loss_cause'] = derive_loss_cause(
                current('incident_type'), current('number_of_vehicles'), current('fault_indicator'))
        return attrs

    def validate_claim_amount(self, value):
        if value is None or value <= 0:
            raise serializers.ValidationError('Claim amount must be greater than zero.')
        return value

    def validate_estimated_repair_cost(self, value):
        if value is not None and value < 0:
            raise serializers.ValidationError('Estimated repair cost cannot be negative.')
        return value

class ClaimStatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=ClaimStatus.choices)
    reason = serializers.CharField(required=False, allow_blank=True)
