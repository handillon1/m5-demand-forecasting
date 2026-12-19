"""
Pandas baseline for the Spark benchmark.

Builds the SAME v1 features as spark/m5_spark_features.py, starting from the
SAME raw CSVs and ending with the SAME parquet output, so the two timings are
comparable. The feature code is taken from notebooks/refit_forecast_confirm.py
(section 1-2), the project's own pandas implementation.

Usage (from the repo root):
  python spark/benchmark_pandas_features.py
  python spark/benchmark_pandas_features.py --out C:/spark_out/features_pandas_v1.parquet
"""
import argparse
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
START, END = "2013-07-17", "2016-05-22"


def build(data, out):
    t0 = time.perf_counter()
    sales = pd.read_csv(f"{data}/sales_train_evaluation.csv")
    calendar = pd.read_csv(f"{data}/calendar.csv", parse_dates=["date"])
    prices = pd.read_csv(f"{data}/sell_prices.csv")

    id_cols = ["item_id", "store_id", "dept_id", "cat_id", "state_id"]
    d_cols = [c for c in sales.columns if c.startswith("d_")]
    df = sales[id_cols + d_cols].melt(id_vars=id_cols, var_name="d", value_name="units_sold")
    del sales
    df = df.merge(
        calendar[["d", "date", "wm_yr_wk", "wday", "month", "year",
                  "snap_CA", "snap_TX", "snap_WI", "event_name_1", "event_type_1"]],
        on="d").drop(columns="d")
    df = df.merge(prices, on=["item_id", "store_id", "wm_yr_wk"], how="left")
    df = df.rename(columns={"snap_CA": "snap_ca", "snap_TX": "snap_tx", "snap_WI": "snap_wi"})
    df = df.sort_values(["item_id", "store_id", "date"]).reset_index(drop=True)

    keys = ["item_id", "store_id"]
    grp = df.groupby(keys, observed=True, sort=False)["units_sold"]
    df["lag_7"] = grp.shift(7)
    df["lag_28"] = grp.shift(28)
    df["shift1"] = grp.shift(1)
    gs = df.groupby(keys, observed=True, sort=False)["shift1"]
    df["roll7_mean"] = gs.rolling(7).mean().droplevel([0, 1])
    df["roll28_mean"] = gs.rolling(28).mean().droplevel([0, 1])
    df["roll7_std"] = gs.rolling(7).std().droplevel([0, 1])
    df = df.drop(columns="shift1")
    df["price_pct_change"] = df["sell_price"] / df.groupby(keys, observed=True)["sell_price"].shift(7) - 1

    df = df[(df["date"] >= START) & (df["date"] <= END)]
    # microsecond timestamps (like features.parquet) so Spark can read the file
    df.to_parquet(out, index=False, coerce_timestamps="us", allow_truncated_timestamps=True)
    elapsed = time.perf_counter() - t0
    print(f"[pandas v1] wrote {len(df):,} rows to {out} in {elapsed:,.1f}s")
    return elapsed


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--data", default=str(ROOT / "data/raw"))
    p.add_argument("--out", default=str(ROOT / "data/processed/features_pandas_v1.parquet"))
    a = p.parse_args()
    build(a.data, a.out)
