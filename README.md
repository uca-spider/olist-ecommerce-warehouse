# Olist e-commerce warehouse

**[The dashboard](https://datastudio.google.com/reporting/4e1d9968-1128-4e6b-a04b-98cbdb34dacb)** — two pages, no login needed. It is the end of the chain the rest of this file describes.

![The first page of the dashboard: 99,441 orders, 96,478 delivered, R$13,221,498 of
revenue, monthly lines for orders and money, and the ten categories and ten states that
carry the most of each.](docs/dashboard-page-1.png)

![The second page: 6,535 late orders out of 96,476 that can be judged, average review
score falling from 4.32 to 1.70 across six lateness buckets, one-star share rising from
6.5% to 69.7% across the same six, the late rate by month, and a table of all 27 states
ranked by late rate.](docs/dashboard-page-2.png)

## Highlights

- **The data.** Nine Olist Brazilian e-commerce CSV files, 1,550,922 rows, from
  2016-09-04 to 2018-10-17. All of it is loaded: 415,201 order rows across 774 daily
  partitions and 1,135,721 rows in five reference tables, with 0 rows quarantined.
- **The finding.** An order that arrives on the day it was promised draws a one-star
  review 8.5% of the time. One day late, 25.2%. Four to seven days late, 58.5%. Olist's
  delivery estimates are generous — nine orders in ten arrive early — and that generosity
  is what protects its reviews.
- **The stack.** A Python 3.12 CLI with uv, ruff and pytest; BigQuery; Terraform for the
  datasets, the eleven tables and the IAM; dbt for 18 models and 36 tests; GitHub Actions
  for three required checks; Data Studio for the dashboard.
- **Reconciled, not assumed.** Every run proves itself: the rows a file held must equal
  the rows BigQuery acknowledged, plus the rows refused, plus the rows outside the day
  being loaded. A run that cannot balance says so.
- **Boundaries held by IAM, not by good intentions.** Two service accounts do opposite
  jobs. The transform account can only read the raw dataset, so dbt cannot write to it
  even by mistake; the pipeline holds no permission to create a table, so a load into a
  table Terraform did not declare is supposed to fail.
- **Idempotent by the day.** Reloading a day replaces that partition rather than
  appending to it, which is what makes a failed backfill safe to resume. The full
  history measured 3,096 load jobs at 31.5 a minute.

A Python CLI that loads the nine Olist Brazilian e-commerce CSV files into a BigQuery
dataset, one day at a time, and a dbt project that models what was loaded into a star
schema. Every row is validated before it is loaded, every refused row is kept with the
reason it was refused, and every run is reconciled: the rows a file held must equal the
rows BigQuery wrote, plus the rows that were refused, plus the rows belonging to a day
the run did not cover.

Three layers are here: the ingestion CLI, the Terraform that creates the datasets, the
tables and the two identities that write them, and the dbt models that turn nine raw
tables into nine views and nine models. The last four of those are aggregates read by a
Data Studio dashboard, which is built in a browser and is not part of this repository.

The whole history is loaded. 415,201 order rows across 774 daily partitions, 1,135,721
rows in the five reference tables, and 18 dbt models with 36 tests over them.

The dataset is from Brazil, covers a fixed historical period from 2016-09-04 to
2018-10-17, and holds 1,550,922 rows across nine files. It is small. This project
therefore demonstrates modelling and pipeline design rather than scale.

## Architecture

```
data/raw CSV  ->  Python ingestion CLI  ->  validate / quarantine  ->  BigQuery dataset `olist_raw`
                                                  |                              |
                                                  |                              v
                                                  |                     dbt  ->  `olist_staging`  (9 views)
                                                  |                              |
                                                  |                              v
                                                  |                     dbt  ->  `olist_marts`    (2 facts, 3 dimensions, 4 aggregates)
                                                  |
                                                  +-> BigQuery table `quarantine` (rejected rows with reason)
                                                  +-> BigQuery table `load_audit` (per-table, per-run counts)
```

The two halves do not call each other. The CLI loads rows and knows nothing about dbt;
dbt reads what was loaded and cannot write to it. The arrow between them is BigQuery.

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

All of it is loaded. The history went in as three runs, one per year, and each
reconciled: 1,371 rows for 2016, 188,534 for 2017, 225,296 for 2018. That is 415,201,
which is every row of the four files. It was split by year rather than run as one
command because an audit row is written only after a run finishes, so a single run that
died late would have left thousands of partitions written and no record that anything
had happened.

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

`uv sync` installs the pipeline and the test tools. dbt is a separate dependency group,
because nothing in `src/olist_pipeline/` imports it and installing the pipeline should
not drag dbt's dependency tree along:

```bash
uv sync --group dbt
```

Then fill in `.env`:

| Variable | Meaning |
| --- | --- |
| `GCP_PROJECT_ID` | the project that owns the BigQuery dataset |
| `BQ_LOCATION` | the dataset's location, for example `southamerica-east1` |
| `RAW_DATASET` | the dataset to load into, `olist_raw` by default |
| `DATA_DIR` | where the CSV files are, `data/raw` by default |
| `PIPELINE_SERVICE_ACCOUNT` | the account a real load impersonates. Optional, see [Credentials](#credentials) |
| `STAGING_DATASET` | the dataset dbt builds its staging models in, `olist_staging` by default |
| `MARTS_DATASET` | the dataset dbt builds its marts in, `olist_marts` by default |
| `TRANSFORM_SERVICE_ACCOUNT` | the account dbt impersonates. Read on `olist_raw`, write on the two above |

The last three are read by dbt and by nothing else. `config.py` does not know they
exist, and `dbt/` does not import the pipeline. They share a file because they describe
one warehouse, not because one program reads both.

Only the commands that talk to BigQuery need the first two. `olist validate` and
`olist load --dry-run` run without them, and `terraform output -raw env_file` prints
them once the infrastructure exists.

Nothing in the code reads `.env`. The configuration comes from the environment and
only from there, which is what lets it be handed a plain dictionary in tests instead of
a file. Put the file into the environment yourself:

```bash
set -a; source .env; set +a
```

`set -a` marks everything assigned after it for export, so the variables reach the
`olist` process rather than staying in the shell. It lasts for that shell only.

## Infrastructure

Terraform creates the dataset, the eleven tables with their partitioning, and the
service account the pipeline runs as. The pipeline creates none of those. It writes
rows into tables that already exist, and a load addressed at a table that does not
exist is meant to fail rather than quietly create one: the loader's job is to put rows
in a known place, not to invent places.

The configuration is two root modules, each with its own local state:
[terraform/bigquery/](terraform/bigquery/) for the warehouse, and
[terraform/github/](terraform/github/) for this repository. They are apart because they
authenticate differently, GCP against Application Default Credentials and GitHub
against a token, so changing a table needs no GitHub token, and a `terraform destroy`
in one cannot reach the other.

### Who owns a column

A column is declared once, in [schemas.py](src/olist_pipeline/schemas.py). Terraform
cannot read Python, so the definitions are exported and the generated files are
committed next to the configuration that reads them:

```bash
uv run python scripts/export_schemas.py
```

That writes `terraform/bigquery/schemas/<table>.json` and a `tables.json` beside them,
which records
which tables exist, which are audit tables, and the column each partitioned table is
partitioned on. Neither is edited by hand.
[tests/test_schema_export.py](tests/test_schema_export.py) compares the committed files
against `schemas.py` on every test run, so a column changed on one side and not
exported fails in CI rather than against a table that is already wrong.

Types are written with the names the BigQuery API reports, `INTEGER`, `FLOAT` and
`BOOLEAN`, rather than the GoogleSQL names `schemas.py` uses. A file that already says
what the API will say leaves `terraform plan` with nothing to reconcile.

### Creating it

The project is not Terraform's to create: that needs organisation level permissions,
and a project is the worst thing to lose to a `terraform destroy`. Create one in the
Console and enable billing on it, then:

```bash
gcloud auth application-default login
cd terraform/bigquery
cp terraform.tfvars.example terraform.tfvars
```

| Variable | Meaning |
| --- | --- |
| `project_id` | the project you created |
| `bq_location` | where the dataset lives, for example `asia-southeast2`. Fixed at creation |
| `impersonators` | who may run the pipeline as its service account, as `["user:you@example.com"]` |

```bash
terraform init
terraform plan
terraform apply
```

`plan` reads what exists and creates nothing. `apply` is the only command here that
creates anything.

### Credentials

No service account key is created, and none should be: a key is a credential with no
expiry that can be copied out of a laptop or a log. The pipeline authenticates with
Application Default Credentials and impersonates its service account, which mints a
token that expires.

```bash
gcloud auth application-default login
```

The account to impersonate is named by `PIPELINE_SERVICE_ACCOUNT`, which the `env_file`
output fills in, and the pipeline impersonates it itself. The exchange works for the
principals listed in `impersonators` and for nobody else.

Naming it there rather than inside the credentials is the point. The alternative is
`terraform output -raw impersonation_login`, which prints a login carrying
`--impersonate-service-account`, and that writes the identity into the ADC file. It
works, and it is what `bq` and other tools reading ADC directly need. What it also does
is put the identity somewhere no prompt reveals: this project once ran a load against
the wrong one, and the load succeeded, reconciled and reported nothing unusual, because
loading as the wrong valid identity is not an error. A variable can be echoed before the
run. A JSON file in `~/.config` has to be remembered.

Leaving `PIPELINE_SERVICE_ACCOUNT` empty is still correct if that is how the credentials
were created; the pipeline then uses them as they are.

### What the pipeline is allowed to do

The service account holds a custom role of five permissions, granted on the dataset
alone — `bigquery.tables.create`, `get`, `getData`, `update` and `updateData` — plus
`roles/bigquery.jobUser` on the project, which a load needs because a BigQuery job is
created against a project rather than against a dataset.

That list is measured, not reasoned. It started at three and grew twice, each time by
exactly what BigQuery refused: `bigquery.tables.create`, which a load job asks for even
when the destination table already exists, because the check happens before the job
knows whether it will have to create anything, and then `bigquery.tables.update` on the
partition being written.

What is absent is `bigquery.tables.delete`. The pipeline can write rows and it can
change a schema, but it cannot drop a table. That is the restriction worth keeping:
Terraform owns these eleven tables, and a bug in the pipeline must not be able to take
one away. `roles/bigquery.dataEditor` would also work and carries far more than this,
including `tables.delete` and every permission over models and routines.

### The repository itself

This repository's own settings are declared in [terraform/github/](terraform/github/):
the description and topics, that merges are squashes and `main` is a straight line,
and that nothing merges into `main` until both CI jobs have passed. Clicking those into
the Settings page would work as well, and nobody would ever be able to see that they
had been set, or why.

Terraform creates the repository as well. Unlike the GCP project, which needs
permissions a personal account does not have, a repository under your own account is
made with a token you can issue yourself in a minute.

```bash
export GITHUB_TOKEN=...
cd terraform/github
cp terraform.tfvars.example terraform.tfvars
terraform init
terraform plan
terraform apply -target=github_repository.this
```

Creating a repository is an account level action, so the token needs more than
Administration on a single repository. A classic token does it, and the measured scope
set is `repo` and `read:org`. With `repo` alone everything works until branch
protection, which GitHub refuses because the `id` field requires `read:org`: that rule
is read back through GraphQL and the actors in its allowances can be teams. The scope
buys nothing on a personal repository and is still required. Issue the token for these
applies, then revoke it.

Without it the rule is created and then cannot be read, so Terraform records it as
tainted, an object it owns but whose contents it never saw, and the next plan replaces
it rather than comparing it. Adding the scope and applying once settles that.

Creating an empty public repository in the UI and handing it over is the other way in:

```bash
terraform import github_repository.this olist-ecommerce-warehouse
```

An import is also the path if the repository already exists. The `plan` after one
reports changes rather than nothing, because a repository arrives with wikis and merge
commits enabled and this configuration turns them off. That diff is Terraform taking
ownership of settings that were already there.

The `-target` is a one-off and not a habit. One resource here describes a branch that
does not exist yet, the default branch, and the protection rule is staged alongside it
rather than guessing whether GitHub accepts a first push to a branch it is already
protecting. So the repository is settled, then the branch is pushed, then the rest
applies:

```bash
cd ../..
git remote add origin "$(terraform -chdir=terraform/github output -raw ssh_clone_url)"
git push -u origin main
cd terraform/github
terraform apply
```

Use `https_clone_url` in place of `ssh_clone_url` if that is how you authenticate to
GitHub. That push is also what runs the CI workflow for the first time.

`main` is protected, but `enforce_admins` is false. The rule holds for ordinary work
and you keep a way through, because a protected branch with one maintainer and no
bypass is a lock with the key sealed inside.

That escape hatch is narrower than it sounds, and the narrowness was measured rather
than read. `enforce_admins` governs the rules a reviewer would recognise: required
status checks, linear history, required reviews. It does not govern `allows_force_pushes`
or `allows_deletions`, which apply to everyone with push access and to the owner of the
account as well. A `git push --force-with-lease` to `main`, to correct nothing more than
a commit message, is answered with `GH006: Cannot force-push to this branch`. Published
history on `main` is not rewritable here by anyone, which is worth knowing before you
reach for an amend rather than after.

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
job, never inserted row by row, so peak memory is a constant rather than a function of
the file. Measured with `/usr/bin/time -v`, the five reference tables, 1,135,721 rows,
peaked at 245 MB, and one day of the four dated tables, 4,931 rows, peaked at 277 MB.
The load 230 times smaller used more, which is the point: nothing in those figures
tracks the row count. What they do track is the cost of starting Python with the
BigQuery client in it, which is paid before the first row is read.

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

## Modelling with dbt

Eighteen models in two datasets, with thirty-six tests over them. The dbt project
lives in `dbt/`, is not a Python package, and nothing in `src/olist_pipeline/` imports
or invokes it. The pipeline loads rows; dbt reads what was loaded.

| Dataset | Models | Materialisation |
| --- | --- | --- |
| `olist_staging` | `stg_orders`, `stg_order_items`, `stg_order_payments`, `stg_order_reviews`, `stg_customers`, `stg_sellers`, `stg_products`, `stg_geolocation`, `stg_product_category_name_translation` | views |
| `olist_marts` | `fct_orders`, `fct_order_items`, `dim_customers`, `dim_products`, `dim_sellers`, `agg_orders_monthly`, `agg_orders_by_state`, `agg_category_performance`, `agg_review_by_lateness` | tables |

### The second identity

Terraform creates both datasets. dbt creates neither, and is not permitted to: a
`dbt run` against a dataset nobody declared is supposed to fail, for the same reason a
load into a missing table is.

It runs as `olist-transform`, which is a different service account from the one the
pipeline uses, and the split is the point. The pipeline writes `olist_raw` and never
needs to read it. dbt reads `olist_raw` and must never write to it. One account holding
both sets of rights would leave that line resting on the models being correct; split in
two, it rests on IAM. `olist-transform` holds `roles/bigquery.dataViewer` on
`olist_raw`, which carries no permission that writes, and `dataEditor` on the two
datasets it owns, which carries no permission to create a dataset.

dbt impersonates that account itself, through `impersonate_service_account` in
`dbt/profiles.yml`, which is the same arrangement `cli.py` makes for the pipeline.
Application Default Credentials stay an ordinary user login and no service account key
exists anywhere in this project.

`dbt/profiles.yml` is committed, which is unusual and safe here: every value in it is
read from the environment through `env_var()`, so the file holds no project, no
location and no identity of its own. dbt does not look in the project directory for it,
hence the `--profiles-dir` in every command below.

`dbt/macros/generate_schema_name.sql` overrides dbt's default, which appends rather
than replaces: a model configured into `olist_marts` against a target whose schema is
`olist_staging` would land in `olist_staging_olist_marts`. That default is right for
several people sharing one project, each in their own prefixed sandbox. Here it names a
dataset that does not exist and that dbt may not create, so the override takes the
configured name literally.

### Staging

Nine views, one per source table, and they are thin on purpose. `validate.py` settled
the types and Terraform declared the modes, so there is nothing to coalesce and only one
kind of cast left to make. What these models do instead is name every column they pass
on rather than `select *`, so a raw table that gains a column does not silently change
the shape of everything downstream.

The cast is `TIMESTAMP` to `DATETIME`, on all seven timestamp columns the layer touches.
A `TIMESTAMP` is a moment in UTC, and the profiling found that the source carries no
timezone at all, so the raw tables name a zone the files never claimed. They are right
to: loading the values unchanged is what keeps a partition's date identical to BigQuery's
own `DATE()` of the column it came from. A `DATETIME` is a civil time with no zone, which
is what the files actually hold, so staging carries their silence forward rather than
replacing it with a guess about Brazil. No value and no date changes, and that was
measured rather than assumed: across the 99,441 orders, `DATE()` returns the same day
before and after the cast, and a round trip back through `TIMESTAMP()` returns every
original value. What changes is
that none can be made to change by accident: `DATE()` over a `DATETIME` takes no
timezone argument, so `DATE(ts, 'America/Sao_Paulo')` — which reads like a correction,
and would push every order placed in the small hours into the day before — is no longer
expressible over these columns.

Three of them do more than project and cast, and each change is one the profiling
evidence asked for:

- `stg_orders` adds `order_purchase_date`, `date()` of the purchase timestamp. The three
  child tables are partitioned on that date and carry it as a column; orders carries
  only the timestamp it was derived from. Deriving it back means every model in the
  layer joins and filters on one column with one name.
- `stg_order_reviews` trims the comment title and message. 9,451 messages and 1,998
  titles arrive with leading or trailing whitespace. The raw layer keeps bytes as they
  came, which is the right rule for a raw layer, and trimming is a transformation. It
  does not turn an empty comment into a null, because how many rows are whitespace only
  was never measured.
- `stg_geolocation` is `select distinct`. The raw table holds 1,000,163 coordinate
  observations of which 261,831 duplicate an earlier row, and the view comes to 738,332.
  It does not collapse to one row per zip code prefix: 19,015 prefixes are spread across
  those rows, and picking or averaging a coordinate is an aggregation that belongs in a
  model that says which it chose. It also keeps the 42 rows whose coordinates fall
  outside Brazil, one of them in China, because dropping them here would hide them from
  whoever should decide what to do about them.

### Marts

Two facts and three dimensions. The shape of `fct_orders` is dictated by a trap worth
stating plainly, because it is the one that quietly ruins totals.

All three child tables have more than one row per order, so joining any of them
directly multiplies the order rows and every sum computed afterwards is wrong by a
factor nobody notices. Items and payments are obviously many per order. Reviews are the
one that catches people, and the arithmetic says so: the data holds 99,224 reviews, and
768 of the 99,441 orders have none at all, so 98,673 orders carry 99,224 reviews and at
least 551 of them carry more than one. A review is not one per order.

So each child is aggregated to order grain in its own CTE and then left joined. Left,
because an order with no children is still an order: 775 have no item, 768 have no
review, one has no payment.

Counts coalesce to zero and money does not. An order with no item rows has zero items,
which is a fact. Its total price is not zero reais; it is absent, and a zero there reads
as a free order to anyone who did not write the file.

`fct_orders` also carries the question this dataset is best at: `days_late`, positive
when an order arrived after the date it was promised, which is true of 6,535 of the
96,476 orders that have both dates. A further 1,292 arrived during the promised day and
count as zero, because a promise made as a day is kept by arriving inside it. It is null
wherever a delivery timestamp is missing: the eight delivered orders that carry none,
and every order not delivered apart from six that carry one anyway.

Those dates are generous, which changes what the column is for. Measured over
`fct_orders`, the median comparable order arrives twelve days early and nine in ten
arrive early at all, so lateness here is a tail and not the ordinary case. The useful
question is not how long delivery takes but what the 6.8% have in common.

`fct_order_items` is the finer grain, 112,650 rows against 99,441, and any question
about products or sellers has to be asked there: an order that bought three products
from two sellers cannot answer it. Four of the order's columns are denormalised onto it
and the rest are a join away, because copying the delivery timestamps onto 112,650 rows
would invite someone to average them.

`dim_customers` is grained on `customer_id`, which is not a person. The 99,441 rows
hold 96,096 distinct `customer_unique_id` values, one of them appearing 17 times: a
`customer_id` is one person on one order. The person-level column is carried as an
attribute rather than becoming the grain, so a person-level question is a `GROUP BY`
away and the choice of which city they live in belongs to whoever needs the answer.
Neither dimension joins to geolocation, because 157 of 14,994 customer zip prefixes and
7 of 2,246 seller prefixes have no geolocation row, and the ones that do have many.

`dim_products` left joins the translation table and coalesces the English name to the
Portuguese one. Two absences meet in that column and they should not look alike: two
categories, `pc_gamer` and `portateis_cozinha_e_preparadores_de_alimentos`, have no
translation but do have a category; the 610 products with no category at all stay null.

Nothing in `olist_marts` is partitioned, and the sizes are why: `fct_orders` 24.16 MB,
`fct_order_items` 23.52 MB, `dim_customers` 8.66 MB, `dim_products` 3.80 MB,
`dim_sellers` 0.17 MB. BigQuery bills a minimum of 10 MB per table a query touches, so
for the three dimensions pruning cannot help at all, and for the two facts the ceiling
on the saving is a hundredth of a cent. The raw tables are partitioned because the
loader writes one day at a time and needs a partition to replace; every model here is
rebuilt whole.

### Aggregates

Four more models in `olist_marts`, named `agg_`, and they are the first in this project
built for a reader rather than for a question. One row per month, per customer state, per
product category, per lateness bucket — hundreds of rows at most, where the facts hold
hundreds of thousands. `dim_` and `fct_` were taken and these are neither.

They exist so that nothing is computed inside Data Studio. Logic written in a
dashboard has no test, no history and nothing to review, and it cannot be shown to
anyone who asks how a number was reached. Every figure on the dashboard therefore comes
from a column that already exists here.

Three populations live in each row of the two order-grain aggregates, and they are named
instead of mixed. `order_count` is every order placed. The `delivered_` columns count
only orders that reached the customer, because the 625 canceled and 609 unavailable
orders carry R$97,243 between them and money that may still be refunded is not revenue.
`comparable_order_count` is the orders that can be judged late at all, meaning the ones
holding both a delivery and an estimate. Dividing by the wrong one of those three is the
easiest wrong number to publish, so each is a column of its own.

`agg_review_by_lateness` is the one the dashboard exists for, and it is measured over
reviews rather than over orders: `fct_orders` carries an average per order, so a bucket
built from that would weight an order with one review the same as an order with three.

| Delivery | Orders | Reviews | Mean score | One star |
| --- | --- | --- | --- | --- |
| 8 or more days early | 70,934 | 71,339 | 4.32 | 6.5% |
| 1 to 7 days early | 17,234 | 17,319 | 4.20 | 7.1% |
| on the promised day | 1,280 | 1,291 | 4.03 | 8.5% |
| 1 to 3 days late | 1,852 | 1,856 | 3.29 | 25.2% |
| 4 to 7 days late | 1,748 | 1,756 | 2.10 | 58.5% |
| 8 or more days late | 2,782 | 2,798 | 1.70 | 69.7% |

The cliff is between the third row and the fourth. Arriving on the promised day draws a
one-star review 8.5% of the time; arriving a single day after it, 25.2%. By four days
late an outright majority of customers give one star. The generous estimates are not a
weakness in Olist's promise, they are what protects it, and the 6,535 orders that miss it
anyway pay out of all proportion to how late they are.

Those bucket counts are lower than the ones `fct_orders` reports for the same boundaries
— 1,280 against 1,292 on the promised day — and the gap is deliberate. A review-grain
model has no row for an order nobody reviewed. 95,830 of the 96,476 comparable orders
appear here; the missing 646 were never reviewed.

Each of the other three carries a reconciliation test, and they are the only tests on
these models that can fail. A `unique` on a column that a `GROUP BY` produced is
guaranteed by that `GROUP BY`, so it states the grain and checks nothing. The
reconciliations compare each aggregate against the fact table it came from: the counts
must sum to the fact's own, and the delivered money must match to the cent, which is
exact rather than approximate because price and freight are `NUMERIC` and not `FLOAT64`.
They are the same rule the loader applies between a file and BigQuery, one layer higher,
and they catch a `GROUP BY` that drops rows or an inner join that quietly subtracts them.
`agg_review_by_lateness` has none, because reconciling it would mean recomputing the
join it is built from, and a test that repeats a model's own arithmetic agrees with it by
construction.

### The dashboard

Two pages, built by hand in Data Studio over the four aggregates and nothing else. The
link is at the top of this file and needs no login.

The first page says what this business is: 99,441 orders, 96,478 of them delivered,
R$13,221,498 of revenue, a monthly line for orders and another for money, and the ten
categories and ten states that carry the most of each. The second page asks one question
and answers it to the end — whether a late delivery costs Olist its reviews.

Two notes sit on those pages because two charts would otherwise be read backwards, and
both say something the charts cannot. The order line falls off a cliff at the right edge,
and the cliff is the data ending rather than the business: August 2018 is the last
complete month with 6,512 orders, September holds 16 and October 4, and none of those 20
had been delivered when the snapshot was taken. The late-rate line opens at 100%, and
that figure is one order: September 2016 holds four orders of which one could be judged
against a promise, and it missed. November 2016 has no orders at all.

The state table is a table rather than a bar chart, and that is the one layout decision
worth explaining. It began as bars with `late_rate` on one axis and `order_count` on the
other, which made São Paulo look like the worst state in Brazil — it has the most late
orders, 1,820, because it has the most orders, 40,495. Its rate is 4.5%, among the
country's best. Two scales drawn as two bar heights are read as one comparison, so the
chart said the opposite of what the data holds. A table puts both numbers on the row as
numbers, with a bar only inside the column that sorts it, and the ranking it gives is
Alagoas at 21.4% and Roraima at 12.2% off 41 orders, which a reader can now weigh for
themselves.

### The tests

| Where | What |
| --- | --- |
| sources | `unique` on the five single-column keys the profiler counted as distinct |
| staging | grain and domain tests, and `relationships` from each child to `stg_orders` |
| `dbt/tests/` | the three composite grains, the fact table's own, and three reconciliations |
| marts | dimension keys, and `relationships` from the facts to the dimensions |
| aggregates | the grain of each, and the reconciliation back to the fact it came from |

Three deliberate absences:

**No `not_null` anywhere.** Every key column is `REQUIRED` in the table Terraform
created, so BigQuery refuses a null before dbt could see one, and
`tests/test_schema_export.py` fails if a mode ever changes. Such a test would restate a
guarantee rather than check anything. Uniqueness is the opposite case: BigQuery does not
enforce it at all, so those tests are the only thing that does.

**No `unique` on `order_reviews.review_id`.** 789 values appear more than once,
accounting for 814 rows beyond the first. The key is `review_id` with `order_id`, and a
`unique` test on the column would fail and be right to.

**No `dbt_utils`.** The three composite grains are plain `GROUP BY ... HAVING COUNT(*) >
1` queries in `dbt/tests/`. `dbt_utils.unique_combination_of_columns` is the usual
answer and the right one in a project with twenty of them; here it would add a package,
a `packages.yml` and a `dbt deps` step to avoid writing five lines of SQL three times.

Two of these tests asked something this project had never asked. The profiler counted
that every order item belongs to an order that exists, because the loader needs the
parent's purchase date to choose a partition. It never counted whether every item's
product and seller exist. The `relationships` tests on `fct_order_items` ask it, and
found no violations across all 112,650 items. That is one measurement rather than a
constraint, which is why the tests stay.

### Commands

```bash
set -a; source .env; set +a

# Build every model and run every test in dependency order.
uv run dbt build --project-dir dbt --profiles-dir dbt

# Read the project without touching BigQuery. This is what CI runs.
uv run dbt parse --project-dir dbt --profiles-dir dbt --no-partial-parse

# Ask only whether the raw tables are intact, building nothing.
uv run dbt test --project-dir dbt --profiles-dir dbt --select source:*
```

`dbt build` rather than `dbt run` followed by `dbt test`, because it runs a model's
tests before anything downstream of it is built. `fct_order_items` inner joins to
orders, which in a fact table normally deserves suspicion because it subtracts rows
without saying so; it is safe here because `stg_order_items` carries a `relationships`
test on `order_id` that fails before the fact table is built. Run separately, the same
loss would be sitting in a table before anyone asked.

## Development

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

And for the models:

```bash
uv run dbt parse --project-dir dbt --profiles-dir dbt --no-partial-parse
```

And for the configuration:

```bash
terraform fmt -check -recursive
```

Each module validates on its own, once `terraform init` has run in it:

```bash
cd terraform/bigquery
terraform validate
cd ../github
terraform validate
```

The test suite needs no credentials and makes no network call: the BigQuery client is
replaced by a fake that reads back the JSON the loader streamed to it. `terraform
validate` makes no call either, and neither module needs its token or credentials to be
checked. `dbt parse` makes none either: the environment variables its profile reads are
set to deliberately false values in CI, because parsing needs them to exist and nothing
more.

CI is three jobs, `check`, `dbt` and `terraform`. It runs the Python commands on 3.12
and the Terraform ones on 1.6.0, the two floors this project declares; development
happens on newer versions of both, so CI is what keeps the floors honest.

`scripts/profile_raw.py` is the profiler the schemas and the rules were derived from.
It uses the standard library only, so it runs before anything is installed:

```bash
python3 scripts/profile_raw.py > docs/data_profile_raw.txt
```

## Limitations

- **Reconciliation proves a write, not a survival.** It compares what a file held with
  what BigQuery acknowledged writing, and it cannot tell you the rows are still there.
  On a sandbox project this was not academic: a load of the 2017-11-24 partition
  reported `reconciled`, and the table held nothing, because a sandbox forces a 60-day
  partition expiration measured from the partition date. The audit row still says that
  load succeeded, and it is right. Whether data persisted is a different question from
  whether it was written, and nothing here answers it.
- **A billing-enabled project is required**, not a BigQuery sandbox, for the reason
  above: every partition in a dataset that ends in 2018 is already past a 60-day
  expiry. Billing lifts that, and the free tier still covers this project's storage and
  queries, which come to a few hundred megabytes and well under a terabyte a month.
- **Terraform state is a local file**, in both modules. One person, one laptop: no
  locking, no shared history. Moving the warehouse state to a GCS bucket changes one
  block in `terraform/bigquery/versions.tf`.
- **Required status checks name CI jobs by id.** Renaming a job in `ci.yml` without
  updating `required_status_checks` leaves a pull request waiting for a check that will
  never report.
- **A full history is 774 load jobs per dated table.** Loading one day at a time is
  what makes a day idempotent, and the price is one job per day per table. Measured over
  the backfill: 3,096 jobs at 31.5 a minute, so about an hour and forty minutes. The
  quota is 1,500 load jobs per table per day, which means a full reload is affordable
  and two in one day are not.
- **A daily run reads the whole file.** The source is a static CSV with no index, so
  selecting one day means reading all of it. A run of 2017-11-24 reads 99,441 orders to
  write 1,176.
- **Duplicate keys are detected only within what is being validated.** `olist validate`
  reads a whole file and so sees every duplicate; a single-day load sees only that day.
- **The orders file is read twice** on a dated run: once for the index of purchase
  dates its child tables need, and once to load orders itself.
- **Timestamps are loaded as written** and therefore read as UTC in `olist_raw`. This
  keeps the date used for partitioning identical to BigQuery's own `DATE()` of the same
  column. The staging layer casts them to `DATETIME`, because the source carries no
  timezone and so a type that names one claims more than the files say. No date changes
  under the cast; what changes is that no date can be made to change, since `DATE()`
  over a `DATETIME` takes no timezone argument.
- **Geolocation is loaded exactly as it arrives**, including 261,831 duplicate rows and
  42 coordinates outside Brazil. Cleaning it belongs in the modelling layer.
- **The audit tables are not partitioned.** They are small and are read whole.
- **Every dbt model is rebuilt whole.** No model is incremental, and none needs to be:
  the two facts and three dimensions come to 60 MB in total and the four aggregates are
  hundreds of rows. An incremental model trades a full rebuild for state to reason about,
  and at this size there is nothing to buy with it.
- **Nothing schedules dbt.** `dbt build` is run by hand, after a load, by whoever
  remembers. Orchestration is a later phase, and there is less to schedule here than it
  looks: the source stopped producing rows in 2018, so a daily run would find nothing new
  to load.
- **The dashboard is not in this repository.** Data Studio is a browser product and what
  it builds cannot be committed, reviewed or diffed. The repository holds the aggregates
  underneath it, and the discipline that keeps them meaningful is that no SQL is written
  inside Data Studio at all.
- **The dashboard shows friendly labels, not column names.** `late_rate` reads as "Late"
  and `delivered_items_price` as "Revenue". The renaming happens in the data source and
  changes no value, but it means a figure on screen and the column behind it are spelled
  differently. The mapping is one word per column and the models are the authority.
- **Its figures are a snapshot, not a live read.** Each of the four aggregates is
  extracted into Data Studio's own storage, so a visitor runs no query against BigQuery
  and nothing is billed for reading the dashboard. A rebuild in dbt therefore does not
  reach the dashboard until the extracts are refreshed. The data stopped in 2018, so the
  snapshot cannot go stale on its own.
- **A dbt test failure is reported, not prevented.** The tests run after the models they
  describe are built, which is what `dbt build` improves on only in dependency order: a
  mart whose own test fails still exists in BigQuery, holding the rows that failed it.
- **The dataset is fixed and historical.** The daily loading here simulates a daily
  feed over data that has already stopped arriving.
- Not here yet: orchestration, Spark, or staging through Cloud Storage.
