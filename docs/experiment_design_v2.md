# Experiment Design v2 — Confirmation A/B Test (n=400/arm)

**Status:** DRAFT — must be committed (git) BEFORE any results are unblinded
**Owner:** Dillon Han
**Purpose:** Confirm the v1 finding (+$12.08/SKU/day, p=0.032, 58% power) at adequate power before production rollout, per the Phase 3 gate in `docs/PM_memo.md`.

---

## What changes vs. v1, and why

| Design element | v1 | v2 | Rationale |
|---|---|---|---|
| Sample size | 100/arm | **400/arm (800 SKUs)** | Post-hoc power retrospective: ~332/arm for 80% power, ~445 for 90% at v1's observed σ. 400 gives ~85% power with margin for the σ shift from a broader SKU population. |
| Test window | d_1886–d_1913 (reused from model eval) | **d_1914–d_1941** from `sales_train_evaluation.csv` | Genuinely unseen data — never used for training, validation, model selection, or the v1 test. Eliminates any window-reuse circularity. Also the canonical M5 evaluation period. |
| Randomization | Block on state only | **Stratified on category × state** | v1 lesson: state-only blocking left category exposure imbalanced (Foods 142/200, Hobbies 20/200). |
| Cost coefficients | 20% / 100%, set by DS | **Locked with finance before unblinding** | v1 significance flipped at 30%/50% (p=0.066). The coefficients are now part of the pre-registration and cannot move after results are seen. |
| Training data | through d_1885 | **through d_1913** (refit both arms' forecasts) | All previously held-out data becomes training; both control and treatment forecast the new window. |

Everything else is held identical to v1: KPI formula, Welch's two-sided t-test at α=0.05, 95% bootstrap CI (10,000 resamples), Cohen's d, bias and coverage guardrails checked before unblinding, and the same four-row decision rule.

## Hypothesis

H0: treatment (LightGBM) and control (seasonal-naive) produce equal per-SKU mean daily cost-adjusted gross margin on d_1914–d_1941. H1: they differ (two-sided).

## Sample

Population: all 30,490 (item, store) pairs. Eligibility: ≥1 unit sold in trailing 90 days (d_1824–d_1913) and non-null `sell_price` on every day of the test window. Selection: top **800** eligible pairs by trailing-90-day revenue. Randomization: stratified by (cat_id × state_id) cell with seed 42; within each cell, randomly assign half to each arm (largest-remainder rounding across cells to hit 400/400).

**Population-shift caveat (pre-registered):** ranks 201–800 are lower-revenue SKUs than the v1 sample, so per-SKU KPI and lift will likely be smaller in absolute dollars. The confirmation criterion is the *direction and significance* of the pooled lift, not replication of the $12.08 magnitude. We will report the top-200 subgroup separately as a direct replication check (exploratory).

## KPI (per SKU-day, identical to v1)

```
KPI = price × min(forecast, actual)
    − c_over  × price × max(0, forecast − actual)
    − c_under × price × max(0, actual − forecast)
```

c_over and c_under to be signed off by finance and entered here before unblinding: c_over = ____, c_under = ____. Sensitivity scenarios reported as supplementary: (0.10, 2.00), (0.20, 1.00), (0.30, 0.50).

## Guardrails (checked before unblinding the primary result)

1. Treatment forecast bias within ±10% of control bias on the test window.
2. All 800 SKUs have 28 days of forecast in both arms.
3. Stratification check: no (category × state) cell deviates from 50/50 by more than rounding.

## Decision rule (as v1)

p<0.05 and lift>0 and no guardrail trip → proceed to production rollout per PM memo phasing. p<0.05 and lift<0 → halt, investigate. p≥0.05 → do not ship beyond the existing Foods pilot; iterate model or escalate sample-size/economics discussion with finance.

## Pre-registered cuts (exploratory, not decision-bearing)

Category, state, and the top-200-revenue replication subgroup. No corrections for multiple comparisons; flagged as exploratory in the memo.

## Commitments

No peeking before this document is committed. No added cuts post-hoc without an "exploratory" flag. No changes to α, n, KPI, or coefficients after unblinding. No reruns with different seeds.

---

*Post-script section (deviations, analyses run, decision applied) to be appended after analysis, as in v1.*
