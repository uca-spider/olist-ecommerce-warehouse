"""The committed Terraform schemas must still match schemas.py.

Two tools read the same column definitions and neither can read the other's language:
the pipeline reads schemas.py, Terraform reads terraform/schemas/*.json. These tests
are the whole reason that is safe. A column changed on one side and not exported fails
here, in a second, rather than at apply time or in a table that is already wrong.
"""

from __future__ import annotations

import json

import pytest

from export_schemas import (
    API_TYPES,
    SCHEMA_DIR,
    TABLES_PATH,
    api_type,
    render_inventory,
    render_schema,
    schema_fields,
    schema_path,
    table_inventory,
)
from olist_pipeline.schemas import ALLOWED_TYPES, DESTINATION_TABLES, NULLABLE, REQUIRED


@pytest.mark.parametrize("table_name", DESTINATION_TABLES)
def test_the_committed_schema_matches_schemas_py(table_name: str) -> None:
    path = schema_path(table_name)
    assert path.exists(), "run: uv run python scripts/export_schemas.py"
    assert path.read_text(encoding="utf-8") == render_schema(table_name)


def test_the_schema_directory_holds_exactly_the_destination_tables() -> None:
    committed = sorted(path.stem for path in SCHEMA_DIR.glob("*.json"))
    assert committed == sorted(DESTINATION_TABLES)


def test_every_declared_type_has_a_bigquery_api_name() -> None:
    missing = ALLOWED_TYPES - set(API_TYPES)
    assert not missing, f"add these to API_TYPES: {sorted(missing)}"


def test_the_three_googlesql_names_are_written_as_the_api_reports_them() -> None:
    # Not a tidiness choice. The API answers with these names, so writing them is what
    # keeps `terraform plan` empty after an apply without relying on the provider to
    # treat INT64 and INTEGER as the same thing.
    assert API_TYPES["INT64"] == "INTEGER"
    assert API_TYPES["FLOAT64"] == "FLOAT"
    assert API_TYPES["BOOL"] == "BOOLEAN"


def test_an_unknown_type_is_refused_rather_than_guessed() -> None:
    with pytest.raises(KeyError):
        api_type("DECIMAL")


@pytest.mark.parametrize("table_name", DESTINATION_TABLES)
def test_a_rendered_schema_is_valid_json_with_one_line_per_column(table_name: str) -> None:
    text = render_schema(table_name)
    fields = schema_fields(table_name)
    assert json.loads(text) == fields
    # The opening and closing brackets, and nothing else sharing a line with a column.
    assert len(text.splitlines()) == len(fields) + 2


@pytest.mark.parametrize("table_name", DESTINATION_TABLES)
def test_every_exported_field_is_required_or_nullable(table_name: str) -> None:
    modes = {field["mode"] for field in schema_fields(table_name)}
    assert modes <= {REQUIRED, NULLABLE}


def test_the_derived_partition_column_is_exported() -> None:
    # order_purchase_date is not in the CSV: the pipeline computes it. The table still
    # needs it, so the export follows the columns, not the file header.
    names = [field["name"] for field in schema_fields("order_items")]
    assert "order_purchase_date" in names


def test_a_renamed_column_is_exported_under_its_bigquery_name() -> None:
    names = [field["name"] for field in schema_fields("products")]
    assert "product_name_length" in names
    assert "product_name_lenght" not in names


def test_the_committed_inventory_matches_schemas_py() -> None:
    assert TABLES_PATH.exists(), "run: uv run python scripts/export_schemas.py"
    assert TABLES_PATH.read_text(encoding="utf-8") == render_inventory()


def test_the_inventory_covers_every_destination_in_order() -> None:
    assert list(table_inventory()) == list(DESTINATION_TABLES)


def test_the_inventory_is_valid_json_with_one_line_per_table() -> None:
    text = render_inventory()
    assert json.loads(text) == table_inventory()
    assert len(text.splitlines()) == len(DESTINATION_TABLES) + 2


def test_exactly_the_four_order_tables_are_partitioned() -> None:
    partitioned = {
        name for name, meta in table_inventory().items() if meta["partition_column"] is not None
    }
    assert partitioned == {"orders", "order_items", "order_payments", "order_reviews"}


def test_the_child_tables_are_partitioned_on_the_column_the_pipeline_derives() -> None:
    inventory = table_inventory()
    assert inventory["orders"]["partition_column"] == "order_purchase_timestamp"
    for child in ("order_items", "order_payments", "order_reviews"):
        assert inventory[child]["partition_column"] == "order_purchase_date"


def test_the_audit_tables_are_unpartitioned_and_labelled_as_audit() -> None:
    inventory = table_inventory()
    for table_name in ("quarantine", "load_audit"):
        assert inventory[table_name]["partition_column"] is None
        assert inventory[table_name]["layer"] == "audit"
