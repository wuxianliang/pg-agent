# v24 kernel boundary — M0 baseline inventory

Status: **M0 complete (2026-12-08)**. This package is the baseline and migration-control plane for the V24 kernel boundary refactor. It is not a new runtime and it does not implement V27.

## Current files

- `contracts.py` — transport-neutral type declarations only. It contains no database connection/cursor import, no raw SQL execution, no adapter behavior, and no runtime ownership transfer.
- `inventory.py` — read-only static inventory builder. It parses Python AST/SQL text, hashes files, and reads Git metadata; it opens no database, network socket, provider connection, or runtime resource.
- `test_m0_inventory.py` — standalone authoritative M0 gate. It prints the complete machine-readable inventory as JSON and exits nonzero on baseline or coverage drift.
- `README.md` — this maintained milestone record.

## M0 machine-readable inventory coverage

The gate asserts the current baseline, including:

1. current Git HEAD, dirty-state boolean/status count, SHA256 for all 12 ordered SQL files, `v24/load.py`, and `v24/ui/run_m4_checks.py`;
2. all 27 public SQL entrypoints, with grant signatures/roles plus definition security and volatility;
3. the closed `HostDB` surface: nine `host_*` readers plus `v24.advance` and `v24.command_recover`, and the exact claim/settle/recover RPC statements;
4. the 18-method `AgentRuntimeBackend` matrix across `DriverBackend`, `SessionBackend`, and duck-typed methods;
5. every current `v24/session` backend call site (25 rows) plus legacy UI backend close/dynamic dispatch rows (27 total) and legacy runtime write-control call inventory;
6. all `sessions.json` active-binding field events, the 14 `SessionStore` methods that flush, all 40 current write call sites, and the three physical live-file mutation/deletion operations;
7. all current frozen SQL hash/provenance/count positions in DP4/DP5/DP6, loader/setup/env, the M4 runner contract, and the source manifest.

The inventory is a migration oracle for M1+ consumer replacement. It is not documentation decoration and must not be weakened into a partial hand-written list.

## Gates

M0 independent gate:

```bash
uv run python v24/kernel/test_m0_inventory.py
```

Authoritative gate (must be run complete; `--only` is never acceptance evidence):

```bash
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m0-checks
```

2026-12-08 execution:

- independent M0 gate: exit 0; assertions `sql_files=12`, `sql_entrypoints=27`, `backend_call_sites=27`, `session_backend_call_sites=25`, `sessions_json_write_call_sites=40`, `frozen_positions=23`;
- full M4 runner: exit 0, 35/35 commands, no `[SKIP]`, no source drift; receipt `/private/tmp/v24-kernel-m0-checks/acceptance-receipt.json`, SHA256 `412e2fb8f093fb15f72dca8fffd651680b5e21c79c331cb99dad3ce205101b07`.

## Boundaries and non-claims

- M0 did not change SQL schema, SQL bytes/hash baselines, catalog fingerprints, product behavior, `HostDB`, `AgentRuntimeBackend`, `SessionService`, legacy UI behavior, or any `v26`/W9 material.
- `session_bindings`/`session_commands` and `48_session.sql` remain absent; those are M2 schema work, not M0.
- The worktree may contain unrelated dirty files. The inventory reports dirty state but does not fail solely because unrelated user work exists.
- Dispatch capability types are same-process-only type declarations. M0 introduces no socket, server, multiprocess protocol, wire token, migration path, or portable serialized capability.
- `contracts.py` is intentionally types-only. Behavioral ports/adapters belong to M1 and must preserve SQL as the authority for canonicalization, permissions, replay, and run/effect semantics.

## Maintenance rule

Every later kernel milestone must keep this inventory current and green. Any added production backend call path, `sessions.json` write path, SQL public surface change, frozen provenance/count location, or kernel source file must be reflected deliberately; silent omission is a failed gate, not a documentation issue.
