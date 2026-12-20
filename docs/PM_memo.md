# Demand Forecast Pilot — Results Memo

**To:** VP Merchandising, Category Managers
**From:** Dillon Han, Data Science PM
**Note:** Simulated business case. The audience and the baseline stock-out/over-stock figures in Background are illustrative, not from the data.
**Date:** May 2026 (results updated December 2026)
**Status:** FINAL

---

## TL;DR

Replacing our seasonal-naive forecast with a LightGBM model **raises cost-adjusted gross margin by $6.18 per product per day (+15.1%)** on our 200 highest-revenue products (95% CI $4.75–$7.61, p < 0.001). LightGBM earns more margin on **84% of those products**, and on **79% of all 30,100 eligible products**. Across all eligible products, the offline estimate is **+$745K over the 28-day test window, about $9.7M a year**.

**Recommendation: phased rollout starting with Foods (about $5.5M of the annual estimate), confirmed by a live store pilot before full deployment.**

The originally reported lift (+$12.08, +31.9%) compared two different groups of products. About half of it came from the treatment group's products already earning more under the *same* forecast. The paired comparison below removes that difference.

---

## Background

Our 10 pilot stores currently order inventory using a seasonal-naive heuristic (this-day = same-day-4-weeks-ago). This causes ~7% stock-outs on top-velocity SKUs and ~12% over-stock on slow movers. A 28-day daily forecast that more accurately matches demand directly attacks both error modes — overstocks tie up working capital and drive markdowns; stockouts lose margin and erode customer trust.

We hypothesized that a global LightGBM model with Tweedie objective, trained on calendar / price / lag / identity features, would beat the seasonal-naive baseline on a cost-adjusted gross-margin KPI.

## Method

- **Pre-registration:** hypothesis, KPI formula, sample size, α=0.05, and decision rule were committed to `docs/experiment_design.md` before any results were unblinded.
- **KPI per (product, day):** revenue captured − overstock cost (20% × price × overstock units) − stockout cost (100% × price × stockout units), averaged over the 28-day test window (2016-04-25 → 2016-05-22).
- **Pre-registered design:** top 200 products by trailing-90-day revenue, randomized into two arms within state (99 control / 101 treatment), compared with Welch's t-test.
- **Main analysis (paired):** because this is an offline evaluation, both forecasts exist for every product. Each of the same 200 products is scored under both forecasts and compared with itself (paired t-test). This removes product-to-product differences between the arms, which the randomized comparison mixes into its estimate.
- **Population impact:** the same paired comparison summed over all 30,100 eligible products, using actual prices.

Full analysis code: `notebooks/04_ab_test_analytics.ipynb`.

## Results

### Main result: paired comparison (same 200 products, both forecasts)

| Metric | Seasonal-naive | LightGBM | Difference |
|---|---|---|---|
| Mean daily margin per product | $40.98 | $47.16 | **+$6.18 (+15.1%)** |
| 95% CI for the lift | — | — | [+$4.75, +$7.61] |
| Paired t-test | — | — | t = 8.52, p < 0.001 |
| Products where LightGBM earns more | — | — | **84%** |

### By category (paired)

| Category | Products | Lift per product per day | LightGBM better on |
|---|---|---|---|
| Foods | 142 | +$5.72 (+13.5%) | 83% |
| Household | 38 | +$7.64 (+26.7%) | 87% |
| Hobbies | 20 | +$6.67 (+12.1%) | 80% |

The randomized comparison had shown Hobbies at +158%. That came from which Hobbies products happened to land in each arm; scored under both forecasts, Hobbies behaves like the other categories.

### Robustness

- **Cost assumptions:** the paired lift is positive and significant under all three cost scenarios: conservative 30%/50% (+$5.75, +12.2%), pre-registered 20%/100% (+$6.18, +15.1%), aggressive 10%/200% (+$7.79, +29.2%). The decision doesn't depend on the cost coefficients.
- **Forecast bias:** LightGBM's bias is −1.0% of mean sales on the top 200 products and −1.4% across all eligible products, within the PRD's ±3% guardrail. Seasonal-naive is outside it (+3.5% and −3.4%).

### Population impact (offline estimate)

| Category | Eligible products | Margin lift, 28 days | Annualized |
|---|---|---|---|
| Foods | 14,230 | +$420K | ~$5.5M |
| Household | 10,329 | +$234K | ~$3.1M |
| Hobbies | 5,541 | +$90K | ~$1.2M |
| **Total** | **30,100** | **+$745K** | **~$9.7M** (95% CI $9.4M–$10.0M) |

This assumes stock follows each forecast exactly and that the 28-day window is typical of the year. It covers only the 10 stores in the data.

### The pre-registered randomized comparison

As registered, the randomized comparison showed +$12.08/product/day (p = 0.032, 95% CI $1.77–$23.42). Under the *same* seasonal-naive forecast, the treatment arm's products already averaged $44.02/day versus $37.87 for the control arm. That $6.15 head start accounts for about half of the reported lift. The paired result replaces it as the main estimate; the full comparison and the deviation are documented in `docs/experiment_design.md`.

## Recommendation

**Phased rollout, confirmed by a live pilot.**

**Phase 1 (next 28 days) — Ship to Foods.** Deploy LightGBM forecasts for Foods across all 10 stores. Foods is the largest category and accounts for about $5.5M of the $9.7M annual estimate.

**Phase 2 (concurrent, 28 days) — Shadow run Hobbies and Household.** Run LightGBM in shadow mode, logging its forecasts next to current orders, to check accuracy on fresh data before extending.

**Phase 3 (gate before extending) — Three requirements:**

1. **A live store pilot.** The offline comparison assumes stock follows the forecast exactly; a live pilot measures real stock-outs and over-stock once orders, lead times and shelf limits are involved. Randomizing products would need about 650 per arm to detect a $6 effect; using each product's pre-pilot margin as a covariate would reduce that.
2. **Finance sign-off on the overstock / stockout cost coefficients** before any $/year figure is used externally. The result holds under all three scenarios tested, but the dollar estimate depends on them.
3. **Per-state, per-category error monitoring** in production, with particular attention to SNAP-eligible Foods.

## Risks & next steps

| Risk | Mitigation |
|---|---|
| Offline estimate may not match live results | Live store pilot before full rollout |
| Dollar estimate depends on cost coefficients | Finance sign-off; result holds under all three scenarios |
| Cold-start products (newly launched) | Out of scope for v1; fall back to the existing process |
| Long-horizon error compounding | Retrain monthly; reassess >14-day forecast accuracy |
| One 28-day window | Shadow run on fresh data (Phase 2) |

**Next milestone (30 days from now):** Phase 1 Foods rollout complete, Phase 2 shadow data collected, live pilot designed.

---

*See `docs/model_card.md` for full technical detail, `docs/experiment_design.md` for the pre-registered analysis plan and deviations, and `notebooks/04_ab_test_analytics.ipynb` for the reproducible analysis.*