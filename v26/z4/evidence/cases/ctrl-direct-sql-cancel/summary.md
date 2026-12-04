# CTRL-DIRECT-SQL-CANCEL formal result

state: `pass`
observed outcome: `controlled-error`

both direct-SQL timeout and pg_cancel controls returned SQLSTATE 57014 with clean residue; artifact labels the SQL-entry-only limitation

This file is a concise index only; `result.json`, `postgres.log` where applicable, `artifacts/harness-evidence.json`, and raw JSONL artifacts are authoritative.
