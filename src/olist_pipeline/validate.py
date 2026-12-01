"""Reading and validating the raw CSV rows. No cloud calls, no writes.

Every rule here comes from `schemas.Table`, which took it from docs/data_profile.md.

Two principles worth knowing before reading the code:

* A broken file is not a broken row. An unreadable or unexpected header raises
  `SourceError` and stops the run, because nothing in such a file can be trusted. A
  row that breaks a rule is quarantined and the run continues.
* One row in, one result out. `validate_rows` yields exactly one `ValidRow` or one
  `Rejection` per source row, and the first failing rule wins. That is what makes
  `source_rows == loaded_rows + rejected_rows` true by construction rather than by
  a later count.
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from olist_pipeline.schemas import Column, Table

#: The translation file carries a UTF-8 BOM; this codec strips it when present.
ENCODING = "utf-8-sig"
TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"
#: Where csv.DictReader puts the surplus values of an over-long row.
EXTRA_FIELDS = "__extra_fields__"
#: Reasons are stored in BigQuery, so a runaway review comment is truncated.
MAX_REASON_VALUE = 80

SourceRow = tuple[int, dict[str, str | None]]


class SourceError(RuntimeError):
    """The file itself is unusable, so no row in it can be trusted."""


@dataclass(frozen=True)
class ValidRow:
    """A row that passed every rule, with its values converted to Python types.

    The raw row is kept so that a later stage can still quarantine this row with its
    original contents: the splitter rejects a child row whose parent order is absent.
    """

    row_number: int
    values: dict[str, Any]
    raw: dict[str, str | None]


@dataclass(frozen=True)
class Rejection:
    """A row that failed one rule, with everything needed to find it again."""

    table_name: str
    source_file: str
    row_number: int
    reason: str
    raw_row: dict[str, object]

    def raw_json(self) -> str:
        """The rejected row as JSON, accents intact for the Portuguese text."""
        return json.dumps(self.raw_row, ensure_ascii=False, default=str)


@dataclass(frozen=True)
class ValidationOutcome:
    """Counts and reasons from validating one whole file.

    Deliberately holds no valid rows: geolocation has 1,000,163 of them, and the only
    callers of this type are `olist validate` and the dry run, which report numbers.
    """

    source_rows: int
    valid_rows: int
    rejected: list[Rejection]

    @property
    def reconciles(self) -> bool:
        return self.source_rows == self.valid_rows + len(self.rejected)


def read_source(table: Table, path: Path) -> Iterator[SourceRow]:
    """Yield (row number, raw row) for each data row, checking the header first.

    The row number counts data rows, not file lines: 3,852 review rows contain a
    newline inside a quoted field, so a line number would not identify a record.
    """
    if not path.is_file():
        raise SourceError(f"{table.name}: no such file: {path}")
    with path.open("r", encoding=ENCODING, newline="") as handle:
        reader = csv.DictReader(handle, restkey=EXTRA_FIELDS, restval=None)
        header = tuple(reader.fieldnames or ())
        if header != table.csv_columns:
            raise SourceError(
                f"{table.name}: unexpected header in {path.name}\n"
                f"  expected: {', '.join(table.csv_columns)}\n"
                f"  found:    {', '.join(header)}"
            )
        # Stays inside the `with` block so the file is open for the whole iteration.
        yield from enumerate(reader, start=1)


def validate_rows(table: Table, rows: Iterable[SourceRow]) -> Iterator[ValidRow | Rejection]:
    """Validate a sequence of rows, rejecting a key that has already been seen."""
    seen: set[tuple[str, ...]] = set()
    for row_number, row in rows:
        result = validate_row(table, row_number, row)
        if isinstance(result, Rejection):
            yield result
            continue
        if table.key:
            key = tuple(str(result.values[name]) for name in table.key)
            if key in seen:
                pairs = zip(table.key, key, strict=True)
                shown = ", ".join(f"{name}={value}" for name, value in pairs)
                yield _reject(table, row_number, row, f"duplicate key: {shown}")
                continue
            seen.add(key)
        yield result


def validate_file(table: Table, path: Path) -> ValidationOutcome:
    """Validate a whole file, counting rows instead of keeping them."""
    valid_rows = 0
    rejected: list[Rejection] = []
    for result in validate_rows(table, read_source(table, path)):
        if isinstance(result, Rejection):
            rejected.append(result)
        else:
            valid_rows += 1
    return ValidationOutcome(
        source_rows=valid_rows + len(rejected),
        valid_rows=valid_rows,
        rejected=rejected,
    )


def validate_row(
    table: Table,
    row_number: int,
    row: dict[str, str | None],
) -> ValidRow | Rejection:
    """Apply every rule to one row and return the first failure, or the typed row."""
    expected = len(table.csv_columns)

    surplus = row.get(EXTRA_FIELDS)
    if surplus:
        found = expected + len(surplus) if isinstance(surplus, list) else expected + 1
        reason = f"too many fields: expected {expected}, found {found}"
        return _reject(table, row_number, row, reason)

    absent = [name for name in table.csv_columns if row.get(name) is None]
    if absent:
        reason = f"too few fields: expected {expected}, found {expected - len(absent)}"
        return _reject(table, row_number, row, reason)

    values: dict[str, Any] = {}
    for column in table.columns:
        if column.derived:
            # Filled in by the splitter, which knows the parent order's date.
            continue
        raw = row[column.csv_name] or ""
        text = raw.strip()
        if text == "":
            if column.required:
                return _reject(table, row_number, row, f"required column {column.name} is empty")
            values[column.name] = None
            continue
        if column.type == "STRING":
            # Stored exactly as it arrived, padding included: this is the raw layer.
            values[column.name] = raw
            continue
        try:
            values[column.name] = _parse(column, text)
        except ValueError as error:
            return _reject(table, row_number, row, str(error))

    for name in table.non_negative:
        value = values.get(name)
        # Every non-negative column is INT64 or NUMERIC, so this comparison is safe.
        if value is not None and value < 0:
            return _reject(table, row_number, row, f"{name} is negative: {value}")

    for later_name, earlier_name in table.not_before:
        later = values.get(later_name)
        earlier = values.get(earlier_name)
        if later is None or earlier is None:
            continue
        if _precedes(later, earlier):
            return _reject(
                table,
                row_number,
                row,
                f"{later_name} precedes {earlier_name}: {later} before {earlier}",
            )

    return ValidRow(row_number=row_number, values=values, raw=dict(row))


def _reject(table: Table, row_number: int, row: dict[str, object], reason: str) -> Rejection:
    return Rejection(
        table_name=table.name,
        source_file=table.source_file,
        row_number=row_number,
        reason=reason,
        raw_row=dict(row),
    )


def _parse(column: Column, text: str) -> object:
    """Convert one non-empty field, raising ValueError with a quarantine reason."""
    if column.type == "INT64":
        try:
            return int(text)
        except ValueError:
            raise ValueError(f"{column.name} is not a valid INT64: {_quote(text)}") from None

    if column.type == "NUMERIC":
        try:
            value = Decimal(text)
        except InvalidOperation:
            raise ValueError(f"{column.name} is not a valid NUMERIC: {_quote(text)}") from None
        if not value.is_finite():
            # Decimal happily parses "NaN" and "Infinity"; BigQuery NUMERIC cannot hold them.
            raise ValueError(f"{column.name} is not a finite NUMERIC: {_quote(text)}")
        return value

    if column.type == "FLOAT64":
        try:
            number = float(text)
        except ValueError:
            raise ValueError(f"{column.name} is not a valid FLOAT64: {_quote(text)}") from None
        if not math.isfinite(number):
            raise ValueError(f"{column.name} is not a finite FLOAT64: {_quote(text)}")
        return number

    if column.type == "TIMESTAMP":
        return _parse_moment(column, text)

    if column.type == "DATE":
        moment = _parse_moment(column, text)
        if (moment.hour, moment.minute, moment.second, moment.microsecond) != (0, 0, 0, 0):
            # Taking .date() here would silently discard the time, so refuse instead.
            raise ValueError(f"{column.name} is a DATE but carries a time of day: {_quote(text)}")
        return moment.date()

    raise NotImplementedError(f"no parser for column type {column.type}")


def _parse_moment(column: Column, text: str) -> datetime:
    """Parse a timestamp, accepting the date-only form the source also uses."""
    for fmt in (TIMESTAMP_FORMAT, DATE_FORMAT):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"{column.name} is not a valid {column.type}: {_quote(text)}")


def _precedes(later: date | datetime, earlier: date | datetime) -> bool:
    """True when `later` falls before `earlier`, compared at the coarser granularity.

    `order_estimated_delivery_date` is a DATE and `order_purchase_timestamp` is a
    TIMESTAMP, so comparing them directly would make every order purchased after
    midnight look late.
    """
    if not isinstance(later, datetime) and isinstance(earlier, datetime):
        earlier = earlier.date()
    elif isinstance(later, datetime) and not isinstance(earlier, datetime):
        later = later.date()
    return later < earlier


def _quote(text: str) -> str:
    if len(text) > MAX_REASON_VALUE:
        text = text[:MAX_REASON_VALUE] + "..."
    return repr(text)
