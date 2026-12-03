"""Accounting for a run: what was read, what was written, what was refused.

Requirement 5 in one line: a table's source rows must equal the rows loaded, plus the
rows refused, plus the rows belonging to a day the run did not cover. A run over a
whole file has no rows of the third kind, and the identity reduces to
`source_rows = loaded_rows + rejected_rows`.

`loaded_rows` is what BigQuery acknowledged, not what the pipeline intended to send.
A run whose two counts disagree does not reconcile, however well the plan looked.

Nothing here talks to BigQuery. It builds the rows and the jobs; `load.Loader` sends
them.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from olist_pipeline.config import Config
from olist_pipeline.load import WRITE_APPEND, JobResult, JsonRow, LoadJob, destination, json_value
from olist_pipeline.schemas import LOAD_AUDIT_TABLE, QUARANTINE_TABLE, Table
from olist_pipeline.validate import Rejection

RUN_ID_FORMAT = "%Y%m%dT%H%M%SZ"


def new_run_id(now: datetime) -> str:
    """An id for one run: when it started, and enough randomness to be unique.

    Two runs can start in the same second and the audit table is read by this, so the
    moment alone will not do. `now` is expected in UTC, which is what the trailing Z
    claims.
    """
    return f"{now.strftime(RUN_ID_FORMAT)}-{secrets.token_hex(3)}"


def started_now() -> datetime:
    """The moment a run started, in UTC.

    Explicitly UTC: a naive local time written into a TIMESTAMP column would be read
    by BigQuery as UTC and land seven hours out for a run in Jakarta.
    """
    return datetime.now(tz=UTC)


@dataclass(frozen=True)
class TableLoad:
    """One table's run: the jobs it sent, the rows it refused, and whether it adds up.

    `source_rows` is the whole file's count, not one partition's, because requirement 5
    is reconciled per table and a daily run still reads the whole file.
    """

    table: Table
    results: list[JobResult]
    source_rows: int
    rejected: list[Rejection]
    #: Valid rows belonging to a day this run did not cover. Zero for a whole-file run.
    skipped_rows: int = 0

    @property
    def loaded_rows(self) -> int:
        """What BigQuery acknowledged writing."""
        return sum(result.written_rows for result in self.results)

    @property
    def sent_rows(self) -> int:
        """What this pipeline handed over."""
        return sum(result.sent_rows for result in self.results)

    @property
    def rejected_rows(self) -> int:
        return len(self.rejected)

    @property
    def counts_agree(self) -> bool:
        """True when BigQuery wrote every row that was sent to it."""
        return all(result.agrees for result in self.results)

    @property
    def reconciles(self) -> bool:
        accounted = self.loaded_rows + self.rejected_rows + self.skipped_rows
        return self.source_rows == accounted and self.counts_agree

    @property
    def partition_date(self) -> date | None:
        """The one partition this run wrote, when it wrote exactly one.

        Null for a reference table, and null for a run over a range of days: an audit
        row describes a table, and a range has no single date.
        """
        days = [result.partition_date for result in self.results if result.partition_date]
        return days[0] if len(days) == 1 else None

    @property
    def destination(self) -> str:
        """The table itself, with no partition decorator."""
        return self._first().destination.split("$", 1)[0]

    @property
    def write_disposition(self) -> str:
        return self._first().write_disposition

    def _first(self) -> JobResult:
        if not self.results:
            raise ValueError(f"{self.table.name} ran no load job, so there is nothing to audit")
        return self.results[0]


@dataclass(frozen=True)
class RunReport:
    """What one whole run came to, table by table."""

    run_id: str
    started_at: datetime
    dry_run: bool
    loads: list[TableLoad]

    @property
    def source_rows(self) -> int:
        return sum(load.source_rows for load in self.loads)

    @property
    def loaded_rows(self) -> int:
        return sum(load.loaded_rows for load in self.loads)

    @property
    def rejected_rows(self) -> int:
        return sum(load.rejected_rows for load in self.loads)

    @property
    def skipped_rows(self) -> int:
        return sum(load.skipped_rows for load in self.loads)

    @property
    def reconciles(self) -> bool:
        return all(load.reconciles for load in self.loads)

    @property
    def rejections(self) -> list[Rejection]:
        return [rejection for load in self.loads for rejection in load.rejected]


def quarantine_row(run_id: str, recorded_at: datetime, rejection: Rejection) -> JsonRow:
    """One refused row, with everything needed to find it in the source file again."""
    return {
        "run_id": run_id,
        "recorded_at": json_value(recorded_at),
        "table_name": rejection.table_name,
        "source_file": rejection.source_file,
        "row_number": rejection.row_number,
        "reason": rejection.reason,
        "raw_row": rejection.raw_json(),
    }


def audit_row(run_id: str, recorded_at: datetime, load: TableLoad, dry_run: bool) -> JsonRow:
    """One table's run, counted and reconciled, whether or not it reconciled."""
    return {
        "run_id": run_id,
        "recorded_at": json_value(recorded_at),
        "table_name": load.table.name,
        "source_file": load.table.source_file,
        "partition_date": json_value(load.partition_date),
        "destination": load.destination,
        "write_disposition": load.write_disposition,
        "source_rows": load.source_rows,
        "loaded_rows": load.loaded_rows,
        "rejected_rows": load.rejected_rows,
        "skipped_rows": load.skipped_rows,
        "reconciled": load.reconciles,
        "dry_run": dry_run,
    }


def plan_quarantine_load(
    config: Config,
    run_id: str,
    recorded_at: datetime,
    rejections: Iterable[Rejection],
) -> LoadJob | None:
    """The job appending this run's refused rows, or nothing when it refused none."""
    rows = [quarantine_row(run_id, recorded_at, rejection) for rejection in rejections]
    return _append_job(config, QUARANTINE_TABLE, rows)


def plan_audit_load(
    config: Config,
    run_id: str,
    recorded_at: datetime,
    loads: Iterable[TableLoad],
    dry_run: bool,
) -> LoadJob | None:
    """The job appending one audit row per table, or nothing when no table ran.

    A run that failed to reconcile is recorded too. A failure that leaves no trace is
    worse than one that fails loudly.
    """
    rows = [audit_row(run_id, recorded_at, load, dry_run) for load in loads]
    return _append_job(config, LOAD_AUDIT_TABLE, rows)


def _append_job(config: Config, table_name: str, rows: list[JsonRow]) -> LoadJob | None:
    """A job into one of the two audit tables, which grow and are never truncated."""
    if not rows:
        return None
    return LoadJob(
        table_name=table_name,
        destination=destination(config, table_name),
        write_disposition=WRITE_APPEND,
        rows=rows,
        partition_date=None,
        source_file="",
    )
