# Same reasoning as the warehouse module: regexall rather than can(regex(...)), so a
# broken pattern fails as the error it is instead of being reported as a bad value.

variable "github_owner" {
  description = "The user or organisation that owns the repository. Kept out of the committed files, like the GCP project id."
  type        = string

  validation {
    condition = (
      length(regexall("^[A-Za-z0-9][A-Za-z0-9-]*$", var.github_owner)) > 0
      && length(var.github_owner) <= 39
    )
    error_message = "A GitHub owner is up to 39 characters of letters, digits and hyphens, and does not start with a hyphen."
  }
}

variable "repository_name" {
  description = "The repository name on GitHub."
  type        = string
  default     = "olist-ecommerce-warehouse"
}

variable "repository_description" {
  description = "The one line description GitHub shows under the repository name."
  type        = string
  default     = "Olist e-commerce warehouse on BigQuery: an ingestion CLI with validation, quarantine and per-run reconciliation, Terraform for the datasets and the IAM, and a dbt star schema over the loaded history."
}

variable "topics" {
  description = "Repository topics. GitHub accepts lower case letters, digits and hyphens."
  type        = list(string)
  default = [
    "bigquery",
    "data-engineering",
    "dbt",
    "gcp",
    "python",
    "terraform",
  ]

  validation {
    condition = alltrue([
      for topic in var.topics : length(regexall("^[a-z0-9][a-z0-9-]*$", topic)) > 0
    ])
    error_message = "A topic is lower case letters, digits and hyphens, and does not start with a hyphen."
  }
}

variable "required_status_checks" {
  description = "Checks that must pass before main accepts a merge. These are the job ids in .github/workflows/ci.yml: a name that never reports leaves a pull request waiting for a check that will not arrive."
  type        = list(string)

  # The order these three were added in matters and cannot be reversed. A job has to be
  # merged to main and seen reporting before its id is required here, because a required
  # check that never arrives blocks every pull request, including the one that would
  # remove it. `dbt` was added to ci.yml, merged, and observed green on a pull request
  # before it was named here.
  default = ["check", "dbt", "terraform"]
}
