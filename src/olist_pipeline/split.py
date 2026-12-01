"""Assigning each row to the day whose partition it belongs to.

`orders` carries its own purchase timestamp. `order_items`, `order_payments` and
`order_reviews` do not, so each of them takes the purchase date of its parent order.
That is the reason `schemas.TABLES` lists orders before its three children, and the
reason a child row whose parent is absent cannot be loaded at all: there is no day to
put it in.

Grouping holds rows in memory, which is bounded by the largest dated table:
`order_items`, at 112,650 rows. The 1,000,163-row geolocation file is a reference
table, is never split, and is streamed straight into its load job.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta

from olist_pipeline.schemas import PARENT_DATE_COLUMN, PARENT_TIMESTAMP_COLUMN, Table
from olist_pipeline.validate import Rejection, ValidRow

PARENT_MISSING = "parent order not found in orders"


@dataclass(frozen=True)
class SplitResult:
    """One table's rows, grouped by the day they belong to, plus what was refused."""

    table: Table
    source_rows: int
    days: dict[date, list[ValidRow]]
    rejected: list[Rejection]

    @property
    def loaded_rows(self) -> int:
        return sum(len(rows) for rows in self.days.values())

    @property
    def reconciles(self) -> bool:
        """Requirement 5, checked where the rows are still in hand."""
        return self.source_rows == self.loaded_rows + len(self.rejected)

    @property
    def sorted_days(self) -> list[date]:
        return sorted(self.days)

    def rows_for(self, day: date) -> list[ValidRow]:
        """The rows of one day. A day with no rows is normal: 140 of them have none."""
        return self.days.get(day, [])


def order_purchase_dates(rows: Iterable[ValidRow]) -> dict[str, date]:
    """Index order ids to their purchase date, from the validated orders rows.

    Built from validated rows on purpose: a child row may only be loaded if its parent
    order was loadable too, so a quarantined order takes its children with it.
    """
    index: dict[str, date] = {}
    for row in rows:
        purchased: datetime = row.values[PARENT_TIMESTAMP_COLUMN]
        index[str(row.values["order_id"])] = purchased.date()
    return index


def partition_day(table: Table, row: ValidRow) -> date:
    """The day whose partition this row belongs to."""
    if table.partition_column is None:
        raise ValueError(f"{table.name} is a reference table and has no partition")
    value = row.values[table.partition_column]
    # orders partitions on a TIMESTAMP, the children on the DATE stamped below.
    return value.date() if isinstance(value, datetime) else value


def split_by_day(
    table: Table,
    results: Iterable[ValidRow | Rejection],
    parent_dates: dict[str, date] | None = None,
) -> SplitResult:
    """Group one table's validation results by day, stamping the children's date.

    Every result that goes in comes out exactly once: in a day, or in `rejected`.
    """
    if table.is_reference:
        raise ValueError(f"{table.name} is a reference table and is not split by day")
    if table.dated_by_parent_order and parent_dates is None:
        raise ValueError(f"{table.name} takes its date from orders, so it needs their dates")

    days: dict[date, list[ValidRow]] = {}
    rejected: list[Rejection] = []
    source_rows = 0

    for result in results:
        source_rows += 1
        if isinstance(result, Rejection):
            rejected.append(result)
            continue
        row = result
        if table.dated_by_parent_order:
            dated = _with_parent_date(table, row, parent_dates or {})
            if isinstance(dated, Rejection):
                rejected.append(dated)
                continue
            row = dated
        days.setdefault(partition_day(table, row), []).append(row)

    return SplitResult(table=table, source_rows=source_rows, days=days, rejected=rejected)


def _with_parent_date(
    table: Table,
    row: ValidRow,
    parent_dates: dict[str, date],
) -> ValidRow | Rejection:
    """Stamp the parent order's purchase date onto a child row, or refuse the row."""
    order_id = str(row.values["order_id"])
    parent_day = parent_dates.get(order_id)
    if parent_day is None:
        return Rejection(
            table_name=table.name,
            source_file=table.source_file,
            row_number=row.row_number,
            reason=f"{PARENT_MISSING}: order_id={order_id}",
            raw_row=dict(row.raw),
        )
    return replace(row, values={**row.values, PARENT_DATE_COLUMN: parent_day})


def days_in_range(first: date, last: date) -> Iterator[date]:
    """Every day from `first` to `last` inclusive, including the days with no orders."""
    if last < first:
        raise ValueError(f"the range ends before it starts: {first} to {last}")
    current = first
    while current <= last:
        yield current
        current += timedelta(days=1)
