"""
Confirmation A/B test — n=400/arm on the canonical M5 evaluation window.

Pre-registration: docs/experiment_design_v2.md (commit BEFORE running
sections 5+ of this script — sections 1-4 are assignment/forecast prep and
may run first; the KPI/test sections constitute "unblinding").

Window: d_1914-d_1941 (2016-05-23 -> 2016-06-19), from
data/raw/sales_train_evaluation.csv — never used anywhere in v1.

Run order:
  1. Build eligibility + top-800 sample, stratified assignment   (blind)
  2. Refit lgbm_v1 on data through d_1913, forecast the window   (blind)
  3. Guardrail checks                                            (blind)
  4. KPI + Welch's t-test + bootstrap CI                         (UNBLIND)
  5. Exploratory cuts + sensitivity                              (post)
"""

from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]

SEED = 42
N_PER_ARM = 400
TEST_DAYS = [f"d_{i}" for i in range(1914, 1942)]          # d_1914-d_1941
TRAIL_DAYS = [f"d_{i}" for i in range(1824, 1914)]         # trailing 90d
COST_OVER, COST_UNDER = 0.20, 1.00   # <- LOCK WITH FINANCE BEFORE UNBLINDING

# ---------------------------------------------------------------------------
# 1. Sample: eligibility -> top 800 by trailing-90d revenue -> stratified
#    assignment on (cat_id x state_id), seed 42
# ---------------------------------------------------------------------------
sales = pd.read_csv(ROOT / "data/raw/sales_train_evaluation.csv")
calendar = pd.read_csv(ROOT / "data/raw/calendar.csv")
prices = pd.read_csv(ROOT / "data/raw/sell_prices.csv")

# trailing-90-day units per (item, store)
sales["trail_units"] = sales[TRAIL_DAYS].sum(axis=1)

# average price over the trailing window (for revenue ranking)
wk_map = calendar.set_index("d")["wm_yr_wk"]
trail_wks = wk_map.loc[TRAIL_DAYS].unique()
trail_price = (prices[prices["wm_yr_wk"].isin(trail_wks)]
               .groupby(["item_id", "store_id"])["sell_price"].mean()
               .rename("avg_price"))

pool = (sales[["item_id", "store_id", "dept_id", "cat_id", "state_id",
               "trail_units"]]
        .merge(trail_price, on=["item_id", "store_id"], how="left"))
pool["trail_revenue"] = pool["trail_units"] * pool["avg_price"]

# eligibility: sold in trailing 90d AND priced every week of the test window
test_wks = wk_map.loc[TEST_DAYS].unique()
priced_all = (prices[prices["wm_yr_wk"].isin(test_wks)]
              .groupby(["item_id", "store_id"])["wm_yr_wk"]
              .nunique() == len(test_wks))
pool = pool.merge(priced_all.rename("priced"), on=["item_id", "store_id"])
eligible = pool[(pool["trail_units"] >= 1) & pool["priced"]]

sample = eligible.nlargest(2 * N_PER_ARM, "trail_revenue").copy()

# stratified assignment within each (cat_id x state_id) cell
rng = np.random.default_rng(SEED)
def assign_cell(cell):
    arms = np.array(["treatment", "control"] * ((len(cell) + 1) // 2))[:len(cell)]
    return pd.Series(rng.permutation(arms), index=cell.index)
sample["arm"] = (sample.groupby(["cat_id", "state_id"], group_keys=False)
                 .apply(assign_cell))

print(sample["arm"].value_counts())
print(pd.crosstab([sample["cat_id"], sample["state_id"]], sample["arm"]))
sample.to_csv(ROOT / "data/processed/confirmation_assignment.csv", index=False)

# ---------------------------------------------------------------------------
# 2. Forecasts for both arms over d_1914-d_1941
#    - Control: seasonal-naive = same weekday 4 weeks earlier (d-28)
#    - Treatment: refit lgbm_v1 pipeline (03_lightgbm_forecast.ipynb) with
#      TRAIN_END moved to d_1913, then recursive 28-day prediction.
#      Output expected at ../data/processed/lgbm_forecast_confirm.parquet
#      with columns: item_id, store_id, date, forecast
# ---------------------------------------------------------------------------
long = sales.melt(
    id_vars=["item_id", "store_id", "cat_id", "state_id"],
    value_vars=[f"d_{i}" for i in range(1886, 1942)],  # need d-28 history
    var_name="d", value_name="units_sold")
long = long.merge(calendar[["d", "date", "wm_yr_wk"]], on="d")
long["date"] = pd.to_datetime(long["date"])

# control forecast: lag-28 within each series
long = long.sort_values(["item_id", "store_id", "date"])
long["naive_fc"] = (long.groupby(["item_id", "store_id"], observed=True)
                    ["units_sold"].shift(28))
window = long[long["d"].isin(TEST_DAYS)].copy()

lgbm_fc = pd.read_parquet(ROOT / "data/processed/lgbm_forecast_confirm.parquet")
window = window.merge(lgbm_fc, on=["item_id", "store_id", "date"], how="left")

# attach daily price
window = window.merge(
    prices, on=["item_id", "store_id", "wm_yr_wk"], how="left")

# keep only sampled SKUs, attach arm; each SKU uses its arm's forecast
window = window.merge(
    sample[["item_id", "store_id", "arm", "cat_id", "state_id"]],
    on=["item_id", "store_id", "cat_id", "state_id"], how="inner")
window["fc"] = np.where(
    window["arm"] == "treatment", window["forecast"], window["naive_fc"])

# ---------------------------------------------------------------------------
# 3. Guardrails — must pass BEFORE running section 4
# ---------------------------------------------------------------------------
bias = (window.groupby("arm", observed=True)
        .apply(lambda g: (g["fc"] - g["units_sold"]).mean()))
coverage = (window.groupby(["item_id", "store_id"], observed=True)["fc"]
            .count().min())
print(f"Bias by arm:\n{bias}\nMin days of forecast per SKU: {coverage}")
assert coverage == 28, "GUARDRAIL TRIP: incomplete forecast coverage"
# bias-parity check (within ±10%) reviewed manually per design doc

# ---------------------------------------------------------------------------
# 4. UNBLINDING — pre-registered primary analysis only
# ---------------------------------------------------------------------------
window["kpi"] = (
    window["sell_price"] * np.minimum(window["fc"], window["units_sold"])
    - COST_OVER * window["sell_price"]
      * np.maximum(0, window["fc"] - window["units_sold"])
    - COST_UNDER * window["sell_price"]
      * np.maximum(0, window["units_sold"] - window["fc"]))

per_sku = (window.groupby(["item_id", "store_id", "arm", "cat_id",
                           "state_id"], observed=True)["kpi"]
           .mean().reset_index())

t_kpi = per_sku.loc[per_sku["arm"] == "treatment", "kpi"]
c_kpi = per_sku.loc[per_sku["arm"] == "control", "kpi"]

t_stat, p = stats.ttest_ind(t_kpi, c_kpi, equal_var=False)
lift = t_kpi.mean() - c_kpi.mean()
pooled_sd = np.sqrt((t_kpi.var() + c_kpi.var()) / 2)
cohens_d = lift / pooled_sd

boot = rng.choice(t_kpi, (10_000, len(t_kpi))).mean(1) \
     - rng.choice(c_kpi, (10_000, len(c_kpi))).mean(1)
ci_lo, ci_hi = np.percentile(boot, [2.5, 97.5])

print(f"\nControl mean KPI:   ${c_kpi.mean():.2f}")
print(f"Treatment mean KPI: ${t_kpi.mean():.2f}")
print(f"Lift: ${lift:+.2f}/SKU/day  (v1: +$12.08 on a top-200 population)")
print(f"Welch t={t_stat:+.3f}, p={p:.4f}  |  d={cohens_d:+.3f}")
print(f"95% bootstrap CI: [${ci_lo:+.2f}, ${ci_hi:+.2f}]")

per_sku.to_parquet(ROOT / "data/processed/confirmation_per_sku.parquet",
                   index=False)

# ---------------------------------------------------------------------------
# 5. Exploratory cuts (flag as exploratory in the memo)
#    - by category, by state
#    - top-200-revenue subgroup = direct replication of v1
#    - cost-coefficient sensitivity: (0.10, 2.00) and (0.30, 0.50)
# ---------------------------------------------------------------------------
for col in ("cat_id", "state_id"):
    for level, g in per_sku.groupby(col, observed=True):
        tt = g.loc[g["arm"] == "treatment", "kpi"]
        cc = g.loc[g["arm"] == "control", "kpi"]
        _, pp = stats.ttest_ind(tt, cc, equal_var=False)
        print(f"{col}={level}: lift ${tt.mean()-cc.mean():+.2f}, p={pp:.3f} "
              f"(n={len(g)}) [exploratory]")
