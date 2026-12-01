"""Day splitting: every order-related row lands in its order's date.

The central property is that splitting is a partition of the input. Nothing is lost,
nothing is duplicated, and every row's day is the day its parent order was purchased.
`test_splitting_is_an_exact_partition_of_the_input` is the test that says so.
"""

from datetime import date, datetime

import pytest

from olist_pipeline import schemas
from olist_pipeline.split import (
    PARENT_MISSING,
    days_in_range,
    order_purchase_dates,
    partition_day,
    split_by_day,
)
from olist_pipeline.validate import Rejection, ValidRow

ORDERS = schemas.table("orders")
ITEMS = schemas.table("order_items")
REVIEWS = schemas.table("order_reviews")
PRODUCTS = schemas.table("products")


def order_row(row_number, order_id, purchased):
    return ValidRow(
        row_number=row_number,
        values={"order_id": order_id, "order_purchase_timestamp": purchased},
        raw={"order_id": order_id, "order_purchase_timestamp": str(purchased)},
    )


def item_row(row_number, order_id, item_id=1, shipping_limit=None):
    values = {
        "order_id": order_id,
        "order_item_id": item_id,
        "shipping_limit_date": shipping_limit,
    }
    return ValidRow(
        row_number=row_number,
        values=values,
        raw={"order_id": order_id, "order_item_id": str(item_id)},
    )


def rejection(row_number, reason="required column order_id is empty"):
    return Rejection(
        table_name="order_items",
        source_file="olist_order_items_dataset.csv",
        row_number=row_number,
        reason=reason,
        raw_row={},
    )


# --- the parent date index --------------------------------------------------------


def test_the_index_maps_an_order_to_the_date_of_its_purchase_timestamp():
    rows = [
        order_row(1, "o1", datetime(2017, 5, 16, 15, 5, 35)),
        order_row(2, "o2", datetime(2018, 1, 1, 0, 0, 1)),
    ]

    assert order_purchase_dates(rows) == {"o1": date(2017, 5, 16), "o2": date(2018, 1, 1)}


def test_the_index_is_empty_when_no_order_was_valid():
    assert order_purchase_dates([]) == {}


# --- which day a row belongs to ---------------------------------------------------


def test_an_order_is_dated_by_its_own_timestamp():
    row = order_row(1, "o1", datetime(2017, 11, 24, 23, 59, 59))

    assert partition_day(ORDERS, row) == date(2017, 11, 24)


def test_a_reference_table_has_no_partition_day():
    with pytest.raises(ValueError, match="reference table"):
        partition_day(PRODUCTS, order_row(1, "o1", datetime(2017, 1, 1)))


def test_a_reference_table_is_not_split():
    with pytest.raises(ValueError, match="not split by day"):
        split_by_day(PRODUCTS, [])


def test_a_child_table_refuses_to_split_without_the_parent_dates():
    with pytest.raises(ValueError, match="needs their dates"):
        split_by_day(ITEMS, [item_row(1, "o1")])


# --- children take their parent's date --------------------------------------------


def test_a_child_row_is_stamped_with_its_parent_order_date():
    parents = {"o1": date(2017, 5, 16)}

    result = split_by_day(ITEMS, [item_row(1, "o1")], parents)

    assert result.sorted_days == [date(2017, 5, 16)]
    row = result.rows_for(date(2017, 5, 16))[0]
    assert row.values[schemas.PARENT_DATE_COLUMN] == date(2017, 5, 16)


def test_a_child_ignores_its_own_timestamp_when_choosing_a_day():
    # shipping_limit_date runs to 2020-04-09, eighteen months past the last order.
    parents = {"o1": date(2018, 8, 1)}
    row = item_row(1, "o1", shipping_limit=datetime(2020, 4, 9, 22, 35, 8))

    result = split_by_day(ITEMS, [row], parents)

    assert result.sorted_days == [date(2018, 8, 1)]


def test_several_children_of_one_order_land_on_the_same_day():
    parents = {"o1": date(2017, 5, 16)}
    rows = [item_row(1, "o1", 1), item_row(2, "o1", 2), item_row(3, "o1", 3)]

    result = split_by_day(ITEMS, rows, parents)

    assert len(result.rows_for(date(2017, 5, 16))) == 3


def test_children_of_orders_on_different_days_are_grouped_apart():
    parents = {"o1": date(2017, 5, 16), "o2": date(2017, 5, 17)}
    rows = [item_row(1, "o1"), item_row(2, "o2"), item_row(3, "o1")]

    result = split_by_day(ITEMS, rows, parents)

    assert [row.row_number for row in result.rows_for(date(2017, 5, 16))] == [1, 3]
    assert [row.row_number for row in result.rows_for(date(2017, 5, 17))] == [2]


def test_the_stamped_date_does_not_mutate_the_original_row():
    parents = {"o1": date(2017, 5, 16)}
    row = item_row(1, "o1")

    split_by_day(ITEMS, [row], parents)

    assert schemas.PARENT_DATE_COLUMN not in row.values


# --- an orphan child --------------------------------------------------------------


def test_a_child_without_a_parent_order_is_quarantined():
    result = split_by_day(ITEMS, [item_row(1, "missing")], {"o1": date(2017, 5, 16)})

    assert result.days == {}
    assert len(result.rejected) == 1
    assert result.rejected[0].reason == f"{PARENT_MISSING}: order_id=missing"


def test_an_orphan_keeps_its_raw_row_for_the_quarantine_table():
    result = split_by_day(ITEMS, [item_row(7, "missing", item_id=3)], {})

    rejected = result.rejected[0]
    assert rejected.row_number == 7
    assert rejected.table_name == "order_items"
    assert '"order_item_id": "3"' in rejected.raw_json()


def test_validation_rejections_pass_straight_through():
    parents = {"o1": date(2017, 5, 16)}
    results = [rejection(1), item_row(2, "o1"), rejection(3)]

    result = split_by_day(ITEMS, results, parents)

    assert [reject.row_number for reject in result.rejected] == [1, 3]
    assert result.loaded_rows == 1


# --- reconciliation ---------------------------------------------------------------


def test_the_counts_add_up():
    parents = {"o1": date(2017, 5, 16)}
    results = [item_row(1, "o1"), item_row(2, "orphan"), rejection(3), item_row(4, "o1")]

    result = split_by_day(ITEMS, results, parents)

    assert result.source_rows == 4
    assert result.loaded_rows == 2
    assert len(result.rejected) == 2
    assert result.reconciles


def test_an_empty_table_reconciles_too():
    result = split_by_day(ITEMS, [], {})

    assert result.source_rows == 0
    assert result.loaded_rows == 0
    assert result.reconciles


def test_splitting_is_an_exact_partition_of_the_input():
    """No row is lost, no row appears twice, and every row is in its parent's day."""
    parents = {
        "o1": date(2017, 5, 16),
        "o2": date(2017, 5, 16),
        "o3": date(2018, 1, 2),
    }
    rows = [
        item_row(1, "o1", 1),
        item_row(2, "o1", 2),
        item_row(3, "o2", 1),
        item_row(4, "o3", 1),
        item_row(5, "nowhere", 1),
        item_row(6, "o3", 2),
    ]

    result = split_by_day(ITEMS, rows, parents)

    placed = [row.row_number for rows in result.days.values() for row in rows]
    refused = [reject.row_number for reject in result.rejected]

    assert sorted(placed + refused) == [1, 2, 3, 4, 5, 6]
    assert len(placed + refused) == len(set(placed + refused))
    assert refused == [5]
    for day, rows_on_day in result.days.items():
        for row in rows_on_day:
            assert parents[str(row.values["order_id"])] == day
            assert row.values[schemas.PARENT_DATE_COLUMN] == day


def test_a_review_is_dated_by_its_order_not_by_its_own_dates():
    # review_answer_timestamp runs to 2018-10-29, after the last order was purchased.
    parents = {"o1": date(2018, 8, 31)}
    review = ValidRow(
        row_number=1,
        values={
            "review_id": "r1",
            "order_id": "o1",
            "review_creation_date": datetime(2018, 10, 1),
            "review_answer_timestamp": datetime(2018, 10, 29, 12, 27, 35),
        },
        raw={"review_id": "r1", "order_id": "o1"},
    )

    result = split_by_day(REVIEWS, [review], parents)

    assert result.sorted_days == [date(2018, 8, 31)]


# --- date ranges ------------------------------------------------------------------


def test_a_range_includes_both_ends():
    days = list(days_in_range(date(2017, 5, 16), date(2017, 5, 18)))

    assert days == [date(2017, 5, 16), date(2017, 5, 17), date(2017, 5, 18)]


def test_a_single_day_range_yields_that_day():
    assert list(days_in_range(date(2017, 5, 16), date(2017, 5, 16))) == [date(2017, 5, 16)]


def test_a_range_crosses_a_month_and_a_leap_day():
    days = list(days_in_range(date(2016, 2, 28), date(2016, 3, 1)))

    assert days == [date(2016, 2, 28), date(2016, 2, 29), date(2016, 3, 1)]


def test_a_backwards_range_is_refused():
    with pytest.raises(ValueError, match="ends before it starts"):
        list(days_in_range(date(2017, 5, 18), date(2017, 5, 16)))


def test_the_full_dataset_range_has_the_number_of_days_the_profile_found():
    # 2016-09-04 to 2018-10-17 inclusive; the profile reported 774 days in the span.
    days = list(days_in_range(date(2016, 9, 4), date(2018, 10, 17)))

    assert len(days) == 774
