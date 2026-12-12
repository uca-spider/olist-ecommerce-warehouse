from pathlib import Path

import pytest

from olist_pipeline.config import (
    DEFAULT_DATA_DIR,
    DEFAULT_RAW_DATASET,
    Config,
    ConfigError,
)

CLOUD = {"GCP_PROJECT_ID": "my-project", "BQ_LOCATION": "southamerica-east1"}


def test_defaults_apply_when_only_the_cloud_variables_are_set():
    config = Config.from_env(CLOUD)

    assert config.raw_dataset == DEFAULT_RAW_DATASET
    assert config.data_dir == DEFAULT_DATA_DIR


def test_the_environment_overrides_the_defaults():
    config = Config.from_env({**CLOUD, "RAW_DATASET": "olist_raw_dev", "DATA_DIR": "/tmp/olist"})

    assert config.raw_dataset == "olist_raw_dev"
    assert config.data_dir == Path("/tmp/olist")


def test_surrounding_whitespace_is_stripped():
    config = Config.from_env({"GCP_PROJECT_ID": "  my-project  ", "BQ_LOCATION": " US "})

    assert config.project_id == "my-project"
    assert config.location == "US"


def test_reading_the_environment_succeeds_with_nothing_set():
    # `olist validate` and `--dry-run` must work on a machine with no credentials.
    config = Config.from_env({})

    assert config.project_id == ""
    assert config.raw_dataset == DEFAULT_RAW_DATASET


def test_require_bigquery_passes_when_both_variables_are_set():
    Config.from_env(CLOUD).require_bigquery()


def test_require_bigquery_names_every_missing_variable():
    with pytest.raises(ConfigError) as error:
        Config.from_env({}).require_bigquery()

    message = str(error.value)
    assert "GCP_PROJECT_ID" in message
    assert "BQ_LOCATION" in message


def test_a_blank_value_counts_as_missing():
    with pytest.raises(ConfigError) as error:
        Config.from_env({"GCP_PROJECT_ID": "   ", "BQ_LOCATION": "US"}).require_bigquery()

    assert "GCP_PROJECT_ID" in str(error.value)
    assert "BQ_LOCATION" not in str(error.value)


def test_the_pipeline_account_is_read_from_the_environment():
    account = "olist-ingestion@my-project.iam.gserviceaccount.com"
    config = Config.from_env({**CLOUD, "PIPELINE_SERVICE_ACCOUNT": account})

    assert config.pipeline_service_account == account


def test_require_bigquery_does_not_demand_a_pipeline_account():
    # Credentials created with --impersonate-service-account already name an account,
    # so a run without this variable is configured differently, not configured wrongly.
    config = Config.from_env(CLOUD)

    config.require_bigquery()
    assert config.pipeline_service_account == ""


def test_table_ref_is_fully_qualified_when_a_project_is_configured():
    assert Config.from_env(CLOUD).table_ref("orders") == "my-project.olist_raw.orders"


def test_table_ref_omits_the_project_when_it_is_unset():
    # Keeps `--dry-run` output readable instead of printing a dangling dot.
    assert Config.from_env({}).table_ref("orders") == "olist_raw.orders"


def test_source_path_joins_the_data_directory():
    config = Config.from_env({"DATA_DIR": "data/raw"})

    assert config.source_path("olist_orders_dataset.csv") == Path(
        "data/raw/olist_orders_dataset.csv"
    )
