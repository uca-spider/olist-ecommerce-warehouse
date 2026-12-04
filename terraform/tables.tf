# Terraform owns the tables, the pipeline owns the rows, and both read the same
# exported column definitions. scripts/export_schemas.py writes schemas/*.json and
# tables.json from schemas.py; tests/test_schema_export.py fails when either falls out
# of step with it. So a column is declared in exactly one place.
#
# There is no clustering here. The largest table is a million rows and the rest are
# tens of thousands: at this size a full scan costs less than keeping the data ordered
# would save. Clustering earns its keep at a scale this dataset does not reach.

locals {
  tables = jsondecode(file("${path.module}/tables.json"))

  # The only structural difference among these eleven tables is whether BigQuery
  # partitions them. The reference tables have no date to narrow them by, and the two
  # audit tables are small and read whole.
  partitioned_tables = {
    for name, table in local.tables : name => table
    if table.partition_column != null
  }

  unpartitioned_tables = {
    for name, table in local.tables : name => table
    if table.partition_column == null
  }
}

resource "google_bigquery_table" "partitioned" {
  for_each = local.partitioned_tables

  project    = var.project_id
  dataset_id = google_bigquery_dataset.raw.dataset_id
  table_id   = each.key
  schema     = file("${path.module}/schemas/${each.key}.json")

  # Daily, on a column of the table itself. This is what makes `orders$20171124`
  # addressable, and BigQuery is then the one enforcing that a row written to that
  # partition really does belong to that day.
  time_partitioning {
    type  = "DAY"
    field = each.value.partition_column
  }

  # No expiration is set: the data is a fixed historical period and no partition in it
  # should age out on its own.
  #
  # require_partition_filter is deliberately left off. It is the right default for a
  # table that keeps growing, because it stops a query from scanning the whole history
  # by accident. Here the whole history is around 120 MB, so that protection is worth
  # nothing, while the cost is real: every ad hoc query and every model downstream
  # would have to carry a partition filter.

  # An incompatible schema change would otherwise replace the table and take the
  # loaded rows with it. This turns that into an error instead.
  deletion_protection = true

  labels = {
    source = "olist"
    layer  = each.value.layer
  }
}

resource "google_bigquery_table" "unpartitioned" {
  for_each = local.unpartitioned_tables

  project    = var.project_id
  dataset_id = google_bigquery_dataset.raw.dataset_id
  table_id   = each.key
  schema     = file("${path.module}/schemas/${each.key}.json")

  deletion_protection = true

  labels = {
    source = "olist"
    layer  = each.value.layer
  }
}
