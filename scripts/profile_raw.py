"""Profile the raw Olist CSV files.

Run this before writing any schema or validation rule: the BigQuery types and the
validation thresholds in this project should follow from what the files actually
contain, not from what they are assumed to contain.

Standard library only, so it runs before any dependency is installed. Each file is
read by streaming over it; nothing is written back to the data directory.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from collections.abc import Iterator
from datetime import date, datetime
from hashlib import blake2b
from pathlib import Path

# The key columns below are a guess. The duplicate counts printed per file are what
# decides whether the guess holds.
PRESUMED_KEYS: dict[str, tuple[str, ...]] = {
    "olist_customers_dataset.csv": ("customer_id",),
    "olist_geolocation_dataset.csv": (),
    "olist_order_items_dataset.csv": ("order_id", "order_item_id"),
    "olist_order_payments_dataset.csv": ("order_id", "payment_sequential"),
    "olist_order_reviews_dataset.csv": ("review_id",),
    "olist_orders_dataset.csv": ("order_id",),
    "olist_products_dataset.csv": ("product_id",),
    "olist_sellers_dataset.csv": ("seller_id",),
    "product_category_name_translation.csv": ("product_category_name",),
}

ORDER_TIMESTAMPS = (
    "order_purchase_timestamp",
    "order_approved_at",
    "order_delivered_carrier_date",
    "order_delivered_customer_date",
)

# Pairs that should hold if the order lifecycle is recorded in order. Checked
# explicitly rather than only between neighbours, because a null in the middle of the
# chain would otherwise hide a violation at the ends.
SEQUENCE_PAIRS = (
    ("order_purchase_timestamp", "order_approved_at"),
    ("order_purchase_timestamp", "order_delivered_carrier_date"),
    ("order_purchase_timestamp", "order_delivered_customer_date"),
    ("order_purchase_timestamp", "order_estimated_delivery_date"),
    ("order_approved_at", "order_delivered_carrier_date"),
    ("order_delivered_carrier_date", "order_delivered_customer_date"),
)
ORDER_DATE_COLUMNS = (*ORDER_TIMESTAMPS, "order_estimated_delivery_date")

# The temporal columns that name a day rather than an instant. This script's own column
# report is the evidence: `with-time-of-day` is 0 of 99,441 rows for the estimated
# delivery date, where every other temporal column carries a time of day in all but one
# of its non-null rows. The value is still written as a midnight timestamp, so nothing
# inside a single value says which of the two it is and the granularity has to be
# decided per column. `validate.py` draws the same line from the declared column type,
# which is why the loader never needed this list.
DATE_ONLY_COLUMNS = frozenset({"order_estimated_delivery_date"})

TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
DATE_FORMAT = "%Y-%m-%d"
INT_RE = re.compile(r"^-?\d+$")
FLOAT_RE = re.compile(r"^-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?$")
UNIT = "\x1f"  # separator that does not occur inside a field of this dataset
# At least one file in this dataset starts with a UTF-8 BOM, which would otherwise end
# up inside the first column name and break every lookup on it.
ENCODING = "utf-8-sig"
DISTINCT_CAP = 200
SHOW_VALUES_UPTO = 12
EXAMPLES = 3

# A rough bounding box for Brazil. Used only to count how many coordinates fall
# outside it; nothing is corrected here.
BRAZIL_LAT = (-34.0, 6.0)
BRAZIL_LNG = (-74.0, -34.0)


def parse_temporal(value: str) -> tuple[str, datetime] | None:
    """Return ("timestamp"|"date", parsed) or None if the value is neither."""
    for kind, fmt in (("timestamp", TIMESTAMP_FORMAT), ("date", DATE_FORMAT)):
        try:
            return kind, datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def inspect_value(value: str) -> tuple[str, float | None, datetime | None]:
    """Classify one raw CSV field and return any parsed payload."""
    if value == "":
        return "null", None, None
    if INT_RE.match(value):
        return "int", float(value), None
    if FLOAT_RE.match(value):
        return "float", float(value), None
    temporal = parse_temporal(value)
    if temporal is not None:
        return temporal[0], None, temporal[1]
    return "text", None, None


def format_number(value: float) -> str:
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.6g}"


def row_digest(row: list[str]) -> int:
    payload = UNIT.join(row).encode("utf-8", "surrogatepass")
    return int.from_bytes(blake2b(payload, digest_size=8).digest(), "big")


class ColumnStats:
    """Single-pass statistics for one CSV column."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.kinds: Counter[str] = Counter()
        self.distinct: set[str] = set()
        self.distinct_capped = False
        self.min_len: int | None = None
        self.max_len = 0
        self.padded = 0
        self.multiline = 0
        self.leading_zero = 0
        self.with_time_of_day = 0
        self.min_number: float | None = None
        self.max_number: float | None = None
        self.min_moment: datetime | None = None
        self.max_moment: datetime | None = None

    def add(self, value: str) -> None:
        kind, number, moment = inspect_value(value)
        self.kinds[kind] += 1
        if kind == "null":
            return
        length = len(value)
        self.max_len = max(self.max_len, length)
        self.min_len = length if self.min_len is None else min(self.min_len, length)
        if value != value.strip():
            self.padded += 1
        if "\n" in value or "\r" in value:
            self.multiline += 1
        if len(value) > 1 and value[0] == "0" and value[1].isdigit():
            self.leading_zero += 1
        if not self.distinct_capped:
            self.distinct.add(value)
            if len(self.distinct) > DISTINCT_CAP:
                self.distinct_capped = True
                self.distinct.clear()
        if number is not None:
            self.min_number = number if self.min_number is None else min(self.min_number, number)
            self.max_number = number if self.max_number is None else max(self.max_number, number)
        if moment is not None:
            self.min_moment = moment if self.min_moment is None else min(self.min_moment, moment)
            self.max_moment = moment if self.max_moment is None else max(self.max_moment, moment)
            if moment.hour or moment.minute or moment.second:
                self.with_time_of_day += 1

    @property
    def nulls(self) -> int:
        return self.kinds["null"]

    def inferred_type(self) -> str:
        kinds = {kind for kind in self.kinds if kind != "null"}
        if not kinds:
            return "ALL-NULL"
        if kinds == {"int"}:
            return "INT64"
        if kinds <= {"int", "float"}:
            return "FLOAT64"
        if kinds <= {"timestamp", "date"}:
            return "TIMESTAMP" if "timestamp" in kinds else "DATE"
        return "STRING"

    def detail(self) -> str:
        parts: list[str] = []
        kinds = {kind for kind in self.kinds if kind != "null"}
        if len(kinds) > 1:
            mix = ", ".join(f"{kind}={self.kinds[kind]}" for kind in sorted(kinds))
            parts.append(f"mixed[{mix}]")
        if self.min_moment is not None:
            low = self.min_moment.isoformat(sep=" ")
            high = self.max_moment.isoformat(sep=" ") if self.max_moment else low
            parts.append(f"range {low} .. {high}")
        elif self.min_number is not None:
            low = format_number(self.min_number)
            high = format_number(self.max_number) if self.max_number is not None else low
            parts.append(f"range {low} .. {high}")
        if self.min_len is not None:
            parts.append(f"len {self.min_len}..{self.max_len}")
        if self.distinct_capped:
            parts.append(f"distinct >{DISTINCT_CAP}")
        else:
            parts.append(f"distinct {len(self.distinct)}")
            if 0 < len(self.distinct) <= SHOW_VALUES_UPTO:
                parts.append("values " + "|".join(sorted(self.distinct)))
        if self.padded:
            parts.append(f"padded {self.padded}")
        if self.multiline:
            parts.append(f"embedded-newlines {self.multiline}")
        if self.leading_zero:
            parts.append(f"leading-zero {self.leading_zero}")
        temporal = self.kinds["timestamp"] + self.kinds["date"]
        if temporal:
            parts.append(f"with-time-of-day {self.with_time_of_day}/{temporal}")
        return "  ".join(parts)


def has_bom(path: Path) -> bool:
    with path.open("rb") as handle:
        return handle.read(3) == b"\xef\xbb\xbf"


def profile_file(path: Path, key: tuple[str, ...]) -> None:
    print(f"\n## {path.name}")
    with path.open("r", encoding=ENCODING, newline="") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration:
            print("file is empty")
            return
        columns = [ColumnStats(name) for name in header]
        key_index = [header.index(name) for name in key if name in header]
        key_counts: Counter[str] = Counter()
        seen: set[int] = set()
        rows = duplicate_rows = ragged = blank = key_blank = 0

        for row in reader:
            if not row:
                blank += 1
                continue
            rows += 1
            if len(row) != len(header):
                ragged += 1
            digest = row_digest(row)
            if digest in seen:
                duplicate_rows += 1
            else:
                seen.add(digest)
            for index, column in enumerate(columns):
                column.add(row[index] if index < len(row) else "")
            if key_index:
                parts = [row[i] if i < len(row) else "" for i in key_index]
                if any(part == "" for part in parts):
                    key_blank += 1
                else:
                    key_counts[UNIT.join(parts)] += 1

    size_mb = path.stat().st_size / 1_000_000
    print(f"rows: {rows}  columns: {len(header)}  file size: {size_mb:.1f} MB")
    print(f"header: {','.join(header)}")
    print(f"ragged rows: {ragged}  blank lines: {blank}  duplicate whole rows: {duplicate_rows}")
    print(f"utf-8 BOM: {'yes' if has_bom(path) else 'no'}")

    if key_index:
        repeated = {value: count for value, count in key_counts.items() if count > 1}
        extra = sum(count - 1 for count in repeated.values())
        print(
            f"presumed key ({'+'.join(key)}): distinct {len(key_counts)}  "
            f"keys seen more than once {len(repeated)}  rows beyond the first {extra}  "
            f"rows with a blank key part {key_blank}"
        )
        for value, count in Counter(repeated).most_common(EXAMPLES):
            shown = value.replace(UNIT, "+")
            print(f"  example repeated key: {shown} x{count}")
    elif key:
        print(f"presumed key columns {key} are not in the header")
    else:
        print("no presumed key for this file")

    width = max(len(name) for name in header)
    print("columns:")
    for column in columns:
        share = 100 * column.nulls / rows if rows else 0.0
        print(
            f"  {column.name:<{width}}  {column.inferred_type():<9}  "
            f"nulls {column.nulls} ({share:.2f}%)  {column.detail()}"
        )


def iter_rows(path: Path) -> Iterator[dict[str, str]]:
    """Stream a CSV file as dicts, so the large files never sit in memory in full."""
    with path.open("r", encoding=ENCODING, newline="") as handle:
        yield from csv.DictReader(handle)


def field(row: dict[str, str], name: str) -> str:
    return (row.get(name) or "").strip()


def column_set(path: Path, name: str) -> set[str]:
    return {field(row, name) for row in iter_rows(path)}


def column_counter(path: Path, name: str) -> Counter[str]:
    return Counter(field(row, name) for row in iter_rows(path))


def report_missing(label: str, missing: set[str], total: int) -> None:
    share = 100 * len(missing) / total if total else 0.0
    sample = ", ".join(sorted(missing)[:EXAMPLES])
    suffix = f"  e.g. {sample}" if sample else ""
    print(f"{label}: {len(missing)} of {total} ({share:.2f}%){suffix}")


def check_orders_vs_children(data_dir: Path, present: set[str]) -> None:
    order_ids = column_set(data_dir / "olist_orders_dataset.csv", "order_id")
    children = (
        ("olist_order_items_dataset.csv", "order_id"),
        ("olist_order_payments_dataset.csv", "order_id"),
        ("olist_order_reviews_dataset.csv", "order_id"),
    )
    for child, column in children:
        if child not in present:
            continue
        child_ids = column_set(data_dir / child, column)
        report_missing(f"orders with no row in {child}", order_ids - child_ids, len(order_ids))
        report_missing(
            f"{child}: distinct order_id not present in orders",
            child_ids - order_ids,
            len(child_ids),
        )


def check_customers(data_dir: Path) -> None:
    customers = data_dir / "olist_customers_dataset.csv"
    customer_ids = column_set(customers, "customer_id")
    ordering_ids = column_set(data_dir / "olist_orders_dataset.csv", "customer_id")
    report_missing(
        "orders whose customer_id is not in customers",
        ordering_ids - customer_ids,
        len(ordering_ids),
    )
    report_missing("customers with no order", customer_ids - ordering_ids, len(customer_ids))
    unique_counts = column_counter(customers, "customer_unique_id")
    repeated = sum(1 for count in unique_counts.values() if count > 1)
    print(
        f"customer_unique_id: {len(unique_counts)} distinct across "
        f"{sum(unique_counts.values())} rows, {repeated} seen more than once "
        f"(most frequent appears {max(unique_counts.values())} times)"
    )


def check_items_parents(data_dir: Path, present: set[str]) -> None:
    items = data_dir / "olist_order_items_dataset.csv"
    for parent, column in (
        ("olist_products_dataset.csv", "product_id"),
        ("olist_sellers_dataset.csv", "seller_id"),
    ):
        if parent not in present:
            continue
        parent_ids = column_set(data_dir / parent, column)
        child_ids = column_set(items, column)
        report_missing(
            f"order_items {column} not found in {parent}",
            child_ids - parent_ids,
            len(child_ids),
        )


def check_reviews(data_dir: Path) -> None:
    """Work out what, if anything, is unique in the reviews file."""
    by_review: dict[str, set[str]] = {}
    by_order: dict[str, set[str]] = {}
    pair_counts: Counter[tuple[str, str]] = Counter()
    rows = 0
    for row in iter_rows(data_dir / "olist_order_reviews_dataset.csv"):
        review_id = field(row, "review_id")
        order_id = field(row, "order_id")
        rows += 1
        by_review.setdefault(review_id, set()).add(order_id)
        by_order.setdefault(order_id, set()).add(review_id)
        pair_counts[(review_id, order_id)] += 1

    repeated_pairs = {pair: count for pair, count in pair_counts.items() if count > 1}
    multi_order = {key: value for key, value in by_review.items() if len(value) > 1}
    multi_review = {key: value for key, value in by_order.items() if len(value) > 1}
    print(
        f"reviews: {rows} rows, {len(by_review)} distinct review_id, "
        f"{len(by_order)} distinct order_id, {len(pair_counts)} distinct (review_id, order_id)"
    )
    print(
        f"(review_id, order_id) pairs seen more than once: {len(repeated_pairs)} "
        f"(rows beyond the first {sum(count - 1 for count in repeated_pairs.values())})"
    )
    print(f"review_id covering more than one order_id: {len(multi_order)}")
    print(f"order_id covered by more than one review_id: {len(multi_review)}")
    for review_id in sorted(multi_order)[:EXAMPLES]:
        orders = sorted(multi_order[review_id])
        print(f"  review_id on several orders: {review_id} -> {orders}")
    for order_id in sorted(multi_review)[:EXAMPLES]:
        reviews = sorted(multi_review[order_id])
        print(f"  order_id with several reviews: {order_id} -> {reviews}")


def check_products(data_dir: Path) -> None:
    """Check whether the blank columns in products are blank together or separately."""
    rows = blank_category = blank_text_metrics = blank_measures = both = 0
    for row in iter_rows(data_dir / "olist_products_dataset.csv"):
        rows += 1
        # The misspelled column names below are the real ones in the file.
        no_category = field(row, "product_category_name") == ""
        no_text = field(row, "product_name_lenght") == ""
        no_measures = field(row, "product_weight_g") == ""
        blank_category += no_category
        blank_text_metrics += no_text
        blank_measures += no_measures
        both += no_category and no_text
    print(
        f"products: {rows} rows, {blank_category} with a blank category, "
        f"{blank_text_metrics} with a blank product_name_lenght, "
        f"{both} blank in both, {blank_measures} with a blank product_weight_g"
    )


def check_categories(data_dir: Path) -> None:
    categories = column_counter(data_dir / "olist_products_dataset.csv", "product_category_name")
    translated = column_set(
        data_dir / "product_category_name_translation.csv", "product_category_name"
    )
    untranslated = {name for name in categories if name and name not in translated}
    print(
        f"product categories: {len(categories)} distinct values in products, "
        f"{len(translated)} in the translation file, "
        f"{categories.get('', 0)} product rows with a blank category"
    )
    print(f"categories with no translation: {sorted(untranslated)}")
    print(f"translations never used by a product: {sorted(translated - set(categories))}")


def check_geolocation(data_dir: Path, present: set[str]) -> None:
    geo_prefixes: set[str] = set()
    rows = outside_box = unparsable = 0
    for row in iter_rows(data_dir / "olist_geolocation_dataset.csv"):
        rows += 1
        geo_prefixes.add(field(row, "geolocation_zip_code_prefix"))
        try:
            latitude = float(field(row, "geolocation_lat"))
            longitude = float(field(row, "geolocation_lng"))
        except ValueError:
            unparsable += 1
            continue
        inside = (
            BRAZIL_LAT[0] <= latitude <= BRAZIL_LAT[1]
            and BRAZIL_LNG[0] <= longitude <= BRAZIL_LNG[1]
        )
        if not inside:
            outside_box += 1
    share = 100 * outside_box / rows if rows else 0.0
    print(f"geolocation: {rows} rows, {len(geo_prefixes)} distinct zip code prefixes")
    print(
        f"coordinates outside a rough Brazil bounding box: {outside_box} ({share:.2f}%), "
        f"unparsable coordinates: {unparsable}"
    )
    for name, column in (
        ("olist_customers_dataset.csv", "customer_zip_code_prefix"),
        ("olist_sellers_dataset.csv", "seller_zip_code_prefix"),
    ):
        if name not in present:
            continue
        prefixes = column_set(data_dir / name, column)
        report_missing(
            f"{column} values with no geolocation row",
            prefixes - geo_prefixes,
            len(prefixes),
        )


def precedes(moments: dict[str, datetime], column: str, other: str) -> bool:
    """True when `column`'s value falls before `other`'s, at the coarser granularity.

    Both sides arrive here as datetimes, but a value from a date-only column names a
    whole day and was parsed to midnight. Compared at full precision it loses every tie
    in both directions: a delivery promised for the purchase day would read as earlier
    than the purchase, and a delivery at 13:00 on the promised day would read as later
    than the promise. A day is kept by falling inside it, so when either side names a
    day, both are compared as days.
    """
    if column in DATE_ONLY_COLUMNS or other in DATE_ONLY_COLUMNS:
        return moments[column].date() < moments[other].date()
    return moments[column] < moments[other]


def check_order_timestamps(path: Path) -> None:
    print("\n### orders: timestamp sequence and completeness by status")
    violations: Counter[str] = Counter()
    per_status: dict[str, Counter[str]] = {}
    per_day: Counter[date] = Counter()
    late_deliveries = 0
    comparable = 0
    for row in iter_rows(path):
        status = field(row, "order_status")
        counts = per_status.setdefault(status, Counter())
        counts["rows"] += 1
        moments: dict[str, datetime] = {}
        for name in ORDER_DATE_COLUMNS:
            value = field(row, name)
            parsed = parse_temporal(value) if value else None
            if parsed is None:
                counts[f"{name}:null"] += 1
            else:
                moments[name] = parsed[1]
        for earlier, later in SEQUENCE_PAIRS:
            if earlier in moments and later in moments and precedes(moments, later, earlier):
                violations[f"{later} < {earlier}"] += 1
        purchased = moments.get("order_purchase_timestamp")
        if purchased is not None:
            per_day[purchased.date()] += 1
        estimated = moments.get("order_estimated_delivery_date")
        delivered = moments.get("order_delivered_customer_date")
        if estimated is not None and delivered is not None:
            comparable += 1
            # Late means the promised day falls before the delivery day. Both of this
            # function's comparisons go through `precedes`, so the rule about which ones
            # are made by day is written once and cannot drift between the two.
            if precedes(moments, "order_estimated_delivery_date", "order_delivered_customer_date"):
                late_deliveries += 1

    print("out-of-sequence pairs:")
    if violations:
        for pair, count in violations.most_common():
            print(f"  {pair}: {count}")
    else:
        print("  none")
    print(
        f"delivered later than estimated: {late_deliveries} of {comparable} orders "
        "that have both dates"
    )

    if per_day:
        days = sorted(per_day)
        span = (days[-1] - days[0]).days + 1
        print(
            f"purchase dates: {len(days)} distinct days from {days[0]} to {days[-1]}, "
            f"{span} days in the span, {span - len(days)} of them with no order"
        )
        print(
            f"orders per day: min {min(per_day.values())}  max {max(per_day.values())}  "
            f"mean {sum(per_day.values()) / len(days):.1f}"
        )
        busiest = ", ".join(f"{day} ({count})" for day, count in per_day.most_common(EXAMPLES))
        print(f"busiest days: {busiest}")

    print("nulls per status:")
    for status, counts in sorted(per_status.items(), key=lambda item: -item[1]["rows"]):
        nulls = "  ".join(
            f"{name.removeprefix('order_')}:null={counts[f'{name}:null']}"
            for name in ORDER_TIMESTAMPS
        )
        print(f"  {status:<12} rows={counts['rows']:<6} {nulls}")


def cross_file_checks(data_dir: Path, present: set[str]) -> None:
    print("\n## cross-file checks")
    if "olist_orders_dataset.csv" in present:
        check_orders_vs_children(data_dir, present)
        if "olist_customers_dataset.csv" in present:
            check_customers(data_dir)
    if "olist_order_items_dataset.csv" in present:
        check_items_parents(data_dir, present)
    if "olist_order_reviews_dataset.csv" in present:
        check_reviews(data_dir)
    if "olist_products_dataset.csv" in present:
        check_products(data_dir)
    if {"olist_products_dataset.csv", "product_category_name_translation.csv"} <= present:
        check_categories(data_dir)
    if "olist_geolocation_dataset.csv" in present:
        check_geolocation(data_dir, present)
    if "olist_orders_dataset.csv" in present:
        check_order_timestamps(data_dir / "olist_orders_dataset.csv")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Profile the raw Olist CSV files.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data/raw"),
        help="directory holding the raw Kaggle CSV files (default: data/raw)",
    )
    args = parser.parse_args(argv)
    data_dir: Path = args.data_dir

    present = {name for name in PRESUMED_KEYS if (data_dir / name).is_file()}
    missing = sorted(set(PRESUMED_KEYS) - present)

    print(f"# raw data profile: {data_dir}")
    print(f"produced by scripts/profile_raw.py on python {sys.version.split()[0]}")
    print(f"files found: {len(present)} of {len(PRESUMED_KEYS)}")
    if missing:
        print("files missing: " + ", ".join(missing))
    if not present:
        print("\nNothing to profile. Put the Kaggle CSV files in the data directory first.")
        return 1

    for name in sorted(present):
        profile_file(data_dir / name, PRESUMED_KEYS[name])
    cross_file_checks(data_dir, present)
    return 0


if __name__ == "__main__":
    sys.exit(main())
