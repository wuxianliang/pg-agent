# v24 kernel boundary — M2 session binding authority

Status: **M2 SQL authority plus narrow Python session port implemented (2026-12-08); acceptance evidence is the current 44-command M4 receipt recorded in the conformance matrix.** This package is the migration-control plane for the V24 kernel boundary refactor. It is not a new runtime and it does not implement V27.

## Current files

- `contracts.py` — transport-neutral type declarations only. It contains no database connection/cursor import, no raw SQL execution, no adapter behavior, and no runtime ownership transfer. M1 adds the shared value types re-exported by `v24.session.models`; the kernel still has no reverse dependency on `v24.session`.
- `commands.py` — `HostCommandAdapter`, the typed run-level command port plus the narrow session command surface. Session cancel/steer/respond take the composite `SessionRunFence(session_id, expected_run_id, expected_generation)` as one value; steer always carries successor input/budget. Validation is local shape validation only, never replay authorization.
- `queries.py` — `HostQueryAdapter`, the closed read-only port over poll/wait, the nine host readers, and `resolve_session`. Debt exceptions are unknown (`None`), never a false “debt cleared”.
- `recovery.py` — `HostRecoveryAdapter` over the existing bounded recovery surface. `recoverable_effects(scope, limit)` intentionally has no keyset cursor in M1.
- `driver.py` — `KernelDriverAdapter`, preserving the owner-thread phase fence, in-flight model-dispatch ledger, exact replay/stale/contradictory completion behavior, journal-debt retention, bounded observation, and same-process-only dispatch capability.
- `settlement.py` — the closed completion sub-contract: original same-process identity, current worker fence/epoch, exact outcome fingerprint, receipt replay, and consumed-before-finish semantics.
- `bindings.py` — typed session-binding value objects, fail-closed unconfigured placeholder, and `HostSessionBindingPort`, a read-only adapter over the closed `resolve_session` query. It returns one deep-copied typed snapshot (or `None` for the hidden envelope), never probes a second source. `session_import_binding` remains outside this Python port.
- `inventory.py` — read-only static inventory builder. It parses Python AST/SQL text, hashes files, and reads Git metadata; it opens no database, network socket, provider connection, or runtime resource.
- `test_m0_inventory.py` — authoritative baseline inventory gate, now including the intentional M1 HostDB typed-control surface while keeping SQL frozen/hash/no-M2-schema assertions intact.
- `test_m1_contracts.py` — immutable/deep-copy/closed-vocabulary/same-process-capability gate.
- `test_m1_driver.py` — owner-fence, completion replay, stale/contradictory completion, crash-debt, unknown-debt, maintenance-only step, and external-I/O isolation gate.
- `test_m1_hostdb_surface.py` — private-database HostDB role/EXECUTE/validator gate.
- `m2_migration.sql` / `migrate_schema_m2.py` — exact additive M1→M2 artifact and fail-closed migration driver. The artifact is byte-compared with the marked fresh-load source blocks.
- `import_sessions.py` — offline-capable inspect/apply/verify legacy binding import tool; it never rewrites input and writes O_EXCL/0600 reports.
- `test_m2_session_sql.py`, `test_m2_permissions.py`, `test_m2_concurrency.py`, `test_m2_migration.py`, `test_m2_import.py` — the five SQL/migration M2 gates.
- `test_m2_session_port.py` — DB-free typed shape/deep-copy/no-exposure checks plus a real private-database Python-port contract for start/resolve/cancel/active-steer/respond/terminal-successor, exact replay/conflict/stale behavior, control/service connection placement, operator hiding, and service denial.
- `README.md` — this maintained milestone record.

## M1 behavior-preserving seam

M1 was a Python-only extraction. M2 deliberately changes the SQL authority exactly once: `48_session.sql` is loaded after `48_loop.sql`; `session_bindings` and `session_commands` are the twelfth/thirteenth catalog additions in a 12-table catalog (10→12 tables, 12→13 SQL files). SQL remains the sole authority for canonicalization, permissions, replay, run/effect semantics, session binding, and receipts.

`HostDB` now exposes explicit audited methods for the fixed RPC surface (`start`, `cancel`, `steer`, `respond`, `poll`, `wait_check`, the five `resolve_session`/`session_*` session functions, scope/install/fiber/dispose control, and bounded `recoverable_effects`). Its `_ALLOWED_SQL_FUNCTIONS` validator is live in the transport executor: arbitrary SQL and raw table access fail before execution. Product commands and session commands are issued only on the control connection; claim/settle remain the only worker write operations on the service connection. The legacy private `_rpc` spellings in `v24/ui/control.py` are a closed compatibility shim: with a production `HostDB` they dispatch to typed methods, and arbitrary SQL or service-role product commands are rejected.

`AgentRuntimeBackend` is now a compatibility shell over `KernelDriverAdapter` while retaining all public S0/session methods. Completion is fenced before any journal write; exact duplicate outcomes replay without side effects, contradictory completions raise `HostContractError`, stale owner/epoch tokens are rejected, and once consumed even a fatal finish/crash path cannot retry finish. Unknown journal/debt reads remain `None`, never `False`.

## Gates

Independent kernel gates:

```bash
uv run python v24/kernel/test_m0_inventory.py
uv run python v24/kernel/test_m1_contracts.py
uv run python v24/kernel/test_m1_driver.py
uv run python v24/kernel/test_m1_hostdb_surface.py
uv run python v24/kernel/test_m2_session_sql.py
uv run python v24/kernel/test_m2_permissions.py
uv run python v24/kernel/test_m2_concurrency.py
uv run python v24/kernel/test_m2_migration.py
uv run python v24/kernel/test_m2_import.py
uv run python v24/kernel/test_m2_session_port.py
```

Authoritative gate (must be run complete; `--only` is never acceptance evidence):

```bash
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m2-checks
```

M0 historical execution remains: full M4 runner exit 0, 35/35 commands, receipt SHA256 `412e2fb8f093fb15f72dca8fffd651680b5e21c79c331cb99dad3ce205101b07`. M1 execution: full M4 runner exit 0, 38/38 commands, no `[SKIP]`, no source drift; receipt SHA256 `58926225c336f4f868aa2f9b16760c1c5aa95406c63dbed8bb73b74d72c3d510`. The three M1 independent gates each exit 0.

## Boundaries and non-claims

- M1 did not add a cross-process dispatch protocol. Dispatch tokens remain same-process capabilities containing live callables; pickle/JSON serialization is not a supported or portable representation.
- `recoverable_effects(scope, limit)` is unchanged for compatibility. M2 adds the overload `recoverable_effects(scope, after_created_at, after_effect_id, limit)` with keyset ordering, a 16-row cap, `has_more`, and `(next_cursor_created_at,next_cursor_effect_id)`; the old row type was not dropped or replaced.
- `HostSessionBindingPort` is read-only resolve/status only. `session_import_binding` remains an admin-only migration operation outside the Python port; there is no session enumeration/list API, no production legacy control-plane cutover, and no V27 product entry.
- Legacy UI composition and direct runtime calls are still the M0 inventoried coupling; M1 does not migrate consumers beyond the HostDB/backend seam.
- The worktree may contain unrelated dirty files. The inventory reports dirty state but does not fail solely because unrelated user work exists.

## M2 schema, migration, and evidence

- Schema authority: `session_bindings` has PK `(principal_id,session_id)`, `current_run_id` FK, controlled generation/provenance columns, and deferrable `last_command_id` → `effects`. `session_commands` has PK `(principal_id,request_key)`, append-only trigger protection, canonical bytes + SHA256 digest, non-null inner key, and closed op vocabulary.
- Session commands derive inner keys as `v24sess:` plus SHA256 over the canonical identity tuple. They take the single-bigint session advisory lock before the existing global advance lock; they write only the two session tables directly and delegate run/effect mutation to run-level verbs.
- Outer receipts are written only for durable inner verb receipts and terminal-path stable stale/run-incarnation rejection. Exact replay is branch-stable; payload mismatch is `request_conflict`; precheck/non-owner/unknown failures are not fossilized.
- Migration evidence: exact M1 wide-catalog pre-fingerprint `3379e2bc3fe6e4e3fff2ce9b59b72fc2e2f246afbed94c1f455f2fb177e757d3`; post-M2 fresh/migrated wide-catalog fingerprint `9fb0772ab1467b0a2cb1a32c61ba6b4ed5b9b8ea5acac639cf4f5afb6111fdda`, byte-equal across functions, columns, constraints/FKs, indexes, triggers, function/table/schema ACL. Non-baseline catalogs are refused before any write.
- Permission matrix: session commands and `resolve_session` are admin+operator only; `session_import_binding` is admin only; service has no session product EXECUTE. Run-level wrapper grants are unchanged.
- Prior SQL-only M2 authoritative receipt: complete: 43/43 exit 0, no errors/source drift, receipt SHA256 `b0f5b2dd38a9e3dc932fe905c38f1d1df37f7aea09118cb96a70da4b9690ac98`.
- Current Python session-port authoritative receipt: `/private/tmp/v24-kernel-session-port-checks-20261208/acceptance-receipt.json`, `status=complete`, 44/44 exit 0, `milestone_acceptance=true`, no errors, no `[SKIP]`, source hashes unchanged; receipt SHA256 `060ddc714bad044f6918ead88fe0db8333f2d48ab8922ad74529265be9cc9142`.

## Maintenance rule

Every later kernel milestone must keep this inventory current and green. Any added production backend call path, `sessions.json` write path, SQL public surface change, frozen provenance/count location, HostDB RPC method, or kernel source file must be reflected deliberately; silent omission is a failed gate, not a documentation issue.
