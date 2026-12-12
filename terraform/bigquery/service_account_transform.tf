# The identity `dbt run` uses. A second account rather than more rights on the first,
# because the two do opposite things: the pipeline writes olist_raw and never needs to
# read it, dbt reads olist_raw and must never write to it. One account holding both
# sets of rights would leave that line resting on the models being correct. Split in
# two, it rests on IAM, and a model with a typo in it cannot reach the loaded data.
#
# No key here either, for the reasons given at the top of service_account.tf.
resource "google_service_account" "transform" {
  project      = var.project_id
  account_id   = var.transform_service_account
  display_name = "Olist dbt transform"
  description  = "Runs dbt. Reads olist_raw, builds olist_staging and olist_marts."

  depends_on = [google_project_service.iam]
}

# Read on the raw dataset, and read is the whole of it. dataViewer carries
# tables.get, tables.getData and tables.list, which is what a SELECT needs, and
# carries nothing that writes. This is what turns "dbt never writes to olist_raw"
# from a rule in a document into a property of the project.
resource "google_bigquery_dataset_iam_member" "transform_reads_raw" {
  project    = var.project_id
  dataset_id = google_bigquery_dataset.raw.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.transform.email}"
}

# dataEditor on the two datasets dbt owns, and here the wide role is the correct one.
# The pipeline was given a hand written custom role because tables.create and
# tables.delete would have let it destroy structures Terraform owns. Nothing in
# olist_staging or olist_marts is owned that way: dbt creates every table and view in
# them and drops and rebuilds them on each run. The permissions the pipeline was
# refused are, here, the work itself.
#
# What dataEditor on a dataset does not carry is datasets.create. That omission is the
# one that keeps dbt from inventing a dataset, and it is why the two above are declared
# in dataset.tf.
resource "google_bigquery_dataset_iam_member" "transform_writes_models" {
  for_each = {
    staging = google_bigquery_dataset.staging.dataset_id
    marts   = google_bigquery_dataset.marts.dataset_id
  }

  project    = var.project_id
  dataset_id = each.value
  role       = "roles/bigquery.dataEditor"
  member     = "serviceAccount:${google_service_account.transform.email}"
}

# A query is a job, and a job is created against the project rather than a dataset, so
# this grant cannot be narrowed the way the two above are. Same role and same _member
# form as the pipeline's; service_account.tf explains why _binding and _policy are not
# used in a project that holds anything else.
resource "google_project_iam_member" "transform_runs_jobs" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.transform.email}"

  depends_on = [google_project_service.cloudresourcemanager]
}

# The people who may run the pipeline may also run dbt. One variable rather than two
# because there is one person here, and a second list would be a copy of the first that
# eventually disagrees with it. Separating them is a one line change on the day the two
# jobs belong to different hands.
resource "google_service_account_iam_member" "transform_impersonators" {
  for_each = toset(var.impersonators)

  service_account_id = google_service_account.transform.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = each.value
}
