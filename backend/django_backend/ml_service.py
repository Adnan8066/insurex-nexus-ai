import os

import joblib
import pandas as pd
from django.conf import settings

from common.risk import FRAUD_HIGH_THRESHOLD


ML_DIR = os.path.join(settings.BASE_DIR.parent, "ml")
MODELS_DIR = os.path.join(ML_DIR, "models")
_MODEL_FILES = {
    "repair_cost": "repair_cost.joblib",
    "fraud_risk": "fraud_risk.joblib",
    "total_loss": "total_loss.joblib",
    "fraud_oracle_fraud": "fraud_oracle_fraud.joblib",
    # US claim fraud model trained on Lumora (backend/ml/lumora/train_fraud_model.py --promote).
    "lumora_fraud": "lumora_fraud.joblib",
    # US claim fraud model v2, one file per stage (backend/ml/lumora/train_fraud_model_v2.py --promote).
    "lumora_fraud_v2_early": "lumora_fraud_v2_early.joblib",
    "lumora_fraud_v2_documents": "lumora_fraud_v2_documents.joblib",
    # US repair-cost model trained on Lumora (backend/ml/lumora/train_repair_cost_model.py --promote).
    "lumora_repair_cost": "lumora_repair_cost.joblib",
}
# US dollars per unit of the training data's currency. The models are trained on US-dollar data
# (data/insurance_claims.csv and fraud_oracle.csv until the Lumora models replace them), so the
# default is 1.
CURRENCY_PER_DATASET_UNIT = float(os.environ.get("ML_CURRENCY_PER_DATASET_UNIT", "1"))
_models = {name: None for name in _MODEL_FILES}
_model_mtimes = {}
_model_load_errors = {}


class MLModelUnavailable(RuntimeError):
    """Raised when a trained model cannot produce a prediction for this input."""

_INSURANCE_FEATURES = [
    "age", "policy_deductable", "policy_annual_premium", "incident_type",
    "incident_severity", "number_of_vehicles_involved", "property_damage",
    "bodily_injuries", "witnesses", "police_report_available", "auto_make",
    "auto_model", "auto_year",
]
# Total-loss model: trained on Lumora claims with damage to the insured vehicle, using only facts
# known when the claim is reported that the app also records (train_project_models.py).
TOTAL_LOSS_NUMERIC = ["vehicles_involved", "vehicle_age", "msrp", "estimated_acv", "injuries", "police_report"]
TOTAL_LOSS_CATEGORICAL = ["incident_type", "segment"]
TOTAL_LOSS_FEATURES = TOTAL_LOSS_CATEGORICAL + TOTAL_LOSS_NUMERIC
# Lumora loss_cause -> the app's Claim.incident_type.
LUMORA_INCIDENT_TYPES = {
    "AF_SINGLE": "collision", "AF_MULTI": "collision", "NAF": "collision", "NAF_UNINSURED": "collision",
    "ANIMAL": "animal", "FIRE": "fire", "FLOOD": "water_damage", "GLASS": "glass",
    "THEFT": "theft", "VANDALISM": "vandalism", "WEATHER": "hail",
}
# Median Lumora MSRP by segment, used when a vehicle has no MSRP so its value still falls with age.
_TYPICAL_MSRP = {
    "sedan_small": 20200, "sedan_mid": 25000, "suv_small": 27300, "suv_mid": 35100, "suv_large": 52700,
    "pickup": 43900, "minivan": 35300, "wagon": 28000, "luxury": 41200, "luxury_suv": 49000,
    "sports": 29800, "ev": 39300,
}
_TYPICAL_MSRP_ANY = 29900
# insurance_claims.csv incident_type -> the app's Claim.incident_type, for claims seeded from that file.
_INSURANCE_INCIDENT_TYPES = {
    "Single Vehicle Collision": "collision", "Multi-vehicle Collision": "collision",
    "Vehicle Theft": "theft", "Parked Car": "other",
}
_ORACLE_FEATURES = [
    "Month", "WeekOfMonth", "DayOfWeek", "Make", "AccidentArea",
    "DayOfWeekClaimed", "MonthClaimed", "WeekOfMonthClaimed", "Sex",
    "MaritalStatus", "Age", "Fault", "PolicyType", "VehicleCategory",
    "VehiclePrice", "Deductible", "DriverRating", "Days_Policy_Accident",
    "Days_Policy_Claim", "PastNumberOfClaims", "AgeOfVehicle",
    "AgeOfPolicyHolder", "PoliceReportFiled", "WitnessPresent", "AgentType",
    "NumberOfSuppliments", "AddressChange_Claim", "NumberOfCars", "Year",
    "BasePolicy",
]



def _sha256(path):
    import hashlib
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _approval_refusal(filename, path):
    """Why a model file may not be served, or None.

    In production (ML_REQUIRE_APPROVED_MODELS, on unless DEBUG) a model is served only if its SHA-256
    is listed in mlops_manifest.json under approved_models, which mlops_ci_check --phase quality writes
    after the model passed the quality gates. A model that skipped or failed the gates is refused.
    """
    import json
    if not getattr(settings, "ML_REQUIRE_APPROVED_MODELS", not settings.DEBUG):
        return None
    try:
        with open(os.path.join(MODELS_DIR, "mlops_manifest.json"), encoding="utf-8") as manifest_file:
            approved = json.load(manifest_file).get("approved_models", {})
    except (OSError, ValueError):
        approved = {}
    if approved.get(filename) != _sha256(path):
        return (f"The model file '{filename}' has not passed the quality gates (it is not in the approved "
                "manifest). Run manage.py mlops_ci_check --phase quality after training.")
    return None


def load_models():
    """Load artifacts lazily and reload them after a new training run."""
    for name, filename in _MODEL_FILES.items():
        path = os.path.join(MODELS_DIR, filename)
        try:
            modified = os.stat(path).st_mtime_ns
        except FileNotFoundError:
            _models[name] = None
            _model_mtimes.pop(name, None)
            _model_load_errors.pop(name, None)
            continue
        except PermissionError:
            _models[name] = None
            _model_mtimes.pop(name, None)
            _model_load_errors[name] = f"The backend cannot read the trained model file '{filename}'. Grant the backend process read access to the model artifacts."
            continue
        if _model_mtimes.get(name) != modified:
            refusal = _approval_refusal(filename, path)
            if refusal:
                _models[name] = None
                _model_mtimes[name] = modified
                _model_load_errors[name] = refusal
                continue
            try:
                _models[name] = _configure_inference_model(joblib.load(path))
                _model_mtimes[name] = modified
                _model_load_errors.pop(name, None)
            except PermissionError:
                _models[name] = None
                _model_mtimes.pop(name, None)
                _model_load_errors[name] = f"The backend cannot read the trained model file '{filename}'. Grant the backend process read access to the model artifacts."
    return _models


def _unavailable_model_message(name, default_message):
    return _model_load_errors.get(name, default_message)


def _configure_inference_model(model):
    """Avoid joblib worker-pipe creation in restricted Windows environments."""
    if hasattr(model, "get_params") and hasattr(model, "set_params"):
        single_threaded = {
            name: 1
            for name, value in model.get_params(deep=True).items()
            if name.endswith("n_jobs") and value not in (None, 1)
        }
        if single_threaded:
            model.set_params(**single_threaded)
    return model


_FEATURE_LABELS = {
    "age": "Policyholder age",
    "policy_deductable": "Deductible",
    "policy_annual_premium": "Annual premium",
    "incident_type": "Incident type",
    "incident_severity": "Damage severity",
    "number_of_vehicles_involved": "Vehicles involved",
    "property_damage": "Property damage",
    "bodily_injuries": "Bodily injuries",
    "witnesses": "Witnesses",
    "police_report_available": "Police report",
    "auto_make": "Vehicle make",
    "auto_model": "Vehicle model",
    "auto_year": "Vehicle year",
    "total_claim_amount": "Claimed amount",
}
_MONEY_FEATURES = {"policy_deductable", "policy_annual_premium", "total_claim_amount"}
# Explanations below this many score points are noise, not reasons.
_MIN_REASON_POINTS = 1.0
_MAX_REASONS = 3


def _input_frame(claim_data, feature_names):
    return pd.DataFrame([{name: claim_data.get(name) for name in feature_names}], columns=feature_names)


def _currency_factor(claim_data):
    """App claims carry the rate their amounts were divided by; dataset rows need none."""
    return float(claim_data.get("_currency_factor") or 1.0)


def _model_features(model, default):
    """Columns the artifact was trained on; older artifacts fall back to the default list."""
    names = getattr(model, "feature_names_in_", None)
    return list(names) if names is not None else default


def _training_report():
    import json
    try:
        with open(os.path.join(MODELS_DIR, "training_report.json"), encoding="utf-8") as report_file:
            return json.load(report_file)
    except (OSError, ValueError):
        return {}


DEFAULT_TOTAL_LOSS_THRESHOLD = 50.0


def total_loss_threshold():
    """Total-loss decision threshold in percent, chosen at training time (training_report.json).

    Total losses are a minority class, so calibrated probabilities rarely reach 50%; a fixed 50%
    cut-off flagged no claim at all. Older reports without the value fall back to 50.
    """
    try:
        return round(float(_training_report()["decision_thresholds"]["total_loss"]) * 100, 2)
    except (KeyError, TypeError, ValueError):
        return DEFAULT_TOTAL_LOSS_THRESHOLD


def _fraud_probability(model, frame):
    probabilities = model.predict_proba(frame)[0]
    classes = list(model.classes_)
    positive_index = classes.index(1) if 1 in classes else classes.index("1")
    return float(probabilities[positive_index])


def _format_value(value):
    if isinstance(value, float):
        return f"{value:,.0f}" if abs(value) >= 100 else f"{value:g}"
    return str(value)


def _score_reasons(model, frame, score, baselines):
    """Explain a score by resetting one input at a time to its typical training value.

    The drop in score when a value is reset is how many points that value added.
    Only values that pushed the score up are returned, largest first.
    """
    reasons = []
    for column in frame.columns:
        value = frame.at[0, column]
        if column not in baselines or value is None or pd.isna(value) or value == baselines[column]:
            continue
        typical = frame.copy()
        typical[column] = typical[column].astype(object)
        typical.at[0, column] = baselines[column]
        points = score - _fraud_probability(model, typical) * 100
        if points >= _MIN_REASON_POINTS:
            reasons.append({
                "feature": column,
                "value": value.item() if hasattr(value, "item") else value,
                "points": round(points, 1),
                "text": f"{_FEATURE_LABELS.get(column, column)} ({_format_value(value)}) added {points:.0f} points",
            })
    reasons.sort(key=lambda reason: reason["points"], reverse=True)
    return reasons[:_MAX_REASONS]


def _fraud_result(score, decision_threshold=FRAUD_HIGH_THRESHOLD, reasons=None):
    score = round(score, 2)
    medium_threshold = min(40.0, decision_threshold * 0.5)
    if score >= decision_threshold:
        level, factors = "high", ["model identified a high-risk pattern", "recommend investigation"]
    elif score >= medium_threshold:
        level, factors = "medium", ["model identified a moderate-risk pattern", "enhanced review recommended"]
    else:
        level, factors = "low", ["model identified a low-risk pattern"]
    if reasons:
        factors = [reason["text"] for reason in reasons]
    return {
        "score": score,
        "level": level,
        "factors": factors,
        "explanations": reasons or [],
        "behavioral": [],
        "network": {"connected_claims": 0, "shared_parties": []},
    }


def predict_repair_cost_ml(claim_data):
    """Predict vehicle repair cost with the model trained on insurance claims."""
    model = load_models()["repair_cost"]
    if claim_data.get("_source_dataset") == "fraud_oracle":
        raise MLModelUnavailable("Repair-cost predictions are not supported for Fraud Oracle records; that dataset has no repair-cost labels.")
    if model is None:
        raise MLModelUnavailable(_unavailable_model_message("repair_cost", "The trained repair-cost model is not available. Train the project models before assessing this claim."))
    try:
        frame = _input_frame(claim_data, _model_features(model, _INSURANCE_FEATURES))
        prediction = max(0.0, float(model.predict(frame)[0])) * _currency_factor(claim_data)
        return {
            "cost": round(prediction, 2),
            "breakdown": {},
            "time_estimate": None,
            "comparable_count": None,
        }
    except (ValueError, TypeError, KeyError) as exc:
        raise MLModelUnavailable(f"The repair-cost model could not score this claim: {exc}") from exc


def detect_fraud_ml(claim_data):
    """Score fraud with the model trained for the source dataset's feature schema."""
    models = load_models()
    oracle = claim_data.get("_source_dataset") == "fraud_oracle"
    model = models["fraud_oracle_fraud"] if oracle else models["fraud_risk"]
    if model is None:
        model_name = "fraud_oracle_fraud" if oracle else "fraud_risk"
        raise MLModelUnavailable(_unavailable_model_message(model_name, "The trained fraud model for this claim type is not available. Train the project models before assessing this claim."))
    model_name = "fraud_oracle_fraud" if oracle else "fraud_risk"
    features = _model_features(model, _ORACLE_FEATURES if oracle else _INSURANCE_FEATURES)
    try:
        frame = _input_frame(claim_data, features)
        score = _fraud_probability(model, frame) * 100
        report = _training_report()
        threshold = FRAUD_HIGH_THRESHOLD
        if oracle:
            try:
                threshold = float(report["decision_thresholds"]["fraud_oracle_fraud"]) * 100
            except (KeyError, TypeError, ValueError):
                pass
        baselines = report.get("feature_baselines", {}).get(model_name, {})
        return _fraud_result(score, threshold, _score_reasons(model, frame, score, baselines))
    except (ValueError, TypeError, KeyError) as exc:
        raise MLModelUnavailable(f"The fraud model could not score this claim: {exc}") from exc


def total_loss_features(*, incident_type, vehicles_involved, model_year, loss_date, msrp=None,
                        segment=None, injuries=False, police_report=False):
    """Total-loss model input. Used for training rows and app claims alike, so both agree."""
    from apps.policies.services.rating import estimated_acv

    vehicle_age = acv = None
    if not msrp:
        msrp = _TYPICAL_MSRP.get(segment, _TYPICAL_MSRP_ANY)
    if model_year and loss_date:
        vehicle_age = max(0, loss_date.year - int(model_year))
        if msrp:
            acv = float(estimated_acv(msrp, model_year, loss_date)[0])
    return {
        "incident_type": incident_type or "other",
        "segment": segment or None,
        "vehicles_involved": vehicles_involved,
        "vehicle_age": vehicle_age,
        "msrp": float(msrp),
        "estimated_acv": acv,
        "injuries": int(bool(injuries)),
        "police_report": int(bool(police_report)),
    }


def _total_loss_input(claim_data):
    """App claims carry the input already; claims seeded from insurance_claims.csv are mapped."""
    if claim_data.get("total_loss_input"):
        return claim_data["total_loss_input"]
    incident_date = pd.to_datetime(claim_data.get("incident_date"), errors="coerce")
    return total_loss_features(
        incident_type=_INSURANCE_INCIDENT_TYPES.get(claim_data.get("incident_type"), "other"),
        vehicles_involved=claim_data.get("number_of_vehicles_involved"),
        model_year=claim_data.get("auto_year"),
        loss_date=None if pd.isna(incident_date) else incident_date.date(),
        injuries=(claim_data.get("bodily_injuries") or 0) > 0,
        police_report=str(claim_data.get("police_report_available")).upper() == "YES",
    )


def predict_total_loss_ml(claim_data):
    """Probability that the insured vehicle is a total loss (model trained on Lumora claims)."""
    model = load_models()["total_loss"]
    if claim_data.get("_source_dataset") == "fraud_oracle":
        raise MLModelUnavailable("Total-loss prediction is not supported for Fraud Oracle records; that dataset has no total-loss outcome label.")
    if model is None:
        raise MLModelUnavailable(_unavailable_model_message("total_loss", "The trained total-loss model is not available. Train the project models before assessing this claim."))
    try:
        frame = _input_frame(_total_loss_input(claim_data), _model_features(model, TOTAL_LOSS_FEATURES))
        probability = round(min(max(_fraud_probability(model, frame) * 100, 0), 100), 2)
        threshold = total_loss_threshold()
        return {"probability": probability, "threshold": threshold, "likely_total_loss": probability >= threshold}
    except (ValueError, TypeError, KeyError) as exc:
        raise MLModelUnavailable(f"The total-loss model could not score this claim: {exc}") from exc


# Readable names and units for the Lumora fraud model's inputs (common/fraud_features.py).
_LUMORA_LABELS = {
    "days_bind_to_loss": ("Days from policy purchase to loss", "{:,.0f}"),
    "days_term_start_to_loss": ("Days from term start to loss", "{:,.0f}"),
    "days_loss_to_term_end": ("Days from loss to term end", "{:,.0f}"),
    "renewal_seq": ("Renewals", "{:,.0f}"),
    "new_business_flag": ("New business", "yes/no"),
    "prior_lapse_days": ("Days uninsured before the term", "{:,.0f}"),
    "nsf_payment_count": ("Returned payments", "{:,.0f}"),
    "n_vehicles": ("Vehicles on the policy", "{:,.0f}"),
    "pip_limit": ("PIP limit", "${:,.0f}"),
    "medpay_limit": ("MedPay limit", "${:,.0f}"),
    "um_flag": ("Uninsured motorist cover", "yes/no"),
    "report_lag_hours": ("Hours from loss to report", "{:,.0f}"),
    "loss_hour": ("Hour of loss", "{:,.0f}:00"),
    "loss_weekday": ("Day of week of loss (0 = Monday)", "{:,.0f}"),
    "is_night": ("Loss at night", "yes/no"),
    "is_catastrophe": ("Catastrophe event", "yes/no"),
    "vehicles_involved": ("Vehicles involved", "{:,.0f}"),
    "occupants_in_vehicle": ("Occupants", "{:,.0f}"),
    "police_report_flag": ("Police report", "yes/no"),
    "operator_listed": ("Driver listed on policy", "yes/no"),
    "operator_age": ("Driver age", "{:,.0f}"),
    "odometer_vs_declared": ("Odometer vs declared mileage", "{:.1f}x"),
    "vehicle_age": ("Vehicle age (years)", "{:,.0f}"),
    "msrp": ("Vehicle MSRP", "${:,.0f}"),
    "adas_equipped": ("Driver-assistance sensors", "yes/no"),
    "lienholder_flag": ("Financed or leased", "yes/no"),
    "loss_state_differs": ("Loss outside the policy state", "yes/no"),
    "loss_zip3_differs": ("Loss away from garaging area", "yes/no"),
    "prior_claims_customer": ("Earlier claims by this customer", "{:,.0f}"),
    "prior_claims_vehicle": ("Earlier claims on this vehicle", "{:,.0f}"),
    "days_since_prev_claim": ("Days since previous claim", "{:,.0f}"),
    "n_features": ("Coverage lines claimed", "{:,.0f}"),
    "n_injury_features": ("Injury coverage lines", "{:,.0f}"),
    "n_claimants": ("Claimants", "{:,.0f}"),
    "claimed_amount": ("Claimed amount", "${:,.0f}"),
    "claimed_vs_msrp": ("Claimed amount vs MSRP", "{:.0%}"),
    "max_acv": ("Vehicle actual cash value", "${:,.0f}"),
    "rental_days": ("Rental days", "{:,.0f}"),
    "attorney_within_30d": ("Attorney within 30 days of report", "yes/no"),
    "state": ("Policy state", "{}"),
    "channel": ("Sales channel", "{}"),
    "payment_plan": ("Payment plan", "{}"),
    "reported_by": ("Reported by", "{}"),
    "report_channel": ("Report channel", "{}"),
    "loss_cause": ("Loss cause", "{}"),
    "loss_location_type": ("Loss location", "{}"),
    "fault_indicator": ("Fault", "{}"),
    "segment": ("Vehicle segment", "{}"),
    "declared_usage": ("Declared usage", "{}"),
    # Fraud model v2 (common/fraud_features_v2.py)
    "prior_claims_attorney": ("Earlier claims with this attorney", "{:,.0f}"),
    "prior_claims_repair_vendor": ("Earlier claims at this repair shop", "{:,.0f}"),
    "prior_claims_tp_vin": ("Earlier claims involving the other vehicle", "{:,.0f}"),
    "prior_claims_claimant": ("Earlier claims by this third-party claimant", "{:,.0f}"),
    "prior_claims_claimant_phone": ("Earlier claims sharing the claimant's phone", "{:,.0f}"),
    "prior_claims_claimant_address": ("Earlier claims sharing the claimant's address", "{:,.0f}"),
    "prior_claims_medical_provider": ("Earlier claims at this medical provider", "{:,.0f}"),
    "vendor_min_age_days": ("Days the repair shop has been in business", "{:,.0f}"),
    "vendor_max_labor_rate": ("Repair shop labor rate", "${:,.0f}/h"),
    "vendor_any_non_drp": ("Repair shop outside the direct-repair network", "yes/no"),
    "address_households": ("Households at the policyholder's address", "{:,.0f}"),
    "phone_households": ("Households sharing the policyholder's phone", "{:,.0f}"),
    "phone_out_of_state": ("Phone area code from another state", "yes/no"),
    "tow_storage": ("Tow and storage", "${:,.0f}"),
    "est_lines": ("Estimate lines", "{:,.0f}"),
    "est_total": ("Estimate total", "${:,.0f}"),
    "est_supplement_amount": ("Estimate supplements", "${:,.0f}"),
    "est_supplement_share": ("Share of estimate added as supplements", "{:.0%}"),
    "est_replace_share": ("Share of estimate lines replaced, not repaired", "{:.0%}"),
    "est_body_hours": ("Body labor hours", "{:,.1f}"),
    "est_zones": ("Damage zones on the estimate", "{:,.0f}"),
    "est_max_labor_rate": ("Estimate labor rate", "${:,.0f}/h"),
    "med_bills": ("Medical bills", "{:,.0f}"),
    "med_billed": ("Medical billed", "${:,.0f}"),
    "med_chiro_pt_share": ("Share of bills for chiropractic or physical therapy", "{:.0%}"),
    "med_mri": ("MRI billed", "yes/no"),
    "med_providers": ("Medical providers", "{:,.0f}"),
    "med_days_to_first": ("Days from loss to first treatment", "{:,.0f}"),
    "med_span_days": ("Days of treatment", "{:,.0f}"),
}


def _lumora_value_text(feature, value):
    label, pattern = _LUMORA_LABELS.get(feature, (feature, "{}"))
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return label, "unknown"
    if pattern == "yes/no":
        return label, "yes" if float(value) else "no"
    try:
        return label, pattern.format(value)
    except (ValueError, TypeError):
        return label, str(value)


def lumora_fraud_available():
    return load_models()["lumora_fraud"] is not None


def lumora_score_scale(probability, scale):
    """Map a model probability onto the app's 0-100 score.

    The cut-off for the share of claims SIU can review lands on the high band (65), and the
    moderate-share cut-off on the moderate band (30); both were set at training time.
    """
    import numpy as np
    anchors_p = [0.0, scale["moderate_probability"], scale["high_probability"], 1.0]
    anchors_s = [0.0, scale["moderate_score"], scale["high_score"], 100.0]
    return float(np.interp(probability, anchors_p, anchors_s))


def score_lumora_fraud(features):
    """Score one claim's fraud inputs (a one-row frame from apps.assessments.fraud_input)."""
    artifact = load_models()["lumora_fraud"]
    if artifact is None:
        raise MLModelUnavailable(_unavailable_model_message(
            "lumora_fraud",
            "The US fraud model is not installed. Run backend/ml/lumora/train_fraud_model.py with --promote."))
    from common.fraud_features import FEATURE_SET_VERSION
    if artifact.get("feature_set") != FEATURE_SET_VERSION:
        raise MLModelUnavailable(
            f"The fraud model was trained on feature set {artifact.get('feature_set')}, but the app builds "
            f"{FEATURE_SET_VERSION}. Retrain it with train_fraud_model.py --promote.")
    return _score_lumora_artifact(artifact, features, "lumora_fraud")


def lumora_fraud_v2_artifact(stage):
    """The installed v2 model for `stage` ('early' or 'documents'), or None."""
    return load_models().get(f"lumora_fraud_v2_{stage}")


def lumora_fraud_v2_available():
    """v2 scores app claims only when both stages are installed, so a claim never mixes versions."""
    from common.fraud_features_v2 import FEATURE_SET_VERSION, STAGES
    artifacts = [lumora_fraud_v2_artifact(stage) for stage in STAGES]
    return all(a is not None and a.get("feature_set") == FEATURE_SET_VERSION for a in artifacts)


def score_lumora_fraud_v2(features, stage):
    """Score one claim's v2 inputs (a one-row frame from apps.assessments.fraud_input_v2) at `stage`."""
    artifact = lumora_fraud_v2_artifact(stage)
    if artifact is None:
        raise MLModelUnavailable(_unavailable_model_message(
            f"lumora_fraud_v2_{stage}",
            "The US fraud model v2 is not installed. Run backend/ml/lumora/train_fraud_model_v2.py with --promote."))
    from common.fraud_features_v2 import FEATURE_SET_VERSION
    if artifact.get("feature_set") != FEATURE_SET_VERSION:
        raise MLModelUnavailable(
            f"The fraud model v2 was trained on feature set {artifact.get('feature_set')}, but the app builds "
            f"{FEATURE_SET_VERSION}. Retrain it with train_fraud_model_v2.py --promote.")
    result = _score_lumora_artifact(artifact, features, "lumora_fraud_v2")
    result["stage"] = stage
    return result


def _score_lumora_artifact(artifact, features, model_name):
    import numpy as np
    model, columns, scale = artifact["model"], artifact["features"], artifact["score_scale"]
    try:
        frame = features[columns]
        probability = float(model.predict_proba(frame)[0, 1])
        contributions = model.predict(frame, pred_contrib=True)[0]
    except (ValueError, TypeError, KeyError) as exc:
        raise MLModelUnavailable(f"The fraud model could not score this claim: {exc}") from exc
    score = lumora_score_scale(probability, scale)

    # Per-claim attributions (SHAP values, in log-odds). The score's rise above a typical claim's is
    # shared among the inputs that pushed it up, in proportion to their push, so the points add up.
    typical = lumora_score_scale(float(1 / (1 + np.exp(-contributions[-1]))), scale)
    pushes = {column: float(push) for column, push in zip(columns, contributions[:-1]) if push > 0}
    total_push = sum(pushes.values())
    rise = score - typical
    reasons = []
    for column, push in pushes.items():
        points = rise * push / total_push if rise > 0 and total_push else 0.0
        if points >= _MIN_REASON_POINTS:
            value = frame.iloc[0][column]
            label, shown = _lumora_value_text(column, value)
            if hasattr(value, "item"):
                value = value.item()
            elif not isinstance(value, str) and pd.isna(value):
                value = None
            reasons.append({
                "feature": column,
                "value": value if isinstance(value, (int, float, type(None))) else str(value),
                "points": round(points, 1),
                "text": f"{label} ({shown}) added {points:.0f} points",
            })
    reasons.sort(key=lambda reason: reason["points"], reverse=True)
    result = _fraud_result(score, scale["high_score"], reasons[:_MAX_REASONS])
    result.update({
        "model": model_name,
        "fraud_probability": round(probability * 100, 2),
        "feature_set": artifact.get("feature_set"),
        "training_label": artifact.get("label"),
        "model_trained_at": artifact.get("trained_at"),
    })
    return result


def lumora_repair_cost_available():
    return load_models()["lumora_repair_cost"] is not None


def predict_repair_cost_lumora(features):
    """Estimate own-vehicle damage in dollars for one claim (a one-row frame from
    apps.assessments.repair_input), with a likely 10th-90th percentile range."""
    import numpy as np
    artifact = load_models()["lumora_repair_cost"]
    if artifact is None:
        raise MLModelUnavailable(_unavailable_model_message(
            "lumora_repair_cost",
            "The US repair-cost model is not installed. Run backend/ml/lumora/train_repair_cost_model.py with --promote."))
    from common.repair_features import FEATURE_SET_VERSION
    if artifact.get("feature_set") != FEATURE_SET_VERSION:
        raise MLModelUnavailable(
            f"The repair-cost model was trained on feature set {artifact.get('feature_set')}, but the app builds "
            f"{FEATURE_SET_VERSION}. Retrain it with train_repair_cost_model.py --promote.")
    try:
        frame = features[artifact["features"]]
        cost = float(np.expm1(artifact["model"].predict(frame)[0])) * artifact["smearing"]
        low = float(np.expm1(artifact["low"].predict(frame)[0]))
        high = float(np.expm1(artifact["high"].predict(frame)[0]))
    except (ValueError, TypeError, KeyError) as exc:
        raise MLModelUnavailable(f"The repair-cost model could not score this claim: {exc}") from exc
    low, high = min(low, cost), max(high, cost)
    metrics = artifact.get("metrics", {}).get("model", {})
    return {
        "cost": round(max(cost, 0.0), -1),
        "breakdown": {
            "method": "US repair-cost model trained on Lumora claims, using facts known at first report",
            "model": "lumora_repair_cost",
            "feature_set": artifact.get("feature_set"),
            "range_low": round(max(low, 0.0), -1),
            "range_high": round(max(high, 0.0), -1),
            "range_note": "The cost falls in this range for about 3 of 4 similar claims",
            "typical_error": metrics.get("median_abs_error"),
            "model_trained_at": artifact.get("trained_at"),
        },
        "time_estimate": None,
        "comparable_count": None,
    }


def get_model_version():
    """Identify the trained artifact set used for a prediction (stored with results).

    The training pipeline does not emit a semantic version, so the training run
    timestamp from training_report.json is used ("trained-<ISO timestamp>").
    """
    report_path = os.path.join(MODELS_DIR, "training_report.json")
    try:
        import json
        with open(report_path, encoding="utf-8") as report_file:
            report = json.load(report_file)
        version = report.get("version") or report.get("trained_at")
        if version:
            return f"trained-{version}"[:50]
    except (OSError, ValueError, AttributeError):
        pass
    return "unknown"


def _vehicle_fraud_report():
    """Training report of the Indian vehicle fraud model, or None before it is trained."""
    from apps.assessments.vehicle_fraud import training_report
    return training_report()


def get_model_status():
    models = load_models()
    report_path = os.path.join(MODELS_DIR, "training_report.json")
    report = None
    if os.path.exists(report_path):
        try:
            import json
            with open(report_path, encoding="utf-8") as report_file:
                report = json.load(report_file)
        except (OSError, ValueError):
            report = None
    return {
        "repair_cost_model": models["repair_cost"] is not None,
        "fraud_risk_model": models["fraud_risk"] is not None,
        "fraud_oracle_model": models["fraud_oracle_fraud"] is not None,
        "total_loss_model": models["total_loss"] is not None,
        "lumora_fraud_model": None if models["lumora_fraud"] is None else {
            key: models["lumora_fraud"].get(key)
            for key in ("feature_set", "label", "trained_at", "score_scale", "metrics")
        },
        "lumora_fraud_v2_model": {
            stage: None if models[f"lumora_fraud_v2_{stage}"] is None else {
                key: models[f"lumora_fraud_v2_{stage}"].get(key)
                for key in ("feature_set", "stage", "label", "trained_at", "score_scale", "metrics")
            }
            for stage in ("early", "documents")
        },
        "lumora_repair_cost_model": None if models["lumora_repair_cost"] is None else {
            key: models["lumora_repair_cost"].get(key) for key in ("feature_set", "trained_at", "metrics")
        },
        "vehicle_fraud_model": _vehicle_fraud_report(),
        "model_load_errors": dict(_model_load_errors),
        "training_report": report,
    }
