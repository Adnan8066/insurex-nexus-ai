"""Train and benchmark a claim fraud model on Lumora data (offline prototype, Phase 3).

Reads the Lumora tables directly (Parquet or CSV), builds features that are known at or soon
after first notice of loss, trains a LightGBM classifier, and compares it with simple red-flag
rules at the same SIU review capacity.

This is an offline experiment. Its output is NOT loaded by the app: the live scoring in
ml_service.py is unchanged until Phases 2 and 3 of docs/US_MIGRATION_PLAN.md are done.

Usage (from backend/):
    python ml/lumora/train_fraud_model.py --data data/us/output --out ml/lumora/runs/full
    python ml/lumora/train_fraud_model.py --data data/us/sample --out ml/lumora/runs/sample

Labels:
    --label truth  ground_truth/truth_claims.is_claim_fraud (the upper bound; never import
                   ground_truth into the app database)
    --label siu    siu_investigations outcomes only (what a real carrier would have)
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

# The feature code is shared with the app (django_backend/common/fraud_features.py), so a claim
# scored in the app gets exactly the inputs the model was trained on.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'django_backend'))
from common.fraud_features import CATEGORICAL, FEATURE_COLUMNS, FEATURE_SET_VERSION, NUMERIC, build_features as build_model_inputs, lumora_raw_frames  # noqa: E402
from common.monitoring import reference_profile  # noqa: E402


def read_table(data_dir, name, columns=None):
    """Read one Lumora table, preferring Parquet."""
    parquet, csv = data_dir / f'{name}.parquet', data_dir / f'{name}.csv'
    if parquet.exists():
        return pd.read_parquet(parquet, columns=columns)
    if csv.exists():
        return pd.read_csv(csv, usecols=columns, low_memory=False)
    raise FileNotFoundError(f'Missing table {name} (.parquet or .csv) in {data_dir}')


def build_features(data_dir):
    raw, lines = lumora_raw_frames(lambda name, columns: read_table(data_dir, name, columns))
    features = build_model_inputs(raw, lines)
    df = features.join(raw.set_index('claim_id')[['report_datetime']]).reset_index()
    df['report_datetime'] = pd.to_datetime(df.report_datetime)
    return df, list(FEATURE_COLUMNS)


def rule_points(df):
    """Red-flag rules in the style of triage_heuristic_v1, adapted to Lumora fields."""
    points = np.zeros(len(df))
    points += 20 * (df.days_bind_to_loss <= 30)
    points += 10 * (df.days_loss_to_term_end <= 15)
    points += 10 * (df.report_lag_hours > 30 * 24)
    points += 20 * ((df.loss_cause == 'THEFT') & (df.police_report_flag == 0))
    points += 10 * ((df.n_injury_features > 0) & (df.police_report_flag == 0))
    points += 20 * (df.prior_claims_customer >= 2)
    points += 25 * (df.prior_claims_vehicle >= 1)
    points += 25 * (df.claimed_vs_msrp > 1)
    return points


def at_capacity(scores, y, excess, capacity):
    """Precision, recall and fraud dollars found when SIU reviews the top `capacity` share."""
    k = max(1, int(round(len(scores) * capacity)))
    order = np.lexsort((np.random.default_rng(0).random(len(scores)), -scores))[:k]
    caught = y[order].sum()
    return {
        'reviewed_claims': int(k),
        'precision': round(float(caught / k), 4),
        'recall': round(float(caught / max(y.sum(), 1)), 4),
        'fraud_dollars_found_share': round(float(excess[order].sum() / max(excess.sum(), 1)), 4),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', type=Path, required=True, help='Folder with the Lumora tables (and ground_truth/)')
    parser.add_argument('--out', type=Path, required=True, help='Folder for the model and report')
    parser.add_argument('--label', choices=['truth', 'siu'], default='truth')
    parser.add_argument('--capacity', type=float, default=0.016, help='Share of claims SIU can review (default 1.6%%)')
    parser.add_argument('--test-share', type=float, default=0.25, help='Latest share of claims held out for testing')
    parser.add_argument('--moderate-share', type=float, default=0.08,
                        help='Share of claims banded moderate risk or above (default 8%%)')
    parser.add_argument('--promote', action='store_true',
                        help='Also install the model for the app (backend/ml/models/lumora_fraud.joblib)')
    args = parser.parse_args()
    started = time.time()
    args.out.mkdir(parents=True, exist_ok=True)

    print(f'Reading {args.data} ...')
    df, feature_columns = build_features(args.data)
    truth = read_table(args.data / 'ground_truth', 'truth_claims', ['claim_id', 'is_claim_fraud', 'fraud_excess_paid'])
    df = df.merge(truth, on='claim_id', how='left')
    df['is_claim_fraud'] = df.is_claim_fraud.astype('boolean').fillna(False).astype(int)
    df['fraud_excess_paid'] = df.fraud_excess_paid.fillna(0.0)

    if args.label == 'siu':
        siu = read_table(args.data, 'siu_investigations', ['claim_id', 'outcome'])
        siu = siu[siu.outcome.isin(['CONFIRMED_FRAUD', 'CLEARED'])]
        siu['siu_label'] = (siu.outcome == 'CONFIRMED_FRAUD').astype(int)
        df = df.merge(siu[['claim_id', 'siu_label']], on='claim_id', how='left')

    # Time-based split: train on older claims, test on the newest, like a model put into service.
    df = df.sort_values('report_datetime').reset_index(drop=True)
    cut = int(len(df) * (1 - args.test_share))
    train, test = df.iloc[:cut], df.iloc[cut:]
    if args.label == 'siu':
        train = train[train.siu_label.notna()]
        y_train = train.siu_label.astype(int).values
    else:
        y_train = train.is_claim_fraud.values
    print(f'{len(df):,} claims - train {len(train):,} ({y_train.sum():,} positive) - test {len(test):,}')
    if y_train.sum() < 20:
        raise SystemExit('Too few positive labels to train. Use a bigger book, or --label truth.')

    positives = max(y_train.sum(), 1)
    model = lgb.LGBMClassifier(
        n_estimators=600, learning_rate=0.03, num_leaves=31, min_child_samples=40,
        subsample=0.8, subsample_freq=1, colsample_bytree=0.8,
        scale_pos_weight=(len(y_train) - positives) / positives, random_state=42, verbose=-1,
    )
    model.fit(train[feature_columns], y_train, categorical_feature=CATEGORICAL)

    # Always evaluate on the true labels, so the two label modes are comparable.
    y_test = test.is_claim_fraud.values
    excess = test.fraud_excess_paid.values
    model_scores = model.predict_proba(test[feature_columns])[:, 1]
    rules = rule_points(test)
    any_flag = rules > 0
    report = {
        'data': str(args.data), 'label': args.label, 'feature_set': FEATURE_SET_VERSION, 'capacity': args.capacity,
        'claims': len(df), 'train_claims': len(train), 'test_claims': len(test),
        'test_fraud_rate': round(float(y_test.mean()), 4),
        'model': {
            'roc_auc': round(float(roc_auc_score(y_test, model_scores)), 4),
            'pr_auc': round(float(average_precision_score(y_test, model_scores)), 4),
            'at_capacity': at_capacity(model_scores, y_test, excess, args.capacity),
        },
        'rules': {
            'roc_auc': round(float(roc_auc_score(y_test, rules)), 4),
            'any_flag_share': round(float(any_flag.mean()), 4),
            'any_flag_precision': round(float(y_test[any_flag].mean()) if any_flag.any() else 0.0, 4),
            'any_flag_recall': round(float(y_test[any_flag].sum() / max(y_test.sum(), 1)), 4),
            'at_capacity': at_capacity(rules, y_test, excess, args.capacity),
        },
        'seconds': round(time.time() - started, 1),
    }
    importance = pd.DataFrame({'feature': feature_columns, 'gain': model.booster_.feature_importance('gain')})
    importance = importance.sort_values('gain', ascending=False)
    report['top_features'] = importance.head(15).feature.tolist()

    # The app shows a 0-100 score banded at 30 (moderate) and 65 (high). Map the model's probability so
    # the share of claims SIU can review lands in the high band and --moderate-share in moderate or above.
    # The cut-offs are score quantiles on the newest claims, so no labels are used to set them.
    report['score_scale'] = {
        'high_probability': round(float(np.quantile(model_scores, 1 - args.capacity)), 6),
        'moderate_probability': round(float(np.quantile(model_scores, 1 - args.moderate_share)), 6),
        'high_score': 65, 'moderate_score': 30,
        'high_share': args.capacity, 'moderate_share': args.moderate_share,
    }
    report['trained_at'] = datetime.now(timezone.utc).isoformat()
    # What the training inputs looked like, for live drift monitoring (common/monitoring.py).
    report['reference_profile'] = reference_profile(train[feature_columns], NUMERIC, CATEGORICAL)
    artifact = {'model': model, 'features': feature_columns, 'categorical': CATEGORICAL,
                'feature_set': FEATURE_SET_VERSION, 'label': args.label, 'score_scale': report['score_scale'],
                'trained_at': report['trained_at'], 'metrics': {'model': report['model'], 'rules': report['rules']}}
    joblib.dump(artifact, args.out / 'lumora_fraud.joblib')
    importance.to_csv(args.out / 'feature_importance.csv', index=False)
    (args.out / 'report.json').write_text(json.dumps(report, indent=2))
    if args.promote:
        models_dir = Path(__file__).resolve().parents[1] / 'models'
        joblib.dump(artifact, models_dir / 'lumora_fraud.joblib')
        (models_dir / 'lumora_fraud_report.json').write_text(json.dumps(report, indent=2))
        print(f'Installed for the app: {models_dir / "lumora_fraud.joblib"}')

    m, r = report['model'], report['rules']
    print(f"\nTest set: {len(test):,} claims, fraud rate {report['test_fraud_rate']:.1%}")
    print(f"SIU capacity {args.capacity:.1%}  ->  {m['at_capacity']['reviewed_claims']:,} claims reviewed")
    print(f"{'':10s}{'ROC-AUC':>9s}{'precision':>11s}{'recall':>9s}{'fraud $':>9s}")
    for name, block in (('Model', m), ('Rules', r)):
        cap = block['at_capacity']
        print(f"{name:10s}{block['roc_auc']:9.3f}{cap['precision']:11.1%}{cap['recall']:9.1%}{cap['fraud_dollars_found_share']:9.1%}")
    print(f"\nTop features: {', '.join(report['top_features'][:8])}")
    print(f"Saved model and report to {args.out}  ({report['seconds']}s)")


if __name__ == '__main__':
    main()
