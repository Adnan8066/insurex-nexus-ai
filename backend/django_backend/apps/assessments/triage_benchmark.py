"""Benchmark the stored Triage Priority Score on held-out Lumora claims.

The training scripts in backend/ml/lumora/ measure the fraud models and the red-flag rules one at a
time. The app stores neither: it stores model score + red-flag points (fraud_rules.combined_fraud_score).
This module rebuilds that combined score for Lumora claims, so it can be measured the same way.

The red flags are fraud_rules.red_flags() translated to Lumora fields, with the app's own points and
thresholds. Where Lumora has no matching field, the flag is left out and listed in UNMAPPED_FLAGS.
Only claims that existed at the time of the loss count as history (as at first notice of loss),
while the app also counts later claims when a claim is re-scored.
"""
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

from common.risk import FRAUD_HIGH_THRESHOLD, FRAUD_MODERATE_THRESHOLD

from .fraud_rules import (
    ALERT_MIN_RED_FLAGS, AMOUNT_OVER_ESTIMATE_RATIO, FREQUENT_CLAIMS_COUNT, FREQUENT_CLAIMS_WINDOW_DAYS,
    LATE_REPORT_DAYS, MAX_COMBINED_SCORE, NEW_POLICY_DAYS, POLICY_ENDING_DAYS, RED_FLAG_POINTS,
    REPEAT_VEHICLE_WINDOW_DAYS,
)

# App red flags with no Lumora field to compute them from.
UNMAPPED_FLAGS = {
    'recent_policy_change': 'Lumora has no policy endorsements.',
}
# Flags computed from a Lumora field that is close to, but not the same as, the app's input.
APPROXIMATED_FLAGS = {
    'amount_over_vehicle_price': "Uses the vehicle's MSRP for its purchase price.",
    'amount_over_estimate': "Uses the repair shop's estimate total (documents stage only) for the AI repair "
                            'estimate, so it is never raised before the estimate is in.',
}


def _count_in_window(keys, times, window_days, include_future=False):
    """For each claim, how many other claims share its key with a loss in the window around it.

    The window is [t - window, t], plus (t, t + window] when include_future is set.
    """
    frame = pd.DataFrame({'key': keys.values, 't': pd.to_datetime(times.values)}).reset_index(drop=True)
    counts = np.zeros(len(frame), dtype=int)
    window = np.timedelta64(window_days, 'D')
    for _, group in frame.dropna(subset=['key', 't']).groupby('key', sort=False):
        if len(group) < 2:
            continue
        t = group.t.values
        order = np.argsort(t, kind='mergesort')
        sorted_t = t[order]
        start = np.searchsorted(sorted_t, sorted_t - window, side='left')
        end = np.searchsorted(sorted_t, sorted_t + window if include_future else sorted_t, side='right')
        counts[group.index.values[order]] = end - start - 1  # minus the claim itself
    return pd.Series(counts, index=keys.index)


def lumora_red_flags(features, claims):
    """One boolean column per app red flag (fraud_rules.red_flags), for each claim in `features`.

    `features`: v2 documents-stage model inputs indexed by claim_id (common.fraud_features_v2).
    `claims`: raw Lumora claims with claim_id, customer_id, vehicle_id, loss_datetime, report_datetime.
    """
    raw = claims.set_index('claim_id')
    loss = pd.to_datetime(raw.loss_datetime)
    if getattr(loss.dt, 'tz', None) is not None:
        loss = loss.dt.tz_convert(None)
    report = pd.to_datetime(raw.report_datetime)
    if getattr(report.dt, 'tz', None) is not None:
        report = report.dt.tz_convert(None)

    customer_claims = _count_in_window(raw.customer_id, loss, FREQUENT_CLAIMS_WINDOW_DAYS)
    vehicle_claims = _count_in_window(raw.vehicle_id, loss, REPEAT_VEHICLE_WINDOW_DAYS)
    late_days = (report.dt.normalize() - loss.dt.normalize()).dt.days

    f = features
    idx = f.index
    no_police = f.police_report_flag.fillna(0) == 0
    flags = pd.DataFrame(index=idx)
    flags['new_policy'] = f.days_term_start_to_loss.between(0, NEW_POLICY_DAYS)
    flags['policy_ending'] = f.days_loss_to_term_end.between(0, POLICY_ENDING_DAYS)
    flags['late_report'] = late_days.reindex(idx) > LATE_REPORT_DAYS
    flags['frequent_claims'] = customer_claims.reindex(idx).fillna(0) >= FREQUENT_CLAIMS_COUNT
    flags['repeat_vehicle'] = vehicle_claims.reindex(idx).fillna(0) > 0
    estimate = f.est_total if 'est_total' in f else pd.Series(np.nan, index=idx)
    flags['amount_over_estimate'] = (estimate > 0) & (f.claimed_amount > estimate * float(AMOUNT_OVER_ESTIMATE_RATIO))
    flags['amount_over_vehicle_price'] = (f.msrp > 0) & (f.claimed_amount > f.msrp)
    flags['theft_without_police_report'] = (f.loss_cause.astype(str) == 'THEFT') & no_police
    flags['injury_without_police_report'] = (f.n_injury_features.fillna(0) > 0) & no_police
    return flags.fillna(False).astype(bool)


def combined_scores(model_scores, flags, points=None, alert_min_red_flags=None):
    """fraud_rules.combined_fraud_score for many claims at once.

    `model_scores`: 0-100 model scores (zeros for rules alone). `flags`: frame from lumora_red_flags.
    `points` and `alert_min_red_flags` default to the app's current heuristic; pass another
    heuristic's values to score with it instead. As in the app, only flags worth points count
    towards the minimum.
    """
    points = RED_FLAG_POINTS if points is None else points
    alert_min = ALERT_MIN_RED_FLAGS if alert_min_red_flags is None else alert_min_red_flags
    weights = np.array([points.get(code, 0) for code in flags.columns], dtype=float)
    matrix = flags.values.astype(float)
    score = np.asarray(model_scores, dtype=float) + matrix @ weights
    if alert_min:
        enough_flags = (matrix @ (weights > 0)) >= alert_min
        score = np.where(enough_flags, np.maximum(score, float(FRAUD_MODERATE_THRESHOLD)), score)
    return np.round(np.minimum(score, MAX_COMBINED_SCORE), 2)


# Fitting a heuristic from data: a flag's points grow with how much more often flagged claims are
# fraud than the base rate (lift). Points = 10 x log2(lift), rounded to 5, between 0 and 25; flags
# with a lift under MIN_FIT_LIFT get 0 points. 10 points per doubling keeps the v1 scale.
MIN_FIT_LIFT = 1.5
POINTS_PER_DOUBLING = 10
MAX_FLAG_POINTS = 25


def fit_points(flags, y):
    """Red-flag points from the lift each flag shows in (training) claims with labels `y`."""
    base = float(np.mean(y))
    points, lifts = {}, {}
    for code in flags.columns:
        mask = flags[code].values
        if not mask.any() or base == 0:
            points[code], lifts[code] = 0, None
            continue
        lift = float(np.mean(y[mask])) / base
        lifts[code] = round(lift, 2)
        raw = POINTS_PER_DOUBLING * np.log2(lift) if lift >= MIN_FIT_LIFT else 0.0
        points[code] = int(min(MAX_FLAG_POINTS, max(0, 5 * round(raw / 5))))
    return points, lifts


def scaled_scores(probabilities, scale):
    """ml_service.lumora_score_scale for many probabilities at once."""
    anchors_p = [0.0, scale['moderate_probability'], scale['high_probability'], 1.0]
    anchors_s = [0.0, scale['moderate_score'], scale['high_score'], 100.0]
    return np.interp(np.asarray(probabilities, dtype=float), anchors_p, anchors_s)


def at_capacity(scores, y, excess, capacity):
    """Precision, recall and fraud dollars found when SIU reviews the top `capacity` share.

    Ties are broken at random with a fixed seed, as in backend/ml/lumora/train_fraud_model.py.
    """
    scores = np.asarray(scores, dtype=float)
    k = max(1, int(round(len(scores) * capacity)))
    order = np.lexsort((np.random.default_rng(0).random(len(scores)), -scores))[:k]
    caught = y[order].sum()
    cutoff = scores[order[-1]]
    return {
        'reviewed_claims': int(k),
        'precision': round(float(caught / k), 4),
        'recall': round(float(caught / max(y.sum(), 1)), 4),
        'fraud_dollars_found_share': round(float(excess[order].sum() / max(excess.sum(), 1)), 4),
        # Claims tied with the last one reviewed: a large number means the score can't rank them.
        'tied_at_cutoff': int((scores == cutoff).sum()),
    }


def bands(scores, y):
    """How many claims land in each risk band (common.risk) and how many of those are fraud."""
    scores = np.asarray(scores, dtype=float)
    out = {}
    for name, mask in (('high', scores > FRAUD_HIGH_THRESHOLD),
                       ('moderate_or_high', scores >= FRAUD_MODERATE_THRESHOLD)):
        out[name] = {
            'share_of_claims': round(float(mask.mean()), 4),
            'fraud_rate': round(float(y[mask].mean()), 4) if mask.any() else None,
            'recall': round(float(y[mask].sum() / max(y.sum(), 1)), 4),
        }
    return out


def evaluate(scores, y, excess, capacity):
    scores = np.asarray(scores, dtype=float)
    return {
        'roc_auc': round(float(roc_auc_score(y, scores)), 4),
        'pr_auc': round(float(average_precision_score(y, scores)), 4),
        'at_capacity': at_capacity(scores, y, excess, capacity),
        'bands': bands(scores, y),
        'claims_at_max_score': int((scores >= MAX_COMBINED_SCORE).sum()),
    }


def flag_report(flags, y):
    """Per flag: how often it fires, how often those claims are fraud, and the lift over the base rate."""
    base = max(float(y.mean()), 1e-9)
    out = {}
    for code in flags.columns:
        mask = flags[code].values
        rate = float(y[mask].mean()) if mask.any() else None
        out[code] = {
            'points': RED_FLAG_POINTS.get(code, 0),
            'share_of_claims': round(float(mask.mean()), 4),
            'fraud_rate': None if rate is None else round(rate, 4),
            'lift': None if rate is None else round(rate / base, 2),
        }
    return out
