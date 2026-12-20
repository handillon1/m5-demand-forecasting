# Experiment Design — M5 Forecast Model A/B Test

**Pre-registered on:** May 2026 (BEFORE results were unblinded)
**Post-script added on:** May 2026 (AFTER analysis completed)
**Owner:** Dillon Han
**Status:** Pre-registration honored; results in `docs/PM_memo.m`.

---

## Why pre-register

Pre-registration prevents p-hacking. By writing down the hypothesis, KPI, sample size, statistical test, and alpha *before* touching the data, we commit to a single planned analysis. Any deviation from this design must be explicitly justified in the results section of the PM memo.

---

## 1. Hypothesis

**H₀ (null):** The LightGBM forecast (treatment) produces the same daily inventory-cost-adjusted gross margin per SKU as the seasonal-naive forecast (control), on average.

**H₁ (alternative, two-sided):** The treatment produces a different per-SKU mean daily gross margin than control.

We use a two-sided test because, in principle, a more accurate forecast could *hurt* margin if it shifts errors from the cheaper direction (overstock) to the more expensive direction (stockout). The pre-registered analysis must be open to that outcome.

## 2. Unit of randomization

`(item_id, store_id)` pair. Each unique SKU-store combination is independently assigned to one of two arms. This is the same granularity as the forecast itself, which keeps the analysis clean.

## 3. Sample

**Population:** all 30,490 (item, store) pairs available in the data.

**Eligibility filter:**
- Must have ≥ 1 unit of sales in the trailing 90 days before the test window (excludes SKUs that are effectively dormant).
- Must have a non-null `sell_price` on every day of the test window (excludes SKUs not stocked in that store).

**Selection:** rank eligible SKUs by total revenue in the trailing 90 days. Take the **top 200**.

**Randomization:** with random seed `42`, randomly assign 100 SKUs to **control** (seasonal-naive) and 100 to **treatment** (LightGBM). Block-randomize within state so we have roughly balanced state representation across arms.

**Sample size rationale:** with n=100 per arm and an assumed within-SKU standard deviation of σ ≈ 1.5 in mean daily KPI (informed by Phase 3's observed RMSE of ~2.1), a Welch's t-test has ~80% power to detect a true mean difference of 0.4 units/day at α=0.05. We will check this assumption with a pre-analysis power calculation on the actual σ once data are loaded.

## 4. Outcome metric (KPI)

**Per-(SKU, day) score:**

```
KPI = revenue − overstock_cost − stockout_cost
    = price × min(forecast, actual)              # revenue captured
    − max(0, forecast − actual) × price × 0.20   # overstock at 20% holding cost
    − max(0, actual − forecast) × price × 1.00   # stockout at 100% lost margin
```

**Aggregation:** for each SKU, average the daily KPI across the 28-day test window. The per-SKU mean becomes one row of data for the t-test.

**Why this KPI:** retail economics are asymmetric. Overstock costs ~20¢ per dollar held (warehousing + spoilage + capital). Stockouts cost the full margin plus customer churn — we approximate that at the full unit price. Real retail teams would derive these coefficients with finance partners; we hold them at 0.20 / 1.00 for transparency.

**Sensitivity analysis (post-hoc, supplementary):** repeat the analysis with stockout coefficients of 0.5 and 2.0 to show the result is not knife-edge-dependent on the assumption.

## 5. Statistical test

- **Primary:** Welch's two-sample t-test (equal_var=False) on per-SKU mean daily KPI, treatment vs. control. **α = 0.05, two-sided.**
- **Effect size:** Cohen's d, reported alongside p-value.
- **Confidence interval:** 95% bootstrap CI for the difference in means, 10,000 resamples. Reported alongside the t-test for robustness.

## 6. Pre-registered cuts

To explore heterogeneity, we will report the same primary test split by:

1. **Category** (FOODS / HOBBIES / HOUSEHOLD) — exploratory; not corrected for multiple comparisons.
2. **State** (CA / TX / WI) — exploratory.

These are exploratory; the **primary decision criterion is the pooled test**. The cuts inform the rollout recommendation in the PM memo but do not determine ship/no-ship.

## 7. Guardrails

The experiment is invalidated if **either** of the following triggers:

- **Bias guardrail:** treatment forecast bias outside ±10% of control bias on the test window.
- **Forecast coverage:** any SKU in either arm with <28 days of forecast.

Both should be checked *before* unblinding the primary result.

## 8. Decision rule

| Outcome | Action |
|---|---|
| p < 0.05 AND treatment lift > 0 AND no guardrail trip | Recommend rollout, sequenced by category |
| p < 0.05 AND treatment lift > 0 AND guardrail trip | Recommend investigation; do not ship |
| p < 0.05 AND treatment lift < 0 | Recommend continued use of seasonal-naive; investigate why treatment hurt margin |
| p ≥ 0.05 | Insufficient evidence; recommend either (a) larger sample re-test or (b) model iteration |

## 9. What we will *not* do

- We will **not** look at the result before this design is committed.
- We will **not** add additional cuts after seeing the data (any post-hoc analysis is flagged as exploratory in the memo).
- We will **not** change the alpha or sample size mid-analysis.
- We will **not** rerun the experiment with a different random seed if the first result is unfavorable.

---

# Post-script: results and deviations from the plan

*Added after analysis was complete. Documents what was actually run vs. what was pre-registered, in keeping with experimentation best practice. Updated December 2026 with the paired analysis.*

## Deviations from pre-registration

| Item | Planned | Actual | Justification |
|---|---|---|---|
| Arm sizes | 100 / 100 | 99 / 101 | Integer division across odd state counts (CA=81, WI=63). Welch's t-test handles unequal arms. |
| Sample-size rationale | σ ≈ 1.5 to detect 0.4 units/day | σ ≈ $29–$48 per product (KPI is in dollars) | The pre-registered power calculation used unit-level error from Phase 3, but the KPI is measured in dollars, so the planned n gave far less power than intended. |
| Bias guardrail | Treatment bias within ±10% of control bias | **Tripped as written** (control +0.78, treatment −0.31 units/day; relative drift 139.8%) | The rule compares against control's bias, which is near zero, so any difference looks large. On the PRD's absolute rule (bias within ±3% of mean sales), LightGBM passes (−1.0% on the top 200, −1.4% on all eligible) and seasonal-naive does not (+3.5%, −3.4%). The earlier version of this post-script reported −0.058 / −0.026; those were the all-product figures from notebook 03, not the experiment's arms. |
| **Main analysis** | Welch's t-test between randomized arms | **Paired t-test on the same 200 products under both forecasts** | Offline, both forecasts exist for every product. The randomized arms differed before treatment: under the same seasonal-naive forecast, treatment-arm products averaged $44.02/day vs $37.87 for control. The paired comparison removes that difference. The pre-registered test is still reported below. |

## Results

### Main result (paired, post-hoc)

| Analysis | Outcome |
|---|---|
| Paired lift, same 200 products | **+$6.18/product/day (+15.1%)**, 95% CI [+$4.75, +$7.61], t = 8.52, p < 0.001 |
| Products where LightGBM earns more | 84% |
| By category | Foods +$5.72 (+13.5%), Household +$7.64 (+26.7%), Hobbies +$6.67 (+12.1%) |
| Cost sensitivity | Significant in all three scenarios: 30%/50% +12.2%, 20%/100% +15.1%, 10%/200% +29.2% |
| All 30,100 eligible products | +$745K over 28 days, ~$9.7M annualized; LightGBM better on 79% |

### Pre-registered analyses (randomized arms)

| Analysis | Outcome |
|---|---|
| Primary Welch's t-test | +$12.08/product/day (+31.9%), t = +2.164, p = 0.032 |
| 95% bootstrap CI | [+$1.77, +$23.42] |
| Cohen's d | +0.305 |
| Forecast coverage check | All 200 products covered for 28 days |
| Category and state cuts | Exploratory; no subgroup significant |
| Cost sensitivity (supplementary) | Significant at 20%/100% and 10%/200%; not at 30%/50% (p = 0.066) |
| Trimmed mean (supplementary) | +$8.62, p = 0.013 |
| Stratified by category (supplementary) | +$12.37 |

The randomized estimate is about twice the paired one because of the head start described above. The 2.5%-trimmed and stratified checks couldn't detect this, since both still compare different products. A post-hoc power calculation and a "rank-paired win rate" in earlier versions of the notebook were removed: post-hoc power doesn't add information beyond the p-value, and the win rate compared sorted lists of different products.

## Decision applied

Under the rule as written, the guardrail trip means "recommend investigation; do not ship." The investigation found that the guardrail's relative definition was the problem, not the forecast: LightGBM's bias is within the PRD's ±3% rule. With the paired result positive and significant (p < 0.001) and the guardrail met on the absolute definition: **recommend rollout, sequenced by category, confirmed by a live store pilot.** See `docs/PM_memo.md`.

## What we learned about the design (for next time)

- **In an offline evaluation, compare each product with itself.** Both forecasts can be scored for every product, so randomizing products into arms only adds noise and can mislead, as it did here.
- **Write guardrails as absolute limits** (bias within ±3% of mean sales), not relative to the control's value.
- **Check the units in the power calculation.** The planned σ came from unit-level forecast error, but the KPI is in dollars.
- **Lock cost coefficients with finance before the analysis.** The paired result holds under all three scenarios tested, but the dollar estimate depends on them.
- **The real confirmation is a live pilot,** where orders, lead times and shelf limits affect results in ways an offline comparison can't capture.