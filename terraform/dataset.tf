resource "google_bigquery_dataset" "raw" {
  project     = var.project_id
  dataset_id  = var.raw_dataset
  location    = var.bq_location
  description = "Raw Olist CSV files, loaded one day at a time by the olist CLI. Tables are defined here, not by the loader."

  # `terraform destroy` refuses while the dataset still holds tables Terraform
  # does not know about. Deleting loaded data should be a decision, not a side
  # effect of tearing down infrastructure.
  delete_contents_on_destroy = false

  labels = {
    source = "olist"
    layer  = "raw"
  }

  depends_on = [google_project_service.bigquery]
}
