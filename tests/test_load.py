"""Load jobs: their shape, their destination, and what reaches BigQuery.

No test here touches the network. `FakeClient` stands in for `bigquery.Client` and
reads back the newline delimited JSON the loader streamed into its temporary file, so
these assertions are about what BigQuery would have received.
"""

from datetime import date, datetime
from decimal import Decimal

import pytest

from olist_pipeline import schemas
from olist_pipeline.config import Config
from olist_pipeline.load import (
    WRITE_TRUNCATE,
    JobResult,
    Loader,
    bq_schema,
    destination,
    json_row,
    json_value,
    partition_suffix,
    plan_day_load,
    plan_reference_load,
    schema_for,
)
from olist_pipeline.validate import ValidRow

from fakes import FakeClient

ORDERS = schemas.table("orders")
ITEMS = schemas.table("order_items")
GEOLOCATION = schemas.table("geolocation")
SELLERS = schemas.table("sellers")

CONFIG = Config.from_env(
    {
        "GCP_PROJECT_ID": "my-project",
        "BQ_LOCATION": "southamerica-east1",
        "RAW_DATASET": "olist_raw",
    }
)

DAY = date(2017, 5, 16)


def order_row(row_number=1, order_id="a" * 32, purchased=datetime(2017, 5, 16, 15, 5, 35)):
    return ValidRow(
        row_number=row_number,
        values={
            "order_id": order_id,
            "customer_id": "b" * 32,
            "order_status": "delivered",
            "order_purchase_timestamp": purchased,
            "order_estimated_delivery_date": date(2017, 6, 6),
        },
        raw={},
    )


def item_row(row_number=1, order_id="a" * 32, item_id=1, day=DAY):
    return ValidRow(
        row_number=row_number,
        values={
            "order_id": order_id,
            "order_item_id": item_id,
            "price": Decimal("58.90"),
            "freight_value": Decimal("13.29"),
            schemas.PARENT_DATE_COLUMN: day,
        },
        raw={},
    )


def seller_row(row_number=1, seller_id="d" * 32):
    return ValidRow(
        row_number=row_number,
        values={
            "seller_id": seller_id,
            "seller_zip_code_prefix": "01003",
            "seller_city": "sao paulo",
            "seller_state": "SP",
        },
        raw={},
    )


# --- schema conversion ------------------------------------------------------------


def test_a_column_becomes_a_schema_field_with_its_name_type_and_mode():
    fields = bq_schema([schemas.Column("order_id", "STRING", schemas.REQUIRED)])

    assert fields[0].name == "order_id"
    assert fields[0].field_type == "STRING"
    assert fields[0].mode == "REQUIRED"


def test_a_nullable_column_is_declared_nullable():
    fields = bq_schema([schemas.Column("customer_city", "STRING")])

    assert fields[0].mode == "NULLABLE"


def test_a_renamed_column_is_declared_under_its_loaded_name():
    names = [field.name for field in schema_for("products")]

    assert "product_name_length" in names
    assert "product_name_lenght" not in names


def test_the_derived_partition_column_is_part_of_the_table():
    names = [field.name for field in schema_for("order_items")]

    assert schemas.PARENT_DATE_COLUMN in names


@pytest.mark.parametrize("table_name", schemas.DESTINATION_TABLES)
def test_every_destination_this_pipeline_writes_has_a_schema(table_name):
    fields = schema_for(table_name)

    assert fields
    assert len(fields) == len(schemas.columns_for(table_name))


# --- where a job writes -----------------------------------------------------------


def test_a_day_becomes_a_partition_decorator():
    assert partition_suffix(date(2017, 11, 24)) == "20171124"


def test_a_single_digit_month_and_day_are_zero_padded():
    assert partition_suffix(date(2016, 9, 4)) == "20160904"


def test_a_dated_table_writes_into_the_partition_of_that_day():
    assert destination(CONFIG, "orders", DAY) == "my-project.olist_raw.orders$20170516"


def test_a_reference_table_writes_into_the_table_itself():
    assert destination(CONFIG, "geolocation") == "my-project.olist_raw.geolocation"


def test_the_destination_uses_the_configured_dataset():
    config = Config.from_env({"GCP_PROJECT_ID": "p", "BQ_LOCATION": "US", "RAW_DATASET": "other"})

    assert destination(config, "orders") == "p.other.orders"


# --- how a value is carried -------------------------------------------------------


def test_a_string_is_carried_as_text():
    assert json_value("sao paulo") == "sao paulo"


def test_a_zero_padded_zip_code_keeps_its_leading_zero():
    assert json_value("01003") == "01003"


def test_an_integer_is_carried_as_a_number():
    assert json_value(21) == 21


def test_money_is_carried_as_text_so_no_decimal_is_lost():
    assert json_value(Decimal("58.90")) == "58.90"


def test_a_coordinate_stays_a_float():
    assert json_value(-23.54562128115268) == -23.54562128115268


def test_a_timestamp_is_carried_with_its_time_of_day():
    assert json_value(datetime(2017, 5, 16, 15, 5, 35)) == "2017-05-16T15:05:35"


def test_a_date_is_carried_without_a_time():
    assert json_value(date(2017, 6, 6)) == "2017-06-06"


def test_a_missing_value_is_carried_as_null():
    assert json_value(None) is None


def test_a_row_carries_every_column_of_its_table():
    carried = json_row(ORDERS, order_row())

    assert set(carried) == {column.name for column in ORDERS.columns}


def test_a_column_the_row_never_held_is_carried_as_null():
    carried = json_row(ORDERS, order_row())

    assert carried["order_delivered_customer_date"] is None


def test_a_value_outside_the_schema_is_not_carried():
    row = order_row()
    row.values["something_else"] = "ignored"

    assert "something_else" not in json_row(ORDERS, row)


# --- a day's job ------------------------------------------------------------------


def test_a_dated_job_replaces_the_partition_it_writes():
    job = plan_day_load(CONFIG, ITEMS, [item_row()], DAY)

    assert job.write_disposition == WRITE_TRUNCATE
    assert job.destination.endswith("$20170516")
    assert job.partition_date == DAY


def test_a_dated_job_names_the_table_and_the_file_its_rows_came_from():
    job = plan_day_load(CONFIG, ITEMS, [item_row()], DAY)

    assert job.table_name == "order_items"
    assert job.source_file == "olist_order_items_dataset.csv"


def test_a_dated_job_carries_the_rows_of_its_day_in_order():
    rows = [item_row(1, item_id=1), item_row(2, item_id=2)]

    job = plan_day_load(CONFIG, ITEMS, rows, DAY)

    assert [row["order_item_id"] for row in job.rows] == [1, 2]


def test_a_day_with_no_rows_still_gets_a_job_so_its_partition_is_truncated():
    # 140 days of this dataset hold no order at all.
    job = plan_day_load(CONFIG, ITEMS, [], DAY)

    assert job.write_disposition == WRITE_TRUNCATE
    assert list(job.rows) == []


def test_a_row_from_another_day_is_refused_before_bigquery_sees_it():
    rows = [item_row(1), item_row(2, day=date(2017, 5, 17))]

    with pytest.raises(ValueError, match="belongs to 2017-05-17"):
        plan_day_load(CONFIG, ITEMS, rows, DAY)


def test_an_order_is_matched_to_its_partition_by_the_date_of_its_timestamp():
    job = plan_day_load(CONFIG, ORDERS, [order_row()], DAY)

    assert job.partition_date == DAY


def test_a_reference_table_has_no_partition_to_load():
    with pytest.raises(ValueError, match="reference table"):
        plan_day_load(CONFIG, GEOLOCATION, [], DAY)


# --- a reference table's job ------------------------------------------------------


def test_a_reference_table_is_replaced_by_one_job():
    job = plan_reference_load(CONFIG, SELLERS, [seller_row(1), seller_row(2, "e" * 32)])

    assert job.write_disposition == WRITE_TRUNCATE
    assert job.destination == "my-project.olist_raw.sellers"
    assert job.partition_date is None
    assert len(list(job.rows)) == 2


def test_a_reference_job_reads_its_rows_lazily():
    # geolocation has 1,000,163 rows, so the planner must not materialise them.
    consumed = []

    def rows():
        for number in (1, 2, 3):
            consumed.append(number)
            yield seller_row(number)

    job = plan_reference_load(CONFIG, SELLERS, rows())

    assert consumed == []
    list(job.rows)
    assert consumed == [1, 2, 3]


def test_a_dated_table_is_not_loaded_as_a_reference_table():
    with pytest.raises(ValueError, match="one day at a time"):
        plan_reference_load(CONFIG, ITEMS, [])


# --- sending a job ----------------------------------------------------------------


def test_running_a_job_sends_its_rows_to_its_destination():
    client = FakeClient()
    loader = Loader(CONFIG, client)

    loader.run(plan_day_load(CONFIG, ITEMS, [item_row()], DAY))

    assert client.destinations() == ["my-project.olist_raw.order_items$20170516"]
    sent = client.rows_sent_to("my-project.olist_raw.order_items$20170516")
    assert sent[0]["price"] == "58.90"


def test_a_job_is_waited_for_rather_than_fired_off():
    client = FakeClient()

    Loader(CONFIG, client).run(plan_reference_load(CONFIG, SELLERS, [seller_row()]))

    assert client.jobs[0].waited is True


def test_the_disposition_reaches_bigquery():
    client = FakeClient()

    Loader(CONFIG, client).run(plan_day_load(CONFIG, ITEMS, [item_row()], DAY))

    assert client.dispositions() == [WRITE_TRUNCATE]


def test_the_declared_schema_reaches_bigquery():
    client = FakeClient()

    Loader(CONFIG, client).run(plan_reference_load(CONFIG, SELLERS, [seller_row()]))

    _, _, job_config = client.loads[0]
    assert [field.name for field in job_config.schema] == [
        column.name for column in SELLERS.columns
    ]


def test_the_result_reports_what_was_sent_and_what_was_written():
    client = FakeClient()

    result = Loader(CONFIG, client).run(plan_reference_load(CONFIG, SELLERS, [seller_row()]))

    assert result.sent_rows == 1
    assert result.written_rows == 1
    assert result.agrees


def test_a_result_disagrees_when_bigquery_wrote_fewer_rows():
    client = FakeClient(writes_fewer_rows=1)

    result = Loader(CONFIG, client).run(
        plan_reference_load(CONFIG, SELLERS, [seller_row(1), seller_row(2, "e" * 32)])
    )

    assert result.sent_rows == 2
    assert result.written_rows == 1
    assert result.agrees is False


def test_accented_text_survives_the_round_trip():
    client = FakeClient()
    row = seller_row()
    row.values["seller_city"] = "brasília"

    Loader(CONFIG, client).run(plan_reference_load(CONFIG, SELLERS, [row]))

    assert client.rows_sent_to("my-project.olist_raw.sellers")[0]["seller_city"] == "brasília"


# --- a dry run --------------------------------------------------------------------


def test_a_dry_run_sends_nothing():
    client = FakeClient()
    loader = Loader(CONFIG, client, dry_run=True)

    loader.run(plan_day_load(CONFIG, ITEMS, [item_row()], DAY))

    assert client.loads == []


def test_a_dry_run_still_counts_the_rows_it_would_have_sent():
    loader = Loader(CONFIG, None, dry_run=True)

    result = loader.run(plan_day_load(CONFIG, ITEMS, [item_row(1), item_row(2)], DAY))

    assert result.sent_rows == 2
    assert result.written_rows == 2
    assert result.agrees


def test_a_dry_run_needs_no_credentials():
    # `olist load --dry-run` has to work before the Terraform phase exists.
    loader = Loader(Config.from_env({}), None, dry_run=True)

    result = loader.run(plan_reference_load(Config.from_env({}), SELLERS, [seller_row()]))

    assert result.destination == "olist_raw.sellers"
    assert result.sent_rows == 1


def test_a_real_run_refuses_to_start_unconfigured():
    from olist_pipeline.config import ConfigError

    with pytest.raises(ConfigError, match="GCP_PROJECT_ID"):
        Loader(Config.from_env({}), FakeClient())


def test_a_real_run_refuses_to_start_without_a_client():
    with pytest.raises(ValueError, match="needs a BigQuery client"):
        Loader(CONFIG, None)


# --- what this module no longer does ----------------------------------------------


def test_the_loader_does_not_create_the_dataset_or_the_tables():
    """Terraform owns the dataset and the tables from the next phase onwards."""
    assert not hasattr(Loader, "ensure_dataset")
    assert not hasattr(Loader, "ensure_tables")


def test_a_job_result_is_plain_data():
    result = JobResult(
        table_name="orders",
        destination="p.d.orders$20170516",
        write_disposition=WRITE_TRUNCATE,
        partition_date=DAY,
        sent_rows=3,
        written_rows=3,
    )

    assert result.agrees
