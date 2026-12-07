# InsureX Nexus AI: complete project history (Day 1 to today)

> **Current state (7 Dec 2026): US only.** The product, its data, its models and its documents are for US customers. The India-based phase (rupee datasets, the Indian vehicle-fraud model and the INR display) was removed on 24 Nov and in the 7 Dec cleanup. The dated entries below are kept as the record of how the project got there; they are not descriptions of the current system.

This document covers the project from the first commit (**9 Oct 2026**) to today (**7 Dec 2026**). That is about two months, **172 commits** on **30 working days**, by two contributors: **Mohammad Adnan** and **Akshay Kumar M S**.

It was built from the git history (`git log`), the code, and the model and MLOps reports in the repo. Commits with vague messages such as "new", "fix" and "latest changes" are described by what their diffs actually changed.

It has six parts:

1. [What InsureX is](#1-what-insurex-is-today)
2. [The project in 7 phases](#2-the-project-in-7-phases-at-a-glance)
3. [Day-by-day log](#3-day-by-day-log)
4. [Datasets, ML models, RL and MLOps explained](#4-datasets-ml-models-rl-and-mlops-explained)
5. [Jenkins and deployment history](#5-jenkins-cicd-and-deployment-history)
6. [Work in progress and lessons](#6-work-in-progress-not-yet-committed-and-key-lessons)

---

## 1. What InsureX is today

InsureX Nexus AI is a **US personal-auto insurance claims platform**. Customers buy policies, register vehicles and file claims. Staff review, investigate, assess and settle those claims. AI helps along the way:

- **Fraud triage.** LightGBM models estimate how suspicious a claim is and explain why using SHAP.
- **Repair cost estimation.** A LightGBM regressor predicts a cost range, the 10th to 90th percentile.
- **Total-loss prediction.** A model estimates whether the car is worth repairing.
- **Claim routing.** A reinforcement-learning (PPO) policy suggests which employee should handle a claim. It is advisory only; a human decides.

| Layer | Technology |
|---|---|
| Frontend | React 18, Vite 6, Tailwind CSS 3, React Router 7, Axios |
| Backend | Django 5.2, Django REST Framework 3.18, SimpleJWT, Celery 5.4, PostgreSQL (Neon) or SQLite locally |
| ML | pandas, scikit-learn 1.9, LightGBM 4.7, SHAP, joblib |
| RL | Gymnasium 1.4, Stable-Baselines3 2.9 (PPO) |
| CI/CD | Jenkins (local, Windows), GitHub Actions, Docker (GHCR), Render (API), Vercel (frontend) |

**Django apps** live in `backend/django_backend/apps/`:

| App | Purpose |
|---|---|
| `accounts` | Users, roles and login |
| `customers` | Customer profiles |
| `vehicles` | Vehicles |
| `policies` | Policies, plans, quotes, applications and endorsements |
| `claims` | Claims, coverage features, assignment and data imports |
| `assessments` | AI scoring, explanations and RL routing |
| `investigations` | SIU cases and vehicle checks |
| `repair_shops` | Repair shops |
| `settlements` | Payouts with maker-checker approval |
| `notifications` | Notifications |
| `analytics` | Dashboards |
| `auditlog` | Who did what |

**Roles:** customer, employee/adjuster, investigator, admin and manager.

---

## 2. The project in 7 phases (at a glance)

| # | Phase | Dates | What happened |
|---|---|---|---|
| 1 | **Foundation** | 9–12 Oct | Repo created. Full React frontend added. Django backend and AI/ML/RL folders organised. First 3 ML models trained on `insurance_claims.csv`. |
| 2 | **Real app + first ML pipeline** | 13–16 Oct | Demo data removed and pages made professional. First Jenkinsfile. Kaggle datasets imported. `train_project_models` command added. Fraud model tuned. Role-based security. Currency display was rupee at this stage (later changed to US dollars). |
| 3 | **Workflows, RL and deployment** | 19 Oct – 3 Nov | Policies, repair shops and settlements rebuilt. First RL claim-routing simulator (PPO). YOLOv8 photo damage models added and later removed. Free deployment on Render. Auto-assignment of claims. |
| 4 | **India data + quality** | 5–17 Nov | Fraud rules engine and vehicle-fraud model. Separate customer and staff login. Synthetic India (₹) datasets. Big cleanup. SHAP-style explanations. Demo loader. Audit log. RL algorithm comparison. |
| 5 | **MLOps in Jenkins** | 19–24 Nov | Investigator vehicle checks. `mlops_ci_check` (data validation, drift, explainability, quality gates). Dependency audits, coverage and lint. |
| 6 | **US migration** | 24 Nov – 1 Dec | India removed. Synthetic **Lumora** US dataset added. US policy and rating spec. Triage Priority Score. Lumora LightGBM fraud and repair models live. Email one-time-code login. Celery. |
| 7 | **Production hardening + CD** | 2–7 Dec | Security fixes. Approved-model manifest. Live drift monitoring. PPO retrained. Release packaging. Docker → staging → approval → production with rollback. Demo and interview docs. Fraud v2 (in progress). |

---

## 3. Day-by-day log

Format: `hash` (author), then what changed. **M** = Mohammad Adnan, **A** = Akshay Kumar M S. Pure "Merge branch…" commits are left out unless they matter.

### Week 1: Foundation

#### Thu 9 Oct 2026: Day 1, the project is born
- `1231606` (M): **Initial commit** of the GitHub repo `Adnan8066/insurex-nexus-ai`, with `LICENSE` and `README`.
- `cb0af75` (M): **Added the complete React frontend**, 89 files and about 18k lines. It includes:
  - pages for login, dashboards, claims, policies, vehicles, fraud, AI assessment and settlement;
  - layout components (Navbar, Sidebar, Footer) and a UI component library.
- `c6174dd` (M): Fixed a README merge conflict.
- `ff14def` (A): Updated `package-lock.json`. This is Akshay's first contribution.

#### Sun 12 Oct: Backend arrives and the first ML models
- `03c0123` (M): **Restructured the project.** The Django backend moved to `backend/django_backend/` with apps for accounts, analytics, assessments, claims, customers, investigations, notifications, policies, repair shops, settlements and vehicles. AI/ML/RL modules were organised under `backend/` (about 6.6k lines).
- `caf8431`, `2b313d6`, `88b8be8`, `da53410` (M): Fixed the Investigator Dashboard: data handling, a syntax error, missing demo claims and missing Table imports.
- `ade5b11` (M): Moved the frontend into the `frontend/` folder and added `.gitignore`.
- `f4b39b4` (M): Backend runs locally on SQLite through `.env`. Added WhiteNoise for static files and fixed the API URL.
- `7fdb6ea` (A): "Backend done", a small backend config fix.
- `5339110` (M): Added **VehicleForm** and **PolicyForm** pages and missing routes. Added the **first datasets**:
  - `insurance_claims.csv` (1,000 rows, Kaggle);
  - `fraud_oracle.csv` (15,420 rows, Kaggle vehicle-insurance fraud).

  Also added the first training scripts (`backend/ml/fraud`, `repair_cost`, `total_loss`), a preprocessing module and `ml_service.py`.
- `39ada8f` (M): **Trained the first 3 ML models** on `insurance_claims.csv`: `repair_cost.joblib`, `fraud_risk.joblib` and `total_loss.joblib`, plus a `preprocessor.joblib`.
- `4fbbed7` (A): Added **dark mode**.

### Week 2: Making it a real app

#### Mon 13 Oct: Demo removed, Jenkins born, datasets imported
- `23a8f7b` (M): "Remove demo and make it professional." Added an ErrorBoundary, Skeleton loaders, Toast notifications and an analytics hook/service. Rewrote the Customer and Employee dashboards.
- `5eaf124` (A): Frontend fixes.
- `5a3be74`, `09f5ffa` (M): **First Jenkinsfile**, moved to the project root. It had 2 stages: *Build Frontend* (`npm install`, `npm run build`) and *Test Backend* (`pip install`, `manage.py test`).
- `15f89af` (M): Backend APIs wired for the demo: accounts, analytics, claims, policies, vehicles and notifications endpoints, plus a vehicle migration.
- `97c1cf2`, `21ef331`, `5daf086` (A): Demo and UI fixes across about 20 files.
- `db1d5a8`, `467dbfd` (M): Added `backend/requirements.txt`.
- `08fb9fc` (A): Fixed adding a vehicle.
- `32d8674` (M): Big frontend addition of the **AI pages**: AIAssessment, AIDecisionCenter, FraudDashboard, InvestigatorDashboard, AIOperations, RepairDashboard and SettlementDashboard, with matching services.
- `735642b` (A): Dark mode UI. `6913e64` (A): data deletion. `199449b` (A): removed an admin security issue.
- `ae8798e` (M): Fixed route ordering for investigation fraud alerts.
- `12d70b5` (M): **Imported the bundled datasets into app records** with a new management command, `import_project_datasets`. Added `backend/DATASETS.md`.
- `5ca8e32` (M): **Train app models from project datasets** with a new `train_project_models` command (224 lines). Added the `fraud_oracle_fraud.joblib` model and `training_report.json`. `ml_service.py` was rewritten to serve 4 models.
- `75f4c89` (M): **Tuned the fraud model for higher precision.**

#### Tue 14 Oct: Security and role-based access
- `80e5951` (M): Production-readiness polish: `.env.example` files, accounts tests, settings hardening and a frontend README.
- `01d8f7e` (A): Settings. `39c0f05` (A): customer dashboard changes. `29ead8b` (A): removed "add policy" from customers.
- `f532585` (M): **Tightened role-based access and ownership checks.** A customer can only see their own claims, vehicles and policies. Added `common/permissions.py`. Calibrated the fraud model with `CalibratedClassifierCV`.
- `b4ea8a7` (M): Connected frontend and backend.
- `c011b9c`, `aaf47e0` (A): Fixed vehicle creation. The fraud_oracle model was retrained with an evaluation chart (`fraud_oracle_evaluation.png`).
- `f71534d` (M): Fixes.

#### Wed 15 Oct
- `62c591b` (A): ML model fix.
- `4afef4d` (M): AI views extended (+124 lines). Settlements API built. Notifications service added. Added the `demo_data_share/` CSVs (policies, vehicles).
- `2939da0`, `bd4b42b` (M): Updates and style changes.
- `55786e2` (M): Accounts and serializers work. An insurance-product model was tried and then removed (migrations 0003–0006). Frontend env and README updates.
- `a47de71`, `1ee27d5`, `2544c8e` (A): Settings file and minor updates.

#### Thu 16 Oct
- `1aeca63` (A): **Switched currency display to INR (₹)** across 12 frontend files.
- `38a15d0` (A): Customer module fixes. `4804881` (A): admin module fixes.

### Week 3: Workflows, RL and Jenkins on Python

#### Sun 19 Oct: The big "latest styling" release, and RL starts
- `3977e7a` (A): Fixed image upload.
- `3389ed3` (M): Fixed backend deployment and schema checks.
- `f77295e` (M): **Major release, 109 files.**
  - New user roles (accounts migration 0002).
  - **Policies rebuilt:** PolicyApplication, PolicyEndorsement and a rating service (`services/rating.py`).
  - **Repair shops rebuilt:** new models, serializers and views.
  - **Settlements:** payout service with asset age and depreciation.
  - Claims gain `complexity_score` and `estimated_repair_cost`.
  - **The first RL module, `backend/rl/`:**
    - `environment.py` is a Gymnasium claim-routing simulator;
    - `training.py` uses PPO;
    - `evaluation.py` compares it with heuristics;
    - `recommendation.py` serves advice;
    - tests are included.
  - Django gets `rl_views.py`: a routing advisory API, agent profiles, recommendation reviews and the `seed_routing_demo_agents` command.
  - Added `render.yaml` (first deployment config), `DEPLOYMENT.md` and `WORKFLOW.md`.
- `d692a3f` (A): **New Home/Landing page.**
- `e243540` (A): small fix. `01208c2`, `87fd8dc`, `0050e48` (A): Jenkins fixes (Windows steps). `c2c0a62` (M): removed a junk file. `119704a` (A): claim page.

#### Mon 20 Oct
- `868c4c8`, `4bfdc58`, `156e9f5` (M): Jenkins pipeline updates and merge-conflict cleanup.
- `80282a0` (M): **Jenkins uses Python 3.12.**
- `38e834f` (M): Aligned backend tests with the current routes.
- `b5a22ec` (A): New UI style.

#### Wed 22 Oct: Computer vision experiment
- `0692c45` (M): **Added photo damage analysis with YOLOv8 segmentation.**
  - `damage_model.pt` detects dent, scratch, crack, flat tire and deformation.
  - `parts_model.pt` segments vehicle parts.
  - Added the endpoint `POST /api/v1/ai/analyze-damage/` and `DAMAGE_ANALYSIS.md`.
- `26906c4` (M): "Accuracy": RL routing view improvements, RL README and `render.yaml` tweak.

#### Thu 23 Oct: RL with expert data
- `347192a` (A): **The RL dataset and behaviour cloning.**
  - `generate_dataset.py` creates `synthetic_claim_routing_transitions.csv` and `..._expert_transitions.csv`, 20,000 rows each.
  - Training was reworked (230 lines) and a full evaluation added (222 lines).
  - New `RoutingAdvisory.jsx` page.
- `fabea85` (A): Follow-up.

#### Sun 26 Oct
- `2b22277` (A): "Modifications."
  - **New SettlementDashboard** (593 lines) with `settlementService`.
  - Claim tracking and details updates.
  - Navbar rework.
  - Removed an empty `car-severity-classifier/` stub.

#### Tue 28 Oct
- `6eeb35a` (A): **Added ML training to Jenkins.** New `ClaimTracking.jsx` page.

#### Wed 29 Oct: Free deployment
- `f4b6211` (M): **"Prepare free deployment and streamline workflows,"** 175 files, about 26k lines removed.
  - Datasets moved to `backend/data/` and demo data to `backend/data/demo/`.
  - **Removed the YOLOv8 damage models** (`.pt` files and `damage_analysis.py`) because they were too heavy for free hosting.
  - Added the `ensure_admin` command and a manager role (accounts migration 0003).
  - Common helpers added: `exceptions.py`, `middleware.py`, `uploads.py` (safe uploads) and `risk.py`.
  - Claim workflow state machine (`claims/workflow.py`).
  - Policy application review and assignment.
  - Large new test suites for claims, policies, vehicles and investigations.
- `0c88b0b` (M): **Alerts admins when no employee is free; waiting work is handed to new employees.**

#### Thu 30 Oct
- `bf1a104` (M): The admin password can be reset from the host environment.

### Week 4: RL assignment, fraud rules, India data

#### Mon 3 Nov
- `a6c5fbc` (M): **"New RL update."**
  - Added `assessments/assignment.py` and the `assign_waiting_claims` command.
  - New `rl/policy.py`; the environment was improved.
  - RL datasets regenerated at 40k rows.
  - Demo admin-password migration added.
  - Added `.env.neon` (Neon Postgres config). This was later removed for security on 2 Dec.

#### Wed 5 Nov
- `feb802d` (M): **Added the fraud red-flag rules engine** (`fraud_rules.py` with tests). Retrained `fraud_risk`. Removed the old AIDecisionCenter page and simplified the admin dashboard.
- `81407bc` (A): Updated Jenkins.

#### Thu 6 Nov
- `e21e550` (M): **"New version."**
  - **Vehicle-fraud model** (`vehicle_fraud.py` and the `train_vehicle_fraud_model` command).
  - `Claim.fraud_outcome` field and the `export_claim_outcomes` command. This was the first step towards learning from investigator outcomes.
  - Policy plans (`plans.py`) and a **PlanCompare** page.
  - **Separate StaffLogin page.**
  - Vehicle images and policy service requests, with tests.
- `4d1ebd3` (A): `.gitignore`.

#### Sun 9 Nov: India rupee datasets
- `5ff68d5` (M): **"Latest changes."**
  - **Synthetic India datasets** from `backend/data/india/generate_india_claims.py`: claims master, fraud oracle, insurance claims and vehicle fraud, 20k rows each, plus reference price tables for cars, spare parts and labour.
  - Repair-estimate service (`repair_estimate.py`).
  - Account-removal service.
  - All models retrained. The US versions were backed up to `backend/ml/models_us_backup/`.
- `0f9272a` (A): Small changes.

#### Tue 11 Nov: Cleanup day (14 commits)
- `be05152` (M): Models train on the **India ₹ datasets by default**, including in Jenkins.
- `9ebc0e3`, `96cc630`, `a3cbb6c` (M): **Dead-code cleanup.** Removed unused imports, helpers, API wrappers and console logs.
- `b8964e2`, `e6d4b9c` (M): Frontend polish: shared error and loading states, consistent tables, card padding and button labels.
- `c8d9575` (A): **Employee profile page** (`EmployeeProfile.jsx`, `workforceService`).
- `64a2a8b` (M): **Jenkins now runs RL tests and trains the vehicle-fraud model.**
- `28a9ead` (M): Fixed a Pillow 11 photo-date test that failed in Jenkins.
- `3c6f7c2` (A): **"Fixed RL."** Added `claims/assignment.py` (250 lines): automatic claim assignment configuration with assignment status and specialisation on agent profiles. Retrained RL data. Added tests.

### Week 5: Explainability, audit, vehicle checks

#### Wed 12 Nov
- `8f98897` (M):
  - **Score explanations** (`assessments/explain.py`, `ScoreExplanation.jsx`) show why a claim scored high.
  - **`load_demo` command** (626 lines) creates a full demo world.
  - Demo login buttons and `.claude/launch.json`.
- `03c3088` (A): Small fixes.

#### Sun 16 Nov
- `ef8fc58` (A): **Audit log app** (`apps/auditlog`). It adds an `AuditEvent` model, request-context capture, signals and an API, wired into claims, investigations, policies and settlements.
- `64858c8` (A): Admin module changes.

#### Mon 17 Nov
- `c59d4dc` (M): **RL algorithm comparison** (`rl/compare_algorithms.py`). DQN, PPO, PPO+BC, A2C, MaskablePPO and LinUCB were each trained for 50k steps and compared with heuristics. The report is in `rl/reports/`. Policy tiers were simplified.
- `873d3c2` (A): Staff see customer details (name, email, phone) on policies.
- `d37c3d9` (A): Admin dashboard tiles removed.
- `0583a70` (M): Fixed conflicting assessments migrations with merge migration 0009.

#### Wed 19 Nov
- `659538c` (A): **Customer-only login endpoint.** Staff login now rejects customers. Added `registration_number`.
- `887ce1c` (M): **Investigator vehicle-check checklist** with 10 checks: VIN, plate, owner, odometer, damage vs incident, estimate, and so on. Bigger InvestigatorDashboard. Added the `ml-learning/` folder of 6 weekly notebooks: Python, NumPy, pandas, probability, gradient descent and a mini project.

#### Thu 20 Nov: MLOps enters Jenkins
- `e143dda` (A): **New `mlops_ci_check` command** with Jenkins stages "Validate Training Data" and "Model Quality Gates and Manifest". Jenkins also gained timestamps, a 120-minute timeout and log rotation. Generalist employee profiles and a "My Policy Requests" page were added.
- `3db53cf` (A): Policy application shows customer details. Routing tests added.

### Week 6: CI hardening and the US migration

#### Mon 24 Nov (13 commits)
- `d4909c8` (A): **CI hardening.**
  - Deterministic runs (`PYTHONHASHSEED`).
  - `npm audit`, `pip-audit` and `ruff` lint.
  - pytest with coverage and JUnit reports.
  - **Drift** and **explainability** phases added.
- `02d03dd` (A): Vite 6.4.4 and esbuild 0.25.12.
- `f809192`, `0fb2acf`, `8b7e234` (A): Jenkins test-report fixes and `DJANGO_SETTINGS_MODULE`.
- `81cb958` (A): **Dependency upgrades:** Django 5.0 → 5.2, DRF 3.18, Pillow 13, pytest 9.
- `ca20d4b` (M): **Started the US migration (Phases 0–1)**, 137 files.
  - **India data deleted** (about 80k lines) and the vehicle-fraud model removed.
  - **Lumora US synthetic data generator** added (`backend/data/us/motorsynth`).
  - Customers sign in with **email plus a one-time code**.
  - USD and en-US formatting.
  - **Celery** background scoring and policy-expiry tasks.
  - **Triage Priority Score (Heuristic v1)**, with versioned weights in `triage_heuristic_v1.json`.
  - Vitest tests.
  - New specs: `US_MIGRATION_PLAN`, `US_POLICY_SPEC`, `US_PRODUCT_CATALOG`, `TRIAGE_SCORE_ROLLOUT` and `US_COST_ESTIMATION_DATASET`.
- `8b9e952` (A): Fixed explainability model loading.
- `70423d0` (M): **Lumora fraud training prototype** (`backend/ml/lumora/train_fraud_model.py`, LightGBM, time split). Admin tiles trimmed.
- `b4d4e79` (M): Jenkins stage order fixed: validate, then drift, explainability and the quality gate. MLOps reports gitignored. Celery runs eagerly in tests.
- `41a42ef` (M): **All backend tests collected by pytest.** Only 127 of 207 had been running before. Vitest upgraded to fix critical advisories.

### Week 7: US models live, CD and hardening

#### Mon 1 Dec
- `b08468b` (M): **ML scoring moved to the US Lumora models.**
  - US first-notice-of-loss (FNOL) fields on claims and a per-coverage `ClaimFeature` table.
  - The `import_lumora` command.
  - Shared feature builders (`common/fraud_features.py`, `repair_features.py`) so training and app use identical features.
  - **The Lumora fraud model goes live with SHAP reasons.**
  - **LightGBM US repair-cost model** with a 10–90% range.
  - US rating engine (`us_rating.py`, state rules).
- `6a27f9b` (M): Fixed Jenkins audit and lint.
- `cd58857` (A): esbuild `allowScripts` in `package.json`.
- `f5c8059` (M): **Jenkins polls GitHub every 5 minutes** because local Jenkins cannot receive webhooks.
- `b0955be`, `2f59fa2` (A): Smarter `npm audit` check that fails only on high or critical findings, made Windows-safe.
- `2ee3e13` (M): **Removed India-specific parts.**
  - US vehicle fields: MSRP, garaging ZIP, annual miles, usage, lienholder and ADAS.
  - US coverages instead of NCB/IDV.
  - **GitHub Actions `ci-cd.yml`** deploys to Render and Vercel only after the checks pass.
- `522e514` (A): Jenkins uses `python` 3.12. Added `docs/MLOPS_PIPELINE.md`.

#### Tue 2 Dec: Security + MLOps day
- `d487f1e` (A): react-router-dom 7.18.7. `b621c9d` (A): added `pyarrow` to requirements.
- `6a294d1` (M): **Security fixes and MLOps**, 67 files.
  - **Secrets:** removed `.env.neon` from git. The leaked password must be rotated.
  - **Settlements:** maker-checker approval, approval limits, locked after approval, US payout = cost or ACV minus the deductible.
  - **Auth:** refresh-token rotation, account lockout, hashed reset tokens, DEBUG off by default.
  - **Data:** signed file links, and licence and bank fields encrypted at rest.
  - **Audit log:** extended to sign-ins, roles, payments and assessments.
  - **MLOps:** Jenkins trains the Lumora models on a 300k-term book. A quality gate and `mlops_manifest.json` (SHA-256 of approved models) are enforced in production by `ML_REQUIRE_APPROVED_MODELS`.
  - **Weekly drift and outcome monitoring** (`monitor_models` command, Celery Beat).
  - **PPO routing model retrained and shipped** (`claim_routing_ppo.zip`).
- `f5842e4` (M): Removed a duplicate pyarrow pin.

#### Wed 3 Dec
- `5b4be8d` (A): **"Package Versioned Release" Jenkins stage** and `scripts/package_release.py`, which builds a zip with a SHA-256 manifest.
- `ae98aea` (A): Customer login page simplified back to email + password.

#### Thu 4 Dec: Continuous delivery
- `6afa8a4` (A): **Full CD in Jenkins.**
  - Builds an immutable Docker image (`deploy/Dockerfile`) and pushes it to GHCR.
  - Deploys to **staging** on Render plus a Vercel preview, then runs smoke tests (`post_deploy_smoke.py`).
  - A **manual approval** gate comes next.
  - Then **production** deploy with `monitor_release.py` and **automatic rollback** on failure.
  - App side:
    - idempotent claim submission (`Idempotency-Key`);
    - `/api/health/ready/` endpoint;
    - new CustomerDashboard.
- `d57ea85` (A): Tests updated for scoring that runs after commit.

#### Sun 7 Dec: Today
- `053016a` (M): Demo settlements created by the real payout service. Added the `SettlementPanel` on claim details. Added demo, interview, test-report and presentation docs and MLOps .docx files.
- `1b6c8f0` (M): Merged Akshay's Jenkins CD, login update and Docker deploy.
- **Uncommitted:** fraud model v2 and a CORS fix (see section 6).

---

## 4. Datasets, ML models, RL and MLOps explained

### 4.1 Datasets: what came and went

| Dataset | Rows | Origin | Added | Status | Used for |
|---|---|---|---|---|---|
| `backend/data/insurance_claims.csv` | 1,000 × 40 cols | Kaggle "insurance claims" (label `fraud_reported`) | 12 Oct | Still there (legacy) | First fraud_risk and repair_cost models |
| `backend/data/fraud_oracle.csv` | 15,420 × 33 cols | Kaggle "vehicle insurance fraud" (label `FraudFound_P`) | 12 Oct | Still there (legacy) | `fraud_oracle_fraud` model |
| `backend/data/demo/` (policies, vehicles) | 12 each | Hand-made | 15 Oct | Still there | Demo seeding |
| `backend/rl/data/*transitions.csv` | 20k, later 40k | Generated by `rl/generate_dataset.py` | 23 Oct | Still there | RL behaviour cloning |
| `backend/data/india/*` (4 CSVs + reference tables) | 20k each | Own generator (`generate_india_claims.py`) | 9 Nov | **Deleted 24 Nov** | India ₹ models, vehicle fraud |
| **Lumora (`backend/data/us/`)** | about 1M policy terms; 148k claims used for fraud | Own generator `motorsynth` (synthetic carrier "Lumora Mutual Auto") | 24 Nov | **Current main dataset** | All current US models |

**About Lumora.** It simulates a US auto insurer for 2023–2025:

- Claim frequency and severity are calibrated to Verisk 2024 Personal Auto figures.
- Fraud is planted as **scenarios**: soft fraud (padding, injury buildup), hard fraud, organized rings and producer fraud. Each scenario leaves probabilistic fingerprints.
- It gives two labels:
  - **`ground_truth/`** is the true fraud label;
  - **`siu_investigations`** is what a real insurer would actually know: only what a capacity-limited SIU (special investigations unit) caught.

### 4.2 ML models: evolution

| Generation | When | Models | Algorithm | Data |
|---|---|---|---|---|
| Gen 1 | 12 Oct | fraud_risk, repair_cost, total_loss | scikit-learn | `insurance_claims.csv` |
| Gen 2 | 13–14 Oct | + `fraud_oracle_fraud`, calibrated and precision-tuned | RandomForest / LightGBM + `CalibratedClassifierCV` | Kaggle CSVs |
| (Vision) | 22–29 Oct | `damage_model.pt`, `parts_model.pt` | YOLOv8 segmentation | Pretrained; **removed** for hosting size |
| Gen 3 | 5–11 Nov | + fraud red-flag rules, `vehicle_fraud` | Rules + ML | India ₹ data (**removed** 24 Nov) |
| **Gen 4 (current)** | 1–2 Dec | `lumora_fraud`, `lumora_repair_cost`; total_loss retrained on Lumora | **LightGBM** + SHAP | Lumora US |
| Gen 5 (in progress) | 7 Dec | `lumora_fraud_v2_early`, `lumora_fraud_v2_documents` | LightGBM, 2 stages | Lumora US |

**Current model metrics** come from the files in `backend/ml/models/`.

**Lumora fraud v1** (`lumora_fraud_report.json`):
- Data: 148,020 claims, split by time (111k train / 37k test). 7.0% of test claims are fraud.
- **ROC-AUC 0.89** and PR-AUC 0.47.
- At SIU capacity (1.6%, so 592 claims reviewed), **precision is 78%**. The rules-only baseline gets 21%. The model finds 38% of fraud dollars.
- Top features: claimed amount, who reported the claim, and loss cause.
- Score bands: "high" is the top 1.6% (score 65 or more); "moderate" is the next band, down to the top 8%.

**Lumora repair cost** (`lumora_repair_cost_report.json`):
- Data: 128k claims, with fraud claims left out.
- **MAE $1,816**, R² 0.50.
- It beats the "median by cause and segment" baseline (MAE $1,930).
- The 10–90% range contains the true cost 75% of the time.

**Legacy models** (`training_report.json`):

| Model | Main metrics | Other metrics |
|---|---|---|
| insurance fraud | ROC-AUC 0.77 | Precision 0.63, recall 0.73 |
| repair_cost | R² 0.67 | MAE $7.7k |
| total_loss (now on Lumora) | ROC-AUC 0.90 | Recall 0.75 |
| fraud_oracle | ROC-AUC 0.85 | Recall 0.77 at threshold 0.1 |

**How the app uses them** (`backend/django_backend/ml_service.py`):

1. A claim is submitted. Celery queues the scoring after the database commit.
2. Features are built with the *same* builder used in training (`common/fraud_features.py`).
3. The fraud probability is mapped to a 0–100 score and combined with red-flag rules into the **Triage Priority Score**.
4. SHAP explains the top reasons for the score.
5. The score is a **prioritisation signal, not a fraud verdict**. Only an investigator records the outcome (`confirmed_fraud`, `cleared` or `inconclusive`). Customers never see any score.

### 4.3 Reinforcement learning: claim routing

The problem is deciding **which employee should get the next claim**.

| Piece | Details |
|---|---|
| Environment | `backend/rl/environment.py`, `ClaimRoutingEnv`, a Gymnasium environment. It supports 1–10 agents. The **action** is which agent slot gets the claim (`Discrete(10)`). The **observation** is the claim's severity and complexity plus each agent's workload, skill tier, experience and availability. |
| Reward | A negative weighted sum: **wait** ×10, **workload imbalance** ×2, **skill mismatch** ×8, **assignment** ×1. |
| Algorithm | **PPO** (Stable-Baselines3), warm-started by **behaviour cloning** from 20k expert transitions. The expert is the "least workload" heuristic, and the clone matches it 99.9% of the time. PPO then fine-tunes; the better of the BC-only and fine-tuned checkpoints is kept. |
| Gate | The PPO model may give advice only if it is at least as good as `least_workload` on all four metrics across 10 held-out seeds. |
| Comparison (17 Nov) | PPO+BC, A2C and LinUCB pass (4/4). DQN fails (3/4). Plain PPO and MaskablePPO fail (1/4). Random is far worse. See `backend/rl/reports/algorithm_comparison.md`. |
| In the app | `recommendation.py` ranks available agents using PPO's action preferences. It is **advisory only** and never writes to the database. A human reviews every recommendation (`RoutingAdvisory.jsx`, `rl_views.py`). Real assignment is rule-based (`claims/assignment.py`). |

RL timeline:
- **19 Oct:** simulator plus PPO.
- **23 Oct:** expert dataset and behaviour cloning.
- **3 Nov:** policy and assignment.
- **11 Nov:** fixed, with specialisations.
- **17 Nov:** algorithm comparison.
- **2 Dec:** retrained and shipped.

### 4.4 MLOps: how models are kept trustworthy

MLOps is run by the `mlops_ci_check` management command in phases, plus the files in `backend/ml/models/`.

| Step | What it does | Output |
|---|---|---|
| Data validation (`--phase data`) | Checks row and column counts, labels and missing values; records a SHA-256 of each dataset | `data_validation.json` |
| Drift diagnostic (`--phase drift`) | Compares the current data distribution with the training reference profile | `data_drift_report.json` |
| Explainability (`--phase explainability`) | Records global feature importance | `fraud_explainability.json` |
| Quality gate (`--phase quality`) | Lumora fraud ROC-AUC ≥ 0.70 and beats rules at SIU capacity; repair beats the median baseline; repair range coverage between 60% and 95%; app feature sets match training; v2 checks | `model_quality_gate.json` (currently **passed**) |
| Manifest | SHA-256 fingerprint of every approved model, plus git revision, Python version and requirements hash | `mlops_manifest.json` |
| Serving guard | With `ML_REQUIRE_APPROVED_MODELS=true` (production), a model whose fingerprint is not in the manifest is **refused** | `ml_service._approval_refusal` |
| Live monitoring | A weekly `monitor_models` Celery Beat job checks drift and investigator outcomes vs predictions and stores `ModelPerformance` | Admin dashboard |
| Feedback loop | `fraud_outcome` and `export_claim_outcomes` let models later train on real SIU labels (`--label siu`) | |

---

## 5. Jenkins, CI/CD and deployment history

### 5.1 How the Jenkinsfile grew

| Date | Change |
|---|---|
| 13 Oct | **v1:** 2 stages (build frontend, test backend), using Linux `sh` commands |
| 19 Oct | Converted to Windows steps (Akshay) |
| 20 Oct | Merge-conflict cleanup; **Python 3.12** |
| 28 Oct | **ML model training stage** added |
| 5 Nov | Updated stages |
| 11 Nov | India data by default; **RL tests** and vehicle-fraud training stages |
| 20 Nov | **MLOps:** "Validate Training Data" and "Model Quality Gates and Manifest"; timestamps, 120-minute timeout, log rotation |
| 24 Nov | Deterministic seeds; `npm audit`, `pip-audit`, `ruff`; pytest with coverage and JUnit; drift and explainability; correct stage order |
| 1 Dec | **`pollSCM` every 5 minutes**; Windows-safe audit; `python` 3.12 |
| 2 Dec | Train US models on a 300k-term Lumora book |
| 3 Dec | **Package Versioned Release** (zip + SHA-256 manifest) |
| 4 Dec | **Full CD:** container, staging, approval, production, rollback |

### 5.2 Current pipeline (15 stages)

| # | Stage | What it does |
|---|---|---|
| 1 | Checkout | Gets the code |
| 2 | Frontend Checks | npm install, audit, lint, Vitest, build |
| 3 | Backend Checks | pip install, pip-audit, ruff, `makemigrations --check`, pytest with coverage |
| 4 | RL Routing Tests | Tests for the RL module |
| 5 | Generate US Sample Data | Builds a Lumora sample book |
| 6 | Validate Training Data | `mlops_ci_check --phase data` |
| 7 | Bundled Data Shift Diagnostic | `mlops_ci_check --phase drift` |
| 8 | Train ML Models | Trains the legacy models |
| 9 | Train US Models | Trains the Lumora fraud and repair models |
| 10 | Model Quality Gates and Manifest | `--phase quality`; writes `mlops_manifest.json` |
| 11 | Package Versioned Release | `scripts/package_release.py` |
| 12 | Build Immutable Container | Builds `deploy/Dockerfile` and pushes it to GHCR |
| 13 | Deploy to Staging | Render staging plus a Vercel preview; `post_deploy_smoke.py` |
| 14 | Approve Production Release | A human clicks approve |
| 15 | Deploy and Verify Production | `monitor_release.py`; rolls back automatically on failure |

A `BOOTSTRAP_ONLY` parameter builds and pushes the image without deploying.

### 5.3 Deployment history

| Date | Change |
|---|---|
| 19 Oct | First `render.yaml`: free Render web service for the API |
| 29 Oct | "Free deployment" cleanup: heavy YOLO models removed; admin bootstrap (`ensure_admin`) |
| 3 Nov | Neon PostgreSQL configured |
| 1 Dec | GitHub Actions `ci-cd.yml` deploys to Render and Vercel only after checks pass; Render auto-deploy turned off |
| 4 Dec | Docker image on GHCR; `render.yaml` has **image-backed** staging, production and v2 services; Jenkins drives CD |

---

## 6. Work in progress (not yet committed) and key lessons

### 6.1 Fraud model v2 (uncommitted as of 7 Dec)

Fraud v2 is a **two-stage** LightGBM model:

- **`early`** is scored days after the report. It adds network signals counted from *earlier claims only*:
  - repeat attorneys, repair shops, third-party VINs, claimants, phones and addresses;
  - repair-shop age and labour rate;
  - shared households.
- **`documents`** is scored after appraisal and medical bills. It adds estimate lines (supplements, replace share, labour hours, damage zones) and medical-bill patterns (chiro/PT share, MRI, number of providers, treatment span).

The new pieces:

| Area | Files |
|---|---|
| Code | `common/fraud_features_v2.py`, `assessments/fraud_input_v2.py`, `ml/lumora/train_fraud_model_v2.py` |
| Database | Migration `0010_fraud_v2_inputs` adds `ServiceProvider`, `ClaimParty` (stores only hashed phone and address keys), `EstimateLine` and `MedicalBill` |
| Fallback | If v2 fails, the app falls back to v1 |
| Gate | Each stage must reach AUC ≥ 0.70 and beat both the rules and v1 at SIU capacity |

| Model | ROC-AUC | Precision @1.6% | Fraud $ found |
|---|---|---|---|
| Rules | 0.61 | 21% | 9% |
| v1 | 0.89 | 78% | 38% |
| v2 early | 0.91 | 99.5% | 36% |
| v2 documents | 0.98 | 100% | 31% |

Caveats:
- Near-perfect precision reflects **synthetic** data.
- v2 finds fewer fraud *dollars* than v1 because it fills the review slots with cheap ring claims.
- Drift monitoring still watches only v1 inputs.

There is also a **CORS fix**. The browser blocked claim submission because the `Idempotency-Key` header was not allowed. `settings.py` now allows it, and `apps/claims/test_cors.py` tests this.

### 6.2 Key lessons from the history

1. **Data drives everything.** The project moved from Kaggle samples to India synthetic data to a full US synthetic insurer (Lumora). Each move forced the models, features, UI currency and policy rules to change together.
2. **Training and serving must share code.** Shared feature builders were introduced on 1 Dec so a model sees exactly the same features in the app as in training.
3. **Measure against a baseline at real capacity.** Fraud models are judged by precision when the SIU can review only 1.6% of claims, compared with simple rules. Accuracy alone is not the test.
4. **Gates before promotion.** Both ML (quality gate + manifest) and RL (must match the heuristic on all 4 metrics) refuse to promote a model just because training finished.
5. **AI advises, humans decide.** The triage score is not a fraud verdict, RL routing is advisory only, and settlements need maker-checker approval.
6. **Heavy assets cost money.** The YOLOv8 vision models were removed so the app could run on free hosting.
7. **Security matured late.** Ownership checks came on 14 Oct and the audit log on 16 Nov. Secrets cleanup, encryption and token hardening came on 2 Dec, after `.env.neon` had been committed on 3 Nov. Its password must be rotated.

### 6.3 Where to read more

| File | Topic |
|---|---|
| `docs/PROJECT_REFERENCE.md` | Overall reference |
| `docs/DATASETS.md`, `backend/data/us/README.md` | Data |
| `backend/ml/lumora/README.md` | US models, including v2 |
| `backend/rl/README.md`, `backend/rl/reports/algorithm_comparison.md` | RL |
| `docs/MLOPS_PIPELINE.md` | MLOps |
| `docs/US_MIGRATION_PLAN.md`, `docs/US_POLICY_SPEC.md`, `docs/TRIAGE_SCORE_ROLLOUT.md` | US migration |
| `docs/DEPLOYMENT.md`, `Jenkinsfile`, `render.yaml`, `deploy/` | Deployment |
| `ml-learning/` | 6 weekly learning notebooks for ML fundamentals |

*To regenerate the raw commit list:* `git log --reverse --date=short --format="%h %ad %an %s"`
