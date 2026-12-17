# Raw data profile and the decisions taken from it

Every number on this page comes from running `scripts/profile_raw.py` against the nine
Kaggle CSV files. The full output is committed as `docs/data_profile_raw.txt` so each
decision below can be traced to the evidence that produced it.

Reproduce it with:

```bash
python3 scripts/profile_raw.py > docs/data_profile_raw.txt
```

## 1. Size and keys

| File | Rows | Key | Key holds? |
| --- | --- | --- | --- |
| `olist_customers_dataset.csv` | 99,441 | `customer_id` | yes, 99,441 distinct |
| `olist_geolocation_dataset.csv` | 1,000,163 | none | no candidate key exists |
| `olist_order_items_dataset.csv` | 112,650 | `order_id` + `order_item_id` | yes, 112,650 distinct |
| `olist_order_payments_dataset.csv` | 103,886 | `order_id` + `payment_sequential` | yes, 103,886 distinct |
| `olist_order_reviews_dataset.csv` | 99,224 | `review_id` + `order_id` | yes, 99,224 distinct pairs |
| `olist_orders_dataset.csv` | 99,441 | `order_id` | yes, 99,441 distinct |
| `olist_products_dataset.csv` | 32,951 | `product_id` | yes, 32,951 distinct |
| `olist_sellers_dataset.csv` | 3,095 | `seller_id` | yes, 3,095 distinct |
| `product_category_name_translation.csv` | 71 | `product_category_name` | yes, 71 distinct |

No file contains a ragged row, a blank line, or an unparseable value.

### Reviews need a composite key

`review_id` alone is not unique: 789 values appear more than once, for 814 rows beyond
the first, and those 789 ids point at two different orders each. In the other
direction, 547 order ids carry more than one review id. The pair of both columns is
unique across all 99,224 rows, so that pair is the key.

### Geolocation has no key

1,000,163 rows hold only 19,015 distinct zip code prefixes, and 261,831 rows are exact
duplicates of an earlier row. The file is a collection of coordinate observations, not
a table of places.

## 2. Encoding

`product_category_name_translation.csv` begins with a UTF-8 byte order mark; the other
eight files do not. Read as plain UTF-8, its first column is named
`﻿product_category_name`, which silently breaks every lookup on that name — the
first version of the profiler reported all 73 product categories as untranslated
because of it. All files are therefore read with the `utf-8-sig` codec, which strips
the mark when present and is harmless when it is absent.

## 3. Column renames

Two column names are misspelled in the source. They are renamed at load time; nothing
else is renamed, because renaming columns that are merely awkward belongs in the
modelling layer, not in a faithful copy of the source.

| File | Source column | Loaded as |
| --- | --- | --- |
| `olist_products_dataset.csv` | `product_name_lenght` | `product_name_length` |
| `olist_products_dataset.csv` | `product_description_lenght` | `product_description_length` |

Table names drop the `olist_` prefix and the `_dataset` suffix that only exist because
these files were published as a Kaggle download: `olist_order_items_dataset.csv` loads
into `order_items`. `product_category_name_translation` keeps its name.

## 4. Type decisions

Schemas are declared explicitly rather than auto-detected, because two of the choices
below are ones auto-detection gets wrong.

### Zip code prefixes are STRING, not INT64

`customer_zip_code_prefix` reads as an integer in the range 1,003 to 99,990, but every
value is exactly five characters long. The short values are zero padded, and 23,995 of
the 99,441 customer rows (24%) begin with a zero. The same holds for 245,733 of the
1,000,163 geolocation rows and 1,027 of the 3,095 seller rows. Loading these as INT64
would turn `01003` into `1003` and break every join between customers, sellers and
geolocation. All three columns load as STRING.

### Only one column is a DATE

`order_estimated_delivery_date` carries a time of day in 0 of 99,441 rows, so it loads
as DATE. Every other temporal column keeps a real time component and loads as
TIMESTAMP, including `review_creation_date`, which looks date-only at both ends of its
range but carries a time in 85 of its 99,224 rows. Casting it to DATE would discard
those 85 values, so it stays a TIMESTAMP.

### Timestamps are loaded as written

The source timestamps carry no timezone. They are loaded unchanged, which means
BigQuery reads them as UTC. That keeps the date this pipeline computes for partitioning
identical to BigQuery's own `DATE()` of the same column, so a partition can never
disagree with its contents. Interpreting them as Brazilian local time would be a
modelling decision, and the layer above declined to make it: dbt casts these columns to
DATETIME, a civil time with no zone, and so carries the files' own silence forward
instead of replacing it with a guess. `dbt/models/staging/stg_orders.sql` argues it.

### Money is NUMERIC, coordinates are FLOAT64

`price`, `freight_value` and `payment_value` load as NUMERIC. Currency summed as a
binary float drifts, and the source is decimal text, so NUMERIC is both the safer and
the more faithful choice. `geolocation_lat` and `geolocation_lng` are genuine
measurements and load as FLOAT64.

### Identifiers and free text are STRING

All id columns are 32-character strings in every file. `review_comment_title` and
`review_comment_message` contain some values that look numeric (307 and 28 rows
respectively, up to `10000000000000`), which is another reason not to auto-detect.

### Required versus nullable

A column is declared REQUIRED only if it is part of the key or carries the partition
date; everything else is NULLABLE, even where no null exists today, because a missing
city or price in a future feed is incomplete data rather than corrupt data. The
validator's list of required columns is exactly the set of REQUIRED fields in the
schema, so the two cannot drift apart.

## 5. Partitioning and the daily feed

`order_purchase_timestamp` runs from 2016-09-04 21:15:19 to 2018-10-17 17:30:18. That
is a span of 774 days, of which 634 contain at least one order and 140 contain none.
Orders per day range from 1 to 1,176, averaging 157; the three busiest days are
2017-11-24 (1,176), 2017-11-25 (499) and 2017-11-27 (403), which is Black Friday
weekend.

774 daily partitions sit far below BigQuery's limit of 4,000 per table, so day
granularity needs no further thought.

| Table | Partition column | Loading |
| --- | --- | --- |
| `orders` | `order_purchase_timestamp` (DAY) | one day per load job |
| `order_items` | `order_purchase_date` (DATE) | one day per load job |
| `order_payments` | `order_purchase_date` (DATE) | one day per load job |
| `order_reviews` | `order_purchase_date` (DATE) | one day per load job |
| `customers`, `sellers`, `products`, `geolocation`, `product_category_name_translation` | none | full refresh |

`orders` partitions directly on its own timestamp and gains no extra column. The three
child tables have no column that holds their parent order's date, so one column,
`order_purchase_date`, is added to each. It is the only column this pipeline adds to
any table.

Every child row can be dated: no order item, payment or review refers to an order id
that is missing from `olist_orders_dataset.csv`.

A day with no orders still gets its load job. Truncating an empty partition costs
nothing and makes re-running a day mean "this partition now equals the source for that
day" without any exception for the 140 empty days.

## 6. Validation rules

A row that breaks one of these rules goes to `quarantine` with its table, source file,
row number, reason and the raw row. The count of rejected rows is reconciled against
the source and loaded counts for every run.

| Rule | Why, and what the profile says |
| --- | --- |
| The row has exactly as many fields as the schema | 0 ragged rows today; a change in the file's shape should stop the row, not reshape the table |
| Every REQUIRED column is non-empty | 0 blank keys today; a null key would be undetectable damage downstream |
| Typed columns parse as their declared type | 0 unparseable values today; this rule is what makes the explicit schema safe |
| `price`, `freight_value`, `payment_value`, `payment_installments`, `product_weight_g` and the three dimensions are not negative | observed minima are 0.85, 0, 0, 0, 0 and 7/2/6; the rule is "not negative", because a strictly positive rule would reject the legitimate zeros |
| `order_approved_at`, `order_delivered_customer_date` and `order_estimated_delivery_date` are not earlier than `order_purchase_timestamp` | each of these three pairs has 0 violations in 99,441 orders, so the rule is free today and would catch a genuinely broken feed |
| A child row's `order_id` exists in orders | required to derive the partition date; 0 violations today |
| A key appears only once in the batch being validated | protects the uniqueness the modelling layer will assume |

### Rules deliberately not applied

These are real properties of the data, not defects, and quarantining them would throw
away good rows:

- **The carrier timestamp is not in sequence.** `order_delivered_carrier_date` precedes
  `order_approved_at` in 1,359 orders and precedes `order_purchase_timestamp` in 166.
  `order_delivered_customer_date` precedes the carrier date in 23. Rejecting these
  would discard about 1.4% of all orders over what looks like a separate clock in the
  carrier handover system.
- **Delivered orders without a delivery timestamp.** 8 of 96,478 delivered orders have
  no `order_delivered_customer_date`, and 2 have no carrier date. Worth a test in the
  modelling layer; not worth refusing the order.
- **Late deliveries.** 6,535 of 96,476 orders arrived after the estimated date, and a
  further 1,292 arrived during that day. This is a business outcome and the dataset's
  most useful question. The profiler first reported 7,827 by comparing a delivery
  moment against an estimated date parsed to midnight, which made every order that
  arrived inside the promised day look late; the promise is a day, and arriving within
  it keeps it. The lifecycle sequence check above compared the same two kinds of value
  the same way, where it could only ever have invented violations rather than hidden
  them, and invented none because an estimated date is always weeks after the purchase.
  Both comparisons now go through one rule that compares days whenever either side
  names a day.
- **Status and payment type domains.** `order_status` has 8 values (approved, canceled,
  created, delivered, invoiced, processing, shipped, unavailable) and `payment_type` has
  5 (boleto, credit_card, debit_card, not_defined, voucher). A ninth status in a future
  feed would be news, not corruption, so it is documented here instead of rejected.
- **Whitespace.** 9,451 review messages, 1,998 review titles and 1 geolocation city have
  leading or trailing whitespace. The raw layer keeps bytes as they came; trimming is a
  transformation.

## 7. Other findings, recorded rather than fixed

- **Geolocation is loaded exactly as it arrives**, including the 261,831 duplicate rows
  and 42 rows whose coordinates fall outside a rough bounding box of Brazil (latitude
  reaches 45.07 and longitude 121.105, which is not in South America). Deduplicating or
  clipping it is a modelling decision and happens later.
- **Orders without children.** 775 orders have no item, 768 have no review, and 1 has no
  payment. The child counts reconcile exactly: 99,441 − 775 = 98,666 distinct order ids
  in order items.
- **610 products have no category**, and those are the same 610 rows that lack
  `product_name_lenght`. `product_description_lenght` and `product_photos_qty` are
  empty in 610 rows each as well. A separate 2 rows lack weight and dimensions, so
  these are two distinct gaps rather than one.
- **2 categories have no translation**: `pc_gamer` and
  `portateis_cozinha_e_preparadores_de_alimentos`. Every translation is used by at least
  one product.
- **`customer_id` is not a person.** 99,441 customer rows hold 96,096 distinct
  `customer_unique_id` values; 2,997 repeat, one of them 17 times. `customer_id` is one
  row per order, which matters for any customer-level model.
- **One seller's city is `4482255`.** It is the only non-text value in
  `seller_city`, and it loads as the string it is.
- **`shipping_limit_date` reaches 2020-04-09**, eighteen months past the last order, so
  no rule may assume it falls inside the order window.
- **157 of 14,994 customer zip prefixes and 7 of 2,246 seller zip prefixes** have no
  matching geolocation row, so a join to geolocation cannot be assumed to find a match.
- **3,852 review messages contain a newline.** Any CSV load job over this file must
  allow quoted newlines.
- **Date coverage differs by file.** Orders are purchased between 2016-09-04 and
  2018-10-17, but `review_answer_timestamp` runs to 2018-10-29 and `shipping_limit_date`
  to 2020-04-09. The order purchase date is the only sensible partition key.
