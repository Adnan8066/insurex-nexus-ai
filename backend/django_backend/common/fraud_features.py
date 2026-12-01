"""Fraud model inputs, built one way for training and for scoring.

Training (backend/ml/lumora/train_fraud_model.py) and the app both turn their data into the same
two raw frames, then call build_features(). Every derived input is computed here and nowhere else,
so a claim scored in the app gets exactly the values the model was trained on.

Raw claim frame: one row per claim with the columns in RAW_CLAIM_COLUMNS (naive timestamps).
Raw line frame: one row per coverage line with the columns in RAW_LINE_COLUMNS.

This module uses only pandas and numpy, so the standalone training script can import it.
"""
import numpy as np
import pandas as pd

FEATURE_SET_VERSION = 'lumora-fraud-v1'

RAW_CLAIM_COLUMNS = [
    'claim_id', 'customer_id', 'vehicle_id', 'loss_datetime', 'report_datetime',
    # policy term
    'bind_datetime', 'term_start', 'term_end', 'renewal_seq', 'new_business_flag', 'prior_lapse_days',
    'nsf_payment_count', 'n_vehicles', 'pip_limit', 'medpay_limit', 'um_flag', 'state', 'channel',
    'payment_plan',
    # vehicle
    'model_year', 'msrp', 'segment', 'adas_equipped', 'lienholder_flag', 'declared_usage',
    'declared_annual_miles', 'vehicle_garaging_zip',
    # first notice of loss
    'reported_by', 'report_channel', 'loss_cause', 'loss_location_type', 'fault_indicator', 'loss_state',
    'loss_zip', 'vehicles_involved', 'occupants_in_vehicle', 'police_report_flag', 'operator_listed',
    'operator_age', 'odometer_at_loss', 'catastrophe_code',
]
RAW_LINE_COLUMNS = ['claim_id', 'coverage', 'claimant_id', 'loss_amount', 'acv', 'rental_days', 'attorney_retained_date']

CATEGORICAL = [
    'state', 'channel', 'payment_plan', 'reported_by', 'report_channel', 'loss_cause',
    'loss_location_type', 'fault_indicator', 'segment', 'declared_usage',
]
NUMERIC = [
    'days_bind_to_loss', 'days_term_start_to_loss', 'days_loss_to_term_end', 'renewal_seq',
    'new_business_flag', 'prior_lapse_days', 'nsf_payment_count', 'n_vehicles', 'pip_limit',
    'medpay_limit', 'um_flag', 'report_lag_hours', 'loss_hour', 'loss_weekday', 'is_night',
    'is_catastrophe', 'vehicles_involved', 'occupants_in_vehicle', 'police_report_flag',
    'operator_listed', 'operator_age', 'odometer_vs_declared', 'vehicle_age', 'msrp',
    'adas_equipped', 'lienholder_flag', 'loss_state_differs', 'loss_zip3_differs',
    'prior_claims_customer', 'prior_claims_vehicle', 'days_since_prev_claim', 'n_features',
    'n_injury_features', 'n_claimants', 'claimed_amount', 'claimed_vs_msrp', 'max_acv',
    'rental_days', 'attorney_within_30d',
]
FEATURE_COLUMNS = NUMERIC + CATEGORICAL
INJURY_COVERAGES = ('BI', 'PIP', 'MEDPAY', 'UMBI')
_FLAGS = ('operator_listed', 'police_report_flag', 'new_business_flag', 'adas_equipped', 'lienholder_flag',
          'um_flag', 'is_catastrophe')
_NUMBERS = ('renewal_seq', 'prior_lapse_days', 'nsf_payment_count', 'n_vehicles', 'pip_limit', 'medpay_limit',
            'model_year', 'msrp', 'declared_annual_miles', 'vehicles_involved', 'occupants_in_vehicle',
            'operator_age', 'odometer_at_loss')


def _zip3(series):
    return series.astype('string').str.zfill(5).str[:3]


def _timestamps(series):
    values = pd.to_datetime(series)
    if getattr(values.dt, 'tz', None) is not None:
        values = values.dt.tz_convert(None)
    return values.astype('datetime64[ns]')


def build_features(claims, lines):
    """Model inputs for every claim in `claims`, indexed by claim_id, columns FEATURE_COLUMNS.

    History inputs (prior claims, days since the previous claim) count the earlier claims present
    in `claims`, so pass a customer's and vehicle's earlier claims along with the one to score.
    """
    df = claims[RAW_CLAIM_COLUMNS].copy()
    for col in ('loss_datetime', 'report_datetime', 'bind_datetime', 'term_start', 'term_end'):
        df[col] = _timestamps(df[col])
    for col in _NUMBERS:
        df[col] = pd.to_numeric(df[col], errors='coerce').astype(float)

    # Policy timing: losses soon after binding or right before the term ends are classic signals.
    df['days_bind_to_loss'] = (df.loss_datetime - df.bind_datetime).dt.total_seconds() / 86400
    df['days_term_start_to_loss'] = (df.loss_datetime - df.term_start).dt.days
    df['days_loss_to_term_end'] = (df.term_end - df.loss_datetime).dt.days

    # Reporting: late reports and night or weekend losses.
    df['report_lag_hours'] = (df.report_datetime - df.loss_datetime).dt.total_seconds() / 3600
    df['loss_hour'] = df.loss_datetime.dt.hour
    df['loss_weekday'] = df.loss_datetime.dt.weekday
    df['is_night'] = df.loss_hour.isin([0, 1, 2, 3, 4, 5, 23]).astype(int)
    df['is_catastrophe'] = df.catastrophe_code.notna() & (df.catastrophe_code.astype('string') != '')

    # Mileage: odometer far above what the declared annual miles suggest.
    vehicle_age = (df.loss_datetime.dt.year - df.model_year).clip(lower=0) + 0.5
    df['odometer_vs_declared'] = df.odometer_at_loss / (df.declared_annual_miles * vehicle_age).replace(0, np.nan)
    df['vehicle_age'] = vehicle_age

    # Geography: loss away from where the car is garaged.
    # Flagged only when both places are known (always so in Lumora; app claims may lack them).
    loss_state, policy_state = df.loss_state.astype('string'), df.state.astype('string')
    df['loss_state_differs'] = (loss_state != policy_state).fillna(False).astype(int)
    loss_zip3, garaging_zip3 = _zip3(df.loss_zip), _zip3(df.vehicle_garaging_zip)
    df['loss_zip3_differs'] = (loss_zip3 != garaging_zip3).fillna(False).astype(int)

    # History: earlier claims by the same customer and vehicle.
    df = df.sort_values(['loss_datetime', 'claim_id'], kind='mergesort')
    df['prior_claims_customer'] = df.groupby('customer_id').cumcount()
    df['prior_claims_vehicle'] = df.groupby('vehicle_id').cumcount()
    df['days_since_prev_claim'] = (df.loss_datetime - df.groupby('customer_id').loss_datetime.shift()).dt.days

    # Claim composition, from the coverage lines.
    lines = lines[RAW_LINE_COLUMNS].copy()
    lines['attorney_retained_date'] = _timestamps(lines.attorney_retained_date)
    for col in ('loss_amount', 'acv', 'rental_days'):
        lines[col] = pd.to_numeric(lines[col], errors='coerce').astype(float)
    lines['is_injury'] = lines.coverage.isin(INJURY_COVERAGES)
    agg = lines.groupby('claim_id').agg(
        n_features=('coverage', 'size'),
        n_injury_features=('is_injury', 'sum'),
        n_claimants=('claimant_id', 'nunique'),
        claimed_amount=('loss_amount', 'sum'),
        max_acv=('acv', 'max'),
        rental_days=('rental_days', 'sum'),
        first_attorney_date=('attorney_retained_date', 'min'),
    )
    df = df.join(agg, on='claim_id')
    attorney_days = (df.first_attorney_date - df.report_datetime).dt.days
    df['attorney_within_30d'] = (attorney_days <= 30).astype(int)
    df['claimed_vs_msrp'] = df.claimed_amount / df.msrp.replace(0, np.nan)

    for col in _FLAGS:
        df[col] = df[col].astype('boolean').fillna(False).astype(int)
    for col in CATEGORICAL:
        df[col] = df[col].astype('string').fillna('NA').replace('', 'NA').astype('category')
    for col in NUMERIC:
        if col not in CATEGORICAL:
            df[col] = df[col].astype(float)
    return df.set_index('claim_id')[FEATURE_COLUMNS]


# -- Lumora tables -> raw frames (training) ------------------------------------------------------

LEAKY_COLUMNS = {
    # Settled amounts, statuses and outcomes are only known after the claim is handled.
    'paid_total', 'reserve_total', 'incurred_total', 'recovery_total', 'net_incurred',
    'claim_status', 'closed_date', 'total_loss_flag', 'attorney_represented',
}


def lumora_raw_frames(read_table):
    """Raw claim and line frames from a Lumora book. `read_table(name, columns)` returns one table."""
    claims = read_table('claims', None)
    claims = claims.drop(columns=[c for c in LEAKY_COLUMNS if c in claims.columns])
    terms = read_table('policy_terms', [
        'term_id', 'renewal_seq', 'new_business_flag', 'term_start', 'term_end', 'channel', 'state',
        'payment_plan', 'prior_lapse_days', 'bind_datetime', 'n_vehicles', 'nsf_payment_count', 'pip_limit',
        'medpay_limit', 'um_flag',
    ])
    vehicles = read_table('vehicles', [
        'vehicle_id', 'model_year', 'segment', 'msrp', 'adas_equipped', 'lienholder_flag', 'declared_usage',
        'declared_annual_miles', 'garaging_zip',
    ]).rename(columns={'garaging_zip': 'vehicle_garaging_zip'})
    raw = claims.merge(terms, on='term_id', how='left').merge(vehicles, on='vehicle_id', how='left')
    lines = read_table('claim_features', RAW_LINE_COLUMNS)
    return raw[RAW_CLAIM_COLUMNS], lines
