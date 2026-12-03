"""The decisions in docs/data_profile.md, expressed as tests.

If a later change breaks one of these, the profile document is the thing to re-read
before changing the test.
"""

import pytest

from olist_pipeline import schemas
from olist_pipeline.schemas import (
    ALLOWED_TYPES,
    DATED_TABLES,
    LOAD_AUDIT_COLUMNS,
    NUMERIC_TYPES,
    PARENT_DATE_COLUMN,
    QUARANTINE_COLUMNS,
    REFERENCE_TABLES,
    TABLES,
)

SOURCE_FILES = {
    "olist_customers_dataset.csv",
    "olist_geolocation_dataset.csv",
    "olist_order_items_dataset.csv",
    "olist_order_payments_dataset.csv",
    "olist_order_reviews_dataset.csv",
    "olist_orders_dataset.csv",
    "olist_products_dataset.csv",
    "olist_sellers_dataset.csv",
    "product_category_name_translation.csv",
}


def test_there_is_one_table_per_source_file():
    assert {table.source_file for table in TABLES} == SOURCE_FILES
    assert len(TABLES) == len(SOURCE_FILES)


def test_table_names_are_unique():
    names = [table.name for table in TABLES]

    assert len(set(names)) == len(names)


def test_looking_up_an_unknown_table_says_what_is_known():
    with pytest.raises(KeyError, match="order_items"):
        schemas.table("orders_items")


@pytest.mark.parametrize("table", TABLES, ids=lambda table: table.name)
def test_every_column_type_is_one_we_decided_on(table):
    for column in table.columns:
        assert column.type in ALLOWED_TYPES


@pytest.mark.parametrize("table", TABLES, ids=lambda table: table.name)
def test_required_columns_are_exactly_the_key_and_the_partition_date(table):
    """The rule stated in the profile: REQUIRED means key or partition date.

    Anything else stays NULLABLE, because a missing city or price in a future feed is
    incomplete data rather than corrupt data.
    """
    expected = set(table.key)
    if table.dated_by_parent_order:
        expected.add(PARENT_DATE_COLUMN)
    elif table.partition_column is not None:
        expected.add(table.partition_column)

    assert set(table.required_columns) == expected


@pytest.mark.parametrize("table", TABLES, ids=lambda table: table.name)
def test_key_and_partition_columns_exist(table):
    names = {column.name for column in table.columns}

    assert set(table.key) <= names
    if table.partition_column is not None:
        assert table.partition_column in names


@pytest.mark.parametrize("table", TABLES, ids=lambda table: table.name)
def test_non_negative_columns_exist_and_are_numeric(table):
    for name in table.non_negative:
        assert table.column(name).type in NUMERIC_TYPES


@pytest.mark.parametrize("table", TABLES, ids=lambda table: table.name)
def test_not_before_pairs_reference_temporal_columns(table):
    for later, earlier in table.not_before:
        assert table.column(later).type in {"TIMESTAMP", "DATE"}
        assert table.column(earlier).type in {"TIMESTAMP", "DATE"}


def test_only_the_two_misspelled_columns_are_renamed():
    renames = {
        (table.name, column.source_name, column.name)
        for table in TABLES
        for column in table.columns
        if column.source_name is not None
    }

    assert renames == {
        ("products", "product_name_lenght", "product_name_length"),
        ("products", "product_description_lenght", "product_description_length"),
    }


def test_the_parent_order_date_is_the_only_added_column():
    derived = {
        (table.name, column.name) for table in TABLES for column in table.columns if column.derived
    }

    assert derived == {
        ("order_items", PARENT_DATE_COLUMN),
        ("order_payments", PARENT_DATE_COLUMN),
        ("order_reviews", PARENT_DATE_COLUMN),
    }


def test_an_added_column_is_not_expected_in_the_csv():
    items = schemas.table("order_items")

    assert PARENT_DATE_COLUMN not in items.csv_columns
    assert items.csv_columns == (
        "order_id",
        "order_item_id",
        "product_id",
        "seller_id",
        "shipping_limit_date",
        "price",
        "freight_value",
    )


def test_the_csv_header_uses_the_misspelled_source_names():
    products = schemas.table("products")

    assert "product_name_lenght" in products.csv_columns
    assert "product_name_length" not in products.csv_columns


def test_the_dated_tables_are_orders_and_its_three_children():
    assert {table.name for table in DATED_TABLES} == {
        "orders",
        "order_items",
        "order_payments",
        "order_reviews",
    }
    assert {table.name for table in REFERENCE_TABLES} == {
        "customers",
        "sellers",
        "products",
        "geolocation",
        "product_category_name_translation",
    }


def test_orders_is_dated_by_itself_and_its_children_by_their_parent():
    assert schemas.table("orders").dated_by_parent_order is False
    for name in ("order_items", "order_payments", "order_reviews"):
        assert schemas.table(name).dated_by_parent_order is True


def test_orders_is_loaded_before_its_children():
    # The children take their partition date from orders, so order matters.
    names = [table.name for table in TABLES]

    for child in ("order_items", "order_payments", "order_reviews"):
        assert names.index("orders") < names.index(child)


def test_reviews_are_keyed_on_the_pair_of_columns():
    # review_id repeats across 789 values; neither column is unique on its own.
    assert schemas.table("order_reviews").key == ("review_id", "order_id")


def test_geolocation_has_no_key_and_no_required_column():
    geolocation = schemas.table("geolocation")

    assert geolocation.key == ()
    assert geolocation.required_columns == ()


def test_zip_code_prefixes_are_strings():
    # 24% of them have a leading zero inside a five character field.
    assert schemas.table("customers").column("customer_zip_code_prefix").type == "STRING"
    assert schemas.table("sellers").column("seller_zip_code_prefix").type == "STRING"
    assert schemas.table("geolocation").column("geolocation_zip_code_prefix").type == "STRING"


def test_money_is_numeric_and_coordinates_are_floats():
    assert schemas.table("order_items").column("price").type == "NUMERIC"
    assert schemas.table("order_items").column("freight_value").type == "NUMERIC"
    assert schemas.table("order_payments").column("payment_value").type == "NUMERIC"
    assert schemas.table("geolocation").column("geolocation_lat").type == "FLOAT64"
    assert schemas.table("geolocation").column("geolocation_lng").type == "FLOAT64"


def test_the_estimated_delivery_date_is_the_only_date_column_in_orders():
    # The only column in the dataset with no time of day in any row.
    dates = [c.name for c in schemas.table("orders").columns if c.type == "DATE"]

    assert dates == ["order_estimated_delivery_date"]


def test_review_creation_date_stays_a_timestamp():
    # 85 of 99,224 rows carry a time of day; a DATE would discard them.
    assert schemas.table("order_reviews").column("review_creation_date").type == "TIMESTAMP"


def test_the_carrier_timestamp_is_not_in_the_sequence_rules():
    # 1,382 orders would be quarantined by it. Documented instead; see the profile.
    checked = {later for later, _ in schemas.table("orders").not_before}

    assert "order_delivered_carrier_date" not in checked
    assert checked == {
        "order_approved_at",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    }


@pytest.mark.parametrize("columns", [QUARANTINE_COLUMNS, LOAD_AUDIT_COLUMNS])
def test_the_audit_tables_are_well_formed(columns):
    names = [column.name for column in columns]

    assert len(set(names)) == len(names)
    for column in columns:
        assert column.type in ALLOWED_TYPES
        assert column.derived is False


def test_the_audit_table_records_both_sides_of_the_reconciliation():
    names = {column.name for column in LOAD_AUDIT_COLUMNS}

    assert {"source_rows", "loaded_rows", "rejected_rows", "reconciled"} <= names


def test_a_quarantined_row_can_be_traced_back_to_its_line():
    names = {column.name for column in QUARANTINE_COLUMNS}

    assert {"table_name", "source_file", "row_number", "reason", "raw_row"} <= names


# --- the destinations this pipeline writes ----------------------------------------


def test_every_destination_is_a_raw_table_or_an_audit_table():
    assert set(schemas.DESTINATION_TABLES) == {table.name for table in TABLES} | {
        "quarantine",
        "load_audit",
    }


def test_a_raw_table_resolves_to_its_own_columns():
    assert schemas.columns_for("orders") == schemas.table("orders").columns


def test_an_audit_table_resolves_to_its_own_columns():
    assert schemas.columns_for("quarantine") == QUARANTINE_COLUMNS
    assert schemas.columns_for("load_audit") == LOAD_AUDIT_COLUMNS


def test_an_unknown_destination_has_no_columns():
    with pytest.raises(KeyError, match="unknown table"):
        schemas.columns_for("orders_backup")


def test_a_dated_table_is_partitioned_on_the_column_it_was_split_by():
    assert schemas.partition_column_for("orders") == "order_purchase_timestamp"
    assert schemas.partition_column_for("order_items") == PARENT_DATE_COLUMN


def test_a_reference_table_is_not_partitioned():
    assert schemas.partition_column_for("geolocation") is None


def test_the_audit_tables_are_not_partitioned():
    # They are small, they are read whole, and a run writes one row per table.
    assert schemas.partition_column_for("quarantine") is None
    assert schemas.partition_column_for("load_audit") is None
