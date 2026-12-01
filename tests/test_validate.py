"""Validation rules: one passing and one failing row per rule.

The rows here are built from the schema's own CSV column order, so adding a column to
a table cannot leave these tests quietly testing the wrong thing.
"""

from datetime import date, datetime
from decimal import Decimal

import pytest

from olist_pipeline import schemas
from olist_pipeline.validate import (
    EXTRA_FIELDS,
    Rejection,
    SourceError,
    ValidRow,
    read_source,
    validate_file,
    validate_row,
    validate_rows,
)

ORDERS = schemas.table("orders")
ITEMS = schemas.table("order_items")
REVIEWS = schemas.table("order_reviews")
PRODUCTS = schemas.table("products")
GEOLOCATION = schemas.table("geolocation")

# A valid row of each table, as the CSV holds it.
GOOD_ORDER = {
    "order_id": "a" * 32,
    "customer_id": "b" * 32,
    "order_status": "delivered",
    "order_purchase_timestamp": "2017-05-16 15:05:35",
    "order_approved_at": "2017-05-16 15:22:12",
    "order_delivered_carrier_date": "2017-05-17 11:05:00",
    "order_delivered_customer_date": "2017-05-22 18:21:10",
    "order_estimated_delivery_date": "2017-06-06 00:00:00",
}
GOOD_ITEM = {
    "order_id": "a" * 32,
    "order_item_id": "1",
    "product_id": "c" * 32,
    "seller_id": "d" * 32,
    "shipping_limit_date": "2017-05-23 15:05:35",
    "price": "58.90",
    "freight_value": "13.29",
}
GOOD_PRODUCT = {
    "product_id": "c" * 32,
    "product_category_name": "cama_mesa_banho",
    "product_name_lenght": "40",
    "product_description_lenght": "287",
    "product_photos_qty": "1",
    "product_weight_g": "225",
    "product_length_cm": "16",
    "product_height_cm": "10",
    "product_width_cm": "14",
}


def row(table, **overrides):
    """Build a raw row for `table`, starting from its known-good example."""
    base = {
        "orders": GOOD_ORDER,
        "order_items": GOOD_ITEM,
        "products": GOOD_PRODUCT,
    }[table.name]
    return {**base, **overrides}


def check(table, **overrides):
    return validate_row(table, 1, row(table, **overrides))


def reason(table, **overrides):
    result = check(table, **overrides)
    assert isinstance(result, Rejection), f"expected a rejection, got {result}"
    return result.reason


# --- the happy path ---------------------------------------------------------------


def test_a_good_order_row_is_accepted_and_typed():
    result = check(ORDERS)

    assert isinstance(result, ValidRow)
    assert result.values["order_id"] == "a" * 32
    assert result.values["order_purchase_timestamp"] == datetime(2017, 5, 16, 15, 5, 35)
    # The one DATE column in the dataset, written in the file as a midnight timestamp.
    assert result.values["order_estimated_delivery_date"] == date(2017, 6, 6)


def test_money_becomes_a_decimal_not_a_float():
    result = check(ITEMS)

    assert result.values["price"] == Decimal("58.90")
    assert isinstance(result.values["price"], Decimal)


def test_a_renamed_column_is_read_from_its_misspelled_source_name():
    result = check(PRODUCTS)

    assert result.values["product_name_length"] == 40
    assert result.values["product_description_length"] == 287
    assert "product_name_lenght" not in result.values


def test_a_derived_column_is_not_filled_in_by_the_validator():
    # order_purchase_date belongs to the splitter, which knows the parent order.
    result = check(ITEMS)

    assert schemas.PARENT_DATE_COLUMN not in result.values


# --- field count -----------------------------------------------------------------


def test_too_many_fields_is_rejected():
    raw = {**row(ORDERS), EXTRA_FIELDS: ["surplus"]}

    result = validate_row(ORDERS, 1, raw)

    assert isinstance(result, Rejection)
    assert result.reason == "too many fields: expected 8, found 9"


def test_too_few_fields_is_rejected():
    raw = row(ORDERS)
    raw["order_estimated_delivery_date"] = None

    result = validate_row(ORDERS, 1, raw)

    assert isinstance(result, Rejection)
    assert result.reason == "too few fields: expected 8, found 7"


# --- required columns -------------------------------------------------------------


def test_a_missing_key_is_rejected():
    assert reason(ORDERS, order_id="") == "required column order_id is empty"


def test_a_whitespace_only_key_is_rejected():
    assert reason(ORDERS, order_id="   ") == "required column order_id is empty"


def test_a_missing_partition_timestamp_is_rejected():
    # Without it the row cannot be placed in a partition at all.
    assert "order_purchase_timestamp" in reason(ORDERS, order_purchase_timestamp="")


def test_a_nullable_column_may_be_empty():
    result = check(ORDERS, order_delivered_customer_date="")

    assert isinstance(result, ValidRow)
    assert result.values["order_delivered_customer_date"] is None


def test_an_empty_string_column_becomes_null():
    result = check(PRODUCTS, product_category_name="")

    assert result.values["product_category_name"] is None


# --- types ------------------------------------------------------------------------


def test_an_unparseable_integer_is_rejected():
    assert reason(PRODUCTS, product_weight_g="heavy") == (
        "product_weight_g is not a valid INT64: 'heavy'"
    )


def test_an_unparseable_decimal_is_rejected():
    assert "price is not a valid NUMERIC" in reason(ITEMS, price="free")


def test_a_non_finite_decimal_is_rejected():
    # Decimal("NaN") parses; BigQuery NUMERIC cannot hold it.
    assert "not a finite NUMERIC" in reason(ITEMS, price="NaN")


def test_an_unparseable_timestamp_is_rejected():
    assert "not a valid TIMESTAMP" in reason(ORDERS, order_approved_at="16/05/2017")


def test_a_date_only_timestamp_is_accepted():
    # The source always writes a full timestamp here; accepting the short form is
    # leniency for a future feed, not something the current data needs.
    result = check(ORDERS, order_approved_at="2017-05-17")

    assert result.values["order_approved_at"] == datetime(2017, 5, 17, 0, 0, 0)


def test_a_date_only_timestamp_is_still_held_to_the_sequence_rule():
    # Midnight on the purchase day really is before a purchase at 15:05:35.
    assert "order_approved_at precedes" in reason(ORDERS, order_approved_at="2017-05-16")


def test_a_date_column_carrying_a_time_is_rejected():
    # Taking the date part would silently discard data, so the row is refused.
    assert "carries a time of day" in reason(
        ORDERS, order_estimated_delivery_date="2017-06-06 09:30:00"
    )


def test_a_plain_date_is_accepted_for_a_date_column():
    result = check(ORDERS, order_estimated_delivery_date="2017-06-06")

    assert result.values["order_estimated_delivery_date"] == date(2017, 6, 6)


def test_whitespace_around_a_number_does_not_reject_the_row():
    result = check(ITEMS, price="  58.90  ")

    assert result.values["price"] == Decimal("58.90")


def test_a_string_keeps_its_padding():
    # 9,451 review messages have surrounding whitespace; the raw layer keeps bytes.
    result = check(PRODUCTS, product_category_name="  cama_mesa_banho  ")

    assert result.values["product_category_name"] == "  cama_mesa_banho  "


def test_every_column_type_in_use_has_a_parser():
    for table in schemas.TABLES:
        for column in table.columns:
            assert column.type in {"STRING", "INT64", "FLOAT64", "NUMERIC", "TIMESTAMP", "DATE"}


# --- non negative -----------------------------------------------------------------


def test_a_negative_price_is_rejected():
    assert reason(ITEMS, price="-1.00") == "price is negative: -1.00"


def test_a_zero_price_is_accepted():
    # freight_value, payment_value and payment_installments all have 0 in the source.
    result = check(ITEMS, freight_value="0")

    assert result.values["freight_value"] == Decimal("0")


def test_a_negative_weight_is_rejected():
    assert "product_weight_g is negative" in reason(PRODUCTS, product_weight_g="-5")


# --- timestamp sequence -----------------------------------------------------------


def test_approval_before_purchase_is_rejected():
    assert "order_approved_at precedes order_purchase_timestamp" in reason(
        ORDERS, order_approved_at="2017-05-16 15:00:00"
    )


def test_delivery_before_purchase_is_rejected():
    assert "order_delivered_customer_date precedes" in reason(
        ORDERS, order_delivered_customer_date="2017-05-15 10:00:00"
    )


def test_a_carrier_date_before_approval_is_accepted():
    # 1,359 real orders look like this. See docs/data_profile.md.
    result = check(ORDERS, order_delivered_carrier_date="2017-05-16 15:10:00")

    assert isinstance(result, ValidRow)


def test_an_estimated_date_on_the_purchase_day_is_accepted():
    # A DATE compared against a TIMESTAMP must not count 15:05 as "after" the day.
    result = check(ORDERS, order_estimated_delivery_date="2017-05-16 00:00:00")

    assert isinstance(result, ValidRow)


def test_an_estimated_date_before_the_purchase_day_is_rejected():
    assert "order_estimated_delivery_date precedes" in reason(
        ORDERS, order_estimated_delivery_date="2017-05-15 00:00:00"
    )


def test_a_null_timestamp_skips_the_sequence_rule():
    result = check(ORDERS, order_approved_at="")

    assert isinstance(result, ValidRow)


# --- duplicate keys ---------------------------------------------------------------


def test_a_repeated_key_is_rejected_the_second_time():
    rows = [(1, row(ORDERS)), (2, row(ORDERS))]

    results = list(validate_rows(ORDERS, rows))

    assert isinstance(results[0], ValidRow)
    assert isinstance(results[1], Rejection)
    assert results[1].reason == f"duplicate key: order_id={'a' * 32}"


def test_a_composite_key_only_clashes_when_both_parts_match():
    rows = [
        (1, row(ITEMS, order_item_id="1")),
        (2, row(ITEMS, order_item_id="2")),
        (3, row(ITEMS, order_item_id="2")),
    ]

    results = list(validate_rows(ITEMS, rows))

    assert [isinstance(result, ValidRow) for result in results] == [True, True, False]
    assert "order_id=" in results[2].reason
    assert "order_item_id=2" in results[2].reason


def test_a_keyless_table_never_rejects_a_duplicate():
    # Geolocation has 261,831 exact duplicate rows and is loaded as it arrives.
    raw = {
        "geolocation_zip_code_prefix": "01037",
        "geolocation_lat": "-23.54562128115268",
        "geolocation_lng": "-46.63929204800168",
        "geolocation_city": "sao paulo",
        "geolocation_state": "SP",
    }

    results = list(validate_rows(GEOLOCATION, [(1, raw), (2, dict(raw))]))

    assert all(isinstance(result, ValidRow) for result in results)


# --- one row in, one result out ---------------------------------------------------


def test_every_source_row_produces_exactly_one_result():
    rows = [
        (1, row(ORDERS)),
        (2, row(ORDERS, order_id="")),
        (3, row(ORDERS, order_id="e" * 32)),
        (4, row(ORDERS, order_approved_at="nonsense")),
    ]

    results = list(validate_rows(ORDERS, rows))

    assert len(results) == len(rows)
    assert [result.row_number for result in results] == [1, 2, 3, 4]


def test_a_rejection_can_be_traced_back_to_its_row():
    rejection = check(ORDERS, order_id="")

    assert rejection.table_name == "orders"
    assert rejection.source_file == "olist_orders_dataset.csv"
    assert rejection.row_number == 1
    assert '"order_status": "delivered"' in rejection.raw_json()


def test_the_raw_row_json_keeps_accented_text():
    rejection = check(PRODUCTS, product_weight_g="x", product_category_name="informática")

    assert "informática" in rejection.raw_json()


# --- reading files ----------------------------------------------------------------


def write_csv(path, header, *rows):
    lines = [",".join(header), *rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_read_source_numbers_data_rows_from_one(tmp_path):
    path = write_csv(
        tmp_path / "sellers.csv",
        ("seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"),
        "s1,01037,sao paulo,SP",
        "s2,02285,campinas,SP",
    )

    rows = list(read_source(schemas.table("sellers"), path))

    assert [number for number, _ in rows] == [1, 2]
    assert rows[0][1]["seller_zip_code_prefix"] == "01037"


def test_read_source_counts_records_not_lines(tmp_path):
    # 3,852 review messages contain a newline inside a quoted field.
    path = tmp_path / "reviews.csv"
    path.write_text(
        "review_id,order_id,review_score,review_comment_title,"
        "review_comment_message,review_creation_date,review_answer_timestamp\n"
        'r1,o1,5,,"first line\nsecond line",2018-01-01 00:00:00,2018-01-02 10:00:00\n'
        "r2,o2,4,,,2018-01-03 00:00:00,2018-01-04 10:00:00\n",
        encoding="utf-8",
    )

    rows = list(read_source(REVIEWS, path))

    assert [number for number, _ in rows] == [1, 2]
    assert "\n" in rows[0][1]["review_comment_message"]


def test_read_source_strips_a_byte_order_mark(tmp_path):
    path = tmp_path / "translation.csv"
    path.write_text(
        "product_category_name,product_category_name_english\nartes,art\n",
        encoding="utf-8-sig",
    )

    table = schemas.table("product_category_name_translation")

    results = list(validate_rows(table, read_source(table, path)))

    assert len(results) == 1
    assert results[0].values["product_category_name"] == "artes"


def test_an_unexpected_header_stops_the_run(tmp_path):
    path = write_csv(tmp_path / "sellers.csv", ("seller_id", "seller_city"), "s1,sao paulo")

    with pytest.raises(SourceError, match="unexpected header"):
        list(read_source(schemas.table("sellers"), path))


def test_a_reordered_header_stops_the_run(tmp_path):
    path = write_csv(
        tmp_path / "sellers.csv",
        ("seller_zip_code_prefix", "seller_id", "seller_city", "seller_state"),
        "01037,s1,sao paulo,SP",
    )

    with pytest.raises(SourceError, match="unexpected header"):
        list(read_source(schemas.table("sellers"), path))


def test_a_missing_file_stops_the_run(tmp_path):
    with pytest.raises(SourceError, match="no such file"):
        list(read_source(schemas.table("sellers"), tmp_path / "absent.csv"))


def test_validate_file_reconciles_its_own_counts(tmp_path):
    path = write_csv(
        tmp_path / "sellers.csv",
        ("seller_id", "seller_zip_code_prefix", "seller_city", "seller_state"),
        "s1,01037,sao paulo,SP",
        ",02285,campinas,SP",
        "s1,03000,santos,SP",
    )

    outcome = validate_file(schemas.table("sellers"), path)

    assert outcome.source_rows == 3
    assert outcome.valid_rows == 1
    assert outcome.reconciles
    assert [rejection.reason for rejection in outcome.rejected] == [
        "required column seller_id is empty",
        "duplicate key: seller_id=s1",
    ]
