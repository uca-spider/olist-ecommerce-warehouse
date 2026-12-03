"""Reconciliation and the audit trail.

The identity under test is requirement 5: a table's source rows equal the rows loaded,
plus the rows refused, plus the rows belonging to a day the run did not cover. The
rows loaded are the ones BigQuery acknowledged, which is why a run whose counts
disagree does not reconcile.
"""

from datetime import UTC, date, datetime

import pytest

from olist_pipeline import schemas
from olist_pipeline.audit import (
    RunReport,
    TableLoad,
    audit_row,
    new_run_id,
    plan_audit_load,
    plan_quarantine_load,
    quarantine_row,
    started_now,
)
from olist_pipeline.config import Config
from olist_pipeline.load import WRITE_APPEND, WRITE_TRUNCATE, JobResult
from olist_pipeline.validate import Rejection

ORDERS = schemas.table("orders")
ITEMS = schemas.table("order_items")
GEOLOCATION = schemas.table("geolocation")

CONFIG = Config.from_env({"GCP_PROJECT_ID": "my-project", "BQ_LOCATION": "US"})

RUN_ID = "20171124T101500Z-abc123"
RECORDED_AT = datetime(2017, 11, 24, 10, 15, 0, tzinfo=UTC)
DAY = date(2017, 5, 16)


def result(sent=10, written=None, day=DAY, table_name="order_items"):
    suffix = f"${day.strftime('%Y%m%d')}" if day else ""
    return JobResult(
        table_name=table_name,
        destination=f"my-project.olist_raw.{table_name}{suffix}",
        write_disposition=WRITE_TRUNCATE,
        partition_date=day,
        sent_rows=sent,
        written_rows=sent if written is None else written,
    )


def rejection(row_number=1, reason="required column order_id is empty"):
    return Rejection(
        table_name="order_items",
        source_file="olist_order_items_dataset.csv",
        row_number=row_number,
        reason=reason,
        raw_row={"order_id": "", "order_item_id": "1"},
    )


# --- the run id -------------------------------------------------------------------


def test_a_run_id_carries_the_moment_the_run_started():
    assert new_run_id(RECORDED_AT).startswith("20171124T101500Z-")


def test_two_runs_in_the_same_second_get_different_ids():
    assert new_run_id(RECORDED_AT) != new_run_id(RECORDED_AT)


def test_a_run_starts_in_utc():
    # A naive local time written into a TIMESTAMP column would land seven hours out.
    assert started_now().tzinfo is not None
    assert started_now().utcoffset().total_seconds() == 0


# --- reconciliation ---------------------------------------------------------------


def test_a_table_reconciles_when_every_row_was_written_or_refused():
    load = TableLoad(
        table=ITEMS,
        results=[result(sent=8)],
        source_rows=10,
        rejected=[
            rejection(1),
            rejection(2),
        ],
    )

    assert load.loaded_rows == 8
    assert load.rejected_rows == 2
    assert load.reconciles


def test_a_table_does_not_reconcile_when_a_row_went_missing():
    load = TableLoad(table=ITEMS, results=[result(sent=7)], source_rows=10, rejected=[rejection()])

    assert load.reconciles is False


def test_a_daily_run_accounts_for_the_days_it_did_not_cover():
    load = TableLoad(
        table=ITEMS,
        results=[result(sent=3)],
        source_rows=100,
        rejected=[rejection()],
        skipped_rows=96,
    )

    assert load.reconciles


def test_a_whole_file_run_skips_nothing():
    load = TableLoad(
        table=GEOLOCATION, results=[result(sent=10, day=None)], source_rows=10, rejected=[]
    )

    assert load.skipped_rows == 0
    assert load.reconciles


def test_a_table_does_not_reconcile_when_bigquery_wrote_fewer_rows_than_were_sent():
    # The audit must report what the warehouse confirmed, not what was intended.
    load = TableLoad(table=ITEMS, results=[result(sent=10, written=9)], source_rows=10, rejected=[])

    assert load.sent_rows == 10
    assert load.loaded_rows == 9
    assert load.counts_agree is False
    assert load.reconciles is False


def test_the_counts_of_several_jobs_add_up():
    load = TableLoad(
        table=ITEMS,
        results=[result(sent=4, day=DAY), result(sent=6, day=date(2017, 5, 17))],
        source_rows=10,
        rejected=[],
    )

    assert load.loaded_rows == 10
    assert load.reconciles


# --- what an audit row says -------------------------------------------------------


def test_an_audit_row_reports_the_counts_of_the_table_it_describes():
    load = TableLoad(
        table=ITEMS,
        results=[result(sent=8)],
        source_rows=10,
        rejected=[
            rejection(1),
            rejection(2),
        ],
    )

    row = audit_row(RUN_ID, RECORDED_AT, load, dry_run=False)

    assert row["table_name"] == "order_items"
    assert row["source_file"] == "olist_order_items_dataset.csv"
    assert row["source_rows"] == 10
    assert row["loaded_rows"] == 8
    assert row["rejected_rows"] == 2
    assert row["reconciled"] is True


def test_an_audit_row_says_so_when_the_counts_do_not_add_up():
    load = TableLoad(table=ITEMS, results=[result(sent=1)], source_rows=10, rejected=[])

    row = audit_row(RUN_ID, RECORDED_AT, load, dry_run=False)

    assert row["reconciled"] is False


def test_an_audit_row_records_whether_anything_was_actually_written():
    load = TableLoad(table=ITEMS, results=[result()], source_rows=10, rejected=[])

    assert audit_row(RUN_ID, RECORDED_AT, load, dry_run=True)["dry_run"] is True
    assert audit_row(RUN_ID, RECORDED_AT, load, dry_run=False)["dry_run"] is False


def test_an_audit_row_names_the_partition_when_the_run_wrote_exactly_one():
    load = TableLoad(table=ITEMS, results=[result()], source_rows=10, rejected=[])

    assert audit_row(RUN_ID, RECORDED_AT, load, dry_run=False)["partition_date"] == "2017-05-16"


def test_an_audit_row_names_no_partition_when_the_run_wrote_several():
    load = TableLoad(
        table=ITEMS,
        results=[result(day=DAY), result(day=date(2017, 5, 17))],
        source_rows=20,
        rejected=[],
    )

    assert audit_row(RUN_ID, RECORDED_AT, load, dry_run=False)["partition_date"] is None


def test_an_audit_row_for_a_reference_table_names_no_partition():
    load = TableLoad(
        table=GEOLOCATION,
        results=[result(day=None, table_name="geolocation")],
        source_rows=10,
        rejected=[],
    )

    row = audit_row(RUN_ID, RECORDED_AT, load, dry_run=False)

    assert row["partition_date"] is None
    assert row["destination"] == "my-project.olist_raw.geolocation"


def test_an_audit_row_names_the_table_not_one_of_its_partitions():
    load = TableLoad(table=ITEMS, results=[result()], source_rows=10, rejected=[])

    assert audit_row(RUN_ID, RECORDED_AT, load, dry_run=False)["destination"] == (
        "my-project.olist_raw.order_items"
    )


def test_an_audit_row_holds_every_column_of_the_audit_table():
    load = TableLoad(table=ITEMS, results=[result()], source_rows=10, rejected=[])

    row = audit_row(RUN_ID, RECORDED_AT, load, dry_run=False)

    assert set(row) == {column.name for column in schemas.LOAD_AUDIT_COLUMNS}


def test_a_table_that_ran_no_job_cannot_be_audited():
    load = TableLoad(table=ITEMS, results=[], source_rows=0, rejected=[])

    with pytest.raises(ValueError, match="nothing to audit"):
        audit_row(RUN_ID, RECORDED_AT, load, dry_run=False)


# --- what a quarantine row says ---------------------------------------------------


def test_a_refused_row_is_recorded_with_the_run_that_refused_it():
    row = quarantine_row(RUN_ID, RECORDED_AT, rejection())

    assert row["run_id"] == RUN_ID
    assert row["recorded_at"] == "2017-11-24T10:15:00+00:00"


def test_a_refused_row_is_recorded_with_where_it_came_from_and_why():
    row = quarantine_row(RUN_ID, RECORDED_AT, rejection(row_number=42))

    assert row["table_name"] == "order_items"
    assert row["source_file"] == "olist_order_items_dataset.csv"
    assert row["row_number"] == 42
    assert row["reason"] == "required column order_id is empty"


def test_the_raw_row_is_kept_as_json():
    row = quarantine_row(RUN_ID, RECORDED_AT, rejection())

    assert '"order_item_id": "1"' in row["raw_row"]


def test_the_raw_row_keeps_its_accents():
    refused = Rejection(
        table_name="products",
        source_file="olist_products_dataset.csv",
        row_number=1,
        reason="product_weight_g is not a valid INT64: 'x'",
        raw_row={"product_category_name": "informática"},
    )

    assert "informática" in quarantine_row(RUN_ID, RECORDED_AT, refused)["raw_row"]


def test_a_quarantine_row_holds_every_column_of_the_quarantine_table():
    row = quarantine_row(RUN_ID, RECORDED_AT, rejection())

    assert set(row) == {column.name for column in schemas.QUARANTINE_COLUMNS}


# --- the jobs that record a run ---------------------------------------------------


def test_quarantine_only_ever_grows():
    job = plan_quarantine_load(CONFIG, RUN_ID, RECORDED_AT, [rejection()])

    assert job.write_disposition == WRITE_APPEND
    assert job.destination == "my-project.olist_raw.quarantine"
    assert job.partition_date is None


def test_a_run_that_refused_nothing_writes_no_quarantine_job():
    assert plan_quarantine_load(CONFIG, RUN_ID, RECORDED_AT, []) is None


def test_the_audit_trail_only_ever_grows():
    load = TableLoad(table=ITEMS, results=[result()], source_rows=10, rejected=[])

    job = plan_audit_load(CONFIG, RUN_ID, RECORDED_AT, [load], dry_run=False)

    assert job.write_disposition == WRITE_APPEND
    assert job.destination == "my-project.olist_raw.load_audit"


def test_a_run_that_loaded_no_table_writes_no_audit_job():
    assert plan_audit_load(CONFIG, RUN_ID, RECORDED_AT, [], dry_run=False) is None


def test_a_failed_reconciliation_is_still_recorded():
    # A failure that leaves no trace is worse than one that fails loudly.
    load = TableLoad(table=ITEMS, results=[result(sent=1)], source_rows=10, rejected=[])

    job = plan_audit_load(CONFIG, RUN_ID, RECORDED_AT, [load], dry_run=False)

    assert list(job.rows)[0]["reconciled"] is False


def test_one_audit_row_is_written_per_table():
    loads = [
        TableLoad(table=ORDERS, results=[result(table_name="orders")], source_rows=10, rejected=[]),
        TableLoad(table=ITEMS, results=[result()], source_rows=10, rejected=[]),
    ]

    job = plan_audit_load(CONFIG, RUN_ID, RECORDED_AT, loads, dry_run=False)

    assert [row["table_name"] for row in job.rows] == ["orders", "order_items"]


# --- the whole run ----------------------------------------------------------------


def test_a_run_report_adds_up_its_tables():
    report = RunReport(
        run_id=RUN_ID,
        started_at=RECORDED_AT,
        dry_run=False,
        loads=[
            TableLoad(
                table=ORDERS,
                results=[result(sent=10, table_name="orders")],
                source_rows=10,
                rejected=[],
            ),
            TableLoad(
                table=ITEMS,
                results=[result(sent=8)],
                source_rows=10,
                rejected=[rejection(1), rejection(2)],
            ),
        ],
    )

    assert report.source_rows == 20
    assert report.loaded_rows == 18
    assert report.rejected_rows == 2
    assert report.reconciles


def test_a_run_report_fails_when_any_table_fails():
    report = RunReport(
        run_id=RUN_ID,
        started_at=RECORDED_AT,
        dry_run=False,
        loads=[
            TableLoad(
                table=ORDERS,
                results=[result(sent=10, table_name="orders")],
                source_rows=10,
                rejected=[],
            ),
            TableLoad(table=ITEMS, results=[result(sent=1)], source_rows=10, rejected=[]),
        ],
    )

    assert report.reconciles is False


def test_a_run_report_gathers_every_refused_row_for_the_quarantine_table():
    report = RunReport(
        run_id=RUN_ID,
        started_at=RECORDED_AT,
        dry_run=False,
        loads=[
            TableLoad(
                table=ITEMS,
                results=[result(sent=8)],
                source_rows=10,
                rejected=[rejection(1), rejection(2)],
            ),
        ],
    )

    assert [refused.row_number for refused in report.rejections] == [1, 2]
