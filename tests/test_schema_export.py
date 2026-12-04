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
    api_type,
    render_schema,
    schema_fields,
    schema_path,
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
