"""Live monitoring of the US fraud and repair-cost models.

For the claims reported in the last `days` days it measures:
- input drift: PSI of every model input against the training reference profile (common/monitoring.py);
- the fraud alert rate: share of claims scored in the high band, against the planned SIU capacity;
- outcomes, once known: precision of high-band fraud scores against recorded investigation outcomes,
  and the repair-cost model's error against approved settlement estimates.

Each run stores one ModelPerformance row per model (metrics JSON holds the details) and recommends
retraining when inputs shift a lot, the alert rate drifts far from plan, or measured accuracy drops.
Run weekly by Celery Beat (apps.assessments.tasks.monitor_models_task) or `manage.py monitor_models`.
"""
import json
import os
from datetime import timedelta

from django.utils import timezone

import ml_service
from common.monitoring import PSI_LARGE, drift_level, drift_report

MIN_CLAIMS = 30
MIN_OUTCOMES = 20
ALERT_RATE_TOLERANCE = 3.0  # retrain if the high-band share is over 3x, or under a third of, the plan


def _report(filename):
    try:
        with open(os.path.join(ml_service.MODELS_DIR, filename), encoding='utf-8') as source:
            return json.load(source)
    except (OSError, ValueError):
        return {}


def _drift_summary(profile, frame):
    drift = drift_report(profile, frame)
    shifted = {name: value for name, value in drift.items() if value > PSI_LARGE}
    return {
        'max_psi': max(drift.values()) if drift else 0.0,
        'level': drift_level(max(drift.values()) if drift else 0.0),
        'large_shifts': shifted,
        'top_inputs': dict(list(drift.items())[:8]),
    }


def monitor_fraud_model(claims):
    from .fraud_input import fraud_features_for_claims

    report = _report('lumora_fraud_report.json')
    artifact = ml_service.load_models()['lumora_fraud']
    if artifact is None or not report:
        return {'status': 'model_unavailable'}
    features = fraud_features_for_claims(claims)
    probabilities = artifact['model'].predict_proba(features[artifact['features']])[:, 1]
    scale = artifact['score_scale']
    high = probabilities >= scale['high_probability']
    planned = float(scale.get('high_share', 0.016))
    alert_rate = float(high.mean())
    result = {
        'claims': len(claims),
        'drift': _drift_summary(report.get('reference_profile'), features),
        'alert_rate': round(alert_rate, 4),
        'planned_alert_rate': planned,
    }
    reasons = []
    if result['drift']['large_shifts']:
        reasons.append('Large shift in model inputs: ' + ', '.join(result['drift']['large_shifts']))
    if alert_rate > planned * ALERT_RATE_TOLERANCE or (alert_rate < planned / ALERT_RATE_TOLERANCE and len(claims) >= 200):
        reasons.append(f'High-risk share {alert_rate:.1%} is far from the planned {planned:.1%}.')

    outcome_of = {claim.pk: claim.fraud_outcome for claim in claims if claim.fraud_outcome in ('fraud', 'genuine')}
    flagged = [pk for pk, is_high in zip(features.index, high) if is_high and pk in outcome_of]
    result['labelled_outcomes'] = len(outcome_of)
    if len(outcome_of) >= MIN_OUTCOMES and flagged:
        precision = sum(outcome_of[pk] == 'fraud' for pk in flagged) / len(flagged)
        trained = float(report.get('model', {}).get('at_capacity', {}).get('precision', 0))
        result['precision_on_outcomes'] = round(precision, 4)
        result['training_precision'] = trained
        if trained and precision < trained / 2:
            reasons.append(f'Precision on real outcomes ({precision:.0%}) is under half the training figure ({trained:.0%}).')
    result['retrain_recommended'] = bool(reasons)
    result['reasons'] = reasons
    result['status'] = 'retrain_recommended' if reasons else 'ok'
    return result


def monitor_repair_model(claims):
    import pandas as pd

    from .repair_input import repair_features_for_claim

    report = _report('lumora_repair_cost_report.json')
    if ml_service.load_models()['lumora_repair_cost'] is None or not report:
        return {'status': 'model_unavailable'}
    frames = [repair_features_for_claim(claim) for claim in claims]
    features = pd.concat(frames) if frames else pd.DataFrame()
    result = {'claims': len(claims), 'drift': _drift_summary(report.get('reference_profile'), features)}
    reasons = []
    if result['drift']['large_shifts']:
        reasons.append('Large shift in model inputs: ' + ', '.join(result['drift']['large_shifts']))

    # Outcomes: the approved settlement estimate is the best available record of the real repair cost.
    errors = []
    for claim in claims:
        settlement = getattr(claim, 'settlement', None) if hasattr(claim, 'settlement') else None
        assessment = getattr(claim, 'assessment', None) if hasattr(claim, 'assessment') else None
        predicted = getattr(assessment, 'predicted_repair_cost', None)
        if settlement is not None and settlement.status in ('approved', 'paid') and predicted is not None:
            errors.append(abs(float(settlement.estimated_amount) - float(predicted)))
    result['labelled_outcomes'] = len(errors)
    if len(errors) >= MIN_OUTCOMES:
        mae = sum(errors) / len(errors)
        trained = float(report.get('model', {}).get('mae', 0))
        result['mae_on_outcomes'] = round(mae, 2)
        result['training_mae'] = trained
        if trained and mae > trained * 1.5:
            reasons.append(f'Average error on settled claims (${mae:,.0f}) is over 1.5x the training error (${trained:,.0f}).')
    result['retrain_recommended'] = bool(reasons)
    result['reasons'] = reasons
    result['status'] = 'retrain_recommended' if reasons else 'ok'
    return result


def run_model_monitoring(days=30, save=True):
    """Monitor both models on recent claims; store and return the results."""
    from apps.claims.models import Claim

    since = timezone.now() - timedelta(days=days)
    claims = list(Claim.objects.filter(submitted_at__gte=since).select_related(
        'policy', 'vehicle', 'settlement', 'assessment'))
    window = {'days': days, 'from': since.isoformat(), 'to': timezone.now().isoformat()}
    if len(claims) < MIN_CLAIMS:
        results = {name: {'status': 'insufficient_data', 'claims': len(claims), 'minimum': MIN_CLAIMS}
                   for name in ('fraud', 'repair_cost')}
    else:
        results = {'fraud': monitor_fraud_model(claims), 'repair_cost': monitor_repair_model(claims)}
    if save:
        _save(results, window)
    return {'window': window, **results}


def _save(results, window):
    from .models import ModelPerformance

    reports = {'fraud': ('fraud_detection', 'lumora_fraud_report.json'),
               'repair_cost': ('repair_cost_prediction', 'lumora_repair_cost_report.json')}
    for name, (model_type, report_file) in reports.items():
        report = _report(report_file)
        result = results[name]
        ModelPerformance.objects.filter(model_type=model_type, is_active=True).update(is_active=False)
        ModelPerformance.objects.create(
            model_type=model_type,
            version=f"trained-{report.get('trained_at', 'unknown')}"[:50],
            mae=result.get('mae_on_outcomes'),
            precision=round(result['precision_on_outcomes'] * 100, 2) if 'precision_on_outcomes' in result else None,
            test_samples=result.get('claims', 0),
            metrics={'kind': 'live_monitoring', 'window': window, **result},
            artifact_path=report_file.replace('_report.json', '.joblib'),
            is_active=True,
            trained_at=report.get('trained_at') or timezone.now(),
        )
