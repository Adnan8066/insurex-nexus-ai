# InsureX Nexus AI: Interview and Review Prep

Every question someone is likely to ask about this project, with an answer grounded in the actual code. Read section 0 first: if you can say that pitch fluently, everything else is detail.

How to use it: cover the answer, say yours out loud, then compare. Where an answer names a file, open it once so you can talk about it confidently.

---

## 0. The 60-second pitch (memorize this)

> InsureX Nexus AI is a full-stack, AI-assisted motor insurance platform covering the whole policy-to-claim lifecycle: quoting and binding policies, vehicle records, first notice of loss (FNOL), claim triage, fraud investigation and settlement.
>
> The frontend is a React 18 + Vite + Tailwind SPA on Vercel. The backend is Django 5 + Django REST Framework with JWT auth on Render, with PostgreSQL in production and Celery + Redis for background work.
>
> On the AI side, LightGBM and scikit-learn models estimate repair cost, rank claims for fraud review and estimate total-loss probability. A PPO reinforcement-learning model recommends which adjuster should take a claim. Every AI output is advisory: a human makes the decision.
>
> I also built the MLOps pipeline: Jenkins generates a deterministic synthetic US dataset, validates it, trains the models, runs quality gates against baselines, and writes a manifest of SHA-256 fingerprints. In production the app only serves models whose fingerprints are in that manifest. A weekly job monitors input drift and outcome accuracy.

---

## 1. Project overview questions

**Q: What problem does this solve?**
Claim handling is slow and manual. Adjusters don't know which claims to look at first, repair estimates vary, and fraud is caught late. InsureX gives staff an estimate, a review-priority score and an explanation the moment a claim arrives, and routes the work. Customers get self-service quoting, FNOL and claim tracking.

**Q: Who are the users?**
Four roles (`accounts.Role`): `customer`, `employee`, `investigator` and `admin`. Each has its own dashboard, its own data scope and its own permissions.

**Q: Walk me through the end-to-end flow.**
Customer registers → adds a vehicle → gets a quote (`POST /policies/quote/`) → an employee binds it (`bind-quote/`) → the policy is active → the customer files a claim (4-step wizard) → the claim gets a complexity score and is saved → Celery scores it asynchronously (repair cost, triage score, total loss) → a FraudAlert is raised if the score is ≥ 30 → an RL routing recommendation is made → an employee reviews it, and assigns an investigator if needed → the investigator records an outcome → the employee approves or rejects → a settlement is calculated and paid → the claim is closed.

**Q: What was your role? What did you personally build?**
Be ready to say concretely: the Django apps, the React pages, the ML training and serving, the MLOps gates, the security hardening and the CI/CD. Pick 2–3 pieces you're proudest of and know them deeply. Good candidates are the model-approval manifest, the triage score design, the maker-checker settlements and the fail-safe async scoring.

**Q: Is it production-ready?**
Answer honestly. It's a demonstration platform. Rating figures are partly placeholders, the training data is synthetic (Lumora) or public benchmark data, and Celery on Render is configured but switched off because it's a paid service. The engineering practices (security, gates, tests, CI/CD) are production-grade.

**Q: Why the move from India to the US?**
The target clients are US carriers. `docs/US_MIGRATION_PLAN.md` describes the phases: US rating, coverages (liability, collision, comprehensive, UM, MedPay, PIP), Lumora data, and replacing India-specific logic (IDV, NCB, GST, FIR, INR formatting). Some code is still India-specific, and you should say so if asked.

---

## 2. Architecture and design decisions

**Q: Draw the architecture.**
```
React SPA (Vercel) --HTTPS + JWT--> Django/DRF API (Render, gunicorn)
                                     ├── PostgreSQL (SQLite in dev)
                                     ├── Redis + Celery worker/beat (async scoring, daily/weekly jobs)
                                     ├── ML artifacts (backend/ml/models/*.joblib, manifest-gated)
                                     ├── RL artifact (backend/rl/models/claim_routing_ppo.zip)
                                     └── S3-compatible storage for uploads (optional)
```

**Q: Why Django + DRF rather than Node/Express or FastAPI?**
- The ML stack is Python, so models load in-process with no extra service.
- Django gives you the ORM, migrations, admin, auth and security middleware for free.
- DRF gives serializers, viewsets, permissions, throttling and filtering.
- drf-spectacular generates the OpenAPI docs.
- FastAPI would be faster for pure inference, but this is a CRUD-heavy business app with many models and relations, which is where Django shines.

**Q: Why a monolith and not microservices?**
One team, one deploy, shared transactions across policy, claim and settlement. ML inference is in-process. If inference load grew, the first split would be a separate model-serving service. The `ml_service.py` boundary already makes that easy.

**Q: Why React SPA + separate API instead of Django templates?**
A rich interactive UI (wizards, dashboards, charts, polling), independent deploys, and the API is reusable by other clients such as mobile apps or partner integrations.

**Q: How is the backend organized?**
There is one Django app per domain: `accounts`, `customers`, `policies`, `vehicles`, `claims`, `assessments`, `investigations`, `settlements`, `auditlog`, `notifications` and `analytics`. Cross-cutting code lives in `common/`: permissions, the exception handler, request-ID middleware, uploads, encryption, risk bands and monitoring. Business logic lives in services and modules (`policies/services/rating.py`, `settlements/services/payout.py`, `claims/workflow.py`), not in views.

**Q: How do the frontend and backend talk?**
Over REST/JSON under `/api/v1/`. Errors come back in a single envelope: `{success:false, error:{code, message, details, request_id}}` (`common/exceptions.py`). On the frontend there's one axios service module per backend area (`frontend/src/services/`).

**Q: Why API versioning (`/api/v1/`)?**
So breaking changes can ship as `/v2/` without breaking existing clients.

---

## 3. Backend (Django / DRF) deep dive

**Q: What's the difference between a ViewSet, an APIView and `@api_view`?**
A ViewSet groups CRUD actions and is wired up by a router. `@action` adds custom endpoints such as `/{id}/update-status/`. An APIView is class-based, with one method per HTTP verb. `@api_view` is for plain function views. The project uses all three: ViewSets for resources, function views for the AI endpoints.

**Q: What does a serializer do?**
It validates input, converts model instances to and from JSON, and handles field-level permissions. Example: customers can't set `credit_score` or `risk_rating`, and model outputs (`fraud_risk_score`, `ai_assessment`) are stripped for customers.

**Q: How do you stop a customer seeing another customer's claim?**
Two layers:
1. **Queryset scoping:** `get_queryset()` filters by role. Customers see only their own records; investigators see only claims assigned to them.
2. **Object permissions:** `IsOwnerOrAdmin`.

A record outside your scope returns 404, not 403, so its existence isn't leaked.

**Q: Explain the claim status workflow.**
It lives in `claims/workflow.py` `check_transition`:
- Only employees and admins may approve or reject (otherwise 403).
- A claim can't be approved straight from `submitted` or `investigation` (409).
- A high-risk claim (score > 65) needs a completed Investigation before approval (409).

Every change writes `ClaimStatusHistory` and `ClaimTimeline` entries and notifies the customer.

**Q: Why 409 Conflict and not 400?**
400 means the request is malformed. 409 means the request is valid but conflicts with the current state of the resource, such as an illegal state transition or a duplicate.

**Q: How is the premium calculated?**
In `policies/services/rating.py`:
```
base = coverage_limit × 0.025
risk_loading = base × risk_score/100
deductible_credit = (base + risk_loading) × min(deductible/limit, 1) × 0.20
premium = max(0.01, base + risk_loading − deductible_credit)
```
It uses `Decimal` with half-up rounding. US rating tables are in `config/us_rating.py`.

**Q: Why `Decimal` and not float for money?**
Floats can't represent 0.1 exactly, so rounding errors accumulate. Money always uses `DecimalField` and `Decimal`.

**Q: How is the settlement payout calculated?**
In `settlements/services/payout.py`:
- **India:** `payout = max(0, repair_cost − deductible − depreciation)`, where depreciation is 5% per year of vehicle age, capped at 80%, and waived with the zero-depreciation add-on.
- **US:** cost, or actual cash value (ACV) for a total loss, minus the applicable coverage deductible.

**Q: What controls protect settlements (money)?**
- Staff only.
- **Maker-checker:** the person who created a settlement can't approve it.
- **Approval limits:** each approver has a maximum amount.
- No edits after approval, and no deletes.
- `select_for_update()` row locks on approve, pay and complete, which prevents double payment from concurrent requests.
- Every action is audit-logged.

**Q: What is `select_for_update` and why use it?**
It takes a database row lock inside a transaction. Without it, two concurrent "pay" requests could both read `status=approved` and both pay.

**Q: How are migrations handled? Why are there merge migrations?**
Parallel branches each added a migration with the same number (`0007_…`, `0008_…`), so Django needed `00xx_merge_…` migrations to reconcile the graph. Data migrations (e.g. `0004_encrypt_personal_data`) encrypt existing rows.

**Q: How do you avoid N+1 queries?**
`select_related` for foreign keys (claim → customer, policy, vehicle) and `prefetch_related` for reverse and many-to-many relations (documents, timeline). Be ready to explain N+1 itself: a list of 20 claims that each lazily load their customer fires 21 queries instead of 1.

**Q: Pagination, filtering, search?**
`PageNumberPagination` with 20 per page, plus `DjangoFilterBackend`, `SearchFilter` and `OrderingFilter`. Bad query parameters return 400 (`common/params.py`). The frontend fetches every page where it needs complete counts.

**Q: How are file uploads handled safely?**
`common/uploads.py`:
- 25 MB limit.
- Extension allow-list.
- **Magic-byte check**, so the file content must match its extension.
- `PIL.verify()` for images.
- Stored under random `uuid4` filenames.
- Served only through **short-lived signed links**, never public URLs.

Optional S3-compatible storage is available because Render's disk is ephemeral.

**Q: What is the request-ID middleware for?**
`common/middleware.py` accepts or generates an `X-Request-ID`, puts it in the logs and echoes it in responses and error bodies. A user can report the ID and you can trace it in the logs.

**Q: What does the audit log record?**
`apps/auditlog`: changes to policies, claims, investigations and settlements, plus deletes, sign-ins, role changes, payments, assessments and documents. It records the JWT actor and is written through signals plus a request context.

---

## 4. Authentication and security (asked a lot)

**Q: How does authentication work?**
JWT via `djangorestframework-simplejwt`. Access tokens last 60 minutes; refresh tokens last 7 days, with **rotation and blacklist**, so each refresh issues a new refresh token and blacklists the old one. Staff sign in with email and password. **Customers sign in with a one-time 6-digit code** sent by email (`accounts/login_codes.py`), which has a TTL of 10 minutes and allows 5 attempts.

**Q: Why JWT rather than sessions?**
JWT is stateless and works across domains (Vercel → Render) without cookie or CSRF complexity, and it suits mobile clients. The downside is that you can't easily revoke an access token, which is why it's short-lived and refresh tokens use a blacklist.

**Q: Where are tokens stored on the frontend, and what are the risks?**
In `localStorage`. The risk is that an XSS bug could steal them. Mitigations: React escapes output by default, there's no `dangerouslySetInnerHTML` of user data, tokens are short-lived and refresh tokens rotate. The stronger alternative is httpOnly, Secure, SameSite cookies for the refresh token. Mention that as a known trade-off and a future improvement.

**Q: How does the frontend refresh tokens?**
An axios interceptor catches a 401, calls `/auth/token/refresh/` **once even when many requests fail in parallel** (a single shared refresh promise), stores the new rotated refresh token and retries the requests. If the refresh fails, the user is logged out. Logout also revokes the refresh token on the server.

**Q: What brute-force protection exists?**
- DRF scoped throttles: login 10/min, password reset 5/hour, register 20/hour, sign-in code 10/hour per IP.
- **Per-account lockout** after N failures, keyed by a SHA-256 of the email in a shared cache (`accounts/security.py`).
- The real client IP comes from `X-Forwarded-For`, trusting only `NUM_PROXIES` hops, so attackers can't spoof their IP to dodge throttles.

**Q: How are password resets secured?**
The token is emailed and stored only as a **SHA-256 hash**, and it's valid for 1 hour. The reply is always generic, so it doesn't reveal whether an account exists. All sessions are revoked after a password change or reset (`revoke_all_sessions` blacklists every outstanding refresh token).

**Q: How is sensitive data protected at rest?**
Field-level encryption (`common/encryption.py`) for driver's licence numbers and bank details. It uses Fernet (AES-128-CBC + HMAC-SHA256) with an `enc1:` prefix, and `MultiFernet` with comma-separated keys allows **key rotation**. The trade-off is that encrypted fields can't be searched or sorted.

**Q: Production hardening?**
- `DEBUG` is off by default (fail closed), and a `SECRET_KEY` is required.
- SSL redirect, HSTS for 1 year, secure cookies, `X-Frame-Options: DENY`, nosniff, `Referrer-Policy: same-origin`.
- CORS allows only the frontend origin.
- 500 errors show a generic message.

**Q: Did you have any security incidents or findings?**
Yes, a real one worth mentioning: a `.env.neon` file containing a database password was tracked in git. The fix was to stop tracking it, ignore `.env.*` except the examples, and **rotate the password**. Removing a secret from the latest commit isn't enough because it stays in git history, so rotation is the real fix. Interviewers like hearing this lesson.

**Q: OWASP Top 10: how does the project address them?**
- **Broken access control:** queryset scoping and permissions.
- **Injection:** the ORM uses parameterized queries.
- **Cryptographic failures:** field encryption and HTTPS.
- **Security misconfiguration:** fail-closed settings.
- **Identification and authentication failures:** lockout, throttles, OTP, token rotation.
- **Insecure file upload:** magic bytes and signed links.
- **Logging and monitoring:** audit log and request IDs.

---

## 5. Database and data modeling

**Q: Explain the main entities and relationships.**
- User 1–1 Customer.
- Customer 1–N Vehicles and 1–N Policies.
- Policy → Vehicle.
- Claim → Customer, Policy and Vehicle.
- Claim 1–1 ClaimAssessment, 1–1 Investigation, 1–1 FraudAlert, and 1–N Documents, StatusHistory, Timeline and Notes.
- Settlement → Claim, with 1–N Payments and Timeline entries.
- PolicyApplication (the quote) → bound Policy.
- PolicyEndorsement holds mid-term changes, with before and after snapshots.

**Q: Why store `ai_assessment` and `coverage` as JSON fields?**
Their shape varies by model or product and changes often. JSON avoids a migration for every new model output. The trade-off is weaker querying and no schema enforcement. Fields that need querying, such as `fraud_risk_score` and `total_loss_probability`, are real columns.

**Q: How is validation enforced?**
Serializer validation:
- The policy and vehicle must belong to the same customer.
- The incident date must fall inside the policy term and not in the future.
- `claim_amount > 0`.
- VIN regex `^[A-HJ-NPR-Z0-9]{17}$` (no I, O or Q), and the VIN can't be changed after creation.

Uniqueness is enforced at the database level.

**Q: SQLite in dev, Postgres in prod: any issues?**
Behaviour can differ (locking, `select_for_update` being a no-op on SQLite, case sensitivity, JSON operators). CI runs tests on Django's test DB, so the ideal is to run CI on Postgres as well.

**Q: Why human-readable IDs like `CLM-XXXXXXXX`?**
They're friendly for customers and support. The primary key is still the internal ID.

**Q: How would you index this?**
Status plus created date on claims, `customer_id` foreign keys, `assigned_investigator`, policy end date (for the expiry jobs), and the audit log's (entity, id). Some already exist (see the auditlog index migration).

---

## 6. Frontend (React)

**Q: Explain the frontend structure.**
`main.jsx` → `BrowserRouter` → `AuthProvider` → `App` (`ToastProvider`) → `AppRoutes`. Every page is lazy-loaded (`React.lazy` + `Suspense`), which means code splitting and a faster first load. The rest of the code is split into `services/` (API), `context/` (auth), `hooks/` (`usePolling`), `components/ui` (Button, Modal, Toast, Skeleton, ErrorBoundary), `pages/` per area, and `routes/` (guards).

**Q: How does route protection work?**
Route guards check authentication and role (`AppRoutes.jsx`), and the navbar hides menus by role. Emphasize that **the frontend guard is UX only; the backend enforces security.**

**Q: State management: why Context and no Redux?**
The global state is small (auth user, toasts). Server data is fetched per page. Redux would be overkill. If the app grew, TanStack Query would be the next step for caching and deduplicating server state.

**Q: How do notifications update?**
The `usePolling` hook polls the unread count every 30 seconds. The alternative is WebSockets via Django Channels, which is more real-time but needs more infrastructure. Polling is simple and enough for this use.

**Q: How does the claim wizard handle uploads?**
It creates the claim first, then uploads files with `Promise.allSettled`, so one failed upload doesn't lose the claim and the user sees which files failed.

**Q: How do you handle errors in the UI?**
`formatApiError` turns any backend or network error into readable text. An `ErrorBoundary` catches render crashes. Toasts show feedback, and skeletons show loading state.

**Q: Performance optimizations?**
Lazy routes, Vite build and tree-shaking, memoization where lists are heavy, and paginated tables.

**Q: Styling and dark mode?**
Tailwind plus CSS-variable design tokens in `index.css`. Dark mode is class-based and persisted in `localStorage.theme`.

**Q: Testing?**
Vitest + Testing Library: `Login.test.jsx`, `ClaimDetails.test.jsx`, `AppRoutes.test.jsx`, `api.test.js` and `usePolling.test.jsx`. These run in GitHub Actions CI.

**Q: Explain these React fundamentals** (be ready for any of them): the virtual DOM and reconciliation, why keys matter in lists, `useEffect` dependencies and cleanup (polling must clear its interval), `useMemo` versus `useCallback`, controlled and uncontrolled inputs, prop drilling versus Context, StrictMode's double-invoking of effects in development, and why React escapes output (XSS).

---

## 7. Machine learning (expect deep questions)

**Q: Which models are there, and what does each do?**

| Model | Algorithm | Purpose |
|---|---|---|
| `lumora_fraud` (US, live) | LightGBM classifier | Fraud review priority; top 1.6% of scores → high band |
| `lumora_repair_cost` (US, live) | LightGBM regressor on `log1p(cost)` + quantile models (10th and 90th percentiles) | Repair estimate with a range |
| `fraud_risk`, `repair_cost`, `total_loss` | RandomForest (250 trees, depth 12) | Fallback models trained on the public insurance_claims data |
| `fraud_oracle_fraud` | LightGBM + sigmoid `CalibratedClassifierCV` | Benchmark on the Fraud Oracle dataset |

**Q: Why LightGBM / tree models and not deep learning?**
The data is tabular, with mixed numeric and categorical features. Gradient-boosted trees beat neural networks on tabular data in most benchmarks, train in seconds, need little preprocessing, handle missing values, and give feature importances that help explainability, which regulators care about.

**Q: How did you handle class imbalance?** (Fraud is about 6–7% of claims.)
- `class_weight='balanced_subsample'` and `scale_pos_weight`.
- Judging the model by **PR-AUC and recall**, not accuracy.
- **Choosing the threshold on a validation set** rather than using 0.5.
- **Capacity-based thresholds:** the high band is the top 1.6% of scores, which matches what the investigation unit (SIU) can actually review.

**Q: Why is accuracy a bad metric here?**
A model that says "never fraud" scores 93% accuracy and catches nothing. Use precision, recall, F1, PR-AUC, and precision at capacity.

**Q: What are the Lumora fraud results?**
On a test set of 37K claims (7% fraud):
- ROC-AUC **0.89**, PR-AUC **0.47**.
- At SIU capacity (the top 592 claims): precision **78%**, finding **38% of fraud dollars**.
- The rule-based red flags alone at the same capacity: 21% precision and 9% of dollars.

**The model is about 3.7× more precise than the rules.** This is a great number to quote.

**Q: What are the repair-cost results?**
MAE about $1,816 against $1,930 for a median-by-cause-and-segment baseline. R² 0.50 against 0.42. The 10th–90th percentile range covers 75% of actual costs. It's trained on `log1p` because costs are right-skewed, and a **smearing factor (1.147)** corrects the bias when converting back from log space. Fraud claims are left out of training so they don't inflate estimates.

**Q: What is the Triage Priority Score? Why not call it a fraud score?**
It's the model score combined with rule-based red flags (`triage_heuristic_v1.json`: repeat vehicle +25, claimed amount over the vehicle price +25, new policy +20, theft without a police report +20, and so on), capped at 99. It means "review first", **not** "this is fraud". Only an investigator's recorded outcome (`fraud_outcome`) is a fraud finding. Customers never see a score. This matters for fairness and legal reasons: you can't deny a claim on a model score.

**Q: How do you avoid data leakage?**
- The total-loss model excludes `incident_severity`, because it nearly *is* the label.
- Time-based or held-out test splits.
- The threshold is chosen on validation, and the test set is used once.
- Preprocessing sits *inside* the pipeline, so scalers are fit only on training data.
- `ground_truth/` from Lumora is never loaded into the app database.
- The score cut-offs use quantiles of scores, not labels.

**Q: What's inside the saved model (`.joblib`)?**
A scikit-learn Pipeline: imputers + StandardScaler + OneHotEncoder(handle_unknown='ignore') + the estimator. The Lumora artifacts are dictionaries holding `model`, `features`, `score_scale` and a reference profile. Saving preprocessing together with the model prevents training/serving skew.

**Q: How do live claims get turned into model features?**
- `apps/assessments/fraud_input.py` and `common/fraud_features.py` build Lumora features: claimed amount compared with MSRP, report lag in hours, days from policy bind to loss, attorney involvement, odometer compared with the declared value, and so on.
- `repair_input.py` builds repair features.
- For the older models, `claim_model_input` maps app fields to the dataset schema (collision → "Multi-vehicle Collision", and so on).

**Q: How does serving work?**
`ml_service.py` lazily loads models, reloads them when the file changes, and forces `n_jobs=1` inside the web process. It tries the Lumora model first and falls back to the older models. It raises `MLModelUnavailable` → HTTP 503. In production it **refuses any model whose SHA-256 isn't in the manifest**.

**Q: How are predictions explained?**
`apps/assessments/explain.py` writes plain-language reasons: for example, a score of 72/100 mainly because of X, with fraud reasons ranked by points and labelled by source (claim history, photos or model). Repair estimates show labour + parts. Global feature importances come from the explainability CI phase. The frontend shows this in "Why these scores".

**Q: Why is the model advisory only?**
Insurance regulation (fair claims practices), model error, and bias risk. A human must decide. The system makes the decision easier and prioritizes work; it doesn't decide.

**Q: What are the weaknesses of the ML?**
The data is synthetic or public benchmark data, not real insurer outcomes. Lumora's fraud labels come from ground truth, which no real insurer has: real labels are investigator outcomes, which are biased because only flagged claims get investigated. That's **selection bias** (the README mentions training on investigator outcomes only). Know this point well; it's a sign of maturity.

---

## 8. MLOps

**Q: Describe your ML pipeline.**
The Jenkins stages are:
1. Generate a deterministic US sample (fixed seed).
2. Validate the training data: columns, row counts, labels, missing values, SHA-256 hashes.
3. Run a data-shift diagnostic (PSI).
4. Train the models.
5. Train the US Lumora models on a 300K-term book.
6. Run the quality gates and write the manifest.
7. Archive and fingerprint the artifacts.

**Q: What are the quality gates?**
From `model_quality_gate.json`:
- All artifacts present.
- ROC-AUC ≥ 0.5 for the classifiers, and ≥ 0.7 for Lumora fraud.
- Fraud recall ≥ 0.75 and precision above prevalence.
- **Lumora fraud beats the rules at SIU capacity.**
- **Repair cost beats the median baseline.**
- The 10–90 range coverage is between 0.6 and 0.95.
- The Lumora feature sets match what the app sends.

**Q: How do you make sure only approved models run in production?**
`mlops_manifest.json` lists `approved_models` with their SHA-256 values, plus the git revision, Python version, requirements hash and dataset hashes. With `ML_REQUIRE_APPROVED_MODELS` (on unless DEBUG), `ml_service` hashes each file and refuses to serve anything that isn't listed. That gives **provenance and tamper-resistance**.

**Q: How do you monitor models in production?**
`apps/assessments/monitoring.py`, run weekly by Celery Beat or `manage.py monitor_models`, checks:
- **Input drift:** PSI of every feature against the training reference profile (decile bins).
- **Alert rate:** the share of claims in the high band compared with the planned 1.6%. It flags retraining if the rate is more than 3× or less than ⅓ of the plan.
- **Outcome accuracy:** precision of high-band scores against investigator outcomes, and repair MAE against approved settlements.

Results are stored in `ModelPerformance`, and minimum sample sizes apply (30 claims, 20 outcomes).

**Q: What is PSI?**
The Population Stability Index:
```
PSI = Σ (actual% − expected%) × ln(actual% / expected%)
```
computed over bins. As a rule of thumb, below 0.1 is stable, 0.1–0.25 is a moderate shift and above 0.25 is a large shift.

**Q: Reproducibility?**
A fixed generator seed, `PYTHONHASHSEED`, pinned requirements (e.g. `lightgbm==4.7.0`, `scikit-learn==1.9.1`), dataset hashes in the manifest, and models trained in the same environment that serves them. A pickle from one scikit-learn version may not load in another.

**Q: What's missing in your MLOps?**
A model registry (MLflow), automatic promotion and deployment, canary or shadow deployments, and feature stores. Retraining on real investigator labels needs real data. Name these yourself before you're asked.

---

## 9. Reinforcement learning (claim routing)

**Q: What does the RL do?**
It recommends which adjuster should take a new claim: the one that balances wait time and workload and has the required skill tier.

**Q: Describe the environment** (`rl/environment.py`, a Gymnasium env).
- **Observation:** 43 floats, made of the claim's [complexity, severity, difficulty] plus [queue, workload, skill_ok, available] for each of 10 agent slots.
- **Action:** the index of the agent to assign.
- **Reward:** `1 − 10·wait/55 − 2·std(workloads)/100 − 8 if skill mismatch`.
- **Episode:** 100 steps. Team size and absences are randomized.

**Q: Why PPO?**
It's stable, on-policy, works with discrete actions, and is the standard default in Stable-Baselines3.

**Q: How was it trained?**
**Behaviour cloning** on expert transitions (the least-workload heuristic) for 100 epochs to warm-start the actor and critic, then PPO fine-tuning. Agent slots are shuffled so it doesn't learn slot positions.

**Q: How do you know it's good enough?**
An **evaluation gate**: PPO must match or beat the least-workload heuristic on reward, wait, workload std and mismatch rate across many held-out seeds, and the gate is tied to the model's fingerprint. Earlier versions **failed** the gate, so it stayed disabled. The current shipped model passes. Being able to say "my RL initially lost to a simple heuristic, so I gated it" shows good judgement.

**Q: What happens if the model isn't qualified?**
The advisory endpoint falls back to the least-busy rule (`routing_mode: rule_fallback`). Auto-assignment is fail-closed: claims wait and admins are notified. Responses always say `advisory_only: true` and `requires_human_review: true`, and reviews carry a signed 24-hour review token.

**Q: Is RL overkill here?**
Honest answer: for this simulator a heuristic is nearly as good. RL pays off when the dynamics are complex (many skills, SLAs, priorities). The value of this part is the safe framework (simulator, gate, fallback, human feedback loop) that's ready for real data.

---

## 10. Background jobs (Celery + Redis)

**Q: What runs in the background?**
- `score_claim_async` for each new claim.
- Daily `check_policy_expirations` and `send_renewal_reminders`.
- Weekly model monitoring.

The scheduled jobs run through Celery Beat.

**Q: Why score asynchronously?**
So FNOL responds fast even if inference is slow, and the user isn't blocked by the models.

**Q: What if Redis is down?**
It **falls back to scoring inside the request**, so a queue outage never stops a claim being saved. Scoring failures are logged and never block the claim. `CELERY_TASK_ALWAYS_EAGER` runs tasks in-process for development and tests.

**Q: How do you make tasks safe to retry?**
Idempotency: re-scoring overwrites the same `ClaimAssessment` (1–1 with the claim), and an existing FraudAlert keeps its status, investigator and notes. Reminder jobs should record what they've already sent.

**Q: Why `--pool=solo` on Windows?**
Celery's prefork pool doesn't work on Windows.

---

## 11. Testing

**Q: What's tested?**
Backend Django tests per app:
- Workflow transitions and the high-risk approval guard.
- Data-leak prevention (customers can't see scores).
- Upload validation, throttles and lockout.
- Encryption, fraud rules and explainability.
- Model approval (an unapproved hash is refused).
- RL advisory, rating, the load_demo command, and the Lumora import.

There are also pytest RL tests (`check_env`, the reward penalty, recommendation ranking) and Vitest frontend tests.

**Q: How do you test ML code?**
Unit-test the feature builders and rules, use the quality gates as "tests" for model metrics, test that serving refuses unapproved artifacts, and test that failures degrade gracefully.

**Q: Unit vs integration vs E2E?**
Mostly unit and API integration tests (DRF test client). No E2E tests yet; Playwright would be the next step.

---

## 12. CI/CD and deployment

**Q: Describe CI/CD.**
- **GitHub Actions** (`.github/workflows/ci-cd.yml`): on every push and PR, the frontend runs `npm ci`, lint, test, build and `npm audit`; the backend runs check, the OpenAPI validation and the tests. On `main`, if everything passes, it triggers the Render deploy hook and deploys to Vercel. `concurrency` cancels outdated runs.
- **Jenkins:** the full ML pipeline (data → train → gates → manifest → archive).

**Q: Why both Jenkins and GitHub Actions?**
Actions handles fast app CI and CD. Jenkins handles the heavy, long-running ML training on a machine with enough memory and data. Separating them keeps PR builds fast.

**Q: How is it deployed?**
- **Render:** gunicorn, `render.yaml` blueprint, build = pip + collectstatic + migrate, health check `/api/health/`, WhiteNoise for static files.
- **Vercel:** SPA rewrites to `index.html`, `VITE_API_BASE_URL` pointing to Render.

**Q: Deployment issues you dealt with?**
- Render's free tier has an ephemeral filesystem, so uploads need S3.
- Free instances cold-start.
- Celery/Redis need paid services, so they're off and scoring runs in-request.
- CORS between Vercel and Render.
- `NUM_PROXIES=1` behind Render's load balancer.

**Q: How do you handle secrets?**
Environment variables and GitHub Secrets (`RENDER_DEPLOY_HOOK_URL`, `VERCEL_TOKEN`), `.env` files are git-ignored, and keys are rotated if one leaks.

**Q: How would you roll back a bad deploy?**
Redeploy the previous commit in Render or Vercel. Model rollback means restoring the previous artifact files and their manifest entries (`models_us_backup/` exists for this). Database migrations need to be backward compatible.

---

## 13. Scalability and performance (system design follow-ups)

**Q: How would this scale to 1M claims a day?**
- Horizontal gunicorn workers behind a load balancer (the app is stateless thanks to JWT).
- Postgres read replicas, indexes, connection pooling (PgBouncer).
- Celery with autoscaled workers for scoring, and a separate model-serving service if inference dominates.
- Redis cache for dashboards and analytics.
- Precomputed analytics snapshots (the `AnalyticsSnapshot` model exists).
- Uploads in S3 behind a CDN.
- Partition or archive old claims and audit logs.

**Q: What's the bottleneck today?**
Synchronous in-request scoring on Render (no worker), and analytics aggregations computed per request.

**Q: How would you make notifications real-time?**
Django Channels + Redis WebSockets, or server-sent events (SSE).

**Q: How would you add email/SMS delivery?**
A Celery task per channel that checks `NotificationPreference` (stored today but not yet read), using a provider such as SES or Twilio, with retries and backoff.

---

## 14. Honest weaknesses and "what would you improve?" (always asked)

Have 4–5 ready, each with its fix:
1. **Synthetic and benchmark data:** retrain on real investigator outcomes, and correct for selection bias.
2. **Tokens in `localStorage`:** move the refresh token to an httpOnly cookie.
3. **No model registry or automatic promotion:** MLflow registry, shadow deployment, then canary.
4. **US migration incomplete:** some India-specific logic remains (IDV, NCB, INR formatting in places).
5. **Celery off in production:** paid Redis and a worker.
6. **No E2E tests, and CI tests on SQLite rather than Postgres.**
7. **Single-vehicle policy foreign key:** US policies cover several vehicles (Lumora mapping gap, Phase 6).
8. **The "multi-agent decision pipeline" is rule-based Python, not LLM agents.** Be upfront if someone assumes otherwise.

---

## 15. Behavioural questions about this project

Answer these in STAR form: Situation, Task, Action, Result. The answers below are ready-made; put them in your own words.

**Q: Tell me about the hardest bug you fixed.**
- **Situation:** When many API calls failed at once with 401 because the access token had expired, the frontend started several token refreshes in parallel.
- **Task:** Refresh tokens rotate, so each refresh blacklists the previous token. The second refresh used an already-blacklisted token, failed, and logged the user out at random.
- **Action:** I changed the axios interceptor so that only one refresh runs at a time. Every failed request waits on the same shared refresh promise, then retries with the new token. The new rotated refresh token is saved, and logout revokes it on the server.
- **Result:** No more random logouts, and the fix has a test (`api.test.js`).

Backup stories: training crashed on Windows with a joblib/libzmq "Bad file descriptor" error after the models had trained, which I fixed by running with `JOBLIB_MULTIPROCESSING=0`. Or parallel branches each added a migration with the same number, which I resolved with merge migrations.

**Q: Tell me about a time your first approach didn't work.**
- **Situation:** The original fraud model used a threshold of 0.803.
- **Task:** I checked how many frauds it actually caught on the test set.
- **Action:** It caught 1 of 185 frauds (0.5% recall). Accuracy looked fine only because 94% of claims aren't fraud. I switched to LightGBM with calibration, then chose the threshold on a separate validation set, requiring recall ≥ 0.75 and precision above the base rate. I used the test set only once.
- **Result:** Recall rose to 77% (143 of 185 frauds caught) at a threshold of 0.10. I learned to judge imbalanced problems by recall and PR-AUC, not accuracy.

**Q: Tell me about a time you decided not to ship something.**
- **Situation:** I trained a PPO reinforcement-learning model to route claims to adjusters.
- **Task:** I needed to prove it was better than the simple "give it to the least-busy adjuster" rule.
- **Action:** I built an evaluation gate that compares both on reward, wait time, workload balance and skill mismatch across many held-out seeds. PPO lost. So I kept it disabled, made the system fall back to the rule, and kept every recommendation advisory. I then improved training with behaviour cloning from the rule and agent-slot shuffling, and tied the gate result to the model's fingerprint.
- **Result:** The current model passes the gate. A model that doesn't pass is never used, and the system still works without it.

**Q: Tell me about a security mistake and what you learned.**
- **Situation:** A `.env.neon` file containing a database password had been committed to git.
- **Action:** I stopped tracking it, changed `.gitignore` to ignore all `.env.*` files except the examples, and rotated the password.
- **Result and lesson:** Deleting a file doesn't remove it from git history, so anyone with a clone could still read the old password. Rotating the secret is the real fix. I also ran a wider security pass: account lockout, hashed reset tokens, field encryption, signed file links, and `DEBUG` off by default.

**Q: Tell me about a trade-off you made.**
Advisory AI versus automation. I could have let the model auto-reject high-scoring claims, which would save staff time. But model scores can be wrong or biased, and insurance regulation requires a fair human decision. So the score only ranks claims for review ("review first", not "fraud"), customers never see it, and only an investigator's recorded outcome counts as a fraud finding.

Other trade-offs you can mention: polling every 30 seconds versus WebSockets (simpler, and good enough), and JSON fields versus columns (flexible, but harder to query, so queried values became real columns).

**Q: What would you do differently if you started again?**
- Design for the US market from day one instead of migrating from India.
- Run CI against PostgreSQL from the start, because SQLite behaves differently (for example, `select_for_update` does nothing on SQLite).
- Keep the refresh token in an httpOnly cookie instead of `localStorage`.
- Add a model registry such as MLflow early, instead of building the manifest myself.

**Q: How did you make sure your work was correct?**
Tests for every business rule (workflow, permissions, data leaks, fraud rules, encryption, model approval), CI on every push, quality gates that compare models with simple baselines, and a demo command (`load_demo`) that builds realistic claims so I can check the whole flow by hand.

---

## 16. Fundamentals, with answers (know these cold)

### Web and HTTP

**Q: What is REST?**
An API style where everything is a resource with a URL (`/claims/12/`), and HTTP methods say what to do with it: GET reads, POST creates, PUT/PATCH updates, DELETE removes. Each request is stateless: it carries everything needed, such as the JWT.

**Q: PUT vs PATCH vs POST?**
PUT replaces the whole resource. PATCH changes only the fields you send. POST creates a resource or triggers an action (`/claims/12/assessment/`).

**Q: What is idempotency?**
Sending the same request twice has the same effect as sending it once. GET, PUT and DELETE are idempotent; POST isn't, because two POSTs create two claims. That's why payment actions need extra protection, such as row locks and status checks.

**Q: Which status codes do you use, and when?**

| Code | Meaning | Example in InsureX |
|---|---|---|
| 200 / 201 / 204 | OK / created / no content | Claim fetched / claim created / deleted |
| 400 | Bad input | Invalid query parameter, amount ≤ 0 |
| 401 | Not authenticated | Missing or expired token |
| 403 | Authenticated but not allowed | Customer tries to approve a claim |
| 404 | Not found (or outside your scope) | Another customer's claim |
| 409 | Conflicts with current state | Approving a high-risk claim with no completed investigation |
| 429 | Too many requests | Login throttle hit |
| 500 | Server bug | Unhandled exception (generic message shown) |
| 503 | Service unavailable | ML model not loaded |

**Q: 401 vs 403?**
401 means "I don't know who you are": log in, or refresh your token. 403 means "I know who you are, and you're not allowed".

**Q: What is CORS?**
A browser rule: JavaScript on one origin (the Vercel frontend) can only call another origin (the Render API) if that API allows it with `Access-Control-Allow-Origin`. For non-simple requests, such as ones with an `Authorization` header, the browser first sends an OPTIONS "preflight" request. InsureX allows only its frontend origin (`CORS_ALLOWED_ORIGINS`).

**Q: What is CSRF, and why does JWT in a header avoid it?**
In a CSRF attack, a malicious site makes your browser send a request to another site, and the browser attaches that site's cookies automatically. A JWT in the `Authorization` header is never attached automatically, so a forged request has no credentials.

**Q: What does HTTPS give you?**
Encryption (no one can read tokens in transit), integrity (no one can modify the traffic) and server authentication (the certificate proves you're talking to the real server). HSTS tells browsers to always use HTTPS for the site.

**Q: Cookies vs localStorage for tokens?**
JavaScript can read `localStorage`, so an XSS bug can steal tokens stored there. httpOnly cookies can't be read by JavaScript, but they're sent automatically, so they need CSRF protection (SameSite). InsureX uses `localStorage` with short-lived tokens; an httpOnly refresh cookie would be stronger.

### Authentication

**Q: What's inside a JWT?**
Three base64url parts: `header.payload.signature`. The header names the algorithm (HS256 here). The payload holds claims such as user ID and expiry. The signature is an HMAC of the first two parts using the server's secret key. **It's signed, not encrypted**: anyone can decode and read the payload, but no one can change it without the secret. So never put secrets in a JWT.

**Q: Why have both access and refresh tokens?**
The access token is short-lived (60 minutes) and sent with every request; if stolen, it's useful only briefly. The refresh token is long-lived (7 days), sent only to the refresh endpoint, and used to get new access tokens. A stateless JWT can't be revoked, so short access lifetimes limit the damage.

**Q: What are token rotation and blacklisting?**
Rotation: every refresh issues a new refresh token. Blacklisting: the old refresh token is recorded in the database as unusable. If an attacker steals a refresh token, it stops working once either side uses it. Logout and password changes blacklist all of a user's tokens.

**Q: Hashing vs encryption?**
Hashing is one-way: you can't get the original back, only compare. Use it for passwords (Django uses PBKDF2 with a salt by default) and reset tokens (SHA-256). Encryption is two-way with a key. Use it for data you need to read back, such as licence numbers (Fernet).

**Q: Why is a salt used in password hashing?**
A random salt per password means identical passwords produce different hashes, which defeats precomputed rainbow tables. A slow algorithm (PBKDF2, bcrypt, Argon2) makes brute force expensive.

**Q: How do one-time codes (OTP) work here?**
The server generates a random 6-digit code, emails it, and stores it with an expiry (10 minutes) and an attempt counter (5 tries). The code is checked once, then invalidated. Request throttling stops attackers spamming codes.

**Q: Throttling vs lockout?**
Throttling limits requests per IP or user per time window (protects the server and slows guessing). Lockout blocks a specific account after N failed passwords (stops someone guessing one account from many IPs). InsureX uses both.

### Django

**Q: Describe the Django/DRF request lifecycle.**
Request → middleware (security, CORS, request ID, auth) → URL router → view or viewset → authentication and permission checks → throttles → serializer validates input → ORM reads or writes the database → serializer converts the result to JSON → response → middleware on the way out.

**Q: What does the ORM give you?**
Python classes for tables, migrations for schema changes, and parameterized SQL that prevents SQL injection. Use raw SQL only for complex reports or performance, and always with parameters.

**Q: What are migrations?**
Versioned files describing schema changes, applied in order with `migrate`. Schema migrations change tables; data migrations change rows (for example, encrypting existing licence numbers). They're committed to git so every environment has the same schema.

**Q: What are signals, and what's the risk?**
Hooks that run on events such as `post_save` and `post_delete`. InsureX uses them for the audit log. The risk is hidden side effects that are hard to trace, and they don't fire for `bulk_update` or `queryset.update()`.

**Q: `select_related` vs `prefetch_related`?**
`select_related` uses a SQL JOIN for foreign keys and one-to-one relations (claim → customer): one query. `prefetch_related` runs a second query for reverse or many-to-many relations (claim → documents) and joins the results in Python. Both fix N+1 queries.

**Q: What does `transaction.atomic` do?**
Everything inside either commits together or rolls back together. Example: approving a settlement updates its status, writes a timeline entry and an audit row. If any step fails, none of them happen.

**Q: What are management commands?**
Custom `python manage.py <name>` scripts, such as `train_project_models`, `load_demo`, `monitor_models` and `assign_waiting_claims`. They're used for training, imports, backfills and scheduled jobs.

### Databases

**Q: What is normalization?**
Organizing tables so each fact is stored once: customers in one table, referenced by ID from claims, instead of copying the name into every claim. This avoids update anomalies. You denormalize deliberately for read speed (for example, copying `fraud_risk_score` onto the claim row).

**Q: How does an index work, and when does it hurt?**
Usually a B-tree that lets the database find rows in logarithmic time instead of scanning the whole table. It helps WHERE, JOIN and ORDER BY on the indexed columns. It costs disk space and slows writes, because every insert or update must also update the index.

**Q: What is ACID?**
- **Atomicity:** all or nothing.
- **Consistency:** constraints always hold.
- **Isolation:** concurrent transactions don't see each other's half-done work.
- **Durability:** committed data survives crashes.

**Q: What are isolation levels?**
Read uncommitted, read committed (the PostgreSQL default), repeatable read and serializable. Higher levels prevent more anomalies (dirty reads, non-repeatable reads, phantoms) but reduce concurrency. For critical rows, InsureX uses explicit row locks (`select_for_update`) under read committed.

**Q: What is the N+1 query problem?**
Loading a list with 1 query, then running 1 more query per item to load a related object: 20 claims means 21 queries. Fix it with `select_related` or `prefetch_related`.

**Q: What does `on_delete` do on a foreign key?**
It controls what happens to child rows when the parent is deleted. CASCADE deletes them too, PROTECT blocks the delete, SET_NULL clears the reference. For financial and audit data, prefer PROTECT or soft deletes; that's why settlements can't be deleted.

### React

**Q: What are the rules of hooks?**
Call hooks only at the top level of a component or custom hook: never inside loops, conditions or nested functions. React relies on the call order to match state to each hook.

**Q: How does `useEffect` work?**
It runs after render. The dependency array controls when it runs again: `[]` means once after mount, `[id]` means whenever `id` changes, and no array means after every render. The function it returns is the cleanup, which runs before the next effect and on unmount. `usePolling` uses cleanup to clear its interval; otherwise polling would continue after the user leaves the page.

**Q: What is the virtual DOM / reconciliation?**
React renders to a lightweight tree, compares it with the previous one ("diffing"), and applies only the changes to the real DOM.

**Q: Why do list items need keys?**
Keys tell React which item is which between renders. With a stable key (the claim ID), React updates the right row. With the array index as the key, reordering or deleting items can show stale data in the wrong row.

**Q: `useMemo` vs `useCallback`?**
`useMemo` caches a computed value (a filtered list). `useCallback` caches a function so its identity stays the same, which avoids re-rendering memoized children. Use them only when there's a measurable cost.

**Q: Context vs props vs Redux?**
Props pass data down one level at a time. Context shares data with a whole subtree without passing it through every level (used for the auth user and toasts). Redux, Zustand and TanStack Query are for larger or complex state. Server data is best handled by a query library.

**Q: Controlled vs uncontrolled inputs?**
A controlled input's value lives in React state and updates through `onChange`. That makes validation and multi-step forms (the claim wizard) easy. An uncontrolled input keeps its own value in the DOM, which you read with a ref.

**Q: What does `React.lazy` do?**
It loads a component's code only when it's first rendered, splitting the bundle so the first page loads faster. `Suspense` shows a fallback while it loads.

**Q: What does an error boundary do?**
It catches errors thrown while rendering its children and shows a fallback UI instead of a blank page. It doesn't catch errors in event handlers or async code; those need try/catch.

**Q: Why does StrictMode run effects twice in development?**
To expose effects that are missing cleanup or that have side effects. It happens only in development.

### Machine learning

**Q: Why train, validation and test sets?**
Train fits the model. Validation is used for choices such as hyperparameters and the threshold. Test is used once at the end for an honest estimate. Choosing anything on the test set makes its score optimistic.

**Q: Overfitting vs underfitting?**
Overfitting: the model memorizes the training data and does badly on new data (training score high, test score low). Underfitting: the model is too simple to capture the pattern (both scores low). Fix overfitting with more data, regularization, limited tree depth or early stopping; fix underfitting with better features or a more expressive model.

**Q: What is the bias-variance trade-off?**
Bias is error from wrong assumptions (too simple). Variance is error from sensitivity to the particular training data (too complex). Random forests reduce variance by averaging many trees; boosting reduces bias by adding trees that correct previous errors.

**Q: What is cross-validation?**
Split the data into k folds, train on k−1 and validate on the remaining one, and repeat k times. Averaging the scores gives a more stable estimate than a single split. `CalibratedClassifierCV(cv=3)` uses it internally.

**Q: Precision, recall and F1?**
Precision: of the claims flagged, how many were really fraud (TP / (TP+FP)). Recall: of all frauds, how many were flagged (TP / (TP+FN)). F1 is their harmonic mean. For fraud you want high recall, so frauds aren't missed, while keeping precision high enough that investigators don't drown in false alerts.

**Q: ROC-AUC vs PR-AUC?**
ROC-AUC is the probability that a random fraud scores higher than a random non-fraud; 0.5 is random guessing. With rare positives, ROC-AUC can look good while precision is poor. PR-AUC focuses on the positive class, and its random baseline equals the fraud rate (0.07 for Lumora). So a PR-AUC of 0.47 is about 6.7× better than random.

**Q: What is calibration?**
Making predicted probabilities match reality: of the claims scored 0.3, about 30% should really be fraud. Tree models and class weighting distort probabilities, and `CalibratedClassifierCV` (sigmoid) fixes them.

**Q: Decision tree → random forest → gradient boosting?**
A decision tree splits the data on feature thresholds; it's easy to read but overfits. A random forest trains many trees on random samples of the rows and features, then averages them (bagging), which reduces variance. Gradient boosting (LightGBM, XGBoost) adds trees one after another, each correcting the previous trees' errors; it's usually the most accurate on tabular data.

**Q: What are feature importance and SHAP?**
Feature importance is a global ranking of which features the model uses most. SHAP explains a single prediction: how much each feature pushed this claim's score up or down. SHAP would be a natural upgrade for the "Why these scores" panel.

**Q: What is data leakage?**
Information at training time that won't be available at prediction time, or that encodes the label. Example: using `incident_severity` to predict total loss, because "Total Loss" is a severity value. The model looks great offline and fails in production.

**Q: Data drift vs concept drift?**
Data drift: the input distribution changes (more young drivers, higher claim amounts); it's measured with PSI. Concept drift: the relationship between inputs and the label changes (fraudsters change tactics); it's detected by watching outcome accuracy. InsureX monitors both.

### Reinforcement learning

**Q: What are the core RL terms?**
- **Agent:** the decision-maker (the router).
- **Environment:** the world it acts in (the claim-queue simulator).
- **State/observation:** what it sees (the claim plus each adjuster's queue, workload, skill and availability).
- **Action:** the choice (which adjuster).
- **Reward:** the feedback signal (low wait, balanced workload, no skill mismatch).
- **Policy:** the mapping from state to action.
- **Episode:** one run (100 claims).

**Q: Exploration vs exploitation?**
Exploring tries new actions to learn; exploiting uses the best known action. PPO explores by sampling from its action probabilities during training and acts deterministically at recommendation time.

**Q: On-policy vs off-policy?**
On-policy methods (PPO) learn only from data collected by the current policy; they're stable but need more samples. Off-policy methods (DQN, SAC) can learn from old or other policies' data, such as logged transitions.

**Q: What is behaviour cloning?**
Supervised learning that copies an expert's actions (here, the least-workload rule). It gives PPO a sensible starting point, so it doesn't begin by routing randomly.

### DevOps

**Q: CI vs CD?**
Continuous integration: every push is automatically built and tested. Continuous delivery or deployment: code that passes is automatically released. InsureX deploys only from `main`, and only when every CI job passed.

**Q: How would you containerize this?**
- One Dockerfile for the API: a Python 3.12 slim image, install the requirements, copy the code, run `collectstatic`, start gunicorn.
- The same image runs the Celery worker and Beat with a different command.
- The frontend builds with Node, then its static files are served by nginx or a CDN.
- `docker-compose` runs the API, worker, Beat, PostgreSQL and Redis together locally.

**Q: How should secrets be managed?**
In environment variables or a secret manager, never in git. Use different secrets per environment and rotate them when they leak or when people leave.

**Q: What is a health check?**
An endpoint (`/api/health/`) that the platform calls to check the service is alive. If it fails, the platform restarts the service or stops sending it traffic.

**Q: Blue-green vs canary deployment?**
Blue-green: run the new version beside the old one and switch all traffic at once, with instant rollback. Canary: send a small percentage of traffic to the new version, watch its metrics, then increase. Model shadow deployment is similar: the new model scores claims in parallel, but its results aren't used yet.

**Q: Logging vs monitoring?**
Logs record events (with request IDs for tracing). Monitoring tracks metrics over time (error rate, latency, model drift) and alerts when they cross thresholds.

### Insurance domain

| Term | Meaning |
|---|---|
| Premium | What the customer pays for cover |
| Deductible | The part of each claim the customer pays first |
| Coverage limit | The most the insurer will pay |
| Binding | Turning an accepted quote into an active policy |
| Endorsement | A change to an active policy mid-term |
| FNOL | First notice of loss: the first report of a claim |
| Adjuster | The staff member who handles and values a claim |
| SIU | Special Investigations Unit: the fraud investigators |
| Total loss | Repair would cost more than the car is worth |
| ACV | Actual cash value: the car's value just before the loss |
| Depreciation | Reduction in value with age |
| Subrogation | The insurer recovering its payout from the at-fault party |
| Liability | Covers damage you cause to others |
| Collision | Covers your car in a crash |
| Comprehensive | Covers theft, fire, flood, glass, animals and so on |
| UM | Uninsured motorist cover |
| MedPay / PIP | Medical payments / personal injury protection |
| Loss ratio | Claims paid ÷ premiums earned |

---

## 17. Rapid-fire numbers to remember

| Fact | Value |
|---|---|
| Lumora fraud ROC-AUC / PR-AUC | 0.89 / 0.47 |
| Precision at SIU capacity (model vs rules) | 78% vs 21% |
| Fraud dollars found at capacity (model vs rules) | 38% vs 9% |
| SIU capacity (high band) | top 1.6% of claims |
| Risk bands | low < 30, medium 30–65, high > 65 |
| Repair MAE (model vs baseline) | $1,816 vs $1,930 |
| Repair 10–90 range coverage | 75% |
| Lumora training data | 148K claims, 7% fraud |
| Access / refresh token lifetime | 60 min / 7 days |
| Customer sign-in code | 6 digits, 10-min TTL, 5 attempts |
| Upload limit | 25 MB |
| RL observation size | 43 floats, up to 10 agents |
| PSI thresholds | < 0.1 stable, > 0.25 large |
