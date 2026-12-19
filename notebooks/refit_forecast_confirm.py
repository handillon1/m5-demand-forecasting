"""
Refit lgbm_v1 with training extended through d_1913 and generate the
recursive 28-day treatment forecast for the confirmation window
(d_1914-d_1941, 2016-05-23 -> 2016-06-19).

Output: ../data/processed/lgbm_forecast_confirm.parquet
        (item_id, store_id, date, forecast) — consumed by
        notebooks/confirmation_ab_test.py, section 2.

This is the standalone-script equivalent of re-running
03_lightgbm_forecast.ipynb with the training cutoff moved forward.
Run AFTER section 1 of confirmation_ab_test.py (needs the 800-SKU
assignment file), but BEFORE unblinding. This script never touches the
KPI, so running it does not break the blind.

Same v1 feature set (lag_7/lag_28/roll7/roll28/roll7_std) and Tweedie
hyperparameters — the confirmation tests the *same model*, not a new one.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import lightgbm as lgb

ROOT = Path(__file__).resolve().parents[1]

HORIZON = 28
TRAIN_END = "2016-04-24"   # d_1885: train on everything before validation
VAL_END   = "2016-05-22"   # d_1886-d_1913 used for early stopping only
                           # -> all data through d_1913 informs the fit,
                           #    none of it comes from the test window
FC_DATES = pd.date_range("2016-05-23", periods=HORIZON)

# ---------------------------------------------------------------------------
# 1. Long-format panel from the evaluation file (has d_1 .. d_1941)
# ---------------------------------------------------------------------------
sales = pd.read_csv(ROOT / "data/raw/sales_train_evaluation.csv")
calendar = pd.read_csv(ROOT / "data/raw/calendar.csv", parse_dates=["date"])
prices = pd.read_csv(ROOT / "data/raw/sell_prices.csv")

id_cols = ["item_id", "store_id", "dept_id", "cat_id", "state_id"]
d_cols = [c for c in sales.columns if c.startswith("d_")]

df = sales[id_cols + d_cols].melt(
    id_vars=id_cols, var_name="d", value_name="units_sold")
df = df.merge(
    calendar[["d", "date", "wm_yr_wk", "wday", "month", "year",
              "snap_CA", "snap_TX", "snap_WI",
              "event_name_1", "event_type_1"]],
    on="d")
df = df.merge(prices, on=["item_id", "store_id", "wm_yr_wk"], how="left")
df = df.rename(columns={"snap_CA": "snap_ca", "snap_TX": "snap_tx",
                        "snap_WI": "snap_wi"})
df = df.sort_values(id_cols[:2] + ["date"]).reset_index(drop=True)

# drop leading rows before a SKU was first stocked (price is null)
df = df[df["sell_price"].notna()].copy()

# ---------------------------------------------------------------------------
# 2. v1 features
# ---------------------------------------------------------------------------
keys = ["item_id", "store_id"]
grp = df.groupby(keys, observed=True, sort=False)["units_sold"]
df["lag_7"] = grp.shift(7)
df["lag_28"] = grp.shift(28)

# Rolling stats on the 1-day-shifted series, fully vectorized (Cython path).
# groupby(...).rolling(...) returns a MultiIndex of (group keys, original
# row index); dropping the key levels leaves the original index, so the
# assignment aligns row-for-row with df.
print("computing rolling features (1-2 min)...")
df["shift1"] = grp.shift(1)
gs = df.groupby(keys, observed=True, sort=False)["shift1"]
df["roll7_mean"] = gs.rolling(7).mean().droplevel([0, 1])
df["roll28_mean"] = gs.rolling(28).mean().droplevel([0, 1])
df["roll7_std"] = gs.rolling(7).std().droplevel([0, 1])
df = df.drop(columns="shift1")
print("features done")
df["price_pct_change"] = (
    df.groupby(["item_id", "store_id"], observed=True)["sell_price"]
      .pct_change(7))

CATEGORICALS = ["item_id", "store_id", "dept_id", "cat_id", "state_id",
                "event_name_1", "event_type_1"]
for c in CATEGORICALS:
    df[c] = df[c].astype("category")

FEATURES = (CATEGORICALS
            + ["wday", "month", "year", "wm_yr_wk",
               "snap_ca", "snap_tx", "snap_wi",
               "sell_price", "price_pct_change",
               "lag_7", "lag_28", "roll7_mean", "roll28_mean", "roll7_std"])

# ---------------------------------------------------------------------------
# 3. Refit (global model: ALL series in training, as in v1)
# ---------------------------------------------------------------------------
train = df[df["date"] <= TRAIN_END].dropna(subset=["lag_28"])
val   = df[(df["date"] > TRAIN_END) & (df["date"] <= VAL_END)]

model = lgb.LGBMRegressor(
    objective="tweedie", tweedie_variance_power=1.1,
    learning_rate=0.05, num_leaves=128,
    feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1,
    n_estimators=2000)
model.fit(train[FEATURES], train["units_sold"],
          eval_set=[(val[FEATURES], val["units_sold"])],
          eval_metric="rmse",
          callbacks=[lgb.early_stopping(50), lgb.log_evaluation(100)])

# cache the fitted model so a crash after this point doesn't cost a retrain
import joblib
joblib.dump(model, ROOT / "models/lgbm_confirm.pkl")

# ---------------------------------------------------------------------------
# 4. Recursive 28-day prediction — restricted to the 800 sampled SKUs
#    (treatment forecasts are only needed for the experiment sample;
#    cuts the recursion from 30,490 series to 800)
# ---------------------------------------------------------------------------
sample = pd.read_csv(ROOT / "data/processed/confirmation_assignment.csv")
keys = sample[["item_id", "store_id"]]
sub = df.merge(keys, on=["item_id", "store_id"], how="inner")

# demand matrix: one row per series, one column per date, actuals to d_1913
hist = (sub[sub["date"] <= VAL_END]
        .pivot_table(index=["item_id", "store_id"], columns="date",
                     values="units_sold", observed=True)
        .sort_index())
H = hist.to_numpy(dtype=float)                       # (800, n_days)

# static per-series metadata
meta = (sub[CATEGORICALS].drop_duplicates(["item_id", "store_id"])
        .set_index(["item_id", "store_id"]).loc[hist.index].reset_index(drop=False))

# the merge with the CSV's plain-text keys stripped the category dtype;
# restore the EXACT training categories or LightGBM rejects the predict frame
for c in ["item_id", "store_id", "dept_id", "cat_id", "state_id"]:
    meta[c] = pd.Categorical(meta[c], categories=df[c].cat.categories)

cal = calendar.set_index("date")
price_lookup = prices.set_index(["item_id", "store_id", "wm_yr_wk"])["sell_price"]

rows = []
for step, dt in enumerate(FC_DATES):
    X = meta.copy()
    crow = cal.loc[dt]
    X["wday"], X["month"], X["year"] = crow["wday"], crow["month"], crow["year"]
    X["wm_yr_wk"] = crow["wm_yr_wk"]
    X["snap_ca"], X["snap_tx"], X["snap_wi"] = (
        crow["snap_CA"], crow["snap_TX"], crow["snap_WI"])
    X["event_name_1"] = pd.Categorical(
        [crow["event_name_1"]] * len(X),
        categories=df["event_name_1"].cat.categories)
    X["event_type_1"] = pd.Categorical(
        [crow["event_type_1"]] * len(X),
        categories=df["event_type_1"].cat.categories)

    idx = pd.MultiIndex.from_frame(X[["item_id", "store_id"]])
    X["sell_price"] = price_lookup.reindex(
        [(i, s, crow["wm_yr_wk"]) for i, s in idx]).to_numpy()
    wk_back = cal.loc[dt - pd.Timedelta(days=7), "wm_yr_wk"]
    price_back = price_lookup.reindex(
        [(i, s, wk_back) for i, s in idx]).to_numpy()
    X["price_pct_change"] = X["sell_price"] / price_back - 1

    # lag features from H — past forecasts already appended as pseudo-actuals
    X["lag_7"] = H[:, -7]
    X["lag_28"] = H[:, -28]
    X["roll7_mean"] = H[:, -7:].mean(axis=1)
    X["roll28_mean"] = H[:, -28:].mean(axis=1)
    X["roll7_std"] = H[:, -7:].std(axis=1, ddof=1)

    pred = np.clip(model.predict(X[FEATURES]), 0, None)
    H = np.column_stack([H, pred])                  # feed forward
    rows.append(pd.DataFrame({"item_id": hist.index.get_level_values(0),
                              "store_id": hist.index.get_level_values(1),
                              "date": dt, "forecast": pred}))

out = pd.concat(rows, ignore_index=True)
out.to_parquet(ROOT / "data/processed/lgbm_forecast_confirm.parquet", index=False)
print(f"Wrote {len(out):,} forecasts "
      f"({out[['item_id','store_id']].drop_duplicates().shape[0]} SKUs x "
      f"{HORIZON} days)")
