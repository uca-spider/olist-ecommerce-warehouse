# Credentials come from Application Default Credentials, created once with
# `gcloud auth application-default login`. No key file is read here, and no key
# is stored in this repository.
#
# No region or zone is set: BigQuery datasets take their own location, and
# nothing else in this configuration needs a default.
provider "google" {
  project = var.project_id
}
