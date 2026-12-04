output "dataset_id" {
  description = "The dataset the ingestion CLI loads into."
  value       = google_bigquery_dataset.raw.dataset_id
}

output "dataset_location" {
  description = "Read back from the dataset itself rather than from the variable, so it shows where the data actually went."
  value       = google_bigquery_dataset.raw.location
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
  EOT
}
