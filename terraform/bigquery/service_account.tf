# The identity `olist load` runs as. No key is created for it anywhere in this
# configuration, and none should be: a service account key is a credential with no
# expiry that can be copied out of a laptop or a log. What exists instead is the
# token creator grant at the bottom of this file, which lets a named human mint a
# short lived token for this account. A project with no keys has no keys to leak.
resource "google_service_account" "pipeline" {
  project      = var.project_id
  account_id   = var.pipeline_service_account
  display_name = "Olist ingestion pipeline"
  description  = "Runs olist load. May replace rows in the raw dataset and do nothing else."

  depends_on = [google_project_service.iam]
}

# roles/bigquery.dataEditor is the obvious choice here, and it is too wide: it carries
# bigquery.tables.create and bigquery.tables.delete, so the pipeline would be able to
# drop the tables Terraform owns and recreate them in a different shape. The whole
# point of Terraform owning the tables is that nothing else can.
#
# This list is empirical, not reasoned, and it grew twice. It began as three
# permissions, and each time a load was refused BigQuery named what was missing:
# bigquery.tables.create, which a load job asks for even when the destination table
# already exists, and then bigquery.tables.update on the partition being written.
#
# So the claim here is narrower than the one it started with. The pipeline can change a
# table's schema. What it cannot do is delete a table, and that is the restriction worth
# keeping: Terraform owns these eleven tables, and nothing the pipeline does can take
# one away.
#
# roles/bigquery.dataEditor would also work. It carries far more than this, including
# bigquery.tables.delete and every permission over models and routines. These five are
# what a load job was observed to use.
resource "google_project_iam_custom_role" "row_writer" {
  project     = var.project_id
  role_id     = "olistRowWriter"
  title       = "Olist row writer"
  description = "Load rows into the tables of one dataset. Cannot delete a table."

  permissions = [
    "bigquery.tables.create",
    "bigquery.tables.get",
    "bigquery.tables.getData",
    "bigquery.tables.update",
    "bigquery.tables.updateData",
  ]
}

# Granted on the dataset, not the project, so the account has standing on these eleven
# tables and on nothing else that project ever holds.
resource "google_bigquery_dataset_iam_member" "pipeline_writes_rows" {
  project    = var.project_id
  dataset_id = google_bigquery_dataset.raw.dataset_id
  role       = google_project_iam_custom_role.row_writer.id
  member     = "serviceAccount:${google_service_account.pipeline.email}"
}

# A BigQuery job is created against the project, not against a dataset, so this grant
# cannot be narrowed the way the one above is. jobUser is already close to minimal: it
# permits starting a job and says nothing about data.
#
# The resource type matters more than the role here. This _member form adds one member
# to one role and leaves the rest of the policy untouched. The _binding form would
# take over that role entirely, dropping every other member of it. The _policy form
# would take over the project's whole IAM policy and delete every grant it does not
# list, including your own. Only the _member form is safe in a project that anything
# else lives in.
resource "google_project_iam_member" "pipeline_runs_jobs" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = "serviceAccount:${google_service_account.pipeline.email}"

  depends_on = [google_project_service.cloudresourcemanager]
}

# Who may run the pipeline as this account. Each principal listed can mint a short
# lived token for it, which is how a load runs from a laptop with no key file in
# existence. An empty list means nobody can, and the account is then only reachable
# from something that already has its identity, such as Cloud Run.
resource "google_service_account_iam_member" "impersonators" {
  for_each = toset(var.impersonators)

  service_account_id = google_service_account.pipeline.name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = each.value
}
