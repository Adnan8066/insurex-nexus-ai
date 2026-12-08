# InsureX Nexus AI — Demo Script (about 15 minutes)

## Before the demo (do this 30 minutes early)

```powershell
cd "D:\InsureX Nexus AI\backend\django_backend"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py load_demo --reset
.\.venv\Scripts\python.exe manage.py runserver 8000
```

```powershell
cd "D:\InsureX Nexus AI\frontend"
npm run dev
```

- Open http://localhost:3000. Staff password for every demo login: `InsureX@Demo2026`.
- Expected after loading: 0002 → 32, 0003 → 39, 0004 → 72 (high). If 0004 is not high, the models or heuristic changed: re-check before presenting.
- `load_demo --reset` puts every demo claim back to its starting state, including the settlement you approve during the demo. Re-run it after every rehearsal.
- Close other apps; first page load after `npm run dev` takes ~10 s while Vite compiles.

| Login | Email |
|---|---|
| Admin | admin@demo.insurex.test |
| Employee (adjuster) | employee@demo.insurex.test |
| Investigator | investigator@demo.insurex.test |
| Customer | customer@demo.insurex.test (one-time code appears in the backend terminal) |

## The story: 7 claims, each showing something

| Claim | Story | What the AI says |
|---|---|---|
| DEMO-CLM-0001 | Honest rear-end collision, paid and closed | Score 1 (low); settlement **paid** $1,880 |
| DEMO-CLM-0002 | Repair bill far above the appraiser estimate | Score 32 (medium), fraud alert; estimate $9,110 vs $18,900 claimed |
| DEMO-CLM-0003 | Claim 8 days after the policy started, reported 41 days late; bill includes older rusted damage | Score 39 (medium), fraud alert |
| DEMO-CLM-0004 | Night theft, no police report, claimed above the price paid, same SUV claimed a month earlier | **Score 72 (high)**, sent to investigator |
| DEMO-CLM-0005 | Flood total loss on a 15-year-old car | Settlement **waiting for approval** $2,815 |
| DEMO-CLM-0006 | Windshield chip | Score 0 (low), estimate $900 |
| DEMO-CLM-0007 | 3-car crash, injuries, police report | Score 19 (low) |

## Flow

1. **Problem (1 min)** — Adjusters can't review every claim deeply; fraud is ~7% of claims but hides among honest ones.
2. **Dashboard (1 min)** — Sign in as **employee**. Point at *High Triage Priority*, *Likely Total Loss*, and the Fraud Alerts card.
3. **The high-risk claim (4 min)** — Open **DEMO-CLM-0004** → *AI Risk & Assessment* tab.
   - Triage score **72/100 (high)**, predicted repair **$14,620** vs **$71,900** claimed ("4.9× the estimate — check the bill").
   - *Why these scores*: plain-language reasons with points — claimed more than the price paid (+20), 2 other claims this year (+15), same car claimed within 6 months (+10), model signals.
   - Point at **"Theft without a police report +0"**: heuristic v2 is fitted on data, and that flag alone barely predicts fraud, so it is shown but adds nothing. Weights come from data, not guesses.
   - *Final decision: Human review* — the AI ranks claims, a person decides. (We deliberately show no fake "confidence %".)
   - Scroll up: the investigator's 10-point vehicle checklist.
4. **Contrast with an honest claim (1 min)** — Open **DEMO-CLM-0006** (glass): fraud 0.1, estimate $900.
5. **Money controls — maker-checker (3 min)** — Open **DEMO-CLM-0005** → *Settlement* panel.
   - Show the calculation: total loss → pays actual cash value minus $500 deductible = **$2,815**.
   - Click **Approve** as the employee → refused: *"The person who prepared a settlement cannot approve it."*
   - Sign out, sign in as **admin**, open the same claim, click **Approve** → approved, timeline updates, claim moves to *Repair / Settlement*.
   - Open **DEMO-CLM-0001** to show a fully **paid** settlement with its timeline.
6. **Models & testing (3 min)** — Slides / `docs/TEST_REPORT.md`:
   - Fraud model v2 (what the app uses, with rules): ROC-AUC **0.97**; when investigators can review only 1.6% of claims, **97%** of the claims it sends them are fraud, against 31% for rules alone, and it finds **44%** of fraud dollars.
   - Realistic figure, trained only on investigator (SIU) outcomes like a real insurer: early-stage precision **63%**, still 3× the rules. Say this before anyone asks.
   - Repair model beats the baseline (MAE $1,816 vs $1,930).
   - Only approved, fingerprinted model files load in production.
   - **330 automated tests** (305 backend, 25 frontend), 0 failures; CI blocks deploys on any failure.
7. **Limitations & next steps (1 min)** — be upfront:
   - Synthetic data (Lumora, 148k US claims) — needs real claims history before production.
   - Repair estimates have a wide range (R² 0.50); best for triage, not final pricing.
   - Frontend test coverage is low (about 10%); next: end-to-end tests, load testing.
   - Still to build: multi-vehicle policies, reserves/subrogation, ring detection (linked claims).

## Likely questions

| Question | Answer |
|---|---|
| Is the data real? | Synthetic, generated with realistic US auto-claim patterns (148,020 claims). The pipeline retrains on real data unchanged. |
| Why is the score "/100" and not a %? | The models aren't calibrated for per-claim confidence; showing a made-up number would mislead adjusters. |
| How accurate will it be on real claims? | Unknown until we test on real history. On synthetic data the realistic (SIU-label) model sends investigators 63% fraud at the early stage vs 21% for rules. Next step is a pilot on a carrier's past claims. |
| Can the AI reject a claim? | No. It ranks and explains; every decision is a person's. |
| What stops a bad model reaching production? | Jenkins quality gate (ROC-AUC, beats-rules, beats-baseline) + SHA-256 approval manifest checked at load time. |
| What if Redis/Celery is down? | Claims are scored inside the request instead, so filing never fails. |
| Security? | Account lockout, hashed reset tokens, signed expiring document links, field-level encryption of personal data, full audit log. |
