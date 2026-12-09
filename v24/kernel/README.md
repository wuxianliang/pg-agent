# v24 kernel boundary — M4 closeout

Status: **M4 journal minimality, compatibility deprecation/closure, documentation, and final 48-command runner integration implemented (2026-12-09).** This package is the migration-control plane for the V24 kernel boundary refactor. It is not a new runtime and it does not implement V27.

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
- `test_m3_import.py` — real v2 `conversations` shape import gate: ordinal generation derivation, single-evidence import, terminal/nonlocal/ambiguous/incomplete/invalid quarantine, reapply no-overwrite, O_EXCL/0600 reports, immutable input, and no run/effect/request creation.
- `test_m3_cutover.py` — legacy control freeze/no-shadow gate: store control guards, service/driver freeze on SQL binding authority, fail-closed probe errors, production start/control refusal, actual imported-row mutation refusal with session-aware mutation still available, and static product-composition audit.
- `test_m3_v27_contract.py` — V27 joint hard gate: SQL-backed cold reattach/projection, N2 facade waiting steer refusal plus exact-once respond/replay, terminal barrier order/stable publication, crash-before/after-commit successor behavior, cross-window replay, fake-only provider use, and external-IO transaction-boundary static pins.
- `test_m4_closeout.py` — offline closeout gate for journal minimality, three-source debt/unknown retention, deprecated-control-plane compatibility closure, V27 adapter/runtime static boundary, documentation/manifest/runner coverage, and frozen-governance presence.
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
uv run python v24/kernel/test_m3_import.py
uv run python v24/kernel/test_m3_cutover.py
uv run python v24/kernel/test_m3_v27_contract.py
uv run python v24/kernel/test_m4_closeout.py
```

Authoritative gate (must be run complete; `--only` is never acceptance evidence):

```bash
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m4-checks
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

## M3 migration, freeze, and joint validation

- **Chosen pre-import policy:** plan §6.4 option 2. Unimported legacy rows may remain legacy-only in the explicit compatibility test surface; as soon as a SQL binding exists, the same session is frozen immediately for legacy control. Production UI/CLI composition is stricter: `AgentRuntimeBackend(..., allow_legacy_control=False)` and `SessionService(..., allow_legacy_start=False)`, so product construction cannot use the legacy service/backend as a new-session write entry.
- SQL remains the sole binding/control authority. `AgentRuntimeBackend` has only a read-only `_sql_session_binding_exists` probe. Probe errors fail closed as frozen; a false answer is not cached, so an offline import becomes visible to a long-lived process.
- `SessionStore` freeze guards cover control-authority writes (command receipts/intents and binding create/switch/detach). Read-only inspection and UI-local presentation/history mirroring remain available. `SessionService` skips legacy recovery for SQL-controlled rows, and `SessionDriver` excludes them from the legacy driving roster as `sql_binding_authority`.
- The importer remains offline/fail-closed. M3 extension accepts exactly one actual v2 `conversations` or canonical `sessions` spelling, requires real-shaped multi-binding `legacy_approx` evidence (`receipts` list, `start_index` dict, and per-binding `at`), reserves the O_EXCL report path before SQL mutation, distinguishes exact reapply from binding/run conflict, and records truthful approximate/derived generation provenance. It does not create or mutate runs/effects/requests and does not rewrite input.
- Final correction acceptance: `/private/tmp/v24-kernel-m3-checks-reviewed/acceptance-receipt.json`, `status=complete`, 47/47 exit 0, `milestone_acceptance=true`, no errors, no source drift, no `[SKIP]`; receipt SHA256 `0966dbba73ace2588bb7463afd2d04f1b84dac2428597ac68189b7b6a2024444`.
- Waiting semantics are pinned at the V27 N2 public compatibility facade: explicit steer while waiting is refused as `interaction_pending`, performs no provider IO, and leaves the original interaction available for exactly one respond plus exact replay. Terminal barrier failure is behavioral evidence: a publication failure during terminal steer returns `teardown_uncertain`, creates no SQL successor/binding mutation, and retries into exactly one successor. This does not reinterpret or redefine the frozen lower-level V24 run-level steer contract.
- M3 does not implement M4 closeout, V27 N2, cross-process dispatch, schema/loader changes, or real-provider gates. No `v24/sql/**`, `v24/load.py`, `v24/s1/setup_db.py`, V27 source, or V26/W9 file was edited.

## M4 closeout: journal minimality and compatibility closure

- Journal minimality: host journal v1 remains an append-only crash-recovery authority with the same six-event closed vocabulary. M4 removes non-recovery projections that duplicated durable or live state: SQL effect `request` objects are no longer copied into every payload, provider raw response bytes are no longer stored, and `dispatch_started.prepared` is a hash/size/key-mapping projection rather than the full provider request body. `mapping`, `http_status`, `wall_ms`, recovery-critical plaintext seed/appended conversation messages, assistant/tool messages, parent/ordinal links, effect/run ids, request digest, claim token, and dispatch outcome remain because `_history`, crash recovery, or existing offline evidence consumes them.
- `sessions.json` is explicitly not a second mutating authority. The v24 session compatibility surface is marked `deprecated-control-plane`; legacy control verbs remain guarded. V27 may maintain UI-local mirror metadata only through the audited `_mirror_run` and `_record_command_generation` seams, never legacy control-authority store verbs. The mirror is retained because removing it in M4 would force an unrelated redesign of the existing service-shaped UI/CLI compatibility composition; it supplies `_scope_hint` reprovisioning, resume-token/run resolution, the presentation allowlist, and successor `history_block`. This metadata is not control authority—SQL decides legality, replay, binding, and run transitions—but it is not mere disposable/reconstructible presentation state: loss or corruption can affect presentation availability and durable successor input content. Removing the mirror is post-M4 UI redesign work, not closeout scope.
- The authoritative runner is now exactly 48 commands, with `v24/kernel/test_m4_closeout.py` immediately after the M3 kernel tests. Frozen governance is updated deliberately: `v24/s13/test_wiring.py` no longer treats `v24/host/journal.py` as byte-frozen at the pre-M4 baseline, but instead pins the exact M4 hardened bytes with `JOURNAL_M4_SHA256`; this is a repin, not a blanket unfreeze. `--only` remains non-acceptance. The runner receipt itself must prove no `[SKIP]` and no source drift; the closeout gate statically pins that receipt logic because a complete receipt cannot exist before the runner finishes.
- Milestone evidence ancestry: M0 `57fd58b`, M1 `94a9d02`, M2 `bdafcf5` through `91a616a`, M3 `faad828`; V27 N0-N2 supporting commits are `10c0d7b`, `9b7e0ec`, and `4246728`. The M4 self-commit hash is intentionally not pre-written.

Pre-reinforcement executed evidence (historical, not current final acceptance): `uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m4-checks-final2` exited 0; receipt `/private/tmp/v24-kernel-m4-checks-final2/acceptance-receipt.json` SHA-256 `d620902dece6f39b92631cb8cd1995b1df5fdce5805a4be6681fe940b157782d` was complete with 48/48 checks, no nonzero exits/errors/skips, and no source drift for the source snapshot then present. Journal hardening, closeout reinforcement, and documentation edits occurred after that run, so this receipt is historical pre-reinforcement evidence only. Before the fresh rerun, the pre-final placeholder stated: "Final acceptance for the current source state awaits the coordinator's fresh complete 48-command runner rerun; no replacement receipt hash is preclaimed here." That placeholder is superseded by the final evidence below.

Final M4 acceptance evidence: `uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m4-checks-final-093014` exited 0; receipt `/private/tmp/v24-kernel-m4-checks-final-093014/acceptance-receipt.json` SHA-256 `c66536be6ed83e4eb460cea3b772bdcf0ab8d58e4a50bdd11afdc6b330971d5b` (`725753` bytes) is complete with 48/48 checks, `milestone_acceptance=true`, `checks_passed=true`, `only=null`, zero nonzero exits, zero errors, zero `[SKIP]` last lines, `source_unchanged=true`, and source before/after equality across 67 manifest-covered files. This evidence is offline/fake-provider only and does not claim real-provider or cross-process acceptance.

## Maintenance rule

Every later kernel milestone must keep this inventory current and green. Any added production backend call path, `sessions.json` write path, SQL public surface change, frozen provenance/count location, HostDB RPC method, or kernel source file must be reflected deliberately; silent omission is a failed gate, not a documentation issue.
