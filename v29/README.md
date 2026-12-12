# V29 G1 skeleton

This package is the G1 independent skeleton described by `docs/plans/v29-g1-implementation-plan-2026-12-12.md`. It provides contracts, seam/evidence/path checks, the migration orchestrator, and a non-connecting CLI doctor. It is not a completed G1 gate by itself.

## Evidence limits

- `vectors.pass` remains `0`. Doctor, import checks, fixture slices, static checks, and migration checks are checks only; they are not vector passes.
- A G1 coverage document uses `vector_execution: "not_run"` and the honest verdict `checks_recorded` when every blocking check passes. `complete` is not a valid G1 coverage verdict because vector closure is not being claimed.
- A green §11 aggregate means only that the skeleton command set is eligible for `docs/reviews/v29-g1-conformance.md`. It does **not** mean that the G1 gate passed, that contract vectors executed, that G2-G8 ran, or that deviations D2 or D4-D10 are closed.
- Public evidence may contain statuses, counts, and hashes. It must not contain DSNs, passwords, ports, socket paths, data-directory paths, provider keys, Authorization values, prompts, model content, reasoning, or key material.

## Doctor

Run from the repository root:

```bash
uv run --frozen python -m v29.cli doctor
```

`doctor` is gateless and non-connecting. It validates that `v29`, `v29.cli`, and `v29.migrations` import, that the frozen G0 baseline and companion digests match, and that the inspected process environment contains no PostgreSQL DSN or provider credential. It does not connect to PostgreSQL, create a scratch cluster, apply SQL, write receipts, or count a vector pass.

Doctor exits `0` only when imports, the freeze baseline, and the environment are clean. It exits `1` when an import fails, a freeze digest drifts, any `PG*` variable or PostgreSQL DSN is present, or a provider credential is present. Doctor prints variable names, never secret values.

Before running doctor or the aggregate, unset `DATABASE_URL`, every `PG*` variable, and provider credentials without printing their values. One Bash pattern is:

```bash
while IFS= read -r name; do
  case "$name" in
    DATABASE_URL|PG*|POSTGRES_DSN|POSTGRES_URL|POSTGRESQL_DSN|POSTGRESQL_URL|*_POSTGRES_DSN|*_POSTGRES_URL|*_POSTGRESQL_DSN|*_POSTGRESQL_URL|*_DATABASE_URL|API_KEY|AUTHORIZATION|BEARER_TOKEN|TOKEN|STEPFUN_CODING_PLAN_API|*_API_KEY|*_API_SECRET|*_AUTH_TOKEN|*_ACCESS_TOKEN|*_REFRESH_TOKEN|*_ID_TOKEN|*_TOKEN|*_CLIENT_SECRET|*_SECRET|*_SECRET_KEY|*_PASSWORD|*_PRIVATE_KEY|*_CREDENTIAL|*_CREDENTIALS|*_AUTHORIZATION)
      unset "$name" ;;
  esac
done < <(compgen -e)
```

## §11 acceptance commands

Run from the repository root after G1 code exists. The freeze-baseline precondition is:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py
```

The install/import/doctor commands are:

```bash
uv sync --frozen
uv run --frozen python -c "import v29, v29.cli, v29.migrations"
uv run --frozen python -m v29.cli doctor
```

The no-network static/fixture test entry points are:

```bash
uv run --frozen python v29/tests/test_seam.py
uv run --frozen python v29/tests/test_session.py
uv run --frozen python v29/tests/test_v25_port_conformance.py
uv run --frozen python v29/tests/test_evidence_store.py
uv run --frozen python v29/tests/test_artifact_paths.py
```

`uv run --frozen python v29/tests/test_contracts.py` first performs the contract/receipt/coverage static checks and then enters migration acceptance. `uv run --frozen python -m v29.migrations accept` is the only public apply entry. Do not substitute another runner, flag, environment switch, or database driver.

The full §11 aggregate is:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py \
&& uv run --frozen python -m v29.cli doctor \
&& uv run --frozen python v29/tests/test_contracts.py \
&& uv run --frozen python v29/tests/test_seam.py \
&& uv run --frozen python v29/tests/test_session.py \
&& uv run --frozen python v29/tests/test_v25_port_conformance.py \
&& uv run --frozen python v29/tests/test_evidence_store.py \
&& uv run --frozen python v29/tests/test_artifact_paths.py \
&& uv run --frozen python -m v29.migrations accept
```

In §11 acceptance semantics, exit `0` is the command-specific pass, exit `1` is `fail_red` or a static failure, and exit `2` is `not_run` because PostgreSQL 18 is unavailable or has the wrong major version. Exit `2` leaves the live half `not_run` and blocks green closeout; a static failure is exit `1`, not exit `2`.

The migration acceptance runner uses a private scratch PostgreSQL 18 cluster. Scratch data directories are runtime output, are not committed, and are destroyed after receipt writing and verified shutdown. Receipt and coverage files under `v29/.scratch/receipts/` are private mode-`0600` evidence and remain untracked.
