"""
Option 2: Direct long-lag forecasting — no recursion.

Idea: every history feature uses a lag of >= 28 days (the forecast horizon).
On forecast day, all 28 future days' features can be computed from *actual*
history — the model never consumes its own predictions, so errors don't
compound across the horizon.

Contrast with v1 (03_lightgbm_forecast.ipynb), which uses lag_7 / roll7 and
therefore must predict day-by-day, feeding forecasts back in recursively.

Assumes the long-format sales table from the existing pipeline
(data/processed/sales_3yr.parquet) with columns:
    date, item_id, store_id, dept_id, cat_id, state_id,
    sales, sell_price, wday, month, year, wm_yr_wk,
    snap_ca, snap_tx, snap_wi, event_name_1, event_type_1
"""

from pathlib import Path

import pandas as pd
import numpy as np
import lightgbm as lgb

HORIZON = 28  # forecast horizon in days; ALL lags must be >= this

# project root = parent of the notebooks/ folder this script lives in,
# so the script works no matter which directory you run it from
ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# 1. Load
# ---------------------------------------------------------------------------
df = pd.read_parquet(ROOT / "data/processed/sales_3yr.parquet")
df = df.sort_values(["item_id", "store_id", "date"]).reset_index(drop=True)
grp = df.groupby(["item_id", "store_id"], observed=True)["units_sold"]

# ---------------------------------------------------------------------------
# 2. Long-lag features (every shift >= HORIZON)
# ---------------------------------------------------------------------------
# v1 feature -> option-2 replacement
#   lag_7      -> lag_28          (nearest lag still known 28 days out)
#   lag_28     -> lag_35, lag_56  (add depth to compensate for lost lag_7)
#   roll7_mean -> roll7_mean_28   (7-day mean, shifted 28 days back)
#   roll28_mean-> roll28_mean_28
#   roll7_std  -> roll28_std_28   (longer window: short-window std is noisy
#                                  this far back)
for lag in (28, 35, 56):
    df[f"lag_{lag}"] = grp.shift(lag)

df["roll7_mean_28"] = grp.transform(
    lambda s: s.shift(HORIZON).rolling(7).mean())
df["roll28_mean_28"] = grp.transform(
    lambda s: s.shift(HORIZON).rolling(28).mean())
df["roll28_std_28"] = grp.transform(
    lambda s: s.shift(HORIZON).rolling(28).std())

# Price features are fine as-is: M5 prices are set weekly and known ahead.
df["price_pct_change"] = (
    df.groupby(["item_id", "store_id"], observed=True)["sell_price"]
      .pct_change(7))

CATEGORICALS = ["item_id", "store_id", "dept_id", "cat_id", "state_id",
                "event_name_1", "event_type_1"]
FEATURES = (CATEGORICALS
            + ["wday", "month", "year", "wm_yr_wk",
               "snap_ca", "snap_tx", "snap_wi",
               "sell_price", "price_pct_change",
               "lag_28", "lag_35", "lag_56",
               "roll7_mean_28", "roll28_mean_28", "roll28_std_28"])

for c in CATEGORICALS:
    df[c] = df[c].astype("category")

# ---------------------------------------------------------------------------
# 3. Time-based splits (same windows as v1 — see model_card.md)
# ---------------------------------------------------------------------------
TRAIN_END = "2016-03-27"
VAL_END   = "2016-04-24"   # test window: 2016-04-25 -> 2016-05-22

train = df[df["date"] <= TRAIN_END].dropna(subset=["lag_56"])
val   = df[(df["date"] > TRAIN_END) & (df["date"] <= VAL_END)]
test  = df[df["date"] > VAL_END]

# ---------------------------------------------------------------------------
# 4. Train — same Tweedie setup as lgbm_v1
# ---------------------------------------------------------------------------
model = lgb.LGBMRegressor(
    objective="tweedie",
    tweedie_variance_power=1.1,
    learning_rate=0.05,
    num_leaves=128,
    feature_fraction=0.8,
    bagging_fraction=0.8,
    bagging_freq=1,
    n_estimators=2000,
)
model.fit(
    train[FEATURES], train["units_sold"],
    eval_set=[(val[FEATURES], val["units_sold"])],
    eval_metric="rmse",
    callbacks=[lgb.early_stopping(50), lgb.log_evaluation(100)],
)

# ---------------------------------------------------------------------------
# 5. Predict the full 28-day horizon IN ONE CALL — this is the payoff.
#    Every test-row feature was computed from actual history (shift >= 28),
#    so no recursive loop and no error compounding.
# ---------------------------------------------------------------------------
test = test.copy()
test["forecast"] = np.clip(model.predict(test[FEATURES]), 0, None)

# ---------------------------------------------------------------------------
# 6. Evaluate vs the recursive v1 — per-horizon-day error curve.
#    Expect option 2 to lose slightly on days 1-7 (no fresh lags) and win
#    on days 8-28 (no compounding). The crossover decides the v2 hybrid.
# ---------------------------------------------------------------------------
test["h"] = (test["date"] - pd.Timestamp(VAL_END)).dt.days

rmse_by_day = (test
    .assign(sq_err=(test["units_sold"] - test["forecast"]) ** 2)
    .groupby("h")["sq_err"].mean() ** 0.5)
print("RMSE by horizon day:\n", rmse_by_day.round(3))

overall = np.sqrt(((test["units_sold"] - test["forecast"]) ** 2).mean())
bias = (test["forecast"] - test["units_sold"]).mean()
print(f"\nOverall RMSE: {overall:.3f}  (v1 recursive: 2.104)")
print(f"Bias: {bias:+.3f}            (v1 recursive: -0.025)")

test[["item_id", "store_id", "date", "units_sold", "forecast"]].to_parquet(
    ROOT / "data/processed/direct_forecast.parquet", index=False)
