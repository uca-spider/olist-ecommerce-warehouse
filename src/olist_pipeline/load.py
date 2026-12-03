"""Turning validated, dated rows into BigQuery load jobs.

This is the only module that imports from google.cloud, which is what keeps
validation, splitting, auditing and most of the test suite free of any cloud
dependency.

Two shapes of job, and nothing else:

* A dated table is written one partition at a time, by name: `orders$20171124`, with
  WRITE_TRUNCATE. BigQuery refuses such a job if any row falls outside that partition,
  so the splitter's promise becomes something the warehouse itself enforces. The job
  replaces the partition it writes, which is what makes re-running a day mean "this
  partition now equals the source for that day" and makes running it twice a no-op.
* A reference table has no date to narrow it by and is replaced whole, also with
  WRITE_TRUNCATE.

Either way one destination is written by exactly one job, so a run either commits or
leaves the destination as it was. Rows are streamed into a temporary file rather than
collected, because geolocation has 1,000,163 of them.
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import IO, Any

from google.cloud import bigquery

from olist_pipeline import schemas
from olist_pipeline.config import Config
from olist_pipeline.schemas import Column, Table
from olist_pipeline.validate import ValidRow

#: BigQuery writes a day's partition by name, with the day as a decorator.
PARTITION_SUFFIX_FORMAT = "%Y%m%d"

#: A raw table or partition is replaced, never appended to: re-running is the norm.
WRITE_TRUNCATE = "WRITE_TRUNCATE"
#: The audit tables are the history of the runs, so they only ever grow.
WRITE_APPEND = "WRITE_APPEND"

JsonRow = dict[str, Any]


def bq_schema(columns: Iterable[Column]) -> list[bigquery.SchemaField]:
    """Convert this pipeline's column definitions into BigQuery schema fields."""
    return [bigquery.SchemaField(column.name, column.type, mode=column.mode) for column in columns]


def schema_for(table_name: str) -> list[bigquery.SchemaField]:
    """The BigQuery schema of any destination this pipeline writes."""
    return bq_schema(schemas.columns_for(table_name))


def partition_suffix(day: date) -> str:
    """The partition decorator for one day, as BigQuery spells it."""
    return day.strftime(PARTITION_SUFFIX_FORMAT)


def destination(config: Config, table_name: str, day: date | None = None) -> str:
    """Where a load job writes: one partition, or the whole table."""
    table_ref = config.table_ref(table_name)
    return table_ref if day is None else f"{table_ref}${partition_suffix(day)}"


def json_value(value: object) -> Any:
    """Convert one Python value into what a JSON load job may carry.

    Money is a Decimal and goes over as text: a NUMERIC sent as a JSON number would be
    parsed as a binary float on the way, which is the drift this pipeline declares it
    does not accept. Timestamps and dates go over in ISO form, with no timezone, so
    BigQuery reads them as UTC exactly as docs/data_profile.md says it should.
    """
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


def json_row(table: Table, row: ValidRow) -> JsonRow:
    """One validated row as a JSON object holding exactly the table's columns.

    A column the row never held is carried as null rather than left out, so every row
    in a job has the same shape as the table it is loaded into.
    """
    return {column.name: json_value(row.values.get(column.name)) for column in table.columns}


@dataclass(frozen=True)
class LoadJob:
    """One load job: these rows, into that destination, with that disposition.

    A job holds no client, so a dry run builds exactly the jobs a real run does and
    simply never sends them. `rows` may be a generator and is consumed once.
    """

    table_name: str
    destination: str
    write_disposition: str
    rows: Iterable[JsonRow]
    partition_date: date | None = None
    #: Empty for the audit tables, whose rows are this pipeline's own record.
    source_file: str = ""


@dataclass(frozen=True)
class JobResult:
    """What one job came to once it had been sent, or counted on a dry run.

    `sent_rows` is what this pipeline handed over and `written_rows` is what BigQuery
    acknowledged. The audit reports the second, and reconciliation fails when they
    disagree: a run must not report rows it only intended to write.
    """

    table_name: str
    destination: str
    write_disposition: str
    partition_date: date | None
    sent_rows: int
    written_rows: int

    @property
    def agrees(self) -> bool:
        return self.sent_rows == self.written_rows


def plan_day_load(
    config: Config,
    table: Table,
    rows: Sequence[ValidRow],
    day: date,
) -> LoadJob:
    """The one job that replaces a single day's partition of a dated table.

    A day with no rows still gets its job: that is what empties the partition, and 140
    days of this dataset hold no order at all.
    """
    if table.is_reference:
        raise ValueError(f"{table.name} is a reference table and has no partitions to load")
    _refuse_foreign_rows(table, rows, day)
    return LoadJob(
        table_name=table.name,
        destination=destination(config, table.name, day),
        write_disposition=WRITE_TRUNCATE,
        rows=(json_row(table, row) for row in rows),
        partition_date=day,
        source_file=table.source_file,
    )


def plan_reference_load(config: Config, table: Table, rows: Iterable[ValidRow]) -> LoadJob:
    """The one job that replaces a whole unpartitioned table.

    `rows` is read lazily and streamed into the job's temporary file, so geolocation's
    1,000,163 rows never sit in memory together.
    """
    if table.is_dated:
        raise ValueError(f"{table.name} is partitioned and is loaded one day at a time")
    return LoadJob(
        table_name=table.name,
        destination=destination(config, table.name),
        write_disposition=WRITE_TRUNCATE,
        rows=(json_row(table, row) for row in rows),
        partition_date=None,
        source_file=table.source_file,
    )


def _refuse_foreign_rows(table: Table, rows: Sequence[ValidRow], day: date) -> None:
    """Fail here rather than let BigQuery fail on a row outside the partition."""
    column = table.partition_column
    if column is None:
        return
    for row in rows:
        value = row.values.get(column)
        found = value.date() if isinstance(value, datetime) else value
        if found != day:
            raise ValueError(
                f"{table.name} row {row.row_number} belongs to {found}, "
                f"not to the partition {day} being written"
            )


def _write_ndjson(buffer: IO[bytes], rows: Iterable[JsonRow]) -> int:
    """Write the rows as newline delimited JSON, returning how many were written."""
    written = 0
    for row in rows:
        line = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
        buffer.write(line.encode("utf-8"))
        buffer.write(b"\n")
        written += 1
    return written


class Loader:
    """The one place that talks to BigQuery.

    A dry run holds no client and makes no call, which is what lets
    `olist load --dry-run` work on a machine with no credentials and before the
    Terraform phase has created anything. Everything a real run computes, a dry run
    computes too; it simply never sends it.

    The dataset and the tables are not created here. They are provisioned with
    Terraform in the next phase, so this phase loads into a dataset that exists.
    """

    def __init__(self, config: Config, client: Any = None, dry_run: bool = False) -> None:
        if not dry_run:
            config.require_bigquery()
            if client is None:
                raise ValueError("a real run needs a BigQuery client")
        self.config = config
        self.client = client
        self.dry_run = dry_run

    def run(self, job: LoadJob) -> JobResult:
        """Send one job and wait for it, or count its rows and send nothing."""
        if self.dry_run:
            counted = sum(1 for _ in job.rows)
            # Nothing was written, so the two counts agree by definition. The audit
            # row's dry_run flag is what says so.
            return self._result(job, sent=counted, written=counted)

        with tempfile.TemporaryFile() as buffer:
            sent = _write_ndjson(buffer, job.rows)
            buffer.seek(0)
            completed = self.client.load_table_from_file(
                buffer,
                job.destination,
                job_config=self._job_config(job),
            ).result()
        return self._result(job, sent=sent, written=int(completed.output_rows or 0))

    def _job_config(self, job: LoadJob) -> bigquery.LoadJobConfig:
        return bigquery.LoadJobConfig(
            schema=schema_for(job.table_name),
            write_disposition=job.write_disposition,
            source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        )

    @staticmethod
    def _result(job: LoadJob, sent: int, written: int) -> JobResult:
        return JobResult(
            table_name=job.table_name,
            destination=job.destination,
            write_disposition=job.write_disposition,
            partition_date=job.partition_date,
            sent_rows=sent,
            written_rows=written,
        )
