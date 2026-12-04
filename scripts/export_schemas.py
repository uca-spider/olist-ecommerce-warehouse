"""Export the table schemas from schemas.py to JSON files Terraform can read.

schemas.py owns every column, type and mode. Terraform needs exactly the same
information to create the tables, and HCL cannot read Python, so it is exported here
and the generated files are committed next to the configuration that reads them.

The export is not the safeguard; tests/test_schema_export.py is. It fails when a
committed file no longer matches schemas.py, so a column added on one side and not the
other breaks the test suite rather than surviving until a table is already wrong.

Run it from the repository root:

    uv run python scripts/export_schemas.py
"""

from __future__ import annotations

import json
from pathlib import Path

from olist_pipeline.schemas import DESTINATION_TABLES, columns_for

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = REPO_ROOT / "terraform" / "schemas"

#: schemas.py names types the way GoogleSQL does. The BigQuery REST API reports three
#: of them back under its own older names, and a file that already says what the API
#: will say leaves `terraform plan` with nothing to reconcile. Writing INT64 here would
#: make an empty plan depend on the provider normalising the difference.
API_TYPES: dict[str, str] = {
    "STRING": "STRING",
    "BOOL": "BOOLEAN",
    "INT64": "INTEGER",
    "FLOAT64": "FLOAT",
    "NUMERIC": "NUMERIC",
    "TIMESTAMP": "TIMESTAMP",
    "DATE": "DATE",
}


def api_type(declared: str) -> str:
    """The name the BigQuery API uses for a type declared in schemas.py."""
    try:
        return API_TYPES[declared]
    except KeyError:
        known = ", ".join(sorted(API_TYPES))
        raise KeyError(f"no BigQuery API name for {declared!r}; known types are {known}") from None


def schema_path(table_name: str) -> Path:
    return SCHEMA_DIR / f"{table_name}.json"


def schema_fields(table_name: str) -> list[dict[str, str]]:
    """One BigQuery schema field per column, in the order schemas.py declares them."""
    return [
        {"name": column.name, "type": api_type(column.type), "mode": column.mode}
        for column in columns_for(table_name)
    ]


def render_schema(table_name: str) -> str:
    """The exact text of a schema file.

    One column per line rather than json.dumps(indent=2), which would spread each
    column over five lines. A schema diff should read as a list of columns, because a
    column is the unit that actually changes.
    """
    fields = schema_fields(table_name)
    lines = [json.dumps(field, separators=(", ", ": ")) for field in fields]
    body = ",\n".join(f"  {line}" for line in lines)
    return f"[\n{body}\n]\n"


def stale_files() -> list[Path]:
    """Committed schemas for destinations schemas.py no longer declares."""
    found = SCHEMA_DIR.glob("*.json")
    return sorted(path for path in found if path.stem not in DESTINATION_TABLES)


def main() -> int:
    SCHEMA_DIR.mkdir(parents=True, exist_ok=True)

    changed = 0
    for table_name in DESTINATION_TABLES:
        path = schema_path(table_name)
        text = render_schema(table_name)
        if path.exists() and path.read_text(encoding="utf-8") == text:
            continue
        path.write_text(text, encoding="utf-8")
        changed += 1
        print(f"wrote {path.relative_to(REPO_ROOT)}")

    # Deleting is left to you: an unexpected file here means a table was removed from
    # schemas.py, and that is worth looking at rather than tidying away.
    stale = stale_files()
    for path in stale:
        print(f"no longer declared, delete it: {path.relative_to(REPO_ROOT)}")

    print(f"{len(DESTINATION_TABLES)} schemas, {changed} written, {len(stale)} stale")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
