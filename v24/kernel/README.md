# v24 kernel boundary — M1 runtime ports

Status: **M1 implemented (2026-12-08); acceptance evidence is the current 38-command M4 receipt recorded in the conformance matrix.** This package is the migration-control plane for the V24 kernel boundary refactor. It is not a new runtime and it does not implement V27.

## Current files

- `contracts.py` — transport-neutral type declarations only. It contains no database connection/cursor import, no raw SQL execution, no adapter behavior, and no runtime ownership transfer. M1 adds the shared value types re-exported by `v24.session.models`; the kernel still has no reverse dependency on `v24.session`.
- `commands.py` — `HostCommandAdapter`, the typed run-level command port for `start`, `cancel`, `steer`, and `respond`. Session-aware commands remain M2.
- `queries.py` — `HostQueryAdapter`, the closed read-only port over poll/wait and the nine host readers. Debt exceptions are unknown (`None`), never a false “debt cleared”.
- `recovery.py` — `HostRecoveryAdapter` over the existing bounded recovery surface. `recoverable_effects(scope, limit)` intentionally has no keyset cursor in M1.
- `driver.py` — `KernelDriverAdapter`, preserving the owner-thread phase fence, in-flight model-dispatch ledger, exact replay/stale/contradictory completion behavior, journal-debt retention, bounded observation, and same-process-only dispatch capability.
- `settlement.py` — the closed completion sub-contract: original same-process identity, current worker fence/epoch, exact outcome fingerprint, receipt replay, and consumed-before-finish semantics.
- `bindings.py` — typed M2 session-binding contract placeholder only. It has no SQL implementation and fails closed if used before the M2 schema exists.
- `inventory.py` — read-only static inventory builder. It parses Python AST/SQL text, hashes files, and reads Git metadata; it opens no database, network socket, provider connection, or runtime resource.
- `test_m0_inventory.py` — authoritative baseline inventory gate, now including the intentional M1 HostDB typed-control surface while keeping SQL frozen/hash/no-M2-schema assertions intact.
- `test_m1_contracts.py` — immutable/deep-copy/closed-vocabulary/same-process-capability gate.
- `test_m1_driver.py` — owner-fence, completion replay, stale/contradictory completion, crash-debt, unknown-debt, maintenance-only step, and external-I/O isolation gate.
- `test_m1_hostdb_surface.py` — private-database HostDB role/EXECUTE/validator gate.
- `README.md` — this maintained milestone record.

## M1 behavior-preserving seam

M1 is a Python-only extraction. SQL remains the sole authority for canonicalization, permissions, replay, run/effect semantics, and receipts. No `v24/sql/*.sql` file, `v24/load.py`, loader order, catalog fingerprint, SQL hash/provenance baseline, or session schema changed; `48_session.sql`, `session_bindings`, and `session_commands` remain absent.

`HostDB` now exposes explicit audited methods for the existing fixed RPC surface (`start`, `cancel`, `steer`, `respond`, `poll`, `wait_check`, scope/install/fiber/dispose control, and bounded `recoverable_effects`). Its `_ALLOWED_SQL_FUNCTIONS` validator is live in the transport executor: arbitrary SQL and raw table access fail before execution. Product commands are issued only on the control connection; claim/settle remain the only worker write operations on the service connection. The legacy private `_rpc` spellings in `v24/ui/control.py` are a closed compatibility shim: with a production `HostDB` they dispatch to typed methods, and arbitrary SQL or service-role product commands are rejected.

`AgentRuntimeBackend` is now a compatibility shell over `KernelDriverAdapter` while retaining all public S0/session methods. Completion is fenced before any journal write; exact duplicate outcomes replay without side effects, contradictory completions raise `HostContractError`, stale owner/epoch tokens are rejected, and once consumed even a fatal finish/crash path cannot retry finish. Unknown journal/debt reads remain `None`, never `False`.

## Gates

Independent kernel gates:

```bash
uv run python v24/kernel/test_m0_inventory.py
uv run python v24/kernel/test_m1_contracts.py
uv run python v24/kernel/test_m1_driver.py
uv run python v24/kernel/test_m1_hostdb_surface.py
```

Authoritative gate (must be run complete; `--only` is never acceptance evidence):

```bash
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m1-checks
```

M0 historical execution remains: full M4 runner exit 0, 35/35 commands, receipt SHA256 `412e2fb8f093fb15f72dca8fffd651680b5e21c79c331cb99dad3ce205101b07`. M1 execution: full M4 runner exit 0, 38/38 commands, no `[SKIP]`, no source drift; receipt SHA256 `58926225c336f4f868aa2f9b16760c1c5aa95406c63dbed8bb73b74d72c3d510`. The three M1 independent gates each exit 0.

## Boundaries and non-claims

- M1 did not add a cross-process dispatch protocol. Dispatch tokens remain same-process capabilities containing live callables; pickle/JSON serialization is not a supported or portable representation.
- `recoverable_effects` still uses `(scope, limit)`. Because SQL has no M2 keyset cursor, a full bounded page reports `has_more=None`; cursor pagination and candidate/fence replay are M2 work. This timing deviation is recorded in the deviation ledger, not silently claimed complete.
- `bindings.py` is a type contract and fail-closed placeholder only. It does not use `sessions.json`, SQL, or network resources and does not implement M2 session resolution/import.
- Legacy UI composition and direct runtime calls are still the M0 inventoried coupling; M1 does not migrate consumers beyond the HostDB/backend seam.
- The worktree may contain unrelated dirty files. The inventory reports dirty state but does not fail solely because unrelated user work exists.

## Maintenance rule

Every later kernel milestone must keep this inventory current and green. Any added production backend call path, `sessions.json` write path, SQL public surface change, frozen provenance/count location, HostDB RPC method, or kernel source file must be reflected deliberately; silent omission is a failed gate, not a documentation issue.
