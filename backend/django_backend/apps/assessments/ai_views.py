import json
import logging

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from django.core.serializers.json import DjangoJSONEncoder
from django.shortcuts import get_object_or_404
from django.utils import timezone
from time import perf_counter
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema

from apps.claims.models import Claim, IncidentSeverity
from .models import ClaimAssessment, AgentOutput, DecisionFlow, AssessmentType, AssessmentStatus
from .serializers import ClaimAssessmentSerializer, DecisionFlowSerializer
from ml_service import (
    detect_fraud_ml,
    predict_repair_cost_ml,
    predict_total_loss_ml,
    total_loss_features,
    total_loss_threshold,
    MLModelUnavailable,
    CURRENCY_PER_DATASET_UNIT,
)
from .explain import explain_assessment
from .fraud_rules import (
    ALERT_MIN_RED_FLAGS, TRIAGE_HEURISTIC_VERSION, combined_fraud_score, connected_claims, red_flags,
)
from common.permissions import IsStaffMember
from common.params import parse_int
from common.risk import FRAUD_HIGH_THRESHOLD, fraud_risk_band

logger = logging.getLogger(__name__)


def _get_claim(request, claim_id):
    """Look up a claim for AI endpoints: malformed IDs give 400, and investigators
    only reach claims assigned to them (same scope as the claims API)."""
    queryset = Claim.objects.all()
    if getattr(request.user, 'role', None) == 'investigator':
        queryset = queryset.filter(assigned_investigator=request.user)
    return get_object_or_404(queryset, id=parse_int(claim_id, 'claim_id'))


def _unexpected_error_response(context):
    logger.exception('AI processing failed: %s', context)
    return Response(
        {'error': 'The AI service failed unexpectedly. The error has been logged; please try again or contact support.'},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def json_safe(value):
    """Convert Python date/time and other Django-supported values to JSON types."""
    return json.loads(json.dumps(value, cls=DjangoJSONEncoder))


@extend_schema(request=OpenApiTypes.OBJECT, responses=ClaimAssessmentSerializer)
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsStaffMember])
def assess_claim(request):
    claim_id = request.data.get('claim_id')
    if not claim_id:
        return Response({'error': 'claim_id is required'}, status=status.HTTP_400_BAD_REQUEST)
    
    claim = _get_claim(request, claim_id)

    try:
        assessment = run_claim_assessment(claim)
    except MLModelUnavailable as e:
        return Response({'error': str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    except Exception:
        return _unexpected_error_response(f'claim {claim.pk}')
    return Response(ClaimAssessmentSerializer(assessment).data)


def run_claim_assessment(claim):
    """Score a claim with the trained models and copy the results onto the claim.

    The claim's scores drive the dashboards, the fraud alert queue and the
    high-risk approval guard, so they must be written here, not only on the
    ClaimAssessment row. Raises MLModelUnavailable when a model cannot score
    the claim; the assessment is then marked failed.
    """
    assessment, _created = ClaimAssessment.objects.get_or_create(
        claim=claim,
        defaults={'assessment_type': AssessmentType.COMPREHENSIVE}
    )
    assessment.status = AssessmentStatus.IN_PROGRESS
    assessment.save()

    try:
        predicted_cost = predict_repair_cost_internal(claim)
        fraud_score = detect_fraud_internal(claim)
        total_loss_prob = predict_total_loss_internal(claim)
    except Exception:
        assessment.status = AssessmentStatus.FAILED
        assessment.save()
        raise

    assessment.predicted_repair_cost = predicted_cost['cost']
    assessment.cost_breakdown = predicted_cost['breakdown']
    assessment.repair_time_estimate_days = predicted_cost['time_estimate']
    assessment.comparable_claims_count = predicted_cost['comparable_count']

    assessment.fraud_risk_score = fraud_score['score']
    assessment.triage_heuristic_version = fraud_score.get('heuristic_version', '')
    assessment.risk_level = fraud_risk_band(fraud_score['score'])
    assessment.risk_factors = fraud_score['factors']
    assessment.behavioral_indicators = fraud_score['behavioral']
    assessment.network_analysis = fraud_score['network']
    assessment.contributing_factors = json_safe(_contributing_factors(fraud_score))

    assessment.total_loss_probability = total_loss_prob['probability']

    if fraud_score['score'] > FRAUD_HIGH_THRESHOLD:
        assessment.claim_priority = 'critical'
    elif fraud_score['score'] > 40 or total_loss_prob['probability'] >= total_loss_threshold():
        assessment.claim_priority = 'high'
    elif fraud_score['score'] > 20 or total_loss_prob['probability'] > 25:
        assessment.claim_priority = 'medium'
    else:
        assessment.claim_priority = 'low'

    from ml_service import get_model_version
    assessment.explanation = json_safe(explain_assessment(claim, predicted_cost, fraud_score, total_loss_prob))
    assessment.ai_recommendation = generate_recommendation(assessment)
    assessment.confidence = calculate_confidence(assessment)
    assessment.model_version = get_model_version()
    assessment.assessed_at = timezone.now()
    assessment.status = AssessmentStatus.COMPLETED
    assessment.save()

    # Merge rather than replace: imported claims keep their source_data row in
    # ai_assessment, which claim_model_input needs for later re-scoring.
    stored = dict(claim.ai_assessment) if isinstance(claim.ai_assessment, dict) else {}
    stored.update(json_safe(ClaimAssessmentSerializer(assessment).data))
    stored['fraud_risk'] = {
        'score': fraud_score['score'],
        'model_score': fraud_score.get('model_score'),
        'rule_points': fraud_score.get('rule_points'),
        'level': assessment.risk_level,
        'factors': fraud_score['factors'],
        'explanations': fraud_score.get('explanations', []),
        'red_flags': fraud_score.get('red_flags', []),
    }
    claim.ai_assessment = stored
    claim.fraud_risk_score = fraud_score['score']
    claim.total_loss_probability = total_loss_prob['probability']
    claim.save(update_fields=['ai_assessment', 'fraud_risk_score', 'total_loss_probability', 'updated_at'])

    _sync_fraud_alert(claim, assessment)
    return assessment


def _sync_fraud_alert(claim, assessment):
    """Raise or refresh the claim's fraud alert once its score reaches the moderate band.

    An existing alert keeps its workflow state (status, investigator, notes);
    only the model fields are refreshed.
    """
    from apps.investigations.models import FraudAlert

    model_fields = {
        'risk_score': assessment.fraud_risk_score,
        'risk_level': assessment.risk_level,
        'risk_factors': assessment.risk_factors,
        'behavioral_indicators': assessment.behavioral_indicators,
        'network_analysis': assessment.network_analysis,
        'ai_recommendation': assessment.ai_recommendation,
    }
    alert = FraudAlert.objects.filter(claim=claim).first()
    if alert:
        for field, value in model_fields.items():
            setattr(alert, field, value)
        alert.save()
    elif assessment.risk_level != 'low' or len(assessment.behavioral_indicators or []) >= ALERT_MIN_RED_FLAGS:
        FraudAlert.objects.create(claim=claim, **model_fields)


def predict_repair_cost_internal(claim):
    """Price reported collision damage when available, otherwise use the existing model fallbacks."""
    from .repair_estimate import RepairEstimateUnavailable, estimate_repair_cost, estimate_reported_damage

    if not (claim.ai_assessment or {}).get('source_data'):
        if claim.incident_severity != IncidentSeverity.TOTAL_LOSS:
            estimate = estimate_reported_damage(claim)
            if estimate and estimate['total'] is not None:
                return {
                    'cost': estimate['total'],
                    'breakdown': {'method': 'reported_vehicle_damage', 'line_items': estimate['line_items']},
                    'time_estimate': None,
                    'comparable_count': None,
                }
        from ml_service import lumora_repair_cost_available, predict_repair_cost_lumora
        if lumora_repair_cost_available():
            from .repair_input import repair_features_for_claim
            return predict_repair_cost_lumora(repair_features_for_claim(claim))
        try:
            return estimate_repair_cost(claim)
        except RepairEstimateUnavailable:
            pass
    return predict_repair_cost_ml(claim_model_input(claim))


def detect_fraud_internal(claim):
    """Model score plus the database red flags the model cannot see.

    `score` is the combined score used for banding, alerts and priority;
    `model_score` keeps the model's own probability for transparency.
    """
    result = _model_fraud_result(claim)
    flags = red_flags(claim)
    model_score = float(result.get('score') or 0)
    score = combined_fraud_score(model_score, flags)
    result['model_score'] = round(model_score, 2)
    result['rule_points'] = round(score - model_score, 2)
    result['score'] = score
    result['level'] = fraud_risk_band(score)
    result['red_flags'] = flags
    result['behavioral'] = [flag['message'] for flag in flags]
    result['factors'] = [f"{flag['message']} (+{flag['points']} points)" for flag in flags] + list(result.get('factors') or [])
    result['network'] = connected_claims(claim)
    result['heuristic_version'] = TRIAGE_HEURISTIC_VERSION
    return result


def _model_fraud_result(claim):
    """App claims use the US fraud model trained on Lumora, which reads the same inputs in
    training and here (common/fraud_features.py). Without it, they fall back to the model trained
    on this app's investigated Indian claims, then the dataset models. Rows seeded from the old
    CSV datasets keep the dataset models that match their columns."""
    if not (claim.ai_assessment or {}).get('source_data'):
        from ml_service import (MLModelUnavailable, lumora_fraud_available, lumora_fraud_v2_artifact,
                                lumora_fraud_v2_available, score_lumora_fraud, score_lumora_fraud_v2)
        # Fraud model v2 (common/fraud_features_v2.py): the documents stage once the claim has an
        # estimate or medical bills, the early stage before that. v1 if v2 is not installed or fails.
        if lumora_fraud_v2_available():
            from django.db import DatabaseError, transaction

            from .fraud_input_v2 import fraud_v2_features_for_claim, stage_for_claim
            try:
                # A savepoint, so a database error here (for example the v2 tables not migrated
                # yet) does not break the request's transaction for the v1 fallback below.
                with transaction.atomic():
                    stage = stage_for_claim(claim)
                    features, stage = fraud_v2_features_for_claim(
                        claim, lumora_fraud_v2_artifact(stage).get('area_states') or {}, stage)
                return dict(score_lumora_fraud_v2(features, stage))
            except (MLModelUnavailable, DatabaseError, ValueError, KeyError, TypeError):
                logger.warning('Fraud model v2 could not score claim %s; using v1.', claim.pk, exc_info=True)
        if lumora_fraud_available():
            from .fraud_input import fraud_features_for_claim
            return dict(score_lumora_fraud(fraud_features_for_claim(claim)))
        from . import vehicle_fraud
        result = vehicle_fraud.score_claim(claim)
        if result is not None:
            return dict(result)
    return dict(detect_fraud_ml(claim_model_input(claim)))


def _contributing_factors(fraud_score):
    """Rows for the assessment page: red flags first, then the model's own reasons."""
    rows = [
        {
            'factor': flag['message'],
            'description': f"Red flag from claim and policy history: +{flag['points']} points",
            'weight': flag['points'] / 100,
            'impact': 'negative',
        }
        for flag in fraud_score.get('red_flags', [])
    ]
    rows += [
        {
            'factor': reason['text'],
            'description': 'Fraud model attribution for this claim',
            'weight': reason['points'] / 100,
            'impact': 'negative',
        }
        for reason in fraud_score.get('explanations', [])
    ]
    return rows


def predict_total_loss_internal(claim):
    return predict_total_loss_ml(claim_model_input(claim))


def claim_model_input(claim):
    """Return dataset-shaped input for model inference on a claim record."""
    assessment_data = claim.ai_assessment or {}
    source_data = assessment_data.get('source_data')
    if source_data:
        result = dict(source_data)
        result['_source_dataset'] = assessment_data.get('source_dataset')
        return result

    incident_types = {
        'collision': 'Single Vehicle Collision' if claim.number_of_vehicles == 1 else 'Multi-vehicle Collision',
        'theft': 'Vehicle Theft',
        'comprehensive': 'Parked Car',
    }
    # The training data grades damage Trivial < Minor < Major < Total Loss.
    severities = {
        'minor': 'Trivial Damage',
        'moderate': 'Minor Damage',
        'major': 'Major Damage',
        'total_loss': 'Total Loss',
    }
    rate = CURRENCY_PER_DATASET_UNIT
    vehicle = claim.vehicle
    policy = claim.policy
    customer_age = None
    try:
        birth_date = claim.customer.customer_profile.date_of_birth
        if birth_date:
            customer_age = max(0, claim.incident_date.year - birth_date.year)
    except AttributeError:
        pass

    return {
        '_source_dataset': 'insurance_claims',
        '_currency_factor': rate,
        'age': customer_age,
        'policy_deductable': float(policy.deductible or 0) / rate,
        'policy_annual_premium': float(policy.premium or 0) / rate,
        'incident_type': incident_types.get(claim.incident_type, 'Other'),
        'incident_severity': severities.get(claim.incident_severity, 'Minor Damage'),
        'number_of_vehicles_involved': claim.number_of_vehicles,
        'property_damage': 'YES' if claim.property_damage else 'NO',
        'bodily_injuries': int(bool(claim.injuries)),
        'witnesses': int(bool(claim.witnesses)),
        'police_report_available': 'YES' if claim.police_report else 'NO',
        'auto_make': vehicle.make,
        'auto_model': vehicle.model,
        'auto_year': vehicle.year,
        'total_claim_amount': float(claim.claim_amount or 0) / rate,
        'total_loss_input': total_loss_features(
            incident_type=claim.incident_type,
            vehicles_involved=claim.number_of_vehicles,
            model_year=vehicle.year,
            loss_date=claim.incident_date,
            msrp=vehicle.msrp,
            segment=vehicle.segment,
            injuries=claim.injuries,
            police_report=claim.police_report,
        ),
    }


def generate_recommendation(assessment):
    if assessment.fraud_risk_score and assessment.fraud_risk_score > FRAUD_HIGH_THRESHOLD:
        return "High fraud risk detected. Recommend SIU investigation before claim approval."
    elif assessment.total_loss_probability and assessment.total_loss_probability >= total_loss_threshold():
        return "High probability of total loss. Refer the claim for adjuster review."
    else:
        return "Standard processing recommended. Proceed with repair assessment."


def calculate_confidence(assessment):
    # The current models do not produce a validated, calibrated claim-level confidence value.
    return None


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsStaffMember])
def predict_repair_cost(request):
    claim_id = request.data.get('claim_id')
    if not claim_id:
        return Response({'error': 'claim_id is required'}, status=status.HTTP_400_BAD_REQUEST)
    
    claim = _get_claim(request, claim_id)
    try:
        result = predict_repair_cost_internal(claim)
    except MLModelUnavailable as exc:
        return Response({'error': str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(result)


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsStaffMember])
def detect_fraud(request):
    claim_id = request.data.get('claim_id')
    if not claim_id:
        return Response({'error': 'claim_id is required'}, status=status.HTTP_400_BAD_REQUEST)
    
    claim = _get_claim(request, claim_id)
    try:
        result = detect_fraud_internal(claim)
    except MLModelUnavailable as exc:
        return Response({'error': str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(result)


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsStaffMember])
def predict_total_loss(request):
    claim_id = request.data.get('claim_id')
    if not claim_id:
        return Response({'error': 'claim_id is required'}, status=status.HTTP_400_BAD_REQUEST)
    
    claim = _get_claim(request, claim_id)
    try:
        result = predict_total_loss_internal(claim)
    except MLModelUnavailable as exc:
        return Response({'error': str(exc)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
    return Response(result)


@extend_schema(request=OpenApiTypes.OBJECT, responses=OpenApiTypes.OBJECT)
@api_view(['POST'])
@permission_classes([IsAuthenticated, IsStaffMember])
def run_agent(request, agent_type):
    claim_id = request.data.get('claim_id')
    input_data = request.data.get('input_data', {})
    supported_agents = {
        'claim_agent', 'policy_agent', 'fraud_agent',
        'damage_agent', 'decision_agent',
    }
    
    if not claim_id:
        return Response({'error': 'claim_id is required'}, status=status.HTTP_400_BAD_REQUEST)

    if agent_type not in supported_agents:
        return Response({'error': 'Unknown agent type'}, status=status.HTTP_404_NOT_FOUND)
    
    claim = _get_claim(request, claim_id)

    policy = claim.policy
    vehicle = claim.vehicle
    telemetry = {
        'claim_number': claim.claim_number,
        'incident_date': claim.incident_date.isoformat() if claim.incident_date else None,
        'incident_type': claim.incident_type,
        'incident_severity': claim.incident_severity,
        'claim_amount': float(claim.claim_amount or 0),
        'injuries_reported': claim.injuries,
        'property_damage_reported': claim.property_damage,
        'policy_number': policy.policy_number,
        'policy_status': policy.status,
        'policy_start_date': policy.start_date.isoformat() if policy.start_date else None,
        'policy_end_date': policy.end_date.isoformat() if policy.end_date else None,
        'deductible': float(policy.deductible or 0),
        'vehicle': {
            'year': vehicle.year,
            'make': vehicle.make,
            'model': vehicle.model,
        } if vehicle else None,
    }
    if isinstance(input_data, dict):
        telemetry.update(input_data)
    else:
        telemetry['provided_input'] = input_data

    agent_output, created = AgentOutput.objects.get_or_create(
        claim=claim,
        agent_type=agent_type,
        defaults={'input_data': input_data}
    )
    
    agent_output.status = 'running'
    agent_output.input_data = telemetry
    agent_output.error_message = ''
    agent_output.save()
    
    started_at = perf_counter()
    try:
        output_data = {}
        if agent_type == 'claim_agent':
            output_data = {
                'status': claim.status,
                'claim_number': claim.claim_number,
                'policy_number': claim.policy.policy_number,
                'summary': 'Claim record and required policy and vehicle links loaded.',
            }
        elif agent_type == 'policy_agent':
            policy = claim.policy
            covered = (
                policy.customer_id == claim.customer_id
                and policy.status == 'active'
                and policy.start_date <= claim.incident_date <= policy.end_date
            )
            vehicle_matches = policy.vehicle_id in (None, claim.vehicle_id)
            output_data = {
                'coverage_valid': covered and vehicle_matches,
                'policy_status': policy.status,
                'incident_within_term': policy.start_date <= claim.incident_date <= policy.end_date,
                'vehicle_matches_policy': vehicle_matches,
                'deductible': float(policy.deductible),
                'review_required': not covered or not vehicle_matches,
            }
        elif agent_type == 'fraud_agent':
            output_data = detect_fraud_internal(claim)
        elif agent_type == 'damage_agent':
            output_data = predict_repair_cost_internal(claim)
        elif agent_type == 'decision_agent':
            fraud = detect_fraud_internal(claim)
            output_data = {
                'decision': 'manual_review',
                'reason': 'AI outputs are review aids; an adjuster must make the coverage decision.',
                'fraud_risk_score': fraud.get('score'),
                'automated_approval': False,
            }
        
        # Keep JSONField data free of Python-only types such as datetime.
        output_data = json_safe(output_data)
        agent_output.output_data = output_data
        agent_output.status = 'completed'
        agent_output.confidence = None  # No calibrated confidence model is configured.
        agent_output.processing_time_seconds = max(0.01, round(perf_counter() - started_at, 2))
        agent_output.completed_at = timezone.now()
        agent_output.save()

        decision_flow, _ = DecisionFlow.objects.get_or_create(
            claim=claim,
            defaults={'rl_recommendation': {'available': False, 'reason': 'No reinforcement-learning optimizer is configured.'}},
        )
        agent_history = list(claim.agent_outputs.order_by('created_at').values(
            'agent_type', 'status', 'input_data', 'output_data', 'confidence',
            'processing_time_seconds', 'error_message', 'created_at', 'completed_at',
        ))
        # The snapshot is stored in a JSONField; normalize values recursively.
        decision_flow.agents = json_safe(agent_history)
        if agent_type == 'decision_agent':
            decision_flow.final_decision = output_data
            decision_flow.decided_by = 'Rules-based review recommendation'
            decision_flow.decided_at = timezone.now()
        decision_flow.save()
        
        return Response({'status': 'completed', 'agent_type': agent_type, 'output': output_data})
        
    except Exception as e:
        agent_output.status = 'failed'
        agent_output.error_message = str(e) if isinstance(e, MLModelUnavailable) else 'Unexpected error; see server log.'
        agent_output.save()
        if isinstance(e, MLModelUnavailable):
            return Response({'error': str(e)}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return _unexpected_error_response(f'claim {claim.pk}')


@extend_schema(responses=DecisionFlowSerializer)
@api_view(['GET'])
@permission_classes([IsAuthenticated, IsStaffMember])
def get_decision_flow(request, claim_id):
    claim = _get_claim(request, claim_id)
    
    decision_flow, created = DecisionFlow.objects.get_or_create(
        claim=claim,
        defaults={
            'agents': ['claim_agent', 'policy_agent', 'fraud_agent', 'damage_agent'],
            'rl_recommendation': {},
            'final_decision': {}
        }
    )
    
    from .serializers import DecisionFlowSerializer
    serializer = DecisionFlowSerializer(decision_flow)
    return Response(serializer.data)


@extend_schema(responses=OpenApiTypes.OBJECT)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def model_status(request):
    if not request.user.is_staff_member:
        return Response({'detail': 'Staff access is required.'}, status=status.HTTP_403_FORBIDDEN)
    from ml_service import get_model_status
    current = get_model_status()
    report = current.pop('training_report', None)
    return Response({
        'models': current,
        'trained_at': report.get('trained_at') if report else None,
        'datasets': report.get('datasets', {}) if report else {},
        'metrics': report.get('metrics', []) if report else [],
        'data_audit': report.get('data_audit', {}) if report else {},
    })
