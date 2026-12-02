"""Drift measurement shared by training (reference profiles) and live monitoring.

A reference profile describes the training inputs: decile bins for numeric inputs and category shares
for categorical ones. Live data is compared with it using the population stability index (PSI):
below 0.10 is stable, 0.10-0.25 a moderate shift, above 0.25 a large shift worth retraining for.
This module uses only pandas and numpy, so the standalone training scripts can import it.
"""
import math

import numpy as np
import pandas as pd

PSI_MODERATE = 0.10
PSI_LARGE = 0.25
_EPSILON = 1e-4
_TOP_CATEGORIES = 25


def reference_profile(frame, numeric, categorical):
    """Bins and shares of each training input, stored in the model report."""
    profile = {'rows': int(len(frame)), 'numeric': {}, 'categorical': {}}
    for column in numeric:
        values = pd.to_numeric(frame[column], errors='coerce')
        present = values.dropna()
        if present.empty:
            continue
        edges = np.unique(np.quantile(present, np.linspace(0, 1, 11)))
        if len(edges) < 2:
            edges = np.array([present.min() - 0.5, present.max() + 0.5])
        inner = [float(edge) for edge in edges[1:-1]]
        profile['numeric'][column] = {
            'edges': inner,
            'shares': _numeric_shares(values, inner),
        }
    for column in categorical:
        counts = frame[column].astype('string').fillna('NA').value_counts(normalize=True)
        top = counts.head(_TOP_CATEGORIES)
        shares = {str(key): float(value) for key, value in top.items()}
        shares['__other__'] = float(max(0.0, 1.0 - sum(shares.values())))
        profile['categorical'][column] = shares
    return profile


def _numeric_shares(values, inner_edges):
    """Shares per bin (inner edges split the line into len+1 bins) plus a final share for missing values."""
    values = pd.to_numeric(values, errors='coerce')
    total = max(len(values), 1)
    missing = float(values.isna().sum()) / total
    present = values.dropna().to_numpy(dtype=float)
    bins = np.searchsorted(np.asarray(inner_edges, dtype=float), present, side='right')
    counts = np.bincount(bins, minlength=len(inner_edges) + 1) / total
    return [float(share) for share in counts] + [missing]


def psi(expected, actual):
    """Population stability index between two lists of shares (same order)."""
    total = 0.0
    for e, a in zip(expected, actual):
        e, a = max(float(e), _EPSILON), max(float(a), _EPSILON)
        total += (a - e) * math.log(a / e)
    return round(total, 4)


def drift_report(profile, frame):
    """PSI of every profiled input for live rows in `frame`."""
    results = {}
    for column, ref in (profile or {}).get('numeric', {}).items():
        if column in frame:
            results[column] = psi(ref['shares'], _numeric_shares(frame[column], ref['edges']))
    for column, ref in (profile or {}).get('categorical', {}).items():
        if column in frame:
            counts = frame[column].astype('string').fillna('NA').value_counts(normalize=True)
            live = [float(counts.get(key, 0.0)) for key in ref if key != '__other__']
            live.append(float(max(0.0, 1.0 - sum(live))))
            results[column] = psi(list(ref.values()), live)
    return dict(sorted(results.items(), key=lambda item: item[1], reverse=True))


def drift_level(value):
    return 'large' if value > PSI_LARGE else 'moderate' if value > PSI_MODERATE else 'stable'
