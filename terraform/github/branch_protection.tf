# The rule matches on a branch name pattern, so it can exist before the branch does
# and takes effect the moment main is first pushed.
resource "github_branch_protection" "main" {
  repository_id = github_repository.this.node_id
  pattern       = "main"

  # What is actually required here is that CI passed. There is no required review
  # block: one maintainer reviewing their own pull request is a ceremony, not a check.
  required_status_checks {
    # Require the branch to be up to date with main before it can merge, so the checks
    # that passed ran against the code that will end up on main.
    strict   = true
    contexts = var.required_status_checks
  }

  # Squash merges plus linear history mean main is a straight line and every commit on
  # it corresponds to one change that passed CI.
  required_linear_history = true

  # False on purpose. You are an admin on your own repository, so this is the escape
  # hatch: the rule holds for ordinary work, and you can still push directly when
  # something is genuinely broken. Setting it true with no second maintainer is how
  # people lock themselves out of their own main branch.
  enforce_admins = false

  # A force push would rewrite published history. A deletion would remove the branch
  # everything else points at. These two are not covered by the line above: they apply
  # to everyone with push access, the repository owner included. Measured by being
  # refused: `git push --force-with-lease` to main answers GH006, "Cannot force-push to
  # this branch", with admin rights on the account that owns it. So enforce_admins
  # governs the rules a reviewer would check, and these two govern the branch itself.
  allows_force_pushes = false
  allows_deletions    = false
}
