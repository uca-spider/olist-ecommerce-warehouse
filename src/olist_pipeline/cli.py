"""The `olist` command: four things to ask for, and one contract on the way out.

    olist validate                              read every file and report what fails
    olist load --day 2017-05-16                 one partition of each dated table
    olist load --from 2017-05-16 --to 2017-05-18    the same, day by day
    olist load --reference-tables               replace the five undated tables

`--dry-run` makes a load compute everything and send nothing, which is how the whole
pipeline can be checked before the Terraform phase has created a dataset.

The exit code is the contract:

* 0 the run accounted for every row
* 1 it ran but did not reconcile, or validation found rows it would refuse
* 2 it could not be carried out at all: a missing variable, an unreadable file, an
  argument that makes no sense

This module holds the orchestration as well as the arguments, because the module
layout for this phase has no separate place for it: `load` talks to BigQuery, `audit`
counts, and the sequence that calls them lives here.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from olist_pipeline import schemas
from olist_pipeline.audit import (
    RunReport,
    TableLoad,
    new_run_id,
    plan_audit_load,
    plan_quarantine_load,
    started_now,
)
from olist_pipeline.config import Config, ConfigError
from olist_pipeline.load import Loader, plan_day_load, plan_reference_load
from olist_pipeline.schemas import Table
from olist_pipeline.split import days_in_range, order_purchase_dates, split_by_day
from olist_pipeline.validate import (
    Rejection,
    SourceError,
    ValidationOutcome,
    ValidRow,
    read_source,
    validate_file,
    validate_rows,
)

#: How many quarantine reasons `olist validate` prints per table before stopping.
REASONS_SHOWN = 5

EXIT_OK = 0
EXIT_DID_NOT_RECONCILE = 1
EXIT_CANNOT_RUN = 2


def main(
    argv: Sequence[str] | None = None,
    environ: dict[str, str] | None = None,
    client_factory: Any = None,
) -> int:
    """Run one command. `client_factory` exists so the tests can hand over a fake."""
    parser = build_parser()
    args = parser.parse_args(argv)
    config = Config.from_env(environ)

    try:
        if args.command == "validate":
            return validate_command(config)
        return load_command(config, args, parser, client_factory or bigquery_client)
    except (ConfigError, SourceError) as error:
        print(f"olist: {error}", file=sys.stderr)
        return EXIT_CANNOT_RUN


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="olist",
        description="Load the Olist e-commerce CSV files into BigQuery.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser(
        "validate",
        help="read every source file, apply every rule, and report what would be refused",
    )

    load = commands.add_parser(
        "load",
        help="load one day, a range of days, or the reference tables",
    )
    load.add_argument("--day", type=iso_date, metavar="YYYY-MM-DD", help="load this one day")
    load.add_argument(
        "--from",
        dest="from_day",
        type=iso_date,
        metavar="YYYY-MM-DD",
        help="the first day of a range, inclusive",
    )
    load.add_argument(
        "--to",
        dest="to_day",
        type=iso_date,
        metavar="YYYY-MM-DD",
        help="the last day of a range, inclusive",
    )
    load.add_argument(
        "--reference-tables",
        action="store_true",
        help="replace the five tables that have no date to load them by",
    )
    load.add_argument(
        "--dry-run",
        action="store_true",
        help="validate, split and reconcile, print what would be loaded, and send nothing",
    )
    return parser


def iso_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a date in YYYY-MM-DD form") from None


def bigquery_client(config: Config) -> Any:
    """The real client, built only for a run that is going to send something."""
    from google.cloud import bigquery

    return bigquery.Client(
        project=config.project_id,
        location=config.location,
        credentials=credentials_for(config),
    )


def credentials_for(config: Config) -> Any:
    """Credentials that impersonate the pipeline account, or None to use ADC as it is.

    Returning None is not a fallback to something weaker: the client then resolves
    Application Default Credentials itself, which is what this did before.

    Naming the account here is worth the few lines because the alternative is an ADC
    file written with --impersonate-service-account, and which identity that file
    carries cannot be seen from a shell prompt. A run against the wrong one does not
    fail; it loads, reconciles and reports success, as the wrong account. Read from
    the environment, the identity is a variable that can be echoed, next to the
    project and the dataset it belongs with.
    """
    if not config.pipeline_service_account:
        return None

    import google.auth
    from google.auth import impersonated_credentials

    source, _ = google.auth.default()
    return impersonated_credentials.Credentials(
        source_credentials=source,
        target_principal=config.pipeline_service_account,
        target_scopes=["https://www.googleapis.com/auth/cloud-platform"],
    )


# --- validate ---------------------------------------------------------------------


def validate_command(config: Config) -> int:
    """Read every file, apply every rule, and report. Makes no cloud call."""
    outcomes = [
        (table, validate_file(table, config.source_path(table.source_file)))
        for table in schemas.TABLES
    ]
    for line in validation_lines(config, outcomes):
        print(line)
    refused = sum(len(outcome.rejected) for _, outcome in outcomes)
    return EXIT_DID_NOT_RECONCILE if refused else EXIT_OK


def validation_lines(
    config: Config,
    outcomes: Sequence[tuple[Table, ValidationOutcome]],
) -> list[str]:
    lines = [f"validating {config.data_dir}"]
    for table, outcome in outcomes:
        lines.append(
            f"  {table.name:<34} "
            f"read {outcome.source_rows:>9,}  "
            f"valid {outcome.valid_rows:>9,}  "
            f"refused {len(outcome.rejected):>6,}"
        )
        lines.extend(_reason_lines(outcome.rejected))
    read = sum(outcome.source_rows for _, outcome in outcomes)
    refused = sum(len(outcome.rejected) for _, outcome in outcomes)
    lines.append(f"  {'total':<34} read {read:>9,}  refused {refused:>6,}")
    return lines


def _reason_lines(rejected: Sequence[Rejection]) -> list[str]:
    lines = [
        f"      row {rejection.row_number}: {rejection.reason}"
        for rejection in rejected[:REASONS_SHOWN]
    ]
    if len(rejected) > REASONS_SHOWN:
        lines.append(f"      and {len(rejected) - REASONS_SHOWN:,} more")
    return lines


# --- load -------------------------------------------------------------------------


def load_command(
    config: Config,
    args: argparse.Namespace,
    parser: argparse.ArgumentParser,
    client_factory: Any,
) -> int:
    days = requested_days(args, parser)

    # The configuration is checked before the client is built: asking for a client
    # first would fail on missing credentials rather than on the missing variable.
    client = None
    if not args.dry_run:
        config.require_bigquery()
        client = client_factory(config)

    loader = Loader(config, client=client, dry_run=args.dry_run)
    report = run_load(config, loader, days=days)
    for line in report_lines(report):
        print(line)
    return EXIT_OK if report.reconciles else EXIT_DID_NOT_RECONCILE


def requested_days(args: argparse.Namespace, parser: argparse.ArgumentParser) -> list[date] | None:
    """The days to load, or None for the reference tables. Refuses a muddled request."""
    asked_for_a_range = args.from_day is not None or args.to_day is not None
    modes = [args.day is not None, asked_for_a_range, args.reference_tables]
    if sum(modes) != 1:
        parser.error("choose exactly one of --day, --from with --to, or --reference-tables")

    if args.reference_tables:
        return None
    if args.day is not None:
        return [args.day]
    if args.from_day is None or args.to_day is None:
        parser.error("a range needs both --from and --to")
    if args.to_day < args.from_day:
        parser.error(f"the range ends before it starts: {args.from_day} to {args.to_day}")
    return list(days_in_range(args.from_day, args.to_day))


def run_load(
    config: Config,
    loader: Loader,
    days: list[date] | None,
    now: datetime | None = None,
) -> RunReport:
    """Load what was asked for, then record the run in quarantine and load_audit."""
    started_at = now or started_now()
    run_id = new_run_id(started_at)

    if days is None:
        loads = load_reference_tables(config, loader)
    else:
        loads = load_dated_tables(config, loader, days)

    report = RunReport(
        run_id=run_id,
        started_at=started_at,
        dry_run=loader.dry_run,
        loads=loads,
    )
    record_run(config, loader, report)
    return report


def load_dated_tables(config: Config, loader: Loader, days: list[date]) -> list[TableLoad]:
    """Load the four dated tables, parents before children.

    The orders file is read twice: once for the index of purchase dates its children
    need, and once to load orders itself. It is 17 MB, and the alternative is holding
    99,441 validated rows to save one pass over it.
    """
    parent_dates = order_purchase_dates(valid_only(results_for(config, schemas.PARENT_TABLE)))
    return [
        load_dated_table(config, loader, table, days, parent_dates)
        for table in schemas.DATED_TABLES
    ]


def load_dated_table(
    config: Config,
    loader: Loader,
    table: Table,
    days: list[date],
    parent_dates: dict[str, date],
) -> TableLoad:
    """One dated table: split the whole file, then write only the days asked for."""
    split = split_by_day(table, results_for(config, table.name), parent_dates)
    results = [loader.run(plan_day_load(config, table, split.rows_for(day), day)) for day in days]
    in_scope = sum(len(split.rows_for(day)) for day in days)
    return TableLoad(
        table=table,
        results=results,
        source_rows=split.source_rows,
        rejected=split.rejected,
        skipped_rows=split.loaded_rows - in_scope,
    )


def load_reference_tables(config: Config, loader: Loader) -> list[TableLoad]:
    """Replace the five undated tables, each in one job."""
    return [load_reference_table(config, loader, table) for table in schemas.REFERENCE_TABLES]


def load_reference_table(config: Config, loader: Loader, table: Table) -> TableLoad:
    """Replace one table, counting its rows as they stream past.

    The counts are taken while the rows are consumed because they are never collected:
    geolocation has 1,000,163 of them. `counts` is therefore only complete after the
    loader has run the job, which is why the TableLoad is built afterwards.
    """
    counts = StreamCounts()
    rows = valid_only(results_for(config, table.name), counts)
    result = loader.run(plan_reference_load(config, table, rows))
    return TableLoad(
        table=table,
        results=[result],
        source_rows=counts.source_rows,
        rejected=counts.rejected,
    )


def record_run(config: Config, loader: Loader, report: RunReport) -> None:
    """Append this run's refused rows and its audit rows, if there are any."""
    quarantine = plan_quarantine_load(config, report.run_id, report.started_at, report.rejections)
    if quarantine is not None:
        loader.run(quarantine)
    audit = plan_audit_load(config, report.run_id, report.started_at, report.loads, report.dry_run)
    if audit is not None:
        loader.run(audit)


@dataclass
class StreamCounts:
    """Counts kept while a file is streamed, because its rows are not kept."""

    source_rows: int = 0
    rejected: list[Rejection] = field(default_factory=list)


def results_for(config: Config, table_name: str) -> Iterator[ValidRow | Rejection]:
    """Every row of one file, validated, in the order the file holds them."""
    table = schemas.table(table_name)
    return validate_rows(table, read_source(table, config.source_path(table.source_file)))


def valid_only(
    results: Iterable[ValidRow | Rejection],
    counts: StreamCounts | None = None,
) -> Iterator[ValidRow]:
    """Keep the rows that passed, counting everything that went by."""
    for result in results:
        if counts is not None:
            counts.source_rows += 1
        if isinstance(result, Rejection):
            if counts is not None:
                counts.rejected.append(result)
            continue
        yield result


def report_lines(report: RunReport) -> list[str]:
    """The run as a person reads it: one line per table, one at the end."""
    head = f"run {report.run_id}"
    if report.dry_run:
        head += " (dry run: nothing was written)"
    lines = [head]
    for load in report.loads:
        lines.append(
            f"  {load.table.name:<34} "
            f"read {load.source_rows:>9,}  "
            f"loaded {load.loaded_rows:>9,}  "
            f"quarantined {load.rejected_rows:>6,}  "
            f"skipped {load.skipped_rows:>9,}  "
            f"{'reconciled' if load.reconciles else 'DOES NOT RECONCILE'}"
        )
    lines.append(
        f"  {'total':<34} "
        f"read {report.source_rows:>9,}  "
        f"loaded {report.loaded_rows:>9,}  "
        f"quarantined {report.rejected_rows:>6,}  "
        f"skipped {report.skipped_rows:>9,}  "
        f"{'reconciled' if report.reconciles else 'DOES NOT RECONCILE'}"
    )
    return lines


if __name__ == "__main__":
    sys.exit(main())
