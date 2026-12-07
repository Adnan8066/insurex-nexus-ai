"""Background claim scoring. FNOL submission must not wait for model inference."""
import logging

from django.db.utils import OperationalError

from common.tasks import CELERY_INSTALLED, shared_task

from .models import AssessmentStatus, ClaimAssessment

logger = logging.getLogger(__name__)
CLAIM_PUBLISH_TIMEOUT = 2


@shared_task(autoretry_for=(OperationalError,), retry_backoff=True, max_retries=3)
def score_claim_async(claim_id):
    """Score one claim, unless it already has a completed score since it was submitted.

    Returns the new assessment id, or None if the claim was skipped or not found.
    """
    from apps.claims.models import Claim
    from .ai_views import run_claim_assessment

    claim = Claim.objects.filter(pk=claim_id).first()
    if claim is None:
        return None
    already_scored = ClaimAssessment.objects.filter(
        claim=claim, status=AssessmentStatus.COMPLETED, assessed_at__gte=claim.submitted_at,
    ).exists()
    if already_scored:
        logger.info('Claim %s already scored since submission; skipping', claim.claim_number)
        return None
    assessment = run_claim_assessment(claim)
    return getattr(assessment, 'pk', None)


def enqueue_claim_scoring(claim_id):
    """Queue scoring on the worker; leave it for a later retry if no worker is available."""
    if not CELERY_INSTALLED:
        logger.warning('Celery is unavailable; skipping inline scoring for claim %s', claim_id)
        return 'skipped'
    try:
        # This runs after commit but before the HTTP response. Results are read from the
        # claim, so the publisher does not need to subscribe to Celery's result backend.
        with score_claim_async.app.connection_for_write(
            connect_timeout=CLAIM_PUBLISH_TIMEOUT,
            transport_options={
                'max_retries': 0,
                'socket_connect_timeout': CLAIM_PUBLISH_TIMEOUT,
                'socket_timeout': CLAIM_PUBLISH_TIMEOUT,
            },
        ) as connection:
            score_claim_async.apply_async(
                args=(claim_id,), connection=connection, ignore_result=True, retry=False,
            )
        return 'queued'
    except Exception:
        logger.warning('Task queue unavailable; skipping inline scoring for claim %s', claim_id, exc_info=True)
        return 'skipped'


@shared_task
def monitor_models_task(days=30):
    """Weekly: drift and outcome monitoring of the live US models (apps/assessments/monitoring.py)."""
    from .monitoring import run_model_monitoring
    result = run_model_monitoring(days=days)
    return {name: result[name].get('status') for name in ('fraud', 'repair_cost')}
