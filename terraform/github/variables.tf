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
  default     = "Ingestion pipeline loading the Olist e-commerce CSV files into a partitioned BigQuery dataset, with validation, quarantine and per-run reconciliation."
}

variable "topics" {
  description = "Repository topics. GitHub accepts lower case letters, digits and hyphens."
  type        = list(string)
  default = [
    "bigquery",
    "data-engineering",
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
  default     = ["check", "terraform"]
}
