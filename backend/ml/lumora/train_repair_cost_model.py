"""Train and evaluate the US repair-cost model on Lumora data.

Predicts the gross cost of damage to the insured's own vehicle (before the deductible) from facts
known when the claim is reported. The inputs are built by django_backend/common/repair_features.py,
which the app uses too.

Claims that ground_truth/ marks as fraud are left out of training and testing, so padded bills do
not teach the model to overestimate. That is the only use of ground truth here, and it is offline.

Three LightGBM models are trained on log dollars: the estimate itself (with a smearing correction
so it estimates the mean, not the median) and the 10th and 90th percentiles for a likely range.

Usage (from backend/):
    python ml/lumora/train_repair_cost_model.py --data data/us/lumora_full --out ml/lumora/runs/repair_cost
    python ml/lumora/train_repair_cost_model.py --data data/us/lumora_full --out ml/lumora/runs/repair_cost --promote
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
from sklearn.metrics import mean_absolute_error, r2_score

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'django_backend'))
from common.repair_features import CATEGORICAL, FEATURE_COLUMNS, FEATURE_SET_VERSION, NUMERIC, build_features, lumora_raw_frame  # noqa: E402
from common.monitoring import reference_profile  # noqa: E402

PARAMS = dict(n_estimators=800, learning_rate=0.03, num_leaves=63, min_child_samples=40,
              subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=42, verbose=-1)


def read_table(data_dir, name, columns=None):
    parquet, csv = data_dir / f'{name}.parquet', data_dir / f'{name}.csv'
    if parquet.exists():
        return pd.read_parquet(parquet, columns=columns)
    if csv.exists():
        return pd.read_csv(csv, usecols=columns, low_memory=False)
    raise FileNotFoundError(f'Missing table {name} (.parquet or .csv) in {data_dir}')


def dollar_metrics(actual, predicted):
    error = np.abs(actual - predicted)
    return {
        'mae': round(float(mean_absolute_error(actual, predicted)), 2),
        'median_abs_error': round(float(np.median(error)), 2),
        'median_abs_pct_error': round(float(np.median(error / np.maximum(actual, 1))), 4),
        'within_25pct': round(float(np.mean(error <= 0.25 * actual)), 4),
        'r2': round(float(r2_score(actual, predicted)), 4),
        'total_predicted_vs_actual': round(float(predicted.sum() / actual.sum()), 4),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--data', type=Path, required=True, help='Folder with the Lumora tables (and ground_truth/)')
    parser.add_argument('--out', type=Path, required=True, help='Folder for the model and report')
    parser.add_argument('--test-share', type=float, default=0.25, help='Latest share of claims held out for testing')
    parser.add_argument('--promote', action='store_true',
                        help='Also install the model for the app (backend/ml/models/lumora_repair_cost.joblib)')
    args = parser.parse_args()
    started = time.time()
    args.out.mkdir(parents=True, exist_ok=True)

    print(f'Reading {args.data} ...')
    raw, target = lumora_raw_frame(lambda name, columns: read_table(args.data, name, columns))
    features = build_features(raw)
    truth = read_table(args.data / 'ground_truth', 'truth_claims', ['claim_id', 'is_claim_fraud']).set_index('claim_id')
    fraud = truth.is_claim_fraud.reindex(features.index).astype('boolean').fillna(False).values
    loss = pd.to_datetime(raw.set_index('claim_id').loss_datetime.reindex(features.index))

    keep = ~fraud & (target.reindex(features.index).values > 0)
    df = features[keep].assign(_cost=target.reindex(features.index).values[keep], _loss=loss.values[keep])
    df = df.sort_values('_loss')
    cut = int(len(df) * (1 - args.test_share))
    train, test = df.iloc[:cut], df.iloc[cut:]
    print(f'{len(features):,} own-damage claims, {int(fraud.sum()):,} fraud left out - '
          f'train {len(train):,} - test {len(test):,}')

    y_train = np.log1p(train._cost.values)
    X_train, X_test = train[FEATURE_COLUMNS], test[FEATURE_COLUMNS]
    model = lgb.LGBMRegressor(objective='regression', **PARAMS)
    model.fit(X_train, y_train, categorical_feature=CATEGORICAL)
    # Duan smearing: exp(mean log) underestimates the mean dollar cost; scale by the mean residual factor.
    smearing = float(np.mean(np.exp(y_train - model.predict(X_train))))
    low = lgb.LGBMRegressor(objective='quantile', alpha=0.1, **PARAMS).fit(X_train, y_train, categorical_feature=CATEGORICAL)
    high = lgb.LGBMRegressor(objective='quantile', alpha=0.9, **PARAMS).fit(X_train, y_train, categorical_feature=CATEGORICAL)

    actual = test._cost.values
    predicted = np.expm1(model.predict(X_test)) * smearing
    range_low, range_high = np.expm1(low.predict(X_test)), np.expm1(high.predict(X_test))

    # Baseline: median training cost for the same loss cause and vehicle segment.
    medians = train.groupby(['loss_cause', 'segment'], observed=True)._cost.median()
    cause_medians = train.groupby('loss_cause', observed=True)._cost.median()
    baseline = np.array([
        medians.get((cause, segment), cause_medians.get(cause, train._cost.median()))
        for cause, segment in zip(test.loss_cause, test.segment)
    ], dtype=float)

    by_cause = {}
    for cause, group in test.assign(_pred=predicted).groupby('loss_cause', observed=True):
        by_cause[str(cause)] = {'claims': len(group), 'mean_actual': round(float(group._cost.mean()), 2),
                                'mae': round(float(np.mean(np.abs(group._cost - group._pred))), 2)}
    report = {
        'data': str(args.data), 'feature_set': FEATURE_SET_VERSION, 'target': 'gross own-vehicle damage (COLL+COMP+UMPD loss_amount)',
        'claims': int(len(features)), 'fraud_claims_left_out': int(fraud.sum()),
        'train_claims': len(train), 'test_claims': len(test),
        'test_mean_cost': round(float(actual.mean()), 2), 'test_median_cost': round(float(np.median(actual)), 2),
        'smearing_factor': round(smearing, 4),
        'model': dollar_metrics(actual, predicted),
        'baseline_median_by_cause_and_segment': dollar_metrics(actual, baseline),
        'range_10_90_coverage': round(float(np.mean((actual >= range_low) & (actual <= range_high))), 4),
        'by_loss_cause': by_cause,
        'trained_at': datetime.now(timezone.utc).isoformat(),
        'seconds': round(time.time() - started, 1),
    }
    # What the training inputs looked like, for live drift monitoring (common/monitoring.py).
    report['reference_profile'] = reference_profile(train[FEATURE_COLUMNS], NUMERIC, CATEGORICAL)
    importance = pd.DataFrame({'feature': FEATURE_COLUMNS, 'gain': model.booster_.feature_importance('gain')})
    report['top_features'] = importance.sort_values('gain', ascending=False).head(10).feature.tolist()

    artifact = {'model': model, 'low': low, 'high': high, 'smearing': smearing, 'features': FEATURE_COLUMNS,
                'feature_set': FEATURE_SET_VERSION, 'trained_at': report['trained_at'],
                'metrics': {'model': report['model'], 'baseline': report['baseline_median_by_cause_and_segment'],
                            'range_10_90_coverage': report['range_10_90_coverage']}}
    joblib.dump(artifact, args.out / 'lumora_repair_cost.joblib')
    (args.out / 'report.json').write_text(json.dumps(report, indent=2))
    if args.promote:
        models_dir = Path(__file__).resolve().parents[1] / 'models'
        joblib.dump(artifact, models_dir / 'lumora_repair_cost.joblib')
        (models_dir / 'lumora_repair_cost_report.json').write_text(json.dumps(report, indent=2))
        print(f'Installed for the app: {models_dir / "lumora_repair_cost.joblib"}')

    m, b = report['model'], report['baseline_median_by_cause_and_segment']
    print(f"\nTest set: {len(test):,} claims, mean cost ${report['test_mean_cost']:,.0f}, median ${report['test_median_cost']:,.0f}")
    print(f"{'':10s}{'MAE':>10s}{'median err':>12s}{'within 25%':>12s}{'R2':>7s}{'total':>8s}")
    for name, block in (('Model', m), ('Baseline', b)):
        print(f"{name:10s}{block['mae']:>10,.0f}{block['median_abs_error']:>12,.0f}{block['within_25pct']:>12.1%}"
              f"{block['r2']:>7.2f}{block['total_predicted_vs_actual']:>8.2f}")
    print(f"10-90% range holds the actual cost for {report['range_10_90_coverage']:.0%} of claims")
    print(f"Top features: {', '.join(report['top_features'][:8])}  ({report['seconds']}s)")


if __name__ == '__main__':
    main()
