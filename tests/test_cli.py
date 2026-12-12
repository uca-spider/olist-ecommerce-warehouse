"""The `olist` command: what it writes, what it prints, and what it exits with.

The exit code is the contract. 0 means the run accounted for every row, 1 means it did
not or that validation found rows it would refuse, and 2 means the command could not
be carried out at all.

No test here reaches the network: the client is handed in, and it is a fake.
"""

import pytest

from olist_pipeline.cli import (
    EXIT_CANNOT_RUN,
    EXIT_DID_NOT_RECONCILE,
    EXIT_OK,
    credentials_for,
    main,
)
from olist_pipeline.config import Config

from fakes import FakeClient
from samples import item, order, payment, review, write_every_table, write_table

ENVIRON = {
    "GCP_PROJECT_ID": "my-project",
    "BQ_LOCATION": "southamerica-east1",
    "RAW_DATASET": "olist_raw",
}

DAY = "2017-05-16"
NEXT_DAY = "2017-05-17"


@pytest.fixture
def data_dir(tmp_path):
    """A directory holding all nine files, each with one valid row."""
    return write_every_table(tmp_path)


def environ(data_dir, **overrides):
    return {**ENVIRON, "DATA_DIR": str(data_dir), **overrides}


def run(argv, data_dir, client=None, **overrides):
    """Run one command against a fake client, returning (exit code, client)."""
    client = client or FakeClient()
    code = main(argv, environ(data_dir, **overrides), client_factory=lambda config: client)
    return code, client


# --- arguments --------------------------------------------------------------------


def test_a_command_is_required(data_dir):
    with pytest.raises(SystemExit) as exit_info:
        main([], environ(data_dir))

    assert exit_info.value.code == EXIT_CANNOT_RUN


def test_a_load_with_no_day_and_no_range_is_refused(data_dir):
    with pytest.raises(SystemExit) as exit_info:
        main(["load"], environ(data_dir))

    assert exit_info.value.code == EXIT_CANNOT_RUN


def test_a_day_and_a_range_together_are_refused(data_dir):
    with pytest.raises(SystemExit) as exit_info:
        main(["load", "--day", DAY, "--from", DAY, "--to", NEXT_DAY], environ(data_dir))

    assert exit_info.value.code == EXIT_CANNOT_RUN


def test_half_a_range_is_refused(data_dir):
    with pytest.raises(SystemExit) as exit_info:
        main(["load", "--from", DAY], environ(data_dir))

    assert exit_info.value.code == EXIT_CANNOT_RUN


def test_a_backwards_range_is_refused(data_dir):
    with pytest.raises(SystemExit) as exit_info:
        main(["load", "--from", NEXT_DAY, "--to", DAY], environ(data_dir))

    assert exit_info.value.code == EXIT_CANNOT_RUN


def test_a_day_that_is_not_a_date_is_refused(data_dir):
    with pytest.raises(SystemExit) as exit_info:
        main(["load", "--day", "16-05-2017"], environ(data_dir))

    assert exit_info.value.code == EXIT_CANNOT_RUN


def test_the_reference_tables_cannot_be_asked_for_with_a_day(data_dir):
    with pytest.raises(SystemExit) as exit_info:
        main(["load", "--day", DAY, "--reference-tables"], environ(data_dir))

    assert exit_info.value.code == EXIT_CANNOT_RUN


# --- validate ---------------------------------------------------------------------


def test_validate_accepts_a_clean_set_of_files(data_dir, capsys):
    code = main(["validate"], environ(data_dir))

    printed = capsys.readouterr().out
    assert code == EXIT_OK
    assert "refused" in printed
    assert "row " not in printed  # no reason lines, because nothing was refused


def test_validate_reports_each_table(data_dir, capsys):
    main(["validate"], environ(data_dir))

    printed = capsys.readouterr().out
    for name in ("orders", "order_items", "geolocation", "product_category_name_translation"):
        assert name in printed


def test_validate_fails_when_a_row_would_be_refused(data_dir, capsys):
    write_table(data_dir, "order_items", item("a" * 32), {"price": "-1.00"})

    code = main(["validate"], environ(data_dir))

    assert code == EXIT_DID_NOT_RECONCILE
    assert "price is negative" in capsys.readouterr().out


def test_validate_says_which_row_it_would_refuse(data_dir, capsys):
    write_table(data_dir, "sellers", {}, {"seller_id": ""})

    main(["validate"], environ(data_dir))

    assert "row 2: required column seller_id is empty" in capsys.readouterr().out


def test_validate_makes_no_cloud_call(data_dir):
    client = FakeClient()

    main(["validate"], environ(data_dir), client_factory=lambda config: client)

    assert client.loads == []


def test_validate_needs_no_credentials(data_dir):
    code = main(["validate"], {"DATA_DIR": str(data_dir)})

    assert code == EXIT_OK


def test_validate_stops_when_a_file_is_missing(data_dir, capsys):
    (data_dir / "olist_sellers_dataset.csv").unlink()

    code = main(["validate"], environ(data_dir))

    assert code == EXIT_CANNOT_RUN
    assert "no such file" in capsys.readouterr().err


# --- loading one day --------------------------------------------------------------


def test_a_day_writes_one_partition_of_each_dated_table(data_dir):
    code, client = run(["load", "--day", DAY], data_dir)

    assert code == EXIT_OK
    assert "my-project.olist_raw.orders$20170516" in client.destinations()
    assert "my-project.olist_raw.order_items$20170516" in client.destinations()
    assert "my-project.olist_raw.order_payments$20170516" in client.destinations()
    assert "my-project.olist_raw.order_reviews$20170516" in client.destinations()


def test_a_day_does_not_touch_the_reference_tables(data_dir):
    _, client = run(["load", "--day", DAY], data_dir)

    assert "my-project.olist_raw.geolocation" not in client.destinations()


def test_a_child_row_is_written_with_its_parent_order_date(data_dir):
    _, client = run(["load", "--day", DAY], data_dir)

    rows = client.rows_sent_to("my-project.olist_raw.order_items$20170516")
    assert rows[0]["order_purchase_date"] == DAY


def test_a_day_with_no_orders_still_writes_its_partition(data_dir):
    # 140 days of this dataset hold no order at all; the partition is emptied.
    _, client = run(["load", "--day", "2017-05-20"], data_dir)

    assert "my-project.olist_raw.orders$20170520" in client.destinations()
    assert client.rows_sent_to("my-project.olist_raw.orders$20170520") == []


def test_only_the_rows_of_the_day_are_written(data_dir):
    write_every_table(
        data_dir,
        orders=[order("a" * 32, f"{DAY} 10:00:00"), order("z" * 32, f"{NEXT_DAY} 10:00:00")],
        order_items=[item("a" * 32), item("z" * 32)],
        order_payments=[payment("a" * 32), payment("z" * 32)],
        order_reviews=[review("e" * 32, "a" * 32), review("y" * 32, "z" * 32)],
    )

    _, client = run(["load", "--day", DAY], data_dir)

    written = client.rows_sent_to("my-project.olist_raw.order_items$20170516")
    assert [row["order_id"] for row in written] == ["a" * 32]


def test_the_other_days_are_counted_as_skipped(data_dir, capsys):
    write_every_table(
        data_dir,
        orders=[order("a" * 32, f"{DAY} 10:00:00"), order("z" * 32, f"{NEXT_DAY} 10:00:00")],
        order_items=[item("a" * 32), item("z" * 32)],
    )

    code, _ = run(["load", "--day", DAY], data_dir)

    assert code == EXIT_OK
    assert "skipped" in capsys.readouterr().out


def test_a_partition_is_replaced_rather_than_added_to(data_dir):
    from olist_pipeline.load import WRITE_TRUNCATE

    _, client = run(["load", "--day", DAY], data_dir)

    orders_jobs = [
        config
        for rows, dest, config in client.loads
        if dest == "my-project.olist_raw.orders$20170516"
    ]
    assert [config.write_disposition for config in orders_jobs] == [WRITE_TRUNCATE]


def test_running_the_same_day_twice_writes_the_same_thing(data_dir):
    _, first = run(["load", "--day", DAY], data_dir)
    _, second = run(["load", "--day", DAY], data_dir)

    assert first.rows_sent_to("my-project.olist_raw.orders$20170516") == second.rows_sent_to(
        "my-project.olist_raw.orders$20170516"
    )


# --- loading a range --------------------------------------------------------------


def test_a_range_writes_one_partition_per_day(data_dir):
    _, client = run(["load", "--from", DAY, "--to", NEXT_DAY], data_dir)

    assert "my-project.olist_raw.orders$20170516" in client.destinations()
    assert "my-project.olist_raw.orders$20170517" in client.destinations()


def test_a_range_covering_everything_skips_nothing(data_dir, capsys):
    main(
        ["load", "--from", DAY, "--to", NEXT_DAY],
        environ(data_dir),
        client_factory=lambda config: FakeClient(),
    )

    printed = capsys.readouterr().out
    assert "DOES NOT RECONCILE" not in printed


# --- loading the reference tables -------------------------------------------------


def test_the_reference_tables_are_replaced_whole(data_dir):
    code, client = run(["load", "--reference-tables"], data_dir)

    assert code == EXIT_OK
    for name in ("customers", "sellers", "products", "geolocation"):
        assert f"my-project.olist_raw.{name}" in client.destinations()


def test_a_reference_table_is_written_without_a_partition_decorator(data_dir):
    _, client = run(["load", "--reference-tables"], data_dir)

    assert all("$" not in destination for destination in client.destinations())


def test_the_reference_tables_do_not_touch_the_dated_ones(data_dir):
    _, client = run(["load", "--reference-tables"], data_dir)

    assert not any("order_items" in destination for destination in client.destinations())


def test_a_zip_code_keeps_its_leading_zero_all_the_way_to_bigquery(data_dir):
    _, client = run(["load", "--reference-tables"], data_dir)

    rows = client.rows_sent_to("my-project.olist_raw.sellers")
    assert rows[0]["seller_zip_code_prefix"] == "01003"


# --- the audit trail --------------------------------------------------------------


def test_a_run_writes_one_audit_row_per_table(data_dir):
    _, client = run(["load", "--day", DAY], data_dir)

    audited = client.rows_sent_to("my-project.olist_raw.load_audit")
    assert [row["table_name"] for row in audited] == [
        "orders",
        "order_items",
        "order_payments",
        "order_reviews",
    ]


def test_an_audit_row_reports_the_counts_and_the_reconciliation(data_dir):
    _, client = run(["load", "--day", DAY], data_dir)

    audited = client.rows_sent_to("my-project.olist_raw.load_audit")
    orders_row = next(row for row in audited if row["table_name"] == "orders")
    assert orders_row["source_rows"] == 1
    assert orders_row["loaded_rows"] == 1
    assert orders_row["rejected_rows"] == 0
    assert orders_row["reconciled"] is True
    assert orders_row["partition_date"] == DAY


def test_a_refused_row_reaches_the_quarantine_table(data_dir):
    write_table(data_dir, "order_items", item("a" * 32), {"price": "-1.00"})

    _, client = run(["load", "--day", DAY], data_dir)

    quarantined = client.rows_sent_to("my-project.olist_raw.quarantine")
    assert len(quarantined) == 1
    assert quarantined[0]["reason"] == "price is negative: -1.00"
    assert quarantined[0]["table_name"] == "order_items"


def test_a_run_that_refused_nothing_writes_no_quarantine_row(data_dir):
    _, client = run(["load", "--day", DAY], data_dir)

    assert client.rows_sent_to("my-project.olist_raw.quarantine") == []


def test_a_refused_row_still_lets_the_table_reconcile(data_dir):
    write_table(data_dir, "order_items", item("a" * 32), {"price": "-1.00"})

    code, client = run(["load", "--day", DAY], data_dir)

    audited = client.rows_sent_to("my-project.olist_raw.load_audit")
    items_row = next(row for row in audited if row["table_name"] == "order_items")
    assert items_row["source_rows"] == 2
    assert items_row["loaded_rows"] == 1
    assert items_row["rejected_rows"] == 1
    assert code == EXIT_OK


def test_an_orphan_child_is_quarantined_with_its_reason(data_dir):
    write_table(data_dir, "order_items", item("a" * 32), item("missing-order"))

    _, client = run(["load", "--day", DAY], data_dir)

    quarantined = client.rows_sent_to("my-project.olist_raw.quarantine")
    assert "parent order not found" in quarantined[0]["reason"]


def test_the_run_fails_when_bigquery_wrote_fewer_rows_than_were_sent(data_dir, capsys):
    code, _ = run(["load", "--day", DAY], data_dir, client=FakeClient(writes_fewer_rows=1))

    assert code == EXIT_DID_NOT_RECONCILE
    assert "DOES NOT RECONCILE" in capsys.readouterr().out


# --- a dry run --------------------------------------------------------------------


def test_a_dry_run_sends_nothing(data_dir):
    code, client = run(["load", "--day", DAY, "--dry-run"], data_dir)

    assert code == EXIT_OK
    assert client.loads == []


def test_a_dry_run_says_that_nothing_was_written(data_dir, capsys):
    run(["load", "--day", DAY, "--dry-run"], data_dir)

    assert "dry run: nothing was written" in capsys.readouterr().out


def test_a_dry_run_still_reports_what_it_would_have_loaded(data_dir, capsys):
    run(["load", "--day", DAY, "--dry-run"], data_dir)

    printed = capsys.readouterr().out
    assert "orders" in printed
    assert "reconciled" in printed


def test_a_dry_run_needs_no_credentials_and_no_client(data_dir, capsys):
    # This is how the pipeline is checked before the Terraform phase exists.
    code = main(["load", "--day", DAY, "--dry-run"], {"DATA_DIR": str(data_dir)})

    assert code == EXIT_OK
    assert "dry run" in capsys.readouterr().out


def test_a_dry_run_still_refuses_a_broken_file(data_dir, capsys):
    (data_dir / "olist_orders_dataset.csv").unlink()

    code = main(["load", "--day", DAY, "--dry-run"], {"DATA_DIR": str(data_dir)})

    assert code == EXIT_CANNOT_RUN
    assert "no such file" in capsys.readouterr().err


# --- a real run that cannot run ---------------------------------------------------


def test_a_real_load_without_a_project_says_which_variable_is_missing(data_dir, capsys):
    code = main(["load", "--day", DAY], {"DATA_DIR": str(data_dir)})

    assert code == EXIT_CANNOT_RUN
    assert "GCP_PROJECT_ID" in capsys.readouterr().err


# --- which account a real run would use -------------------------------------------
#
# The client is never built here, only the credentials handed to it. google.auth is
# imported so it can be replaced: these tests mint no token and reach no network.


def test_no_configured_account_leaves_the_client_to_resolve_credentials():
    # None is not a weaker credential. It is the client resolving ADC itself.
    assert credentials_for(Config.from_env(ENVIRON)) is None


def test_a_blank_account_counts_as_unset():
    assert credentials_for(Config.from_env({**ENVIRON, "PIPELINE_SERVICE_ACCOUNT": "  "})) is None


def test_the_configured_account_is_the_one_impersonated(monkeypatch):
    import google.auth
    from google.auth import impersonated_credentials

    account = "olist-ingestion@my-project.iam.gserviceaccount.com"
    captured = {}

    def record(**kwargs):
        captured.update(kwargs)
        return "impersonated"

    monkeypatch.setattr(google.auth, "default", lambda: ("the-developer", "my-project"))
    monkeypatch.setattr(impersonated_credentials, "Credentials", record)

    result = credentials_for(Config.from_env({**ENVIRON, "PIPELINE_SERVICE_ACCOUNT": account}))

    assert result == "impersonated"
    assert captured["source_credentials"] == "the-developer"
    assert captured["target_principal"] == account
