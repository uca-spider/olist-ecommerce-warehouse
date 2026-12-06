resource "github_repository" "this" {
  name        = var.repository_name
  description = var.repository_description
  topics      = var.topics

  # Public. Branch protection on a private repository needs a paid plan, and a
  # portfolio nobody can open is not a portfolio.
  visibility = "public"

  # The history already exists on the laptop. auto_init would put a commit of GitHub's
  # own in front of it, which then has to be merged or discarded.
  auto_init = false

  has_issues   = true
  has_projects = false
  has_wiki     = false

  # One way to merge, so the history stays readable: a pull request becomes a single
  # commit on main. Combined with required_linear_history below, that means main is a
  # straight line of commits and `git log` on it is the list of changes.
  allow_merge_commit = false
  allow_squash_merge = true
  allow_rebase_merge = false

  delete_branch_on_merge = true

  # Without this, `terraform destroy` deletes the repository and everything in it,
  # including issues and history, with no undo. Archiving is reversible.
  archive_on_destroy = true
}

# A repository argument until the provider deprecated it in favour of this resource.
resource "github_repository_vulnerability_alerts" "this" {
  repository = github_repository.this.name
  enabled    = true
}

# The branch a visitor lands on, declared rather than left to chance: without this it
# is whichever branch happens to be pushed first. This one needs the branch to already
# exist on GitHub, so it is the resource that can only be applied after the first push.
resource "github_branch_default" "main" {
  repository = github_repository.this.name
  branch     = "main"
}
