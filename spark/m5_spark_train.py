"""
Optional extension: train the direct long-lag model per store, in parallel with Spark.

notebooks/direct_long_lag_forecast.py trains ONE global LightGBM on the long-lag
features. Because every feature is lagged >= 28 days, the whole 28-day test
window can be predicted in one call (no recursion), which makes the model easy
to distribute: here Spark runs groupBy("store_id").applyInPandas(...) and fits
10 store-level models at the same time.

Same splits and Tweedie hyperparameters as the direct script:
  train <= 2016-03-27, early-stopping val 2016-03-28..2016-04-24,
  test 2016-04-25..2016-05-22 (the dashboard's forecast window)

Output has the same schema as data/processed/direct_forecast.parquet:
  item_id, store_id, date, units_sold, forecast   (853,720 rows on the full data)

Usage (from the repo root, after building the direct features):
  python spark/m5_spark_features.py --feature-set direct
  python spark/m5_spark_train.py
Databricks: %pip install lightgbm, then call train(spark, features_path, out_path).
"""
import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd
from pyspark.sql import functions as F

from m5_spark_features import get_spark

ROOT = Path(__file__).resolve().parents[1]
TRAIN_END = pd.Timestamp("2016-03-27")
VAL_END = pd.Timestamp("2016-04-24")

# store_id / state_id are constant inside one store's model, so they are dropped
CATEGORICALS = ["item_id", "dept_id", "cat_id", "event_name_1", "event_type_1"]
FEATURES = CATEGORICALS + [
    "wday", "month", "year", "wm_yr_wk", "snap_ca", "snap_tx", "snap_wi",
    "sell_price", "price_pct_change",
    "lag_28", "lag_35", "lag_56", "roll7_mean_28", "roll28_mean_28", "roll28_std_28",
]
OUT_SCHEMA = "item_id string, store_id string, date timestamp, units_sold short, forecast double"


def train_store(pdf: pd.DataFrame) -> pd.DataFrame:
    import lightgbm as lgb

    pdf["date"] = pd.to_datetime(pdf["date"])
    for c in CATEGORICALS:
        pdf[c] = pdf[c].astype("category")

    train = pdf[(pdf["date"] <= TRAIN_END) & pdf["lag_56"].notna()]
    val = pdf[(pdf["date"] > TRAIN_END) & (pdf["date"] <= VAL_END)]
    test = pdf[pdf["date"] > VAL_END]

    model = lgb.LGBMRegressor(
        objective="tweedie", tweedie_variance_power=1.1,
        learning_rate=0.05, num_leaves=128,
        feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1,
        n_estimators=2000, n_jobs=4, verbose=-1,
    )
    model.fit(
        train[FEATURES], train["units_sold"],
        eval_set=[(val[FEATURES], val["units_sold"])], eval_metric="rmse",
        callbacks=[lgb.early_stopping(50, verbose=False)],
    )
    return pd.DataFrame({
        "item_id": test["item_id"].astype(str).values,
        "store_id": test["store_id"].values,
        "date": test["date"].values,
        "units_sold": test["units_sold"].values,
        "forecast": np.clip(model.predict(test[FEATURES]), 0, None),
    })


def train(spark, features, out):
    t0 = time.perf_counter()
    df = spark.read.parquet(str(features)).select("store_id", "date", "units_sold", *FEATURES)
    preds = df.groupBy("store_id").applyInPandas(train_store, OUT_SCHEMA)
    preds.write.mode("overwrite").parquet(str(out))
    elapsed = time.perf_counter() - t0

    preds = spark.read.parquet(str(out))
    err = F.col("units_sold") - F.col("forecast")
    r = preds.agg(F.count("*").alias("n"), F.sqrt(F.avg(err * err)).alias("rmse"),
                  F.avg(F.abs(err)).alias("mae"), F.avg(-err).alias("bias")).first()
    print(f"[spark per-store direct] {r.n:,} forecast rows in {elapsed:,.1f}s  "
          f"RMSE={r.rmse:.3f}  MAE={r.mae:.3f}  bias={r.bias:+.3f}  (v1 recursive RMSE: 2.104)")
    return elapsed, r.rmse


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--features", default=str(ROOT / "data/processed/features_spark_direct"))
    p.add_argument("--out", default=str(ROOT / "data/processed/spark_direct_forecast"))
    a = p.parse_args()
    train(get_spark("m5-train"), a.features, a.out)
