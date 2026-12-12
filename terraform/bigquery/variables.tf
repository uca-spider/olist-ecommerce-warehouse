# These checks use regexall rather than the more common can(regex(...)). The
# difference matters: can() swallows a broken pattern and reports it as a bad
# value, so a typo in the regex becomes a false accusation against the input.
# regexall returns an empty list when nothing matches, so a pattern that cannot
# compile fails as the error it is. Lengths are checked with length(), because
# RE2 refuses a repeat count above 1000.

variable "project_id" {
  description = "The GCP project that owns the dataset. It must already exist and have billing enabled; this configuration does not create it."
  type        = string

  validation {
    condition = (
      length(regexall("^[a-z][a-z0-9-]*[a-z0-9]$", var.project_id)) > 0
      && length(var.project_id) >= 6
      && length(var.project_id) <= 30
    )
    error_message = "A project id is 6 to 30 characters of lower case letters, digits and hyphens, starts with a letter and does not end with a hyphen."
  }
}

variable "bq_location" {
  description = "Where the dataset is stored, for example asia-southeast2 or US. Fixed when the dataset is created and not changeable afterwards, so there is no default: state it deliberately."
  type        = string

  validation {
    condition     = length(var.bq_location) > 0
    error_message = "Set bq_location in terraform.tfvars. A dataset cannot be moved after it is created."
  }
}

variable "pipeline_service_account" {
  description = "The account id the pipeline runs as, without the project suffix."
  type        = string
  default     = "olist-ingestion"

  validation {
    condition = (
      length(regexall("^[a-z][a-z0-9-]*[a-z0-9]$", var.pipeline_service_account)) > 0
      && length(var.pipeline_service_account) >= 6
      && length(var.pipeline_service_account) <= 30
    )
    error_message = "A service account id is 6 to 30 characters of lower case letters, digits and hyphens, and starts with a letter."
  }
}

variable "impersonators" {
  description = "Principals allowed to run the pipeline as its service account without a key, for example [\"user:someone@example.com\"]. Empty grants nobody that, and no key is created either way."
  type        = list(string)
  default     = []

  validation {
    condition = alltrue([
      for principal in var.impersonators :
      length(regexall("^(user|group|serviceAccount):[^@]+@[^@]+$", principal)) > 0
    ])
    error_message = "Prefix each principal with its type: user:, group: or serviceAccount:."
  }
}

variable "raw_dataset" {
  description = "The dataset the ingestion CLI loads into. Must match RAW_DATASET in .env."
  type        = string
  default     = "olist_raw"

  validation {
    condition = (
      length(regexall("^[a-zA-Z0-9_]+$", var.raw_dataset)) > 0
      && length(var.raw_dataset) <= 1024
    )
    error_message = "A dataset id holds only letters, digits and underscores, and is at most 1024 characters."
  }
}

variable "staging_dataset" {
  description = "The dataset dbt builds its staging models in. Must match the schema in dbt's profile."
  type        = string
  default     = "olist_staging"

  validation {
    condition = (
      length(regexall("^[a-zA-Z0-9_]+$", var.staging_dataset)) > 0
      && length(var.staging_dataset) <= 1024
    )
    error_message = "A dataset id holds only letters, digits and underscores, and is at most 1024 characters."
  }
}

variable "marts_dataset" {
  description = "The dataset dbt builds its marts in. Must match the schema in dbt's profile."
  type        = string
  default     = "olist_marts"

  validation {
    condition = (
      length(regexall("^[a-zA-Z0-9_]+$", var.marts_dataset)) > 0
      && length(var.marts_dataset) <= 1024
    )
    error_message = "A dataset id holds only letters, digits and underscores, and is at most 1024 characters."
  }
}

variable "transform_service_account" {
  description = "The account id dbt runs as, without the project suffix."
  type        = string
  default     = "olist-transform"

  validation {
    condition = (
      length(regexall("^[a-z][a-z0-9-]*[a-z0-9]$", var.transform_service_account)) > 0
      && length(var.transform_service_account) >= 6
      && length(var.transform_service_account) <= 30
    )
    error_message = "A service account id is 6 to 30 characters of lower case letters, digits and hyphens, and starts with a letter."
  }
}
