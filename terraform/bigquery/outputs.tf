output "dataset_id" {
  description = "The dataset the ingestion CLI loads into."
  value       = google_bigquery_dataset.raw.dataset_id
}

output "dataset_location" {
  description = "Read back from the dataset itself rather than from the variable, so it shows where the data actually went."
  value       = google_bigquery_dataset.raw.location
}

output "partitioned_tables" {
  description = "Tables BigQuery partitions by day, and the column each one is partitioned on."
  # A direct traversal rather than one(table.time_partitioning).field. That form hands
  # the whole block to a function, which counts as reading every attribute in it,
  # including a deprecated one this configuration never sets.
  value = {
    for name, table in google_bigquery_table.partitioned :
    name => table.time_partitioning[0].field
  }
}

output "unpartitioned_tables" {
  description = "Tables written whole: the five reference tables and the two audit tables."
  value       = sort(keys(google_bigquery_table.unpartitioned))
}

output "staging_dataset_id" {
  description = "The dataset dbt builds its staging models in."
  value       = google_bigquery_dataset.staging.dataset_id
}

output "marts_dataset_id" {
  description = "The dataset dbt builds its marts in."
  value       = google_bigquery_dataset.marts.dataset_id
}

output "pipeline_service_account" {
  description = "The account olist load should run as."
  value       = google_service_account.pipeline.email
}

output "transform_service_account" {
  description = "The account dbt should run as. dbt-bigquery impersonates it through impersonate_service_account in its profile, which is the arrangement the pipeline already uses, so Application Default Credentials stay an ordinary user login."
  value       = google_service_account.transform.email
}

# Printed rather than documented, so the command carries the real account id and
# cannot drift from it. This is the other way to impersonate: it writes the account
# into the ADC file instead of reading it from PIPELINE_SERVICE_ACCOUNT, which leaves
# the identity somewhere no shell prompt reveals. Kept because it is what works when
# the account must be impersonated by something that is not this pipeline, bq included.
output "impersonation_login" {
  description = "Authenticate as the pipeline account for tools that read ADC directly. Requires being listed in var.impersonators."
  value = join(" ", [
    "gcloud auth application-default login",
    "--impersonate-service-account=${google_service_account.pipeline.email}",
  ])
}

# The two phases meet here: these are the values phase 1 reads from the
# environment, taken from the infrastructure that was just created rather than
# typed twice.
output "env_file" {
  description = "Lines to copy into .env after an apply."
  value       = <<-EOT
    GCP_PROJECT_ID=${var.project_id}
    BQ_LOCATION=${google_bigquery_dataset.raw.location}
    RAW_DATASET=${google_bigquery_dataset.raw.dataset_id}
    PIPELINE_SERVICE_ACCOUNT=${google_service_account.pipeline.email}
  EOT
}
