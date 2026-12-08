# InsureX Nexus AI — Status brief (8 Dec 2026)

A short script for a status update. Every figure comes from the reports in
`backend/ml/models/` and the test runs. All ML figures are on **synthetic** data
(Lumora, 148,020 US auto claims; test set is the newest 25% = 37,005 claims).

## 1. One-line summary

"The platform works end to end for US auto claims: policies, claims, AI fraud
triage, repair estimate, investigation, settlement. The models beat the rule
baseline, but every number is on synthetic data, so real-world accuracy is not
proven yet. The main open work is the remaining US migration phases."

## 2. What works

- Full claim flow: customer sign-in (email + one-time code), FNOL, auto-assignment,
  AI assessment, investigation, settlement with maker-checker.
- US locale and US rating (no rupee/INR left in the frontend).
- Fraud model v2 (two stages: early and documents), triage heuristic v2, RL routing
  advisor, MLOps quality gate (all gates passed on 7 Dec), drift check.
- Tests: 305 backend and 25 frontend tests, all pass.

## 3. Accuracy (what to say)

Fraud is measured at SIU capacity: the team can review 1.6% of claims (592 of 37,005).
7.0% of test claims are fraud.

| Model | ROC-AUC | Precision in top 1.6% | Fraud caught (recall) | Fraud $ found |
|---|---:|---:|---:|---:|
| Rules only (baseline) | 0.64 | 31% | 7% | 15% |
| Fraud model v1 | 0.89 | 78% | 18% | 38% |
| Fraud model v2, early stage | 0.91 | 99.5% | 23% | 36% |
| Fraud model v2 + rules (what the app uses) | 0.97 | 97% | 22% | 44% |

- "Recall is low because the team can only review 592 claims; 2,600 are fraud."
- Repair cost model: median error $766 (36%); 37% of estimates within ±25%;
  R² 0.50. Beats the median baseline (R² 0.42) but is weak on theft, fire, flood
  and multi-vehicle claims (MAE about $3,000–5,000).
- Total-loss model: ROC-AUC 0.90, recall 75%, precision 51%.

## 4. Main problems / not done

1. **Synthetic data only.** 99.5–100% precision is too good to be real; the
   generator makes fraud easy to spot (top signal: age of the repair vendor).
   Expect much lower numbers on real claims. Needs a real or pilot dataset.
2. **Realistic labels cost accuracy.** The live model is trained on ground
   truth, which a real insurer never has. Trained on SIU outcomes only (what a
   carrier has: 1,546 investigated claims, 580 confirmed fraud), on the same
   37,005 test claims at 1.6% capacity (8 Dec):

   | Model | Labels | ROC-AUC | Precision | Recall | Fraud $ |
   |---|---|---:|---:|---:|---:|
   | Rules | — | 0.61 | 21% | 5% | 9% |
   | v2 early | ground truth | 0.91 | 99.5% | 23% | 36% |
   | v2 early | SIU outcomes | 0.86 | 63% | 14% | 29% |
   | v2 documents | ground truth | 0.98 | 100% | 23% | 31% |
   | v2 documents | SIU outcomes | 0.94 | 99% | 23% | 33% |

   "With only investigator labels, early-stage precision drops from 99.5% to
   63%, still three times the rules. Quote the SIU figures as the realistic
   ones." The SIU model is not promoted; the run is in
   `backend/ml/lumora/runs/v2_siu/` (not in git).
3. **Rules lower precision of the early model** (99.5% → 71%). Rules help find
   more fraud dollars at the documents stage, but cost precision early.
4. **Repair estimate is rough** — only 37% within ±25%.
5. **US migration not finished:**
   - Phase 2: multi-vehicle policies (`PolicyVehicle`), `providers` app,
     payments and recoveries models — not built.
   - Phase 4: new US red flags (attorney, odometer, tow rate, ADAS, etc.) — not added.
   - Phase 6: reserves, salvage, subrogation per coverage — not built.
   - Phase 7: ring detection / linked-claims panel — not built.
   - Phase 8: RL advisor still uses its own simulator, not Lumora SIU data.
   - Phase 9: compliance notes page (NAIC AI bulletin, FCRA, GLBA) — not written.
6. **Old models still shipped** (`fraud_risk`, `repair_cost` on a 1,000-row
   dataset, `fraud_oracle` with 16% precision). They should be retired or
   clearly marked legacy.
7. **Score rename** (`fraud_risk_score` → `triage_priority_score`) and MLflow
   tracking: not started.
8. **Frontend test coverage is low** (about 10%).


## 5. Test status (8 Dec 2026)

- Frontend: 25 tests, all pass.
- Backend: 305 tests, all pass (8 Dec).
