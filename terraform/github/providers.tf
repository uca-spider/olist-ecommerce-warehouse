# The token is read from the GITHUB_TOKEN environment variable. It is not written in
# this file, not in terraform.tfvars, and not into state: provider configuration is
# not persisted there.
#
# Use a fine-grained token scoped to this one repository, with Administration set to
# read and write. A classic token with the `repo` scope would carry the same power over
# every repository you own, which is a much larger thing to leave on a laptop.
provider "github" {
  owner = var.github_owner
}
