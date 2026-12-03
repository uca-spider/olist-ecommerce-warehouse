# Olist e-commerce warehouse: ingestion

A Python CLI that loads the nine Olist Brazilian e-commerce CSV files into a BigQuery
dataset, one day at a time. Every row is validated before it is loaded, every refused
row is kept with the reason it was refused, and every run is reconciled: the rows a
file held must equal the rows BigQuery wrote, plus the rows that were refused, plus the
rows belonging to a day the run did not cover.

This is phase 1, the ingestion layer. A dbt star schema and a dashboard come later.

The dataset is from Brazil, covers a fixed historical period from 2016-09-04 to
2018-10-17, and holds 1,550,922 rows across nine files. It is small. This project
therefore demonstrates modelling and pipeline design rather than scale.

## Architecture

```
data/raw CSV  ->  Python ingestion CLI  ->  validate / quarantine  ->  BigQuery dataset `olist_raw`
                                                  |
                                                  +-> BigQuery table `quarantine` (rejected rows with reason)
                                                  +-> BigQuery table `load_audit` (per-table, per-run counts)
```

## The tables

| Table | Rows | Key | Loaded by |
| --- | --- | --- | --- |
| `orders` | 99,441 | `order_id` | day, partitioned on `order_purchase_timestamp` |
| `order_items` | 112,650 | `order_id` + `order_item_id` | day, partitioned on `order_purchase_date` |
| `order_payments` | 103,886 | `order_id` + `payment_sequential` | day, partitioned on `order_purchase_date` |
| `order_reviews` | 99,224 | `review_id` + `order_id` | day, partitioned on `order_purchase_date` |
| `customers` | 99,441 | `customer_id` | full refresh |
| `sellers` | 3,095 | `seller_id` | full refresh |
| `products` | 32,951 | `product_id` | full refresh |
| `geolocation` | 1,000,163 | none | full refresh |
| `product_category_name_translation` | 71 | `product_category_name` | full refresh |

The three child tables have no date of their own, so each takes the purchase date of
its parent order and carries it in an added `order_purchase_date` column. That is the
only column this pipeline adds to any table.

Order purchase dates span 774 days, of which 634 hold at least one order.

## Getting the data

The CSV files are not in this repository. `data/raw/` is git-ignored.

With the Kaggle CLI:

```bash
kaggle datasets download -d olistbr/brazilian-ecommerce -p data/raw --unzip
```

Or download the archive from the dataset page on Kaggle and unzip the nine `.csv`
files into `data/raw/`.

Data: Brazilian E-Commerce Public Dataset by Olist (Kaggle). See the dataset page for
the license terms.

## Setup

Python 3.12 or newer, with [uv](https://docs.astral.sh/uv/) for dependencies.

```bash
uv sync
cp .env.example .env
```

Then fill in `.env`:

| Variable | Meaning |
| --- | --- |
| `GCP_PROJECT_ID` | the project that owns the BigQuery dataset |
| `BQ_LOCATION` | the dataset's location, for example `southamerica-east1` |
| `RAW_DATASET` | the dataset to load into, `olist_raw` by default |
| `DATA_DIR` | where the CSV files are, `data/raw` by default |

Only the commands that talk to BigQuery need the first two. `olist validate` and
`olist load --dry-run` run without them.

## Commands

```bash
# Read every file, apply every rule, report what would be refused. No cloud call.
uv run olist validate

# One day of each dated table.
uv run olist load --day 2017-11-24

# The same, day by day, over a range. Both ends included.
uv run olist load --from 2017-11-24 --to 2017-11-30

# Replace the five tables that have no date to load them by.
uv run olist load --reference-tables

# Any load, with everything computed and nothing sent.
uv run olist load --day 2017-11-24 --dry-run
```

The exit code is the contract:

| Code | Meaning |
| --- | --- |
| 0 | the run accounted for every row |
| 1 | it ran but did not reconcile, or `validate` found rows it would refuse |
| 2 | it could not run at all: a missing variable, an unreadable file, a nonsensical argument |

A dated load prints one line per table:

```
run 20261203T145438Z-8f3dbf (dry run: nothing was written)
  orders       read 99,441  loaded 1,176  quarantined 0  skipped 98,265  reconciled
```

## How idempotency works

A dated table is written one partition at a time, addressed by name with a partition
decorator, and with `WRITE_TRUNCATE`:

```
my-project.olist_raw.orders$20171124
```

Three properties follow from that, and they are the reason this shape was chosen:

- **Re-running a day is safe.** The job replaces the partition it writes rather than
  adding to it, so running the same day twice leaves the same rows. No row is ever
  written twice, and nothing has to be deleted first.
- **It is atomic per partition.** One destination is written by exactly one job. A job
  either commits or leaves the partition exactly as it was, so a failure never leaves
  a half-loaded day.
- **The warehouse enforces the split.** BigQuery refuses a job addressed to
  `orders$20171124` if any row in it belongs to another day. The promise the splitter
  makes is therefore checked by BigQuery, not only by this code. The planner also
  checks it locally first, so a mistake fails on a laptop rather than in the cloud.

Reference tables have no date to narrow them by and are replaced whole, also with
`WRITE_TRUNCATE` and also in a single job.

Rows are streamed into a temporary newline-delimited JSON file and handed to a load
job, never inserted row by row. That keeps memory bounded, which matters for the
1,000,163-row geolocation file.

## What is validated

Every rule comes from profiling the real files. The evidence is in
[docs/data_profile_raw.txt](docs/data_profile_raw.txt) and the reasoning in
[docs/data_profile.md](docs/data_profile.md), including the anomalies that are
deliberately **not** rejected and the counts behind that decision.

A row is refused when:

- it has more or fewer fields than the schema declares
- a required column is empty, which means a key column or the partition date
- a value does not parse as its declared type
- `price`, `freight_value`, `payment_value`, `payment_installments`,
  `product_weight_g` or a product dimension is negative
- `order_approved_at`, `order_delivered_customer_date` or
  `order_estimated_delivery_date` falls before `order_purchase_timestamp`
- a child row's `order_id` is not in the orders file, so there is no day to put it in
- a key has already been seen in what is being validated

Refused rows go to the `quarantine` table with the table name, the source file, the
row number, the reason, and the raw row as JSON. On the published dataset no row is
refused, which is the intended outcome: the rules reject only what cannot be loaded,
and this data contains none of it. The quarantine path is covered by tests instead.

Schemas are declared explicitly rather than auto-detected, because two of the choices
matter and auto-detection gets them wrong: zip code prefixes are strings, since a
quarter of them are zero padded inside a five-character field, and money is `NUMERIC`
rather than a float.

## Reconciliation

For every table in every run:

```
source_rows = loaded_rows + rejected_rows + skipped_rows
```

`source_rows` is counted at the file boundary, one increment per row read, before any
logic touches it. `loaded_rows` is what BigQuery acknowledged writing, not what the
pipeline intended to send; a run whose two counts disagree does not reconcile.
`skipped_rows` is the valid rows belonging to a day this run did not cover, which is
zero whenever a run covers a whole file — and then the identity reads
`source_rows = loaded_rows + rejected_rows`.

One row per table per run is written to `load_audit`, including for a run that failed
to reconcile. A failure that leaves no trace is worse than one that fails loudly. A run
that does not reconcile exits 1.

## Development

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

The test suite needs no credentials and makes no network call: the BigQuery client is
replaced by a fake that reads back the JSON the loader streamed to it. CI runs these
three commands on Python 3.12.

`scripts/profile_raw.py` is the profiler the schemas and the rules were derived from.
It uses the standard library only, so it runs before anything is installed:

```bash
python3 scripts/profile_raw.py > docs/data_profile_raw.txt
```

## Limitations

- **No real load has happened yet.** The BigQuery dataset, the tables and their
  partitioning are provisioned with Terraform in the next phase, and this CLI loads
  into a dataset that already exists. Until then `--dry-run` is what exercises the
  pipeline end to end.
- **A full history is 774 load jobs per dated table.** Loading one day at a time is
  what makes a day idempotent, and the price is one job per day per table.
- **A daily run reads the whole file.** The source is a static CSV with no index, so
  selecting one day means reading all of it. A run of 2017-11-24 reads 99,441 orders to
  write 1,176.
- **Duplicate keys are detected only within what is being validated.** `olist validate`
  reads a whole file and so sees every duplicate; a single-day load sees only that day.
- **The orders file is read twice** on a dated run: once for the index of purchase
  dates its child tables need, and once to load orders itself.
- **Timestamps are loaded as written** and therefore read as UTC. This keeps the date
  used for partitioning identical to BigQuery's own `DATE()` of the same column.
  Interpreting them as Brazilian local time is a modelling decision for the next phase.
- **Geolocation is loaded exactly as it arrives**, including 261,831 duplicate rows and
  42 coordinates outside Brazil. Cleaning it belongs in the modelling layer.
- **The audit tables are not partitioned.** They are small and are read whole.
- **The dataset is fixed and historical.** The daily loading here simulates a daily
  feed over data that has already stopped arriving.
- Not in this phase: dbt, Terraform, orchestration, Spark, a dashboard, or staging
  through Cloud Storage.
