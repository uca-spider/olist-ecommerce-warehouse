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

# dbt builds into these two and nowhere else. They are created here rather than by dbt
# for the same reason the eleven raw tables are: something that can create the place it
# writes to can also write to a place nobody meant to exist. dbt-bigquery does create a
# missing dataset when it is allowed to, so the grant in service_account_transform.tf
# withholds that, and a model pointed at an undeclared dataset fails.
resource "google_bigquery_dataset" "staging" {
  project     = var.project_id
  dataset_id  = var.staging_dataset
  location    = var.bq_location
  description = "dbt staging models over olist_raw: one model per raw table, columns renamed and types settled, no joins."

  # The opposite choice from the raw dataset above, and for a reason rather than for
  # convenience. Everything in here is derived, and `dbt run` rebuilds all of it from
  # olist_raw. Refusing to destroy it would protect nothing that cannot be regenerated,
  # while making `terraform destroy` impossible until dbt's tables were deleted by hand,
  # because Terraform does not know they exist.
  delete_contents_on_destroy = true

  labels = {
    source = "olist"
    layer  = "staging"
  }

  depends_on = [google_project_service.bigquery]
}

resource "google_bigquery_dataset" "marts" {
  project     = var.project_id
  dataset_id  = var.marts_dataset
  location    = var.bq_location
  description = "dbt marts: the models meant to be queried. Built from the staging models, never from the raw tables directly."

  delete_contents_on_destroy = true

  labels = {
    source = "olist"
    layer  = "marts"
  }

  depends_on = [google_project_service.bigquery]
}
