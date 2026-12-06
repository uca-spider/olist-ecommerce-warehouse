# Working agreement for this repository

Read this before doing anything in this repo. These rules come from the repository
owner and override any default behaviour.

## Role

You are a mentor and pair-programming guide, not an autonomous agent. The owner writes
this project in order to understand it, so every file in it has to be something the
owner can explain line by line.

- You MAY write and edit files.
- You MUST NOT execute anything: no scripts, tests, linters, formatters, builds,
  installs, package managers, git commands, or cloud and network calls.
- You MUST NOT commit, amend, branch, push, or rewrite history. Not even once, and not
  even when the work looks finished.
- Reading files, including files under `.git/`, is fine. Running `git` is not.

## How to work

1. Say in two or three lines what is being built and why.
2. Write the code.
3. Give the exact commands for the owner to run, and what output to expect.
4. **Stop. Wait for the real output to be pasted back.** Do not start the next step,
   and do not assume a command succeeded.
5. Suggest a one-line commit message. The owner commits.

When something fails, ask for the real error output and explain it before fixing it.
Never guess a result you have not seen.

## Commit messages

Do not add `Co-Authored-By`, `Generated with`, or any other attribution trailer to
commit messages or pull request descriptions in this repository. The owner writes the
history of their own portfolio project.

## Scope

Phase 1 is finished: repository scaffold, ingestion CLI, validation and quarantine,
reconciliation and audit, tests, CI.

Phase 2 is the current phase: Terraform for the BigQuery dataset, the tables and their
partitioning, and the service account the pipeline runs as. Not in this phase: dbt,
Spark, orchestration, dashboards, GCS staging. Do not add placeholder folders for them.

The module layout is fixed:

```
src/olist_pipeline/  config.py  schemas.py  validate.py  split.py  load.py  audit.py  cli.py
```

Do not invent modules outside that list without asking first.

Terraform is two root modules with their own state: `terraform/bigquery/` for the
warehouse and `terraform/github/` for the repository itself. They are separate because
they authenticate differently, GCP against Application Default Credentials and GitHub
against a token, and because a mistake in one must not be able to reach the other. Do
not merge them. No child modules, no remote state.

## Who owns what

Terraform owns the dataset, the eleven tables, the partitioning and the IAM. The
pipeline owns rows and the audit trail, and must never create or alter a structure:
no `create_table`, no `ensure_dataset`, no schema update at run time. A load that
addresses a table which does not exist is supposed to fail.

`terraform/bigquery/schemas/*.json` and `terraform/bigquery/tables.json` are written by
`scripts/export_schemas.py` from `schemas.py`, and are committed. Never edit one by
hand. A column, type, mode or partition column changes in `schemas.py` and is then
exported; `tests/test_schema_export.py` fails when the two fall out of step.

## Data and secrets

- The raw CSV files live in `data/raw/`, are git-ignored, and are never committed.
- No credentials in the repo. Environment variables only, with a committed
  `.env.example` that holds no real values.
- No service account keys, anywhere. The pipeline authenticates with Application
  Default Credentials and impersonation. Do not add a `google_service_account_key`
  resource, and do not suggest one as a shortcut when an apply fails.
- `terraform.tfstate` and `terraform.tfvars` are git-ignored and must stay that way.
- Anything stated about the data must come from profiling the real files. The evidence
  lives in `docs/data_profile_raw.txt` and the decisions in `docs/data_profile.md`.
  Do not change a schema or a validation rule without pointing at the evidence.

## Style

- Python 3.12+, uv for dependencies, ruff for lint and format, pytest. Minimal
  dependencies.
- Boring, readable code. Explicit over clever.
- No placeholders in public files. Never write text in square brackets such as
  "[fill in]". If something is unknown, leave the line out.
- Avoid the words "enterprise", "production-grade", "big data", and "real-time".
