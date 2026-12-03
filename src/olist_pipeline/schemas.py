"""Explicit table definitions for the nine raw tables, plus the two audit tables.

Nothing here is inferred at run time. Every type, mode, key and rename is a decision
recorded in docs/data_profile.md, and tests/test_schemas.py holds this module to the
invariants stated there.

This module deliberately imports nothing from google.cloud: it is data, and the
conversion to BigQuery SchemaField objects happens in load.py. That keeps validation,
splitting and the whole test suite free of any cloud dependency.
"""

from __future__ import annotations

from dataclasses import dataclass

# The three child tables carry their parent order's purchase date in this column. It is
# the only column this pipeline adds to any table.
PARENT_TABLE = "orders"
PARENT_DATE_COLUMN = "order_purchase_date"
PARENT_TIMESTAMP_COLUMN = "order_purchase_timestamp"

QUARANTINE_TABLE = "quarantine"
LOAD_AUDIT_TABLE = "load_audit"

NUMERIC_TYPES = frozenset({"INT64", "FLOAT64", "NUMERIC"})
TEMPORAL_TYPES = frozenset({"TIMESTAMP", "DATE"})
ALLOWED_TYPES = frozenset({"STRING", "BOOL"}) | NUMERIC_TYPES | TEMPORAL_TYPES

REQUIRED = "REQUIRED"
NULLABLE = "NULLABLE"


@dataclass(frozen=True)
class Column:
    """One BigQuery column, and where it comes from in the CSV file."""

    name: str
    type: str
    mode: str = NULLABLE
    #: Set only when the CSV header spells the column differently.
    source_name: str | None = None
    #: True when this pipeline computes the value and the CSV has no such column.
    derived: bool = False

    @property
    def csv_name(self) -> str:
        return self.source_name or self.name

    @property
    def required(self) -> bool:
        return self.mode == REQUIRED


@dataclass(frozen=True)
class Table:
    """One raw table: its source file, its columns, its key and how it is dated."""

    name: str
    source_file: str
    columns: tuple[Column, ...]
    key: tuple[str, ...] = ()
    #: The column BigQuery partitions on. None means the table is fully refreshed.
    partition_column: str | None = None
    #: True when the partition date comes from the parent order rather than this row.
    dated_by_parent_order: bool = False
    #: Columns that may not hold a negative value.
    non_negative: tuple[str, ...] = ()
    #: Pairs of (later, earlier) columns where the first may not precede the second.
    not_before: tuple[tuple[str, str], ...] = ()

    @property
    def is_dated(self) -> bool:
        return self.partition_column is not None

    @property
    def is_reference(self) -> bool:
        return self.partition_column is None

    @property
    def csv_columns(self) -> tuple[str, ...]:
        """The header this table expects in its CSV file, in order."""
        return tuple(column.csv_name for column in self.columns if not column.derived)

    @property
    def required_columns(self) -> tuple[str, ...]:
        return tuple(column.name for column in self.columns if column.required)

    def column(self, name: str) -> Column:
        for column in self.columns:
            if column.name == name:
                return column
        raise KeyError(f"{self.name} has no column named {name}")


#: Load order, parents before children: the child tables take their date from orders.
TABLES: tuple[Table, ...] = (
    Table(
        name="orders",
        source_file="olist_orders_dataset.csv",
        key=("order_id",),
        partition_column=PARENT_TIMESTAMP_COLUMN,
        columns=(
            Column("order_id", "STRING", REQUIRED),
            Column("customer_id", "STRING"),
            Column("order_status", "STRING"),
            Column(PARENT_TIMESTAMP_COLUMN, "TIMESTAMP", REQUIRED),
            Column("order_approved_at", "TIMESTAMP"),
            Column("order_delivered_carrier_date", "TIMESTAMP"),
            Column("order_delivered_customer_date", "TIMESTAMP"),
            # The only column in the dataset with no time of day in any row.
            Column("order_estimated_delivery_date", "DATE"),
        ),
        # Only the three pairs that the profile found zero violations for. The carrier
        # timestamp is left out on purpose; see docs/data_profile.md.
        not_before=(
            ("order_approved_at", PARENT_TIMESTAMP_COLUMN),
            ("order_delivered_customer_date", PARENT_TIMESTAMP_COLUMN),
            ("order_estimated_delivery_date", PARENT_TIMESTAMP_COLUMN),
        ),
    ),
    Table(
        name="order_items",
        source_file="olist_order_items_dataset.csv",
        key=("order_id", "order_item_id"),
        partition_column=PARENT_DATE_COLUMN,
        dated_by_parent_order=True,
        columns=(
            Column("order_id", "STRING", REQUIRED),
            Column("order_item_id", "INT64", REQUIRED),
            Column("product_id", "STRING"),
            Column("seller_id", "STRING"),
            Column("shipping_limit_date", "TIMESTAMP"),
            Column("price", "NUMERIC"),
            Column("freight_value", "NUMERIC"),
            Column(PARENT_DATE_COLUMN, "DATE", REQUIRED, derived=True),
        ),
        non_negative=("price", "freight_value"),
    ),
    Table(
        name="order_payments",
        source_file="olist_order_payments_dataset.csv",
        key=("order_id", "payment_sequential"),
        partition_column=PARENT_DATE_COLUMN,
        dated_by_parent_order=True,
        columns=(
            Column("order_id", "STRING", REQUIRED),
            Column("payment_sequential", "INT64", REQUIRED),
            Column("payment_type", "STRING"),
            Column("payment_installments", "INT64"),
            Column("payment_value", "NUMERIC"),
            Column(PARENT_DATE_COLUMN, "DATE", REQUIRED, derived=True),
        ),
        non_negative=("payment_installments", "payment_value"),
    ),
    Table(
        name="order_reviews",
        source_file="olist_order_reviews_dataset.csv",
        # review_id alone repeats across 789 values; the pair is unique.
        key=("review_id", "order_id"),
        partition_column=PARENT_DATE_COLUMN,
        dated_by_parent_order=True,
        columns=(
            Column("review_id", "STRING", REQUIRED),
            Column("order_id", "STRING", REQUIRED),
            Column("review_score", "INT64"),
            Column("review_comment_title", "STRING"),
            Column("review_comment_message", "STRING"),
            # Date-like, but 85 rows carry a time of day, so not a DATE.
            Column("review_creation_date", "TIMESTAMP"),
            Column("review_answer_timestamp", "TIMESTAMP"),
            Column(PARENT_DATE_COLUMN, "DATE", REQUIRED, derived=True),
        ),
    ),
    Table(
        name="customers",
        source_file="olist_customers_dataset.csv",
        key=("customer_id",),
        columns=(
            Column("customer_id", "STRING", REQUIRED),
            Column("customer_unique_id", "STRING"),
            # Zero padded to five characters; an integer would destroy the leading zero.
            Column("customer_zip_code_prefix", "STRING"),
            Column("customer_city", "STRING"),
            Column("customer_state", "STRING"),
        ),
    ),
    Table(
        name="sellers",
        source_file="olist_sellers_dataset.csv",
        key=("seller_id",),
        columns=(
            Column("seller_id", "STRING", REQUIRED),
            Column("seller_zip_code_prefix", "STRING"),
            Column("seller_city", "STRING"),
            Column("seller_state", "STRING"),
        ),
    ),
    Table(
        name="products",
        source_file="olist_products_dataset.csv",
        key=("product_id",),
        columns=(
            Column("product_id", "STRING", REQUIRED),
            Column("product_category_name", "STRING"),
            # The two misspellings in the source, corrected here.
            Column("product_name_length", "INT64", source_name="product_name_lenght"),
            Column(
                "product_description_length",
                "INT64",
                source_name="product_description_lenght",
            ),
            Column("product_photos_qty", "INT64"),
            Column("product_weight_g", "INT64"),
            Column("product_length_cm", "INT64"),
            Column("product_height_cm", "INT64"),
            Column("product_width_cm", "INT64"),
        ),
        non_negative=(
            "product_weight_g",
            "product_length_cm",
            "product_height_cm",
            "product_width_cm",
        ),
    ),
    Table(
        name="geolocation",
        source_file="olist_geolocation_dataset.csv",
        # 1,000,163 rows over 19,015 prefixes, 261,831 of them exact duplicates: this
        # file has no key, and it is loaded exactly as it arrives.
        key=(),
        columns=(
            Column("geolocation_zip_code_prefix", "STRING"),
            Column("geolocation_lat", "FLOAT64"),
            Column("geolocation_lng", "FLOAT64"),
            Column("geolocation_city", "STRING"),
            Column("geolocation_state", "STRING"),
        ),
    ),
    Table(
        name="product_category_name_translation",
        source_file="product_category_name_translation.csv",
        key=("product_category_name",),
        columns=(
            Column("product_category_name", "STRING", REQUIRED),
            Column("product_category_name_english", "STRING"),
        ),
    ),
)

TABLES_BY_NAME: dict[str, Table] = {table.name: table for table in TABLES}
DATED_TABLES: tuple[Table, ...] = tuple(table for table in TABLES if table.is_dated)
REFERENCE_TABLES: tuple[Table, ...] = tuple(table for table in TABLES if table.is_reference)


def table(name: str) -> Table:
    try:
        return TABLES_BY_NAME[name]
    except KeyError:
        known = ", ".join(sorted(TABLES_BY_NAME))
        raise KeyError(f"unknown table {name!r}; known tables are {known}") from None


#: Every row this pipeline refuses, with the reason it refused it.
QUARANTINE_COLUMNS: tuple[Column, ...] = (
    Column("run_id", "STRING", REQUIRED),
    Column("recorded_at", "TIMESTAMP", REQUIRED),
    Column("table_name", "STRING", REQUIRED),
    Column("source_file", "STRING", REQUIRED),
    Column("row_number", "INT64", REQUIRED),
    Column("reason", "STRING", REQUIRED),
    #: The rejected row as a JSON object of its raw string fields.
    Column("raw_row", "STRING", REQUIRED),
)

#: One row per table per run, including runs that failed to reconcile.
LOAD_AUDIT_COLUMNS: tuple[Column, ...] = (
    Column("run_id", "STRING", REQUIRED),
    Column("recorded_at", "TIMESTAMP", REQUIRED),
    Column("table_name", "STRING", REQUIRED),
    Column("source_file", "STRING", REQUIRED),
    #: Null for the reference tables, which have no partition.
    Column("partition_date", "DATE"),
    Column("destination", "STRING", REQUIRED),
    Column("write_disposition", "STRING", REQUIRED),
    Column("source_rows", "INT64", REQUIRED),
    Column("loaded_rows", "INT64", REQUIRED),
    Column("rejected_rows", "INT64", REQUIRED),
    #: Valid rows belonging to a day the run did not cover, so that a run over one
    #: day still accounts for every row of its source file.
    Column("skipped_rows", "INT64", REQUIRED),
    Column("reconciled", "BOOL", REQUIRED),
    Column("dry_run", "BOOL", REQUIRED),
)

#: The two tables this pipeline writes that are not a copy of a source file.
AUDIT_COLUMNS: dict[str, tuple[Column, ...]] = {
    QUARANTINE_TABLE: QUARANTINE_COLUMNS,
    LOAD_AUDIT_TABLE: LOAD_AUDIT_COLUMNS,
}

#: Every table this pipeline writes, raw tables first.
DESTINATION_TABLES: tuple[str, ...] = tuple(item.name for item in TABLES) + tuple(AUDIT_COLUMNS)


def columns_for(table_name: str) -> tuple[Column, ...]:
    """The columns of any destination, whether it mirrors a file or records a run."""
    if table_name in AUDIT_COLUMNS:
        return AUDIT_COLUMNS[table_name]
    return table(table_name).columns


def partition_column_for(table_name: str) -> str | None:
    """The column a destination is partitioned by, or None when it is not.

    The audit tables are deliberately unpartitioned: they are small, they are read
    whole, and one run writes one row per table into them.
    """
    if table_name in AUDIT_COLUMNS:
        return None
    return table(table_name).partition_column
