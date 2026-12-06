terraform {
  # Same floor as the warehouse module, and CI runs both on it.
  required_version = ">= 1.6.0"

  required_providers {
    github = {
      source  = "integrations/github"
      version = "~> 6.0"
    }
  }

  # Its own state file, separate from the warehouse's. That separation is the point of
  # this being a second root module: a change here needs no Google credentials, a
  # change there needs no GitHub token, and a destroy in one cannot reach the other.
  backend "local" {
    path = "terraform.tfstate"
  }
}
