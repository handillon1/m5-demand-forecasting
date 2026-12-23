"""
Check that the Spark features match a reference parquet, row for row.

Usage (from the repo root):
  # against the features.parquet notebook 03 was trained on
  python spark/validate_features.py data/processed/features_spark_v1 data/processed/features.parquet

Prints row counts, then for every numeric feature: how many rows differ by
more than 1e-4 and how many rows are null in one file but not the other.
Exit code 1 if anything differs.
"""
import sys

from pyspark.sql import functions as F

from m5_spark_features import get_spark

KEYS = ["item_id", "store_id", "date"]
TOL = 1e-4


def main(spark_path, ref_path):
    spark = get_spark("m5-validate")
    a = spark.read.parquet(spark_path).withColumn("date", F.to_date("date"))
    b = spark.read.parquet(ref_path).withColumn("date", F.to_date("date"))

    na, nb = a.count(), b.count()
    print(f"rows: spark={na:,}  reference={nb:,}  {'OK' if na == nb else 'MISMATCH'}")

    num_cols = [c for c, t in a.dtypes if c in b.columns and c not in KEYS
                and t in ("float", "double", "int", "smallint", "bigint")]
    j = a.select(*KEYS, *[F.col(c).alias(f"a_{c}") for c in num_cols]).join(
        b.select(*KEYS, *[F.col(c).alias(f"b_{c}") for c in num_cols]), KEYS, "full_outer")

    aggs = []
    for c in num_cols:
        x, y = F.col(f"a_{c}"), F.col(f"b_{c}")
        aggs += [
            F.sum((F.abs(x - y) > TOL).cast("int")).alias(f"{c}__diff"),
            F.sum((x.isNull() != y.isNull()).cast("int")).alias(f"{c}__null"),
        ]
    r = j.agg(*aggs).first().asDict()

    bad = na != nb
    print(f"{'column':<20}{'value diffs':>14}{'null mismatches':>18}")
    for c in num_cols:
        d, n = r[f"{c}__diff"] or 0, r[f"{c}__null"] or 0
        bad |= bool(d or n)
        print(f"{c:<20}{d:>14,}{n:>18,}")
    print("RESULT:", "MATCH" if not bad else "DIFFERENCES FOUND")
    return not bad


if __name__ == "__main__":
    sys.exit(0 if main(sys.argv[1], sys.argv[2]) else 1)
