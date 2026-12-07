"""Fraud model v2 inputs: v1 plus shared-party links, repair estimates and medical bills.

v2 adds what v1 (common/fraud_features.py) leaves out: the parties a claim shares with earlier
claims (attorneys, repair shops, other drivers' vehicles, claimants and their phones and addresses),
the repair shop itself, the policyholder's household, and, once they arrive, the repair estimate and
the medical bills.

It scores in two stages:
    early      v1 inputs + party links, shop, household and tow. Known within days of the report.
    documents  early + estimate lines and medical bills. Known after appraisal and treatment.

Every count looks only backwards: a link counts the EARLIER claims (by loss time) that used the
same party, and household counts include only customers who had joined by the loss date. So a
model trained on history never sees the future, and the app can score a claim from the claims
before it, as v1 does.

Training (backend/ml/lumora/train_fraud_model_v2.py) and the app (apps/assessments/fraud_input_v2.py)
build the same raw frames and call build_features(). Claimant phones and addresses are compared as
one-way hashes (contact_key), so the app never needs to store them.
This module uses only pandas, numpy and the standard library, so the training script can import it.
"""
import hashlib
import re

import numpy as np
import pandas as pd

from common import fraud_features as v1

FEATURE_SET_VERSION = 'lumora-fraud-v2'
STAGES = ('early', 'documents')

# One row per (claim, party it is linked to).
RAW_LINK_COLUMNS = ['claim_id', 'kind', 'entity']
EARLY_LINK_KINDS = ('attorney', 'repair_vendor', 'tp_vin', 'claimant', 'claimant_phone', 'claimant_address')
DOCUMENT_LINK_KINDS = ('medical_provider',)
# One row per (claim, repair shop on it).
RAW_VENDOR_COLUMNS = ['claim_id', 'established_date', 'drp_flag', 'labor_rate']
# One row per claim: the policyholder's household, counted as of the loss date.
RAW_HOUSEHOLD_COLUMNS = ['claim_id', 'address_households', 'phone_households', 'phone_out_of_state']
# v1 coverage lines plus tow and storage.
RAW_LINE_COLUMNS = v1.RAW_LINE_COLUMNS + ['tow_storage_amount']
RAW_ESTIMATE_COLUMNS = ['claim_id', 'line_amount', 'is_supplement', 'operation', 'body_labor_hours', 'zone',
                        'labor_rate']
RAW_MEDICAL_COLUMNS = ['claim_id', 'service_date', 'service_code', 'billed_amount', 'provider_id']

CATEGORICAL = list(v1.CATEGORICAL)
EARLY_NUMERIC = [f'prior_claims_{kind}' for kind in EARLY_LINK_KINDS] + [
    'vendor_min_age_days', 'vendor_max_labor_rate', 'vendor_any_non_drp',
    'address_households', 'phone_households', 'phone_out_of_state', 'tow_storage',
]
DOCUMENT_NUMERIC = [f'prior_claims_{kind}' for kind in DOCUMENT_LINK_KINDS] + [
    'est_lines', 'est_total', 'est_supplement_amount', 'est_supplement_share', 'est_replace_share',
    'est_body_hours', 'est_zones', 'est_max_labor_rate',
    'med_bills', 'med_billed', 'med_chiro_pt_share', 'med_mri', 'med_providers', 'med_days_to_first',
    'med_span_days',
]


def contact_key(value):
    """One-way key for a phone or address: equal for equal values, ignoring case and spacing."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return None
    text = re.sub(r'\s+', ' ', str(value)).strip().lower()
    return hashlib.sha256(text.encode('utf-8')).hexdigest() if text else None


def customer_address_text(address, city, state, zip_code):
    """A policyholder's address as the app stores it (User.address, written by import_lumora)."""
    parts = [str(part).strip() for part in (address, city) if isinstance(part, str) and part.strip()]
    zip_text = str(zip_code).strip() if isinstance(zip_code, str) else ''
    return f"{', '.join(parts)}, {state or ''} {zip_text}".strip()


def phone_area(phone):
    match = re.search(r'\((\d{3})\)', phone) if isinstance(phone, str) else None
    return match.group(1) if match else None


def phone_area_states(phones, states):
    """Area code -> the state most customers with that area code live in (saved with the model)."""
    frame = pd.DataFrame({'area': [phone_area(p) for p in phones], 'state': list(states)}).dropna()
    return {area: group.value_counts().index[0] for area, group in frame.groupby('area').state}


def phone_out_of_state(phone, state, area_states):
    """1 if the phone's area code belongs to another state, 0 if it matches, NaN if unknown."""
    expected = area_states.get(phone_area(phone))
    if expected is None or not state:
        return np.nan
    return float(expected != state)


def numeric_columns(stage):
    if stage not in STAGES:
        raise ValueError(f'Unknown stage {stage!r}; use one of {STAGES}')
    return list(v1.NUMERIC) + EARLY_NUMERIC + (DOCUMENT_NUMERIC if stage == 'documents' else [])


def feature_columns(stage):
    return numeric_columns(stage) + CATEGORICAL


def prior_link_counts(links, loss_times, kinds, history_links=None):
    """Per claim and kind: the most earlier claims that any one of its linked parties appears on.

    `loss_times` is a Series of loss datetimes indexed by claim_id. Ties on loss time are broken by
    claim_id, as in v1's history counts. A claim with no party of a kind gets NaN.
    `history_links` (claim_id, kind, entity, loss_datetime) adds other claims that only count as
    history, so the app can count earlier claims at a shop or attorney without loading them whole.
    """
    out = pd.DataFrame(index=loss_times.index)
    links = links[RAW_LINK_COLUMNS].dropna()
    links = links[links.claim_id.isin(loss_times.index)]
    times = loss_times
    if history_links is not None and len(history_links):
        history = history_links[RAW_LINK_COLUMNS + ['loss_datetime']].dropna()
        history_times = pd.Series(v1._timestamps(history.loss_datetime).values, index=history.claim_id.values)
        history_times = history_times[~history_times.index.duplicated()]
        times = pd.concat([loss_times, history_times[~history_times.index.isin(loss_times.index)]])
        links = pd.concat([links, history[RAW_LINK_COLUMNS]], ignore_index=True)
    links = links[links.entity.astype(str).str.strip() != ''].drop_duplicates()
    for kind in kinds:
        part = links[links.kind == kind]
        part = part.assign(_t=part.claim_id.map(times)).sort_values(['_t', 'claim_id'], kind='mergesort')
        part['_n'] = part.groupby('entity').cumcount()
        out[f'prior_claims_{kind}'] = part.groupby('claim_id')._n.max().reindex(out.index).astype(float)
    return out


def count_as_of(event_keys, event_times, query_keys, query_times):
    """For each query, how many events share its key and happened at or before its time."""
    events = pd.DataFrame({'key': event_keys.values, 't': pd.to_datetime(event_times.values), 'w': 1, 'q': -1})
    queries = pd.DataFrame({'key': query_keys.values, 't': pd.to_datetime(query_times.values), 'w': 0,
                            'q': np.arange(len(query_keys))})
    both = pd.concat([events.dropna(subset=['key', 't']), queries], ignore_index=True)
    # Events sort before a query at the same moment, so they count as "at or before".
    both = both.sort_values(['key', 't', 'w'], ascending=[True, True, False], kind='mergesort')
    both['n'] = both.groupby('key', dropna=False).w.cumsum()
    counts = both[both.q >= 0].set_index('q').n.reindex(np.arange(len(query_keys)))
    counts[query_keys.isna().values] = np.nan
    return pd.Series(counts.values, index=query_keys.index, dtype=float)


def _vendor_features(vendors, loss_times):
    v = vendors[RAW_VENDOR_COLUMNS].copy()
    v = v[v.claim_id.isin(loss_times.index)]
    v['age_days'] = (v.claim_id.map(loss_times) - v1._timestamps(v.established_date)).dt.days
    v['non_drp'] = ~v.drp_flag.astype('boolean').fillna(False).astype(bool)
    agg = v.groupby('claim_id').agg(vendor_min_age_days=('age_days', 'min'),
                                    vendor_max_labor_rate=('labor_rate', 'max'),
                                    vendor_any_non_drp=('non_drp', 'max'))
    return agg.astype(float).reindex(loss_times.index)


def _estimate_features(estimates, index):
    e = estimates[RAW_ESTIMATE_COLUMNS].copy()
    e = e[e.claim_id.isin(index)]
    e['is_supplement'] = e.is_supplement.astype('boolean').fillna(False).astype(bool)
    e['supplement_amount'] = e.line_amount.where(e.is_supplement, 0.0)
    e['is_replace'] = (e.operation == 'REPLACE').astype(float)
    agg = e.groupby('claim_id').agg(est_lines=('line_amount', 'size'), est_total=('line_amount', 'sum'),
                                    est_supplement_amount=('supplement_amount', 'sum'),
                                    est_replace_share=('is_replace', 'mean'),
                                    est_body_hours=('body_labor_hours', 'sum'), est_zones=('zone', 'nunique'),
                                    est_max_labor_rate=('labor_rate', 'max'))
    agg['est_supplement_share'] = agg.est_supplement_amount / agg.est_total.replace(0, np.nan)
    return agg.astype(float).reindex(index)


def _medical_features(medical, loss_times):
    m = medical[RAW_MEDICAL_COLUMNS].copy()
    m = m[m.claim_id.isin(loss_times.index)]
    m['service_date'] = v1._timestamps(m.service_date)
    code = m.service_code.astype('string')
    m['chiro_pt'] = code.isin(['CHIRO', 'PT']).astype(float)
    m['mri'] = code.str.contains('MRI', na=False).astype(float)
    agg = m.groupby('claim_id').agg(med_bills=('billed_amount', 'size'), med_billed=('billed_amount', 'sum'),
                                    med_chiro_pt_share=('chiro_pt', 'mean'), med_mri=('mri', 'max'),
                                    med_providers=('provider_id', 'nunique'),
                                    first=('service_date', 'min'), last=('service_date', 'max'))
    agg['med_days_to_first'] = (agg['first'] - loss_times.reindex(agg.index)).dt.days
    agg['med_span_days'] = (agg['last'] - agg['first']).dt.days
    return agg.drop(columns=['first', 'last']).astype(float).reindex(loss_times.index)


def build_features(claims, lines, links, vendors, households, estimates=None, medical=None, stage='documents',
                   history_links=None):
    """Model inputs for every claim in `claims`, indexed by claim_id, columns feature_columns(stage).

    `claims` and `lines` are v1's raw frames (lines with tow_storage_amount added). Link and history
    counts use only the claims present, so pass a claim's earlier claims along with it, as in v1.
    `estimates` and `medical` are needed only for the documents stage; a claim without any gets NaN.
    `history_links`: see prior_link_counts.
    """
    base = v1.build_features(claims, lines)
    loss_times = v1._timestamps(claims.set_index('claim_id').loss_datetime).reindex(base.index)

    kinds = EARLY_LINK_KINDS + (DOCUMENT_LINK_KINDS if stage == 'documents' else ())
    parts = [base, prior_link_counts(links, loss_times, kinds, history_links), _vendor_features(vendors, loss_times)]
    house = households[RAW_HOUSEHOLD_COLUMNS].drop_duplicates('claim_id').set_index('claim_id')
    parts.append(house.astype(float).reindex(base.index))
    tow = pd.to_numeric(lines.tow_storage_amount, errors='coerce').fillna(0.0).groupby(lines.claim_id).sum()
    parts.append(tow.rename('tow_storage').reindex(base.index).fillna(0.0).to_frame())
    if stage == 'documents':
        if estimates is None or medical is None:
            raise ValueError('The documents stage needs the estimates and medical frames')
        parts += [_estimate_features(estimates, base.index), _medical_features(medical, loss_times)]
    df = pd.concat(parts, axis=1)
    for col in numeric_columns(stage):
        df[col] = df[col].astype(float)
    return df[feature_columns(stage)]


# -- Lumora tables -> raw frames (training) ------------------------------------------------------

def households_frame(claims, customers, area_states):
    """Per claim: customers sharing the policyholder's address and phone as of the loss, and whether
    the phone's area code is out of state.

    `claims`: claim_id, customer_id, loss_datetime. `customers`: customer_id, address_text, phone,
    state, customer_since (address_text as customer_address_text builds it).
    """
    c = claims[['claim_id', 'customer_id', 'loss_datetime']].merge(
        customers[['customer_id', 'address_text', 'phone', 'state']], on='customer_id', how='left')
    loss = v1._timestamps(c.loss_datetime)
    since = v1._timestamps(customers.customer_since)
    return pd.DataFrame({
        'claim_id': c.claim_id.values,
        'address_households': count_as_of(customers.address_text, since, c.address_text, loss).values,
        'phone_households': count_as_of(customers.phone, since, c.phone, loss).values,
        'phone_out_of_state': [phone_out_of_state(p, s, area_states) for p, s in zip(c.phone, c.state)],
    })


def lumora_raw_frames(read_table):
    """All v2 raw frames from a Lumora book, as a dict, plus the area-code map ('area_states').

    `read_table(name, columns)` returns one table.
    """
    claims, _ = v1.lumora_raw_frames(read_table)
    lines = read_table('claim_features', ['claim_id', 'coverage', 'claimant_id', 'loss_amount', 'acv', 'rental_days',
                                          'attorney_retained_date', 'tow_storage_amount', 'attorney_id',
                                          'repair_vendor_id', 'tp_vehicle_vin'])
    persons = read_table('claim_persons', ['person_id', 'phone', 'address', 'city', 'state', 'zip'])
    persons['phone_key'] = [contact_key(v) for v in persons.phone]
    persons['address_key'] = [contact_key(customer_address_text(a, c, s, z))
                              for a, c, s, z in zip(persons.address, persons.city, persons.state, persons.zip)]
    medical = read_table('medical_bills', RAW_MEDICAL_COLUMNS)

    link_parts = [lines[['claim_id', col]].rename(columns={col: 'entity'}).assign(kind=kind)
                  for kind, col in (('attorney', 'attorney_id'), ('repair_vendor', 'repair_vendor_id'),
                                    ('tp_vin', 'tp_vehicle_vin'))]
    # Third-party claimants only: the insured is on every one of their own claims anyway.
    third = lines[lines.claimant_id.astype('string').str.startswith('CLT', na=False)][['claim_id', 'claimant_id']]
    third = third.merge(persons, left_on='claimant_id', right_on='person_id', how='left')
    for kind, col in (('claimant', 'claimant_id'), ('claimant_phone', 'phone_key'), ('claimant_address', 'address_key')):
        link_parts.append(third[['claim_id', col]].rename(columns={col: 'entity'}).assign(kind=kind))
    link_parts.append(medical[['claim_id', 'provider_id']].rename(columns={'provider_id': 'entity'})
                      .assign(kind='medical_provider'))
    links = pd.concat(link_parts, ignore_index=True)[RAW_LINK_COLUMNS]

    shops = read_table('service_providers', ['provider_id', 'established_date', 'drp_flag', 'labor_rate'])
    vendors = (lines[['claim_id', 'repair_vendor_id']].dropna()
               .merge(shops, left_on='repair_vendor_id', right_on='provider_id'))[RAW_VENDOR_COLUMNS]

    customers = read_table('customers', ['customer_id', 'address', 'city', 'state', 'zip', 'phone', 'customer_since'])
    customers['address_text'] = [customer_address_text(a, c, s, z) for a, c, s, z in
                                 zip(customers.address, customers.city, customers.state, customers.zip)]
    area_states = phone_area_states(customers.phone, customers.state)
    loss = read_table('claims', ['claim_id', 'customer_id', 'loss_datetime'])

    return {
        'area_states': area_states,
        'claims': claims,
        'lines': lines[RAW_LINE_COLUMNS],
        'links': links,
        'vendors': vendors,
        'households': households_frame(loss, customers, area_states),
        'estimates': read_table('estimate_lines', RAW_ESTIMATE_COLUMNS),
        'medical': medical,
    }
