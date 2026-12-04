# A project created through the Console already has the BigQuery API enabled, so
# the first apply usually adopts this rather than changing anything. Declaring
# it is still worth the four lines: it states the dependency, and an apply into
# a project that does not have it enables it instead of failing with a
# permission error that does not mention the API.
resource "google_project_service" "bigquery" {
  project = var.project_id
  service = "bigquery.googleapis.com"

  # Leaving the API enabled on destroy is deliberate. Disabling it would reach
  # outside what this configuration owns and break anything else in the project
  # that uses BigQuery.
  disable_on_destroy = false
}
