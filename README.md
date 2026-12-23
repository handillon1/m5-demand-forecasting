# Retail Demand Forecasting — M5 Dataset

> A Data Science Product Manager project: end-to-end demand forecasting with **SQL + Python + PySpark + Tableau + Power BI**, framed as a real DS-PM workflow — PRD → warehouse → model → pre-registered A/B test → executive memo → dashboards.

**[Tableau dashboard](https://public.tableau.com/app/profile/dillon.han3625/viz/5DemandForecastPilotResults/M5ForecastDashboard)** · **[Power BI dashboard](powerbi/)** (file in this repo)

---

## TL;DR

Built an end-to-end retail demand-forecasting solution on the M5 dataset (3,049 products × 10 stores × 1,941 days = 59M sales rows).

- **Forecast accuracy:** a LightGBM model with a Tweedie objective cuts forecast error by **25.6%** (RMSE) versus a seasonal-naive baseline, with similar gains in every category (25.0–27.5%).
- **Business impact:** scoring the same 200 top-revenue products under both forecasts, LightGBM raises cost-adjusted margin by **$6.18 per product per day (+15.1%)**, 95% CI $4.75–$7.61, p < 0.001, and earns more on **84%** of them. Across all 30,100 eligible products, that's **about $9.7M a year** (offline estimate).
- **Recommendation** ([PM memo](docs/PM_memo.md)): phased rollout starting with Foods, confirmed by a live store pilot.
- **Validation:** the pre-registered randomized comparison had reported +$12.08 (+31.9%). About half of that came from the treatment group's products already earning more; the paired comparison removes that difference (see [experiment design](docs/experiment_design.md)).

![LightGBM earns more margin on 84% of the top 200 products](docs/img/15_paired_margin.png)

---

## Headline results

| Phase | Result |
|---|---|
| **Data engineering** | PostgreSQL star schema loading 59M rows via bulk COPY (~3 min for the sales fact table). |
| **Spark feature pipeline** | Feature engineering rebuilt in PySpark with window functions over all 59M sales rows. Output matches `features.parquet` exactly (31,740,090 rows, 0 differing values). About **1.9× faster than pandas** on the same PC (123–141 s vs 216–289 s), and it still finishes with only 4 GB of memory, while pandas ran out of memory on a 7 GB machine. |
| **Modeling** | LightGBM Tweedie reduces 28-day-horizon **RMSE by 25.6%** vs. seasonal-naive (MAE 1.28 → 1.05, bias within ±3%). Gains in every category: Foods 25.0%, Hobbies 27.2%, Household 27.5%. |
| **A/B test** | Same 200 products, both forecasts: **+$6.18/product/day (+15.1%), p < 0.001**, LightGBM better on 84%. Significant under all three cost scenarios (+12.2% to +29.2%). |
| **Business impact** | All 30,100 eligible products: **+$745K over the 28-day window, ~$9.7M annualized** (Foods ~$5.5M, Household ~$3.1M, Hobbies ~$1.2M). |

---

## Documents (read in this order)

| Document | Purpose |
|---|---|
| [`docs/PRD.md`](docs/PRD.md) | Product Requirements Doc — problem, goal, success metrics, RACI, risks. |
| [`docs/experiment_design.md`](docs/experiment_design.md) | Pre-registered A/B test plan, plus a post-script on what was actually run and why the main analysis changed. |
| [`docs/model_card.md`](docs/model_card.md) | Model detail: training data, architecture, performance, failure modes, ethics. |
| [`docs/PM_memo.md`](docs/PM_memo.md) | 1-page executive memo with the rollout recommendation (simulated business case). |

---

## Dashboards

**Power BI** — three pages: executive summary, forecast vs. actual sales, and A/B test lift by category and state, with filters down to store and product. File: [`powerbi/Forecasting Dashboard.pbix`](powerbi/).

![Power BI dashboard](docs/img/powerbi_dashboard.png)

**Tableau Public** — [M5 Demand Forecast Dashboard](https://public.tableau.com/app/profile/dillon.han3625/viz/5DemandForecastPilotResults/M5ForecastDashboard), built from the CSVs in `tableau/data/`.

---

## Project structure

```
m5-demand-forecasting/
├── README.md
├── LICENSE
├── requirements.txt
├── .gitignore
├── data/
│   ├── raw/                      ← M5 CSVs (gitignored — download from Kaggle)
│   └── processed/                ← parquet outputs (gitignored)
├── sql/
│   ├── 01_create_schema.sql      ← PostgreSQL star schema
│   ├── 02_dimensions.sql         ← dim_item, dim_store, dim_date
│   ├── 03_fact_sales.sql         ← 59M-row fact table
│   └── 04_views_features.sql     ← lightweight feature view
├── spark/
│   ├── m5_spark_features.py      ← PySpark feature pipeline (raw CSVs → features, window functions)
│   ├── validate_features.py      ← row-by-row check against features.parquet
│   ├── benchmark_pandas_features.py ← same pipeline in pandas, for the benchmark
│   ├── m5_spark_train.py         ← optional: 10 store-level LightGBM models in parallel
│   └── requirements-spark.txt
├── notebooks/
│   ├── 00_load_raw.ipynb         ← CSV → Postgres via psycopg2 COPY
│   ├── 01_eda.ipynb              ← EDA charts + "what a PM should know"
│   ├── 02_features.ipynb         ← lag, rolling and price features → features.parquet
│   ├── 03_lightgbm_forecast.ipynb ← seasonal-naive baseline, training, recursive 28-day forecast
│   ├── 04_ab_test_analytics.ipynb ← pre-registered A/B test + paired analysis + impact
│   └── 05_quantile_forecasts.ipynb ← quantile (probabilistic) forecasts
├── powerbi/                      ← Power BI dashboard
├── tableau/
│   └── data/                     ← CSV inputs for the Tableau dashboard
└── docs/
    ├── PRD.md
    ├── experiment_design.md
    ├── model_card.md
    ├── PM_memo.md
    └── img/                      ← charts used in the docs
```

---

## How to reproduce

### Prerequisites

- Python 3.11+
- PostgreSQL 15+ running locally (database name `demand_forecasting`)
- Kaggle account to download the M5 dataset (~450 MB)
- Optional: Tableau Public Desktop or Power BI Desktop to edit the dashboards

### Setup

```bash
# 1. Clone the repo
git clone https://github.com/handillon1/m5-demand-forecasting.git
cd m5-demand-forecasting

# 2. Create a Python environment and install dependencies
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. Download M5 data
# Visit https://www.kaggle.com/competitions/m5-forecasting-accuracy/data
# Place these into data/raw/:
#   - sales_train_evaluation.csv
#   - calendar.csv
#   - sell_prices.csv

# 4. Create the Postgres database
psql -U postgres -c "CREATE DATABASE demand_forecasting;"
```

The notebooks read the Postgres password from the `PG_PASSWORD` environment variable and ask for it if it isn't set.

### Run the pipeline

```bash
# Phase 1: Build the warehouse
psql -U postgres -d demand_forecasting -f sql/01_create_schema.sql
# Load calendar.csv and sell_prices.csv into m5.raw_calendar and m5.raw_prices
# (e.g. pgAdmin's Import tool or psql's \copy), then load and melt the sales file:
jupyter notebook notebooks/00_load_raw.ipynb       # melts sales and bulk-loads it with COPY
psql -U postgres -d demand_forecasting -f sql/02_dimensions.sql
psql -U postgres -d demand_forecasting -f sql/03_fact_sales.sql
psql -U postgres -d demand_forecasting -f sql/04_views_features.sql

# Phase 2: EDA and features
jupyter notebook notebooks/01_eda.ipynb
jupyter notebook notebooks/02_features.ipynb

# Phase 3: Baseline and LightGBM forecast
jupyter notebook notebooks/03_lightgbm_forecast.ipynb

# Phase 4: A/B test and business impact
jupyter notebook notebooks/04_ab_test_analytics.ipynb

# Extension: quantile forecasts
jupyter notebook notebooks/05_quantile_forecasts.ipynb
```

Each notebook runs top to bottom from a fresh kernel and uses parquet caches to keep re-runs fast.

### Optional: Spark feature pipeline

`spark/m5_spark_features.py` builds the same features as `02_features.ipynb`, straight from the raw CSVs, with PySpark. It needs Java 17 or 21 (`JAVA_HOME` set). On Windows, Spark also needs `winutils.exe` and `hadoop.dll` (Hadoop 3.x) in `%HADOOP_HOME%\bin` to write Parquet; if it reports `UnsatisfiedLinkError ... NativeIO$Windows.access0`, copy `hadoop.dll` into `C:\Windows\System32` too. Running it in WSL avoids all of this.

```bash
pip install -r spark/requirements-spark.txt

python spark/m5_spark_features.py              # → data/processed/features_spark_v1/
python spark/validate_features.py data/processed/features_spark_v1 data/processed/features.parquet
python spark/benchmark_pandas_features.py      # pandas version of the same job, for timing
```

Spark uses 4 GB of memory by default; set `M5_SPARK_MEMORY=8g` on a 16 GB machine. The output is a folder of Parquet files; `pd.read_parquet` reads it like a single file, and it can replace `features.parquet` in notebook 03 after casting the ID and event columns to `category`.

Both scripts time the whole job: read the CSVs, reshape, join, build features, write Parquet.

| Engine | Machine | Rows out | Time (2 runs) |
|---|---|---|---|
| Spark 4.3, local mode (4 GB) | Windows PC, 22 threads, 32 GB RAM | 31,740,090 | 123 s, 141 s |
| pandas | same PC | 31,740,090 | 216 s, 289 s |
| Spark 4.3, local mode (4 GB) | Linux, 2 cores, 7 GB RAM | 31,740,090 | 286 s |
| pandas 3.0 | same Linux machine | — | out of memory |

---

## Methodology highlights

- **PostgreSQL bulk loading via `COPY`** is 5–10× faster than ORM-based `to_sql` for the 59M-row sales fact table. Wide-format CSV (1,941 daily columns) is melted in pandas first because Postgres caps tables at 1,600 columns.
- **Spark window functions for features.** Lags and rolling statistics are `Window.partitionBy("item_id", "store_id").orderBy("date")` with row frames (`rowsBetween(-7, -1)` = the 7 days before today). Features are computed over the full 2011–2016 history and then filtered, so every rolling window is complete, and the result is checked value by value against the pandas output.
- **Recursive 28-day prediction** uses the model's own outputs to update lag features each day. Day-28 forecasts are built entirely from model-generated lag values — error compounds across the horizon and is one of the known failure modes documented in the [model card](docs/model_card.md).
- **Tweedie objective** in LightGBM handles M5's heavy zero-inflation (73% of product-days have zero sales). Standard regression loss would bias the forecast toward over-prediction on slow movers.
- **Cost-adjusted margin KPI** uses asymmetric over/under-stock penalties (20% / 100% of unit price) to reflect retail economics, with results reported under two alternative cost scenarios.
- **Paired A/B analysis.** The test was pre-registered as a randomized comparison of two groups of products. Because it's an offline evaluation, both forecasts exist for every product, so each product can be compared with itself. That paired comparison is the main result: it removes product-to-product differences between the groups, which had roughly doubled the randomized estimate. The [experiment design doc](docs/experiment_design.md) records the pre-registered result, the deviation, and why.
- **Absolute bias guardrail.** The pre-registered guardrail compared treatment bias with control bias, which tripped because control's bias is near zero. On an absolute rule (bias within ±3% of mean sales), LightGBM passes and seasonal-naive does not.

---

## Extensions (completed)

- **Quantile regression for prediction intervals.** Trained 5 LightGBM models at q = 0.025, 0.25, 0.5, 0.75 and 0.975 to produce 1-day-ahead probabilistic forecasts. The 95% interval contains 97.3% of actual values (target 95%), so it is slightly too wide. Restricted to days with positive demand, all quantiles under-predict (the median covers only 19.7% of actuals vs a 50% target), a standard zero-inflation problem in quantile regression. Documented in the [model card](docs/model_card.md#probabilistic-forecasts-quantile-regression-extension); the fix (a two-stage hurdle model) is deferred to v2.

---

## What I would do next (v2 roadmap)

1. **Live store pilot** before production deployment. The offline paired result is conclusive, but it assumes stock follows the forecast exactly; a live pilot measures real stock-outs and over-stock.
2. **Hurdle model for probabilistic forecasts** — a P(units > 0) classifier feeding a conditional quantile model, to fix the under-prediction found in the quantile extension.
3. **Hierarchical reconciliation (MinT)** so store-level forecasts sum cleanly to state and total — required for top-down inventory rollups.
4. **Cold-start handling** via item-similarity embeddings derived from `dept_id` × `cat_id` × launch-week peers.
5. **MLflow tracking** around model training for experiment versioning.
6. **Refactor `notebooks/` → `src/` modules** (`features.py`, `train.py`, `evaluate.py`, `ab_test.py`) for a production-style codebase.

---

## Data source & license

- Sales / calendar / price data: M5 Forecasting Competition (Kaggle, released by Walmart × University of Nicosia, 2020). See the [Kaggle competition page](https://www.kaggle.com/competitions/m5-forecasting-accuracy) for the original license and use restrictions.
- All code and documentation in this repository: MIT License (see [LICENSE](LICENSE)).

---

## Contact

Dillon Han — handillon1@gmail.com