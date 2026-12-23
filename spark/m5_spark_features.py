"""
PySpark rewrite of the project's feature engineering.

Reads the raw M5 CSVs in data/raw/, melts sales to long format (59,181,090 rows),
joins calendar + prices, and builds lag / rolling / price features with Spark
window functions.

Feature sets:

  --feature-set v1      (default) the same 23 columns and 31,740,090 rows as
                        data/processed/features.parquet from notebooks/02_features.ipynb:
                        lag_7, lag_28, roll7_mean, roll28_mean, roll7_std, price_pct_change
  --feature-set direct  long-lag features (every lag >= the 28-day horizon), used by
                        spark/m5_spark_train.py: lag_28, lag_35, lag_56, roll7_mean_28,
                        roll28_mean_28, roll28_std_28, price_pct_change

Usage (from the repo root):
  python spark/m5_spark_features.py                      # -> data/processed/features_spark_v1/
  python spark/validate_features.py data/processed/features_spark_v1 data/processed/features.parquet

Memory: Spark uses 4 GB by default; set M5_SPARK_MEMORY=8g on a 16 GB machine.

Databricks: put the three CSVs in a Volume, then in a notebook
  from m5_spark_features import build_features
  build_features(spark, "/Volumes/workspace/default/m5", "/Volumes/workspace/default/m5/features_v1", "v1")
"""
import argparse
import time
from pathlib import Path

from pyspark.sql import SparkSession, Window
from pyspark.sql import functions as F

ROOT = Path(__file__).resolve().parents[1]

ID_COLS = ["item_id", "dept_id", "cat_id", "store_id", "state_id"]
KEYS = ["item_id", "store_id"]

# Same row window as the existing parquet files:
#   v1:     features.parquet covers 2013-07-17 .. 2016-05-22 (31,740,090 rows)
#   direct: sales_3yr starts 2013-06-19; the direct script trains from the first
#           row with a lag_56, i.e. 2013-08-14
DEFAULT_START = {"v1": "2013-07-17", "direct": "2013-08-14"}
DEFAULT_END = "2016-05-22"

# Column order of features.parquet, so pandas code downstream sees the same frame
V1_COLUMNS = [
    "item_id", "store_id", "date", "units_sold", "wm_yr_wk", "wday", "month", "year",
    "event_name_1", "event_type_1", "snap_ca", "snap_tx", "snap_wi", "sell_price",
    "dept_id", "cat_id", "state_id",
    "lag_7", "lag_28", "roll7_mean", "roll28_mean", "roll7_std", "price_pct_change",
]
DIRECT_FEATURES = [
    "lag_28", "lag_35", "lag_56",
    "roll7_mean_28", "roll28_mean_28", "roll28_std_28", "price_pct_change",
]


def load_panel(spark, data):
    """Raw CSVs -> one row per (item, store, day) with calendar and price columns."""
    sales = spark.read.csv(f"{data}/sales_train_evaluation.csv", header=True)
    day_cols = [c for c in sales.columns if c.startswith("d_")]
    long = (
        sales.select(*ID_COLS, *day_cols)
        .unpivot(ID_COLS, day_cols, "d", "units_sold")
        .withColumn("units_sold", F.col("units_sold").cast("short"))
    )

    cal = (
        spark.read.csv(f"{data}/calendar.csv", header=True, inferSchema=True)
        .select(
            "d", F.col("date").cast("timestamp").alias("date"),
            *[F.col(c).cast("short").alias(c) for c in ("wm_yr_wk", "wday", "month", "year")],
            "event_name_1", "event_type_1",
            F.col("snap_CA").cast("short").alias("snap_ca"),
            F.col("snap_TX").cast("short").alias("snap_tx"),
            F.col("snap_WI").cast("short").alias("snap_wi"),
        )
    )
    prices = (
        spark.read.csv(f"{data}/sell_prices.csv", header=True, inferSchema=True)
        .withColumn("wm_yr_wk", F.col("wm_yr_wk").cast("short"))
        .withColumn("sell_price", F.col("sell_price").cast("float"))
    )
    return (
        long.join(F.broadcast(cal), "d")
        .join(prices, ["store_id", "item_id", "wm_yr_wk"], "left")
        .drop("d")
    )


def add_features(df, feature_set):
    w = Window.partitionBy(*KEYS).orderBy("date")
    y = F.col("units_sold")

    def roll(fn, lo, hi):  # aggregate over rows [i-lo, i-hi]
        return fn(y).over(w.rowsBetween(-lo, -hi)).cast("float")

    if feature_set == "v1":
        # pandas: shift(7), shift(28), shift(1).rolling(7/28).mean(), shift(1).rolling(7).std()
        df = (
            df.withColumn("lag_7", F.lag(y, 7).over(w).cast("float"))
            .withColumn("lag_28", F.lag(y, 28).over(w).cast("float"))
            .withColumn("roll7_mean", roll(F.avg, 7, 1))
            .withColumn("roll28_mean", roll(F.avg, 28, 1))
            .withColumn("roll7_std", roll(F.stddev_samp, 7, 1))  # ddof=1, same as pandas
        )
    else:
        # pandas: shift(28/35/56), shift(28).rolling(7/28).mean(), shift(28).rolling(28).std()
        df = (
            df.withColumn("lag_28", F.lag(y, 28).over(w).cast("float"))
            .withColumn("lag_35", F.lag(y, 35).over(w).cast("float"))
            .withColumn("lag_56", F.lag(y, 56).over(w).cast("float"))
            .withColumn("roll7_mean_28", roll(F.avg, 34, 28))
            .withColumn("roll28_mean_28", roll(F.avg, 55, 28))
            .withColumn("roll28_std_28", roll(F.stddev_samp, 55, 28))
        )
    # pandas: groupby(...)["sell_price"].pct_change(7)
    return df.withColumn(
        "price_pct_change",
        (F.col("sell_price") / F.lag("sell_price", 7).over(w) - 1).cast("float"),
    )


def build_features(spark, data, out, feature_set="v1", start=None, end=DEFAULT_END):
    start = start or DEFAULT_START[feature_set]
    t0 = time.perf_counter()

    # Features are computed on the FULL history (from 2011-01-29) and only then
    # filtered, so every rolling window in the output is complete.
    df = add_features(load_panel(spark, data), feature_set)
    df = df.filter(F.col("date").between(F.lit(start).cast("timestamp"), F.lit(end).cast("timestamp")))

    cols = V1_COLUMNS if feature_set == "v1" else V1_COLUMNS[:17] + DIRECT_FEATURES
    df.select(*cols).write.mode("overwrite").parquet(str(out))
    elapsed = time.perf_counter() - t0

    rows = spark.read.parquet(str(out)).count()
    print(f"[spark {feature_set}] wrote {rows:,} rows to {out} in {elapsed:,.1f}s")
    return elapsed, rows


def get_spark(app="m5-features"):
    active = SparkSession.getActiveSession()  # Databricks: reuse the notebook's session
    if active is not None:
        return active
    import os
    spark = (
        SparkSession.builder.appName(app)
        # local mode only; ignored on Databricks. Set M5_SPARK_MEMORY=8g on a 16 GB machine.
        .config("spark.driver.memory", os.environ.get("M5_SPARK_MEMORY", "4g"))
        .config("spark.sql.shuffle.partitions", "64")
        .config("spark.sql.session.timeZone", "UTC")   # keep dates from shifting a day
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--feature-set", choices=["v1", "direct"], default="v1")
    p.add_argument("--data", default=str(ROOT / "data/raw"))
    p.add_argument("--out", default=None, help="default: data/processed/features_spark_<set>")
    p.add_argument("--start", default=None)
    p.add_argument("--end", default=DEFAULT_END)
    a = p.parse_args()
    out = a.out or str(ROOT / f"data/processed/features_spark_{a.feature_set}")
    build_features(get_spark(), a.data, out, a.feature_set, a.start, a.end)
