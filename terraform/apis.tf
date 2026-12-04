# A project created through the Console already has these enabled, so the first apply
# usually adopts them rather than changing anything. Declaring them is still worth the
# lines: it states the dependency, and an apply into a project that does not have them
# enables them instead of failing with a permission error that never mentions an API.
#
# disable_on_destroy is false everywhere here on purpose. Disabling an API would reach
# outside what this configuration owns and break anything else in the project using it.

resource "google_project_service" "bigquery" {
  project            = var.project_id
  service            = "bigquery.googleapis.com"
  disable_on_destroy = false
}

# Creating the service account goes through this one.
resource "google_project_service" "iam" {
  project            = var.project_id
  service            = "iam.googleapis.com"
  disable_on_destroy = false
}

# Setting IAM on the project itself goes through this one.
resource "google_project_service" "cloudresourcemanager" {
  project            = var.project_id
  service            = "cloudresourcemanager.googleapis.com"
  disable_on_destroy = false
}
