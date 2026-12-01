"""Repair-cost model inputs, built one way for training and for scoring.

The model predicts the gross cost of damage to the insured's own vehicle (collision,
comprehensive and uninsured-motorist property damage, before the deductible; the vehicle's value
for a total loss or unrecovered theft). It uses only facts known when the claim is reported.

Training (backend/ml/lumora/train_repair_cost_model.py) and the app both build the raw frame below,
then call build_features(). This module uses only pandas, so the training script can import it.
"""
import pandas as pd

FEATURE_SET_VERSION = 'lumora-repair-v1'
OWN_DAMAGE_COVERAGES = ('COLL', 'COMP', 'UMPD')
INJURY_COVERAGES = ('BI', 'PIP', 'MEDPAY', 'UMBI')

RAW_COLUMNS = [
    'claim_id', 'loss_datetime', 'loss_cause', 'has_coll', 'has_comp', 'has_umpd',
    'model_year', 'msrp', 'segment', 'adas_equipped', 'odometer_at_loss',
    'loss_state', 'loss_zip', 'loss_location_type', 'fault_indicator', 'vehicles_involved',
    'injuries', 'police_report_flag', 'catastrophe_code',
]
CATEGORICAL = ['loss_cause', 'segment', 'loss_state', 'loss_zip3', 'loss_location_type', 'fault_indicator']
NUMERIC = [
    'has_coll', 'has_comp', 'has_umpd', 'vehicle_age', 'msrp', 'adas_equipped', 'odometer_at_loss',
    'vehicles_involved', 'injuries', 'police_report_flag', 'is_catastrophe', 'loss_month',
]
FEATURE_COLUMNS = NUMERIC + CATEGORICAL


def build_features(raw):
    """Model inputs for every row of `raw` (columns RAW_COLUMNS), indexed by claim_id."""
    df = raw[RAW_COLUMNS].copy()
    loss = pd.to_datetime(df.loss_datetime)
    if getattr(loss.dt, 'tz', None) is not None:
        loss = loss.dt.tz_convert(None)
    for col in ('model_year', 'msrp', 'odometer_at_loss', 'vehicles_involved'):
        df[col] = pd.to_numeric(df[col], errors='coerce').astype(float)
    df['vehicle_age'] = (loss.dt.year - df.model_year).clip(lower=0)
    df['loss_month'] = loss.dt.month.astype(float)
    df['is_catastrophe'] = df.catastrophe_code.notna() & (df.catastrophe_code.astype('string') != '')
    df['loss_zip3'] = df.loss_zip.astype('string').str.zfill(5).str[:3]
    for col in ('has_coll', 'has_comp', 'has_umpd', 'adas_equipped', 'injuries', 'police_report_flag', 'is_catastrophe'):
        df[col] = df[col].astype('boolean').fillna(False).astype(int)
    for col in CATEGORICAL:
        df[col] = df[col].astype('string').fillna('NA').replace('', 'NA').astype('category')
    for col in NUMERIC:
        df[col] = df[col].astype(float)
    return df.set_index('claim_id')[FEATURE_COLUMNS]


def lumora_raw_frame(read_table):
    """Raw frame and target from a Lumora book: one row per claim with own-vehicle damage.

    Returns (raw, target) where target is the gross own-damage loss in dollars, indexed by claim_id.
    `read_table(name, columns)` returns one table.
    """
    lines = read_table('claim_features', ['claim_id', 'coverage', 'loss_amount'])
    own = lines[lines.coverage.isin(OWN_DAMAGE_COVERAGES)]
    target = own.groupby('claim_id').loss_amount.sum()
    flags = pd.DataFrame({
        f'has_{code.lower()}': own[own.coverage == code].groupby('claim_id').size().reindex(target.index).notna()
        for code in OWN_DAMAGE_COVERAGES
    })
    flags['injuries'] = target.index.isin(lines[lines.coverage.isin(INJURY_COVERAGES)].claim_id)

    claims = read_table('claims', [
        'claim_id', 'vehicle_id', 'loss_datetime', 'loss_cause', 'odometer_at_loss', 'loss_state', 'loss_zip',
        'loss_location_type', 'fault_indicator', 'vehicles_involved', 'police_report_flag', 'catastrophe_code',
    ])
    vehicles = read_table('vehicles', ['vehicle_id', 'model_year', 'msrp', 'segment', 'adas_equipped'])
    raw = (claims[claims.claim_id.isin(target.index)]
           .merge(vehicles, on='vehicle_id', how='left')
           .join(flags, on='claim_id'))
    return raw[RAW_COLUMNS], target
