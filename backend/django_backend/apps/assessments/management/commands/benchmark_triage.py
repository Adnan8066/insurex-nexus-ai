"""Measure the Triage Priority Score that the app stores, on held-out Lumora claims.

The app stores model score + red-flag points (apps/assessments/fraud_rules.py), but the training
scripts only measure the models and the rules one at a time. This command scores the newest 25% of
Lumora claims (the test split the installed fraud models never trained on) with:

    rules only            red-flag points alone, as the app would with no model
    v1, v1 + rules        US fraud model v1, alone and as the app combines it
    v2 early (+ rules)    v2 before the estimate and medical bills are in
    v2 documents (+ rules)
    v2 app (+ rules)      the documents stage when a claim has an estimate or medical bills, else early,
                          as apps/assessments/fraud_input_v2.stage_for_claim picks it

and writes backend/ml/models/benchmark_report.json. Labels come from Lumora's ground_truth/, which is
read here only and never loaded into the database.

    python manage.py benchmark_triage
    python manage.py benchmark_triage --data ../data/us/sample
"""
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.assessments import triage_benchmark as tb
from apps.assessments.fraud_rules import RED_FLAG_POINTS, TRIAGE_HEURISTIC_LABEL, TRIAGE_HEURISTIC_VERSION


def _read_table(data_dir):
    def read(name, columns=None):
        parquet, csv = data_dir / f'{name}.parquet', data_dir / f'{name}.csv'
        if parquet.exists():
            return pd.read_parquet(parquet, columns=columns)
        if csv.exists():
            return pd.read_csv(csv, usecols=columns, low_memory=False)
        raise CommandError(f'Missing Lumora table {name} (.parquet or .csv) in {data_dir}')
    return read


class Command(BaseCommand):
    help = 'Benchmark the stored Triage Priority Score (model + red flags) on held-out Lumora claims.'

    def add_arguments(self, parser):
        backend_dir = settings.BASE_DIR.parent
        lumora_full = backend_dir / 'data' / 'us' / 'lumora_full'
        parser.add_argument('--data', type=Path,
                            default=lumora_full if lumora_full.is_dir() else backend_dir / 'data' / 'us' / 'sample',
                            help='Lumora book with ground_truth/ (default: lumora_full, else the 50K sample)')
        parser.add_argument('--models-dir', type=Path, default=backend_dir / 'ml' / 'models')
        parser.add_argument('--out', type=Path, default=None,
                            help='Report path (default: <models-dir>/benchmark_report.json)')
        parser.add_argument('--capacity', type=float, default=0.016, help='Share of claims SIU can review')
        parser.add_argument('--test-share', type=float, default=0.25,
                            help='Newest share of claims to test on; keep it equal to training')
        parser.add_argument('--candidate', type=Path, default=None,
                            help='Another heuristic JSON (like triage_heuristic_v2.json) to compare with the current one')
        parser.add_argument('--fit-out', type=Path, default=None,
                            help='Fit red-flag points on the training claims (never the test claims), write them '
                                 'to this heuristic JSON, and compare it with the current one')

    def handle(self, *args, **options):
        from common import fraud_features as v1
        from common import fraud_features_v2 as v2

        started = time.time()
        data_dir, models_dir = options['data'], options['models_dir']
        capacity = options['capacity']
        out_path = options['out'] or models_dir / 'benchmark_report.json'
        if not (data_dir / 'ground_truth').is_dir():
            raise CommandError(f'{data_dir} has no ground_truth/ folder. Generate or copy the Lumora book '
                               'first (backend/data/us/README.md).')

        artifacts = {}
        for name, filename in (('v1', 'lumora_fraud.joblib'), ('v2_early', 'lumora_fraud_v2_early.joblib'),
                               ('v2_documents', 'lumora_fraud_v2_documents.joblib')):
            path = models_dir / filename
            if path.is_file():
                artifacts[name] = joblib.load(path)
            else:
                self.stdout.write(self.style.WARNING(f'{filename} is not installed; skipping {name}.'))
        if not artifacts:
            raise CommandError(f'No Lumora fraud model in {models_dir}. Train one with backend/ml/lumora/.')

        # Same features, join and time split as backend/ml/lumora/train_fraud_model_v2.py, so the test
        # claims are the ones the installed models held out.
        self.stdout.write(f'Reading {data_dir} ...')
        read = _read_table(data_dir)
        raw = v2.lumora_raw_frames(read)
        features = v2.build_features(raw['claims'], raw['lines'], raw['links'], raw['vendors'], raw['households'],
                                     raw['estimates'], raw['medical'], stage='documents')
        report_time = pd.to_datetime(raw['claims'].set_index('claim_id').report_datetime)
        truth = read_table_truth(data_dir)
        df = features.join(truth).assign(report_datetime=report_time.reindex(features.index))
        df['is_claim_fraud'] = df.is_claim_fraud.astype('boolean').fillna(False).astype(int)
        df['fraud_excess_paid'] = df.fraud_excess_paid.fillna(0.0)
        df = df.sort_values('report_datetime', kind='mergesort')
        cut = int(len(df) * (1 - options['test_share']))
        test = df.iloc[cut:]
        y, excess = test.is_claim_fraud.values, test.fraud_excess_paid.values
        self.stdout.write(f'{len(df):,} claims; testing on the newest {len(test):,} '
                          f'(fraud rate {y.mean():.1%})')

        flags = tb.lumora_red_flags(test, raw['claims'])
        variants = {'rules_only': tb.combined_scores(np.zeros(len(test)), flags)}
        model_scores = {}
        for name, artifact in artifacts.items():
            columns = artifact['features']
            probabilities = artifact['model'].predict_proba(test[columns])[:, 1]
            model_scores[name] = tb.scaled_scores(probabilities, artifact['score_scale'])
        if 'v2_early' in model_scores and 'v2_documents' in model_scores:
            has_documents = (test.est_lines.fillna(0) > 0) | (test.med_bills.fillna(0) > 0)
            model_scores['v2_app'] = np.where(has_documents.values, model_scores['v2_documents'],
                                              model_scores['v2_early'])
        for name, scores in model_scores.items():
            variants[name] = scores
            variants[f'{name}_plus_rules'] = tb.combined_scores(scores, flags)

        candidate, fit_lifts = None, None
        if options['fit_out']:
            train = df.iloc[:cut]
            points, fit_lifts = tb.fit_points(tb.lumora_red_flags(train, raw['claims']), train.is_claim_fraud.values)
            for code, value in RED_FLAG_POINTS.items():
                points.setdefault(code, value)  # flags Lumora can't measure keep their current points
            candidate = _fitted_heuristic(points, fit_lifts, len(train))
            options['fit_out'].write_text(json.dumps(candidate, indent=2) + '\n')
            self.stdout.write(f"Fitted points on {len(train):,} training claims -> {options['fit_out']}")
        elif options['candidate']:
            candidate = json.loads(options['candidate'].read_text())
        if candidate:
            c_points = {code: int(v) for code, v in candidate['red_flag_points'].items()}
            c_min = int(candidate['alert_min_red_flags'])
            variants['rules_only_candidate'] = tb.combined_scores(np.zeros(len(test)), flags, c_points, c_min)
            for name, scores in model_scores.items():
                variants[f'{name}_plus_candidate'] = tb.combined_scores(scores, flags, c_points, c_min)

        report = {
            'data': str(data_dir),
            'heuristic_version': TRIAGE_HEURISTIC_VERSION,
            'heuristic_label': TRIAGE_HEURISTIC_LABEL,
            'capacity': capacity,
            'claims': len(df),
            'test_claims': len(test),
            'test_fraud_rate': round(float(y.mean()), 4),
            'split_matches_training': _split_matches_training(models_dir, len(df), len(test)),
            'unmapped_flags': tb.UNMAPPED_FLAGS,
            'approximated_flags': tb.APPROXIMATED_FLAGS,
            'flags': tb.flag_report(flags, y),
            'variants': {name: tb.evaluate(scores, y, excess, capacity) for name, scores in variants.items()},
            'models': {name: {'trained_at': a.get('trained_at'), 'feature_set': a.get('feature_set'),
                              'label': a.get('label')} for name, a in artifacts.items()},
        }
        if 'v2_app' in model_scores:
            report['v2_app_documents_share'] = round(float(has_documents.mean()), 4)
        if candidate:
            report['candidate'] = {'version': candidate.get('version'), 'red_flag_points': candidate['red_flag_points'],
                                   'alert_min_red_flags': candidate['alert_min_red_flags'],
                                   'training_lifts': fit_lifts}
        report['verdict'] = _verdict(report['variants'])
        report['benchmarked_at'] = datetime.now(timezone.utc).isoformat()
        report['seconds'] = round(time.time() - started, 1)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2))
        self._print(report, out_path)

    def _print(self, report, out_path):
        cap = report['capacity']
        reviewed = next(iter(report['variants'].values()))['at_capacity']['reviewed_claims']
        self.stdout.write(f"\nSIU capacity {cap:.1%} = {reviewed:,} claims reviewed")
        self.stdout.write(f"{'':22s}{'ROC-AUC':>8s}{'PR-AUC':>8s}{'prec':>7s}{'recall':>7s}{'fraud $':>8s}"
                          f"{'ties':>7s}{'mod+ %':>8s}")
        for name, block in report['variants'].items():
            at = block['at_capacity']
            self.stdout.write(
                f"{name:22s}{block['roc_auc']:8.3f}{block['pr_auc']:8.3f}{at['precision']:7.1%}{at['recall']:7.1%}"
                f"{at['fraud_dollars_found_share']:8.1%}{at['tied_at_cutoff']:7,d}"
                f"{block['bands']['moderate_or_high']['share_of_claims']:8.1%}")
        self.stdout.write('\nRed flags (share of claims / fraud rate / lift):')
        for code, f in report['flags'].items():
            rate = '-' if f['fraud_rate'] is None else f"{f['fraud_rate']:.1%}"
            lift = '-' if f['lift'] is None else f"{f['lift']:.2f}x"
            self.stdout.write(f"  {code:30s}{f['points']:>4d} pts {f['share_of_claims']:7.1%} {rate:>7s} {lift:>7s}")
        for line in report['verdict']:
            self.stdout.write(self.style.WARNING(line) if 'worse' in line else line)
        if report['split_matches_training'] is False:
            self.stdout.write(self.style.WARNING(
                'The claim counts differ from the v2 training report: the models may have seen some test claims.'))
        self.stdout.write(self.style.SUCCESS(f"\nSaved {out_path} ({report['seconds']}s)"))


def read_table_truth(data_dir):
    columns = ['claim_id', 'is_claim_fraud', 'fraud_excess_paid']
    return _read_table(data_dir / 'ground_truth')('truth_claims', columns).set_index('claim_id')


def _split_matches_training(models_dir, claims, test_claims):
    """True if the v2 training report used the same number of claims and test claims."""
    path = models_dir / 'lumora_fraud_v2_report.json'
    if not path.is_file():
        return None
    trained = json.loads(path.read_text())
    return trained.get('claims') == claims and trained.get('test_claims') == test_claims


def _verdict(variants):
    """One line per model: does adding the red-flag points help or hurt at SIU capacity?"""
    lines = []
    for name, block in variants.items():
        combined = variants.get(f'{name}_plus_rules')
        if name.endswith('_plus_rules') or name == 'rules_only' or combined is None:
            continue
        alone, both = block['at_capacity'], combined['at_capacity']
        changes = [both[key] - alone[key] for key in ('precision', 'fraud_dollars_found_share')]
        ups, downs = sum(c > 0.005 for c in changes), sum(c < -0.005 for c in changes)
        word = 'mixed' if ups and downs else 'better' if ups else 'worse' if downs else 'no different'
        lines.append(f"{name}: adding the red-flag points is {word} at SIU capacity "
                     f"(precision {alone['precision']:.1%} -> {both['precision']:.1%}, "
                     f"fraud $ {alone['fraud_dollars_found_share']:.1%} -> {both['fraud_dollars_found_share']:.1%})")
    return lines


def _fitted_heuristic(points, lifts, train_claims):
    """A heuristic file in the format of triage_heuristic_v2.json, with points fitted by tb.fit_points."""
    return {
        'version': 'v2',
        'label': 'Triage Priority Score (Heuristic v2)',
        'description': (
            'Review-priority points added to the model score. Fitted on the older 75% of the Lumora claims '
            f'({train_claims:,}; the test claims were not used): 10 points per doubling of the fraud rate a '
            f'flag shows over the base rate, rounded to 5, capped at {tb.MAX_FLAG_POINTS}; flags with a lift '
            f'under {tb.MIN_FIT_LIFT} get 0 points and are shown but not scored. Flags Lumora cannot measure '
            'keep their v1 points. A high score prioritises a claim for human review; it is not a finding of fraud.'),
        'fitted_by': 'manage.py benchmark_triage --fit-out',
        'training_lifts': lifts,
        'alert_min_red_flags': 2,
        'max_combined_score': 99.0,
        'red_flag_points': dict(sorted(points.items(), key=lambda item: -item[1])),
    }
