"""The profiler's one rule that holds a decision rather than a count.

Everything else `scripts/profile_raw.py` prints is a tally of what the files contain,
and a tally cannot be wrong about the data without the data changing. `precedes` is the
exception: it decides which comparisons are made by day, and it was wrong once. A
delivery promised for the purchase day, compared at full precision, counts as a
violation of the order lifecycle, because midnight falls before 15:05.

No row in the Kaggle files is affected, because an estimated delivery date is always
weeks after the purchase. These tests are here so that the rule is right for a reason
rather than by luck of the data.
"""

from __future__ import annotations

from datetime import datetime

from profile_raw import (
    DATE_ONLY_COLUMNS,
    ORDER_DATE_COLUMNS,
    SEQUENCE_PAIRS,
    TIMESTAMP_FORMAT,
    precedes,
)

PURCHASE = "order_purchase_timestamp"
APPROVED = "order_approved_at"
DELIVERED = "order_delivered_customer_date"
ESTIMATED = "order_estimated_delivery_date"


def moments(**values: str) -> dict[str, datetime]:
    """One row's parsed moments, written the way every row of the file writes them.

    The estimated delivery date included: it carries no time of day, but it is still
    spelled as a midnight timestamp, which is the whole reason this rule has to exist.
    """
    return {name: datetime.strptime(text, TIMESTAMP_FORMAT) for name, text in values.items()}


# --- a day-only column against a real moment ---------------------------------------


def test_a_delivery_promised_for_the_purchase_day_is_not_out_of_sequence():
    row = moments(
        order_purchase_timestamp="2017-05-16 15:05:35",
        order_estimated_delivery_date="2017-05-16 00:00:00",
    )

    assert not precedes(row, ESTIMATED, PURCHASE)


def test_a_delivery_promised_for_the_day_before_the_purchase_is_out_of_sequence():
    row = moments(
        order_purchase_timestamp="2017-05-16 15:05:35",
        order_estimated_delivery_date="2017-05-15 00:00:00",
    )

    assert precedes(row, ESTIMATED, PURCHASE)


def test_a_delivery_during_the_promised_day_is_not_late():
    row = moments(
        order_estimated_delivery_date="2017-06-06 00:00:00",
        order_delivered_customer_date="2017-06-06 13:22:46",
    )

    assert not precedes(row, ESTIMATED, DELIVERED)


def test_a_delivery_the_day_after_the_promise_is_late():
    row = moments(
        order_estimated_delivery_date="2017-06-06 00:00:00",
        order_delivered_customer_date="2017-06-07 00:12:00",
    )

    assert precedes(row, ESTIMATED, DELIVERED)


# --- two real moments --------------------------------------------------------------


def test_two_moments_are_still_compared_to_the_second():
    # Midnight on the purchase day really is before a purchase at 15:05:35. Both columns
    # carry a time of day in every non-null row, so there is no day to round to here and
    # rounding to one would hide a violation. The loader reaches the same answer from the
    # declared column types, and tests/test_validate.py holds it to it.
    row = moments(
        order_purchase_timestamp="2017-05-16 15:05:35",
        order_approved_at="2017-05-16 00:00:00",
    )

    assert precedes(row, APPROVED, PURCHASE)


def test_an_approval_in_the_same_second_as_the_purchase_is_not_out_of_sequence():
    row = moments(
        order_purchase_timestamp="2017-05-16 15:05:35",
        order_approved_at="2017-05-16 15:05:35",
    )

    assert not precedes(row, APPROVED, PURCHASE)


# --- the list the rule reads from ---------------------------------------------------


def test_the_estimated_delivery_date_is_the_only_day_only_column():
    # with-time-of-day is 0 of 99,441 rows for this column and all but one row for each
    # of the others; see the column report in docs/data_profile_raw.txt.
    assert ESTIMATED in DATE_ONLY_COLUMNS
    assert len(DATE_ONLY_COLUMNS) == 1


def test_the_day_only_column_is_profiled_and_is_in_a_sequence_pair():
    # A column named here but in neither of these would make the rule unreachable.
    assert ESTIMATED in ORDER_DATE_COLUMNS
    assert (PURCHASE, ESTIMATED) in SEQUENCE_PAIRS
