output "repository_url" {
  description = "The repository on github.com."
  value       = github_repository.this.html_url
}

# Two outputs rather than one map holding both. A map cannot be read with
# `output -raw`, and these exist precisely so a remote can be added without anyone
# retyping a URL.
output "ssh_clone_url" {
  description = "Use this if you authenticate to GitHub with an SSH key."
  value       = github_repository.this.ssh_clone_url
}

output "https_clone_url" {
  description = "Use this if you authenticate to GitHub over HTTPS."
  value       = github_repository.this.http_clone_url
}
