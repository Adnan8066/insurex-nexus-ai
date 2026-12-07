# InsureX Nexus AI — Test Plan & Test Report

| | |
|---|---|
| **Phase** | Testing |
| **Build tested** | `main` @ `f5842e4` ("Keep one pinned pyarrow requirement") |
| **Report date** | 5 December 2026 |
| **Overall result** | **PASS** — 314 automated tests, 0 failures; ML quality gate passed |

---

## 1. Summary

| Suite | Tool | Tests | Result | Line coverage |
|---|---|---:|---|---:|
| Backend API & business logic (12 Django apps + `common`) | Django test runner / pytest-django | 272 | ✅ All passed | **78%** |
| Reinforcement-learning advisor (`backend/rl`) | pytest | 20 | ✅ All passed | 66% |
| Frontend (React) | Vitest + Testing Library | 22 | ✅ All passed | 9.6% |
| Frontend static analysis | ESLint | — | ✅ 0 errors | — |
| ML model quality gate | `model_quality_gate.json` | 10 gates | ✅ All passed | — |
| Data drift check | `data_drift_report.json` | — | ✅ Passed | — |
| **Total automated tests** | | **314** | **✅ 0 failures** | |

---

## 2. Scope & test strategy

### 2.1 In scope
- **Backend REST API** (`/api/v1/...`): accounts & auth, customers, vehicles, policies, claims, assessments (AI scoring), investigations, settlements, repair shops, analytics.
- **Business rules**: US rating engine, settlement calculation (deductible, ACV, total loss), maker-checker approval limits, automatic claim assignment, fraud-score rules.
- **Security controls**: account lockout, session revocation, hashed reset tokens, signed document links, role-based permissions, field-level encryption, audit trail.
- **ML models**: fraud-risk classifier, repair-cost regressor, model approval (only fingerprinted/approved models load).
- **RL advisor**: environment, policy, recommendations, training gate.
- **Frontend**: login, routing/role guards, claim details page, API client, polling hook.

### 2.2 Test levels

| Level | What it checks | Where |
|---|---|---|
| **Unit** | Pure functions — rating maths, fraud-flag scoring, settlement calculation, encryption | `test_rating.py`, `test_fraud_rules.py`, `test_fraud_score.py`, `common/test_encryption.py` |
| **Integration / API** | Full request → view → DB → response, with real permissions | `apps/*/tests.py`, `test_fnol.py`, `test_assignment.py`, settlements tests |
| **Security** | Auth hardening, access control, audit logging | `test_security.py`, `test_customer_login.py`, `test_account_removal.py` |
| **ML validation** | Model metrics vs baselines, feature-set match, drift | Jenkins ML stages → `model_quality_gate.json`, `*_report.json` |
| **Component (UI)** | React components render and behave per role | `frontend/src/**/*.test.jsx` |
| **Static analysis** | Lint, Django system check, missing migrations, dependency audit | Ruff, ESLint, `manage.py check`, `makemigrations --check`, `npm audit` |

### 2.3 Entry / exit criteria
- **Entry:** code merged to `main`; migrations apply cleanly; dependencies install from pinned requirements.
- **Exit:** 100% of automated tests pass; all ML quality gates pass; no high/critical `npm audit` findings; no missing migrations.

---

## 3. Test environment

| Item | Value |
|---|---|
| OS | Windows 11 Pro (local), Ubuntu (GitHub Actions) |
| Python | 3.12 (matches CI) |
| Node.js | 22 |
| Database | SQLite test DB (created and destroyed per run) |
| Background jobs | Celery tasks run in-process during tests |
| Test data | Factories + fixtures; synthetic US auto-claims data (Lumora, 148,020 claims) for ML |

---

## 4. Test inventory — backend (272 tests)

| App / module | Tests | What is covered |
|---|---:|---|
| **accounts** | 45 | Staff & customer login (6-digit email code), lockout, password reset, account removal, role changes, audit of sign-ins |
| **claims** | 66 | Claim CRUD, first notice of loss (FNOL) validation, auto-assignment by capacity/shift/expertise, fraud outcome recording, Lumora & demo data import |
| **assessments** | 57 | Fraud score + rule flags, score explanations, repair estimate, model approval, RL advisory, triage config, vehicle fraud checks, workforce routing, async tasks |
| **policies** | 52 | US rating engine (23 tests), policy lifecycle, service requests, expiry/renewal tasks |
| **analytics** | 12 | Dashboard metrics, permission checks |
| **settlements** | 10 | Payout calculation, maker-checker, approval limits, immutability after approval, single payment |
| **investigations** | 8 | Investigator assignment and case flow |
| **vehicles** | 7 | Vehicle validation, documents, registration expiry, image upload |
| **common** | 7 | Field encryption & key rotation, monitoring |
| **customers** | 3 | Customer records & access |
| **repair_shops** | 2 | Repair-shop listing |
| **auditlog** | 0 | *(exercised indirectly by security tests — see §9)* |
| **notifications** | 0 | *(no direct tests — see §9)* |

### RL advisor (20 tests)
| File | Tests | Covers |
|---|---:|---|
| `test_environment.py` | 6 | Gymnasium environment: reset, step, rewards, action masking |
| `test_compare_algorithms.py` | 6 | PPO vs MaskablePPO vs baseline comparison |
| `test_recommendation.py` | 4 | Advice output for a claim |
| `test_policy.py` | 2 | Policy loading/inference |
| `test_training_gate.py` | 2 | A trained policy is only used if it beats the baseline |

### Frontend (22 tests)
| File | Covers |
|---|---|
| `pages/auth/Login.test.jsx` | Staff and customer sign-in flows |
| `routes/AppRoutes.test.jsx` | Role-based route guards |
| `pages/claims/ClaimDetails.test.jsx` | Claim details rendering & role actions |
| `services/api.test.js` | Axios client, token handling |
| `hooks/usePolling.test.jsx` | Polling hook |

---

## 5. Key test cases (highlights)

### 5.1 Security
| Test | Expected behaviour | Result |
|---|---|---|
| `test_account_locks_after_repeated_failures_even_with_the_right_password` | After N bad attempts the account locks; correct password is still refused | ✅ |
| `test_password_change_signs_out_other_devices` | Changing password revokes other sessions | ✅ |
| `test_reset_tokens_are_stored_hashed_and_revoke_sessions` | Reset tokens never stored in plain text | ✅ |
| `test_client_ip_ignores_spoofed_forwarded_for` | Spoofed `X-Forwarded-For` cannot bypass lockout | ✅ |
| `test_documents_are_served_only_through_signed_expiring_links` | Uploaded documents need a signed, expiring URL | ✅ |
| `test_only_admins_edit_ai_assessments` | Non-admins cannot change AI output | ✅ |
| `test_sign_ins_role_changes_and_deletes_are_recorded_with_the_actor` | Audit log records who did what | ✅ |
| `test_license_number_is_stored_encrypted_and_read_back_plain` | PII encrypted at rest | ✅ |
| `test_old_keys_still_decrypt_after_rotation` | Key rotation does not lose data | ✅ |
| `test_unapproved_model_is_refused` | A tampered / unapproved ML model will not load | ✅ |

### 5.2 Settlements (money)
| Test | Expected behaviour | Result |
|---|---|---|
| `test_amounts_are_calculated_not_typed_in` | Payout is computed server-side | ✅ |
| `test_repair_pays_cost_minus_the_right_deductible_with_no_depreciation` | Repair = cost − deductible | ✅ |
| `test_total_loss_pays_acv_minus_deductible` | Total loss = ACV − deductible | ✅ |
| `test_missing_coverage_pays_nothing_and_says_why` | Uncovered loss → $0 with reason | ✅ |
| `test_maker_checker_and_approval_limit` | Creator cannot approve own settlement; limits enforced | ✅ |
| `test_large_settlements_need_an_admin` | Above limit → admin approval | ✅ |
| `test_no_changes_after_approval_and_no_deletes` | Approved settlements are immutable | ✅ |
| `test_payment_runs_once_and_history_is_kept` | No double payment | ✅ |

### 5.3 Claim assignment & fraud scoring
| Test | Expected behaviour | Result |
|---|---|---|
| `test_eligible_employee_gets_auto_assigned_and_audited` | Claim auto-assigned and logged | ✅ |
| `test_capacity_leave_shift_and_expertise_exclude_employee` | Over-capacity / on-leave / off-shift / wrong-skill staff skipped | ✅ |
| `test_sequential_claims_do_not_exceed_capacity` | Capacity never exceeded | ✅ |
| `test_ppo_gate_requires_the_report_for_this_exact_model` | RL routing only with a passing report for that exact model | ✅ |
| `test_two_flags_reach_at_least_moderate_even_with_low_model_score` | Rule flags can raise a low model score | ✅ |
| `test_score_never_reaches_certainty` | Fraud score is capped below 100% | ✅ |
| `test_rejects_bad_first_report_values` | Invalid FNOL input rejected | ✅ |

---

## 6. ML model validation

Quality gate (`backend/ml/models/model_quality_gate.json`, validated 2 Dec 2026): **PASSED**.

| Gate | Threshold | Status |
|---|---|---|
| All expected model artifacts present | — | ✅ |
| Fraud ROC-AUC (Lumora) | ≥ 0.70 | ✅ 0.890 |
| Fraud model beats rules at investigator (SIU) capacity | must beat | ✅ |
| Fraud recall minimum (legacy model) | ≥ 0.75 | ✅ |
| Fraud precision above prevalence | must beat | ✅ |
| Repair-cost model beats median baseline | must beat | ✅ |
| Repair-cost 10–90% range coverage | 0.60 – 0.95 | ✅ 0.747 |
| Repair-cost error metrics finite | — | ✅ |
| Feature sets match the app | exact match | ✅ |

### Fraud model vs rule-based check (37,005 held-out claims, 7.0% fraud)
| Metric | ML model | Rules only |
|---|---:|---:|
| ROC-AUC | **0.890** | 0.611 |
| PR-AUC | **0.475** | — |
| Precision when reviewing top 1.6% (592 claims) | **77.9%** | 20.8% |
| Fraud dollars found in those 592 claims | **38.3%** | 9.0% |

### Repair-cost model vs baseline (29,537 held-out claims)
| Metric | ML model | Median baseline |
|---|---:|---:|
| Mean absolute error | **$1,816** | $1,930 |
| Median absolute error | **$766** | $844 |
| R² | **0.497** | 0.418 |
| Predictions within ±25% | **36.7%** | 31.8% |
| Total predicted / actual | **0.95** | 0.88 |

### Data drift
First-half vs second-half PSI / total-variation check: **passed**, no errors. Two features flagged for large shift (`policy_bind_date`, `incident_location`) — expected, as they are time/location based.

---

## 7. CI/CD quality gates

Every push and pull request runs (GitHub Actions `ci-cd.yml`; Jenkins for the full ML pipeline):

1. Frontend: `npm ci` → ESLint → Vitest → production build → `npm audit` (fails on high/critical)
2. Backend: Ruff lint → `manage.py check` → `makemigrations --check` → pytest
3. Jenkins only: dataset generation → model training → model quality gate → RL tests
4. **Deploy (Render API + Vercel frontend) runs only on `main` and only if all checks pass.**

---

## 8. Coverage

| Area | Statements / lines | Notes |
|---|---:|---|
| Backend (`apps`, `common`, `config`) | **78%** (6,602 / 8,467 statements) | Migrations and test files excluded |
| RL package | 66% (566 / 855) | Inference code 76–98%; `training.py` (20%) and dataset scripts (0%) run in Jenkins, not unit tests |
| Frontend (`src`) | 9.6% lines (359 / 3,753) | 20 of 84 files exercised; strongest on auth, routing, API client, claim details |

### Backend coverage by app

| App | Statements covered | Coverage |
|---|---:|---:|
| settlements | 358 / 397 | 90% |
| investigations | 382 / 428 | 89% |
| vehicles | 289 / 327 | 88% |
| accounts | 565 / 648 | 87% |
| auditlog | 136 / 157 | 87% |
| common | 387 / 452 | 86% |
| policies | 1,062 / 1,241 | 86% |
| customers | 177 / 207 | 86% |
| analytics | 315 / 372 | 85% |
| notifications | 125 / 157 | 80% |
| assessments | 1,412 / 1,829 | 77% |
| config | 110 / 143 | 77% |
| claims | 1,279 / 2,104 | 61% |

Lowest-covered files (where the next tests should go): `common/tasks.py` 18%, `assessments/monitoring.py` 34%, `notifications/views.py` 55%, `auditlog/views.py` 56%, `common/permissions.py` 58%, `assessments/ai_views.py` 63%, `claims/views.py` 70%.

> `auditlog` and `notifications` have no test files of their own but are 87% / 80% covered, because the security and claim tests exercise them along the way.

---

## 9. Known gaps & next steps

| # | Gap | Risk | Planned action |
|---|---|---|---|
| 1 | Frontend coverage low (9.6%) — dashboards, policy & admin pages untested | Medium | Add component tests for the policy, fraud and settlement pages |
| 2 | `notifications` and `auditlog` have no dedicated tests (covered only indirectly; their views are 55–56%) | Low–Medium | Add API tests for notification read/unread and audit-log filtering |
| 3 | `claims` app is the least covered (61%) — mostly `claims/views.py` and data-import commands | Medium | Add API tests for the uncovered claim views |
| 4 | Thin tests for `repair_shops` (2), `customers` (3) | Low | Add permission and validation tests |
| 5 | No end-to-end browser test | Medium | Playwright: login → submit claim → fraud score → settlement |
| 6 | No load / performance test | Medium | Locust test on claim submission & scoring endpoint |
| 7 | One frontend test logs `ECONNREFUSED` (calls real API) | Low (noise) | Mock the request |

### Planned user-acceptance scenarios (manual)

| ID | Role | Scenario | Expected result | Status |
|---|---|---|---|---|
| UAT-01 | Customer | Sign in with email + 6-digit code | Customer dashboard opens | Planned |
| UAT-02 | Customer | Submit a new claim (FNOL) with photos | Claim created, reference number shown | Planned |
| UAT-03 | System | New claim is scored | Fraud score + explanation visible to staff | Planned |
| UAT-04 | System | Auto-assignment | Claim assigned to eligible employee | Planned |
| UAT-05 | Employee | Review claim, request investigation | Investigator receives case | Planned |
| UAT-06 | Investigator | Record outcome (fraud / not fraud) | Outcome saved and audited | Planned |
| UAT-07 | Employee | Create settlement | Amount calculated automatically | Planned |
| UAT-08 | Employee | Approve own settlement | Refused (maker-checker) | Planned |
| UAT-09 | Admin | Approve large settlement | Approved, payment recorded once | Planned |
| UAT-10 | Customer | Open another customer's claim URL | Access denied | Planned |
| UAT-11 | Any | 5 wrong passwords | Account locked | Planned |
| UAT-12 | Admin | View audit log | Sign-ins and role changes listed with actor | Planned |

---

## 10. How to reproduce

```powershell
# Backend (Python 3.12 virtual env)
cd backend\django_backend
..\..\.venv312\Scripts\python.exe -m pytest -q --cov=apps --cov=common --cov-report=term --cov-report=html
```

```powershell
# RL package
cd backend
..\.venv312\Scripts\python.exe -m pytest rl\tests -q --cov=rl
```

```powershell
# Frontend
cd frontend
npm run test:coverage
```

> **Known local issue:** on this Windows machine a native DLL crashes the Python process at shutdown (`Bad file descriptor ... libzmq ... epoll.cpp`) when coverage is enabled. All tests still run and the coverage data is saved, but the summary is not printed. Recover it from the same folder with `.....venv312Scriptspython.exe -m coverage combine`, then `.....venv312Scriptspython.exe -m coverage report --omit="*/migrations/*,*/test*.py,*/tests.py"`. CI on Linux is not affected.

HTML coverage reports: `backend/django_backend/htmlcov/index.html` and `frontend/coverage/index.html`.
