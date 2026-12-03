"""A BigQuery client that records what it was asked to do instead of doing it.

The real one is `bigquery.Client`. Every test in this suite runs against this, which
is what keeps the suite free of credentials and of the network.

The loader streams newline delimited JSON into a temporary file and hands that file
over, so this fake reads the rows back out of it. That means the tests assert on what
BigQuery would actually have received, not on what the planner held.
"""

import json


class FakeLoadJob:
    def __init__(self, rows, output_rows=None):
        self.rows = rows
        self.output_rows = len(rows) if output_rows is None else output_rows
        self.waited = False

    def result(self):
        self.waited = True
        return self


class FakeClient:
    """Records every load job. `writes_fewer_rows` makes BigQuery disagree."""

    def __init__(self, writes_fewer_rows=0):
        self.loads = []
        self.jobs = []
        self.writes_fewer_rows = writes_fewer_rows

    def load_table_from_file(self, file_obj, destination, job_config=None):
        payload = file_obj.read().decode("utf-8")
        rows = [json.loads(line) for line in payload.splitlines() if line]
        self.loads.append((rows, destination, job_config))
        job = FakeLoadJob(rows, output_rows=max(len(rows) - self.writes_fewer_rows, 0))
        self.jobs.append(job)
        return job

    # --- what the tests ask it afterwards -----------------------------------------

    def rows_sent_to(self, destination):
        """Every row sent to one destination, across all the jobs that wrote it."""
        return [row for rows, dest, _ in self.loads if dest == destination for row in rows]

    def destinations(self):
        return [dest for _, dest, _ in self.loads]

    def dispositions(self):
        return [config.write_disposition for _, _, config in self.loads]
