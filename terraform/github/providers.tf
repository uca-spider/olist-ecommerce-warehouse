# The token is read from the GITHUB_TOKEN environment variable. It is not written in
# this file, not in terraform.tfvars, and not into state: provider configuration is
# not persisted there.
#
# Prefer a fine-grained token with Administration read and write, scoped as narrowly as
# the work allows. Creating the repository is an account level action and may need more
# than a single-repository scope; everything after it does not. A classic token with the
# `repo` scope carries the same power over every repository you own, so if one is needed
# for the first apply, revoke it afterwards rather than leaving it on a laptop.
provider "github" {
  owner = var.github_owner
}
