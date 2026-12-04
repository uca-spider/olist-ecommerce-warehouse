variable "project_id" {
  description = "The GCP project that owns the dataset. It must already exist and have billing enabled; this configuration does not create it."
  type        = string

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "A project id is 6 to 30 characters of lower case letters, digits and hyphens, and starts with a letter."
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

variable "raw_dataset" {
  description = "The dataset the ingestion CLI loads into. Must match RAW_DATASET in .env."
  type        = string
  default     = "olist_raw"

  validation {
    condition     = can(regex("^[a-zA-Z0-9_]{1,1024}$", var.raw_dataset))
    error_message = "A dataset id holds only letters, digits and underscores."
  }
}
