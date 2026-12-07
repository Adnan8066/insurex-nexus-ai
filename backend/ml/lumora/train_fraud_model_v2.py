"""Train and benchmark the v2 claim fraud model on Lumora data (offline).

v2 adds shared-party links, the repair shop, the policyholder's household and, in its second stage,
repair estimates and medical bills to v1's inputs (django_backend/common/fraud_features_v2.py).
It trains one LightGBM model per stage and compares each with v1 and with the red-flag rules on the
same time-based split and the same SIU review capacity.

    early      scores a claim within days of the report
    documents  rescores it once the estimate and medical bills are in

With --promote, both stages are installed for the app (backend/ml/models/lumora_fraud_v2_*.joblib).
The app then scores a claim with the documents stage once it has estimate lines or medical bills,
with the early stage before that, and with v1 when v2 is not installed. Run
manage.py mlops_ci_check --phase quality afterwards so production accepts the new files.

Usage (from backend/):
    python ml/lumora/train_fraud_model_v2.py --data data/us/lumora_full --out ml/lumora/runs/v2_truth
    python ml/lumora/train_fraud_model_v2.py --data data/us/lumora_full --out ml/lumora/runs/v2_siu --label siu
    python ml/lumora/train_fraud_model_v2.py --data data/us/lumora_full --out ml/lumora/runs/v2_truth --promote
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'django_backend'))
from common import fraud_features as v1  # noqa: E402
from common import fraud_features_v2 as v2  # noqa: E402
from common.monitoring import reference_profile  # noqa: E402
from train_fraud_model import at_capacity, read_table, rule_points  # noqa: E402  (same folder)


def classifier(y):
    positives = max(int(y.sum()), 1)
    return lgb.LGBMClassifier(
        n_estimators=600, learning_rate=0.03, num_leaves=31, min_child_samples=40,
        subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
        scale_pos_weight=(len(y) - positives) / positives, random_state=42, verbose=-1,
    )


def evaluate(scores, y, excess, capacity):
    return {
        'roc_auc': round(float(roc_auc_score(y, scores)), 4),
        'pr_auc': round(float(average_precision_score(y, scores)), 4),
        'at_capacity': at_capacity(scores, y, excess, capacity),
    }


def recall_by_family(scores, test, share):
    """Share of each fraud family's test claims that land in the top `share` of scores."""
    top = scores >= np.quantile(scores, 1 - share)
    fraud = test.is_claim_fraud.values == 1
    frame = pd.DataFrame({'family': test.primary_family.values[fraud], 'top': top[fraud]})
    return {family: {'claims': int(len(g)), 'recall': round(float(g.top.mean()), 4)}
            for family, g in frame.groupby('family')}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', type=Path, required=True, help='Folder with the Lumora tables (and ground_truth/)')
    parser.add_argument('--out', type=Path, required=True, help='Folder for the models and report')
    parser.add_argument('--label', choices=['truth', 'siu'], default='truth')
    parser.add_argument('--capacity', type=float, default=0.016, help='Share of claims SIU can review (default 1.6%%)')
    parser.add_argument('--test-share', type=float, default=0.25, help='Latest share of claims held out for testing')
    parser.add_argument('--moderate-share', type=float, default=0.08,
                        help='Share of claims banded moderate risk or above (default 8%%)')
    parser.add_argument('--promote', action='store_true',
                        help='Also install both stages for the app (backend/ml/models/lumora_fraud_v2_*.joblib)')
    args = parser.parse_args()
    started = time.time()
    args.out.mkdir(parents=True, exist_ok=True)

    print(f'Reading {args.data} ...')
    raw = v2.lumora_raw_frames(lambda name, columns: read_table(args.data, name, columns))
    features = v2.build_features(raw['claims'], raw['lines'], raw['links'], raw['vendors'], raw['households'],
                                 raw['estimates'], raw['medical'], stage='documents')
    report_time = pd.to_datetime(raw['claims'].set_index('claim_id').report_datetime)
    truth = read_table(args.data / 'ground_truth', 'truth_claims',
                       ['claim_id', 'is_claim_fraud', 'fraud_excess_paid', 'primary_family']).set_index('claim_id')
    df = features.join(truth).assign(report_datetime=report_time.reindex(features.index))
    df['is_claim_fraud'] = df.is_claim_fraud.astype('boolean').fillna(False).astype(int)
    df['fraud_excess_paid'] = df.fraud_excess_paid.fillna(0.0)
    if args.label == 'siu':
        siu = read_table(args.data, 'siu_investigations', ['claim_id', 'outcome'])
        siu = siu[siu.outcome.isin(['CONFIRMED_FRAUD', 'CLEARED'])].drop_duplicates('claim_id').set_index('claim_id')
        df['siu_label'] = (siu.outcome == 'CONFIRMED_FRAUD').astype(float).reindex(df.index)

    # Time-based split, as in v1: train on older claims, test on the newest.
    df = df.sort_values('report_datetime', kind='mergesort')
    cut = int(len(df) * (1 - args.test_share))
    train, test = df.iloc[:cut], df.iloc[cut:]
    if args.label == 'siu':
        train = train[train.siu_label.notna()]
        y_train = train.siu_label.astype(int).values
    else:
        y_train = train.is_claim_fraud.values
    print(f'{len(df):,} claims - train {len(train):,} ({int(y_train.sum()):,} positive) - test {len(test):,}')
    if y_train.sum() < 20:
        raise SystemExit('Too few positive labels to train. Use a bigger book, or --label truth.')

    # Always evaluate on the true labels, so label modes and model versions are comparable.
    y_test, excess = test.is_claim_fraud.values, test.fraud_excess_paid.values
    report = {
        'data': str(args.data), 'label': args.label, 'feature_set': v2.FEATURE_SET_VERSION,
        'capacity': args.capacity, 'claims': len(df), 'train_claims': len(train), 'test_claims': len(test),
        'test_fraud_rate': round(float(y_test.mean()), 4),
        'rules': evaluate(rule_points(test), y_test, excess, args.capacity),
    }
    baseline = classifier(y_train).fit(train[v1.FEATURE_COLUMNS], y_train, categorical_feature=v1.CATEGORICAL)
    report['v1'] = evaluate(baseline.predict_proba(test[v1.FEATURE_COLUMNS])[:, 1], y_test, excess, args.capacity)

    report['stages'], artifacts = {}, {}
    for stage in v2.STAGES:
        columns = v2.feature_columns(stage)
        model = classifier(y_train).fit(train[columns], y_train, categorical_feature=v2.CATEGORICAL)
        scores = model.predict_proba(test[columns])[:, 1]
        importance = pd.Series(model.booster_.feature_importance('gain'), index=columns).sort_values(ascending=False)
        block = evaluate(scores, y_test, excess, args.capacity)
        block['recall_top5pct_by_family'] = recall_by_family(scores, test, 0.05)
        block['top_features'] = importance.head(15).index.tolist()
        # Same 0-100 mapping as v1: SIU capacity lands on the high band, --moderate-share on moderate.
        # Score quantiles on the newest claims, so no labels set the cut-offs.
        block['score_scale'] = {
            'high_probability': round(float(np.quantile(scores, 1 - args.capacity)), 6),
            'moderate_probability': round(float(np.quantile(scores, 1 - args.moderate_share)), 6),
            'high_score': 65, 'moderate_score': 30, 'high_share': args.capacity, 'moderate_share': args.moderate_share,
        }
        block['reference_profile'] = reference_profile(train[columns], v2.numeric_columns(stage), v2.CATEGORICAL)
        report['stages'][stage] = block
        importance.rename('gain').to_csv(args.out / f'feature_importance_{stage}.csv', index_label='feature')
        artifacts[stage] = {
            'model': model, 'features': columns, 'categorical': v2.CATEGORICAL, 'stage': stage,
            'feature_set': v2.FEATURE_SET_VERSION, 'label': args.label, 'score_scale': block['score_scale'],
            'area_states': raw['area_states'], 'trained_at': datetime.now(timezone.utc).isoformat(),
            'metrics': {key: block[key] for key in ('roc_auc', 'pr_auc', 'at_capacity')},
        }
        joblib.dump(artifacts[stage], args.out / f'lumora_fraud_v2_{stage}.joblib')

    report['trained_at'] = datetime.now(timezone.utc).isoformat()
    report['seconds'] = round(time.time() - started, 1)
    (args.out / 'report.json').write_text(json.dumps(report, indent=2))
    if args.promote:
        models_dir = Path(__file__).resolve().parents[1] / 'models'
        for stage, artifact in artifacts.items():
            joblib.dump(artifact, models_dir / f'lumora_fraud_v2_{stage}.joblib')
        (models_dir / 'lumora_fraud_v2_report.json').write_text(json.dumps(report, indent=2))
        print(f'Installed for the app: {models_dir}/lumora_fraud_v2_early.joblib and _documents.joblib')

    print(f"\nTest set: {len(test):,} claims, fraud rate {report['test_fraud_rate']:.1%}, "
          f"SIU capacity {args.capacity:.1%} ({report['rules']['at_capacity']['reviewed_claims']:,} claims)")
    print(f"{'':14s}{'ROC-AUC':>9s}{'PR-AUC':>8s}{'precision':>11s}{'recall':>9s}{'fraud $':>9s}")
    rows = [('Rules', report['rules']), ('v1', report['v1'])] + \
           [(f'v2 {stage}', block) for stage, block in report['stages'].items()]
    for name, block in rows:
        cap = block['at_capacity']
        print(f"{name:14s}{block['roc_auc']:9.3f}{block['pr_auc']:8.3f}{cap['precision']:11.1%}"
              f"{cap['recall']:9.1%}{cap['fraud_dollars_found_share']:9.1%}")
    for stage, block in report['stages'].items():
        print(f"\n{stage}: top features {', '.join(block['top_features'][:8])}")
        print('  recall in top 5% by family: ' + ', '.join(
            f"{family} {v['recall']:.0%}" for family, v in block['recall_top5pct_by_family'].items()))
    print(f"\nSaved models and report to {args.out}  ({report['seconds']}s)")


if __name__ == '__main__':
    main()
