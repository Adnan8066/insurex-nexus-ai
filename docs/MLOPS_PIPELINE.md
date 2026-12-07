# InsureX MLOps pipeline

This document maps the MLOps pipeline that is already in the repository and the boundaries around it. The supervised claim models run through Jenkins CI; the Lumora fraud experiment and the RL routing model have separate workflows.

## Pipeline at a glance

```mermaid
flowchart LR
    A[Versioned code and requirements] --> B[Generate deterministic synthetic sample]
    B --> C[Validate bundled training data]
    C --> D[Dataset shift diagnostic]
    D --> E[Train supervised claim models]
    E --> F[Explainability report]
    F --> G[Quality gates and manifest]
    G --> H[Archive and fingerprint artifacts in Jenkins]
    H -. controlled artifact handoff .-> I[Backend model files]
    I --> J[Django inference service]
    J --> K[Claim triage and cost estimates]
    L[Lumora offline training] -. separate, opt-in promotion .-> I
    M[RL training and held-out evaluation] -. separate gated artifact .-> N[Advisory routing endpoint]
```

## Repository structure

```text
Jenkinsfile
backend/
  data/
    insurance_claims.csv             # bundled supervised training sample
    fraud_oracle.csv                 # bundled fraud training sample
    us/                              # deterministic generated Lumora data (ignored)
  django_backend/
    apps/claims/management/commands/
      train_project_models.py        # supervised training and evaluation
      mlops_ci_check.py              # data, drift, explainability, quality, manifest
    ml_service.py                    # loads artifacts and serves claim predictions
  ml/
    models/                          # current app model artifacts and CI reports
    lumora/                          # offline Lumora experiments; runs are ignored
  rl/                                # independent routing simulator and PPO workflow
docs/
  DATASETS.md
  MLOPS_PIPELINE.md
```

Generated data, training outputs, and CI reports should be treated as build artifacts. The repository ignores generated Lumora runs and transient MLOps reports. Jenkins archives model files and reports with fingerprints after the quality gate.

## Jenkins stages

| Stage | Current behavior | Main implementation |
| --- | --- | --- |
| Data generation | Builds and validates a deterministic 300K-term Lumora sample for the build | `backend/data/us`, `Jenkinsfile` |
| Data validation | Checks required columns, row counts, label values, target validity, missingness, and records dataset SHA-256 values | `mlops_ci_check --phase data` |
| Data shift diagnostic | Compares the two halves of the bundled CSVs with PSI / total variation and writes a report | `mlops_ci_check --phase drift` |
| Training | Fits fraud, repair-cost, total-loss, and Fraud Oracle models; writes metrics and evaluation charts | `manage.py train_project_models` |
| Explainability | Writes global feature importances for the fraud model | `mlops_ci_check --phase explainability` |
| Quality gate | Checks expected files and metrics, including ROC-AUC floors and Fraud Oracle validation recall / precision | `mlops_ci_check --phase quality` |
| Provenance | Writes a manifest with Git revision, Python version, requirements hash, dataset hashes, artifact hashes, and report hashes | `backend/ml/models/mlops_manifest.json` |
| Artifact retention | Archives and fingerprints model files and reports in Jenkins | `Jenkinsfile` |
| Release packaging | Builds a versioned ZIP with this build's frontend and trained models, a dependency record, file hashes, and SHA-256 sidecar | `scripts/package_release.py` |
| Staged delivery | Publishes one digest-pinned GHCR image, deploys it and the packaged Vercel static output to staging, waits for smoke checks and approval, then promotes the same artifacts to production | `Jenkinsfile`, `scripts/cd_pipeline.py` |

The data-shift stage is a CI diagnostic over bundled sample data. It is not a production drift monitor: production request features are not currently collected into a reference/current monitoring pipeline. A report can contain large-shift findings without failing the build; malformed or undersized inputs fail the diagnostic.

## Model tracks and serving

### App claim models

`train_project_models` currently trains from `backend/data/insurance_claims.csv` and `backend/data/fraud_oracle.csv`. It writes `fraud_risk.joblib`, `fraud_oracle_fraud.joblib`, `repair_cost.joblib`, `total_loss.joblib`, `training_report.json`, and evaluation output into `backend/ml/models/`. Django loads the app artifacts through `backend/django_backend/ml_service.py`. New claims are scored by the application; retraining and rescoring existing claims are explicit management commands.

The datasets are demonstration / benchmark data, not production insurer outcomes. The model's fraud score is a review priority, not a fraud finding or an automated claim decision.

### Lumora fraud experiment

`backend/ml/lumora/train_fraud_model.py` is a separate offline workflow that consumes generated or downloaded Lumora data and writes a model plus report under `backend/ml/lumora/runs/`. The script's `--promote` option explicitly copies its result into the app model location. It is not part of the current Jenkins training stage, and its output must not be treated as deployed just because it trained successfully. See [the Lumora training guide](../backend/ml/lumora/README.md).

### RL routing model

The routing policy has its own simulator, training, held-out evaluation, and advisory qualification gate in `backend/rl/`. It is not a claim-fraud model. The routing endpoint checks the configured artifact and evaluation report when the deployment gate is enabled. See [the RL guide](../backend/rl/README.md).

## Run the supervised pipeline locally

From `backend/django_backend` with the backend requirements installed:

```powershell
python manage.py mlops_ci_check --phase data
python manage.py mlops_ci_check --phase drift
python manage.py train_project_models
python manage.py mlops_ci_check --phase explainability
python manage.py mlops_ci_check --phase quality
```

Training outputs and reports are written under `backend/ml/models/`. Jenkins executes these same MLOps checks after its frontend, backend, and RL checks. The approved release package carries the trained model files into the same container image promoted through staging and production.

## Operational boundary and next step

Jenkins publishes the qualified application image to GHCR and deploys it only after staging smoke checks and an approval gate. The post-deploy monitor checks service readiness and frontend availability; it is not a production model-drift monitor. Production request features and investigator outcomes are not currently collected into a reference/current monitoring pipeline. Synthetic sample reports are not a substitute for permitted production training and monitoring data.
