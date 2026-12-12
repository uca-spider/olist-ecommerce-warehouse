"""Configuration read from the environment.

Only the commands that talk to BigQuery need a project and a location, so reading the
configuration never fails on their absence. `require_bigquery` is what refuses, and it
is called only by code that is about to make a cloud call. That is what lets
`olist validate` and `olist load --dry-run` work on a machine with no credentials.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_RAW_DATASET = "olist_raw"
DEFAULT_DATA_DIR = Path("data/raw")


class ConfigError(RuntimeError):
    """The configuration cannot support the command that was asked for."""


@dataclass(frozen=True)
class Config:
    """Everything this pipeline needs to know that is not in the code."""

    project_id: str
    location: str
    raw_dataset: str
    data_dir: Path

    #: The account a real run impersonates. Optional, and left out of
    #: `require_bigquery` on purpose: an ADC file written with
    #: --impersonate-service-account already names an account, and a run that uses one
    #: is not misconfigured. Setting this moves that choice out of a file nobody can
    #: see and into the environment, where it is read back with the rest.
    pipeline_service_account: str = ""

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> Config:
        source = os.environ if environ is None else environ
        return cls(
            project_id=_read(source, "GCP_PROJECT_ID"),
            location=_read(source, "BQ_LOCATION"),
            raw_dataset=_read(source, "RAW_DATASET") or DEFAULT_RAW_DATASET,
            data_dir=Path(_read(source, "DATA_DIR") or DEFAULT_DATA_DIR),
            pipeline_service_account=_read(source, "PIPELINE_SERVICE_ACCOUNT"),
        )

    def require_bigquery(self) -> None:
        """Refuse to continue if a cloud call is about to be made unconfigured."""
        missing = []
        if not self.project_id:
            missing.append("GCP_PROJECT_ID")
        if not self.location:
            missing.append("BQ_LOCATION")
        if missing:
            raise ConfigError(
                "these environment variables are needed for this command and are not set: "
                + ", ".join(missing)
                + ". Copy .env.example to .env and fill them in."
            )

    def table_ref(self, table: str) -> str:
        """Fully qualified table id, or `dataset.table` when no project is configured."""
        prefix = f"{self.project_id}." if self.project_id else ""
        return f"{prefix}{self.raw_dataset}.{table}"

    def source_path(self, file_name: str) -> Path:
        return self.data_dir / file_name


def _read(source: Mapping[str, str], name: str) -> str:
    """Read one variable, treating a blank or whitespace-only value as unset."""
    return (source.get(name) or "").strip()
