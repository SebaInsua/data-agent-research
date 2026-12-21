# agent/scripts

Small utilities that are run by hand, not imported by the application.

Run them from the `agent/` directory with the project virtualenv:

```
cd agent
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe scripts/<name>.py
```

They read `DATABASE_URL` from `agent/.env` via `python-dotenv`. No credentials
are stored in this directory.

## run_isolated_tests.py

Runs the test suite against the isolated test database.

## Measurement scripts

The research pipeline is measured, not guessed. These read `research_executions`
and compare stored runs. They exist because a prior feature was built, measured
and then reverted: the hypothesis was falsified by measurement, and only the
numbers showed it. Keep measuring before adding sources.

| Script | What it reports | Arguments |
|---|---|---|
| `compare_runs.py` | Side-by-side comparison of stored executions: evidence count, domains, candidates, geographic tags | none |
| `get_e2e_metrics.py` | Evidence, domain diversity and confidence split for one execution | optional execution id |
| `geo_attribution.py` | Whether geographic tags reflect the retrieved snippet text, per execution | optional execution id, geography |

The execution-id defaults reproduce the runs recorded in `odd/tasks/*.md`, so a
recorded measurement can be re-read without passing arguments.

**Note on the executions table**: there is no `status` column. The column is
`state`, and terminal values are `succeeded`, `failed`, `cancelled`, `expired`
and `tombstoned`.