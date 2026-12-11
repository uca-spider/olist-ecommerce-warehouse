# The token is read from the GITHUB_TOKEN environment variable. It is not written in
# this file, not in terraform.tfvars, and not into state: provider configuration is
# not persisted there.
#
# The measured scope set for a classic token is `repo` and `read:org`. With `repo` alone
# the repository is created and its options are set, and then branch protection is
# refused: GitHub answers that the `id` field requires one of `read:org` or
# `read:discussion`. That rule is read back through GraphQL, and the actors in its push
# and review allowances can be teams or organizations, so the query asks for ids of a
# kind that scope governs. It asks because of the shape of the query, not because this
# repository belongs to an organization, so on a personal account the scope buys nothing
# and is still required.
#
# That is wide power over every repository the owner has, which is why the token is
# issued for one apply and revoked afterwards rather than left on a laptop. A
# fine-grained token with Administration read and write is narrower where it works, but
# creating a repository is an account level action and a single-repository scope may not
# cover it.
provider "github" {
  owner = var.github_owner
}
