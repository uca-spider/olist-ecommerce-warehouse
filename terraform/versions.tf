terraform {
  # Anything from 1.6 onwards runs this configuration. The floor exists so that
  # a much older Terraform fails loudly instead of behaving differently.
  required_version = ">= 1.6.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }

  # The state file sits next to this one. One person, one laptop, no locking
  # needed. Moving it to a GCS bucket is a later change, and the only thing it
  # would alter is this block.
  backend "local" {
    path = "terraform.tfstate"
  }
}
