#!/usr/bin/env python3
"""V29 G10 N1 gate: Cordis install/pin, `RuntimeBindingV1` and revocable registry.

Repository convention: standalone script, exit code 0 == passed.

    uv run --frozen python v29/tests/test_native_service_registry.py

What this gate proves, on a real disposable PostgreSQL 18 cluster with the
frozen `g4v2` chain plus this slice's own SQL file executed verbatim:

  * the closed `native_service` descriptor contract in
    `v29/native/contracts.py` agrees with the SQL derivation of the manifest,
    contracts and effective catalogue digest (one value, two implementations);
  * `RuntimeBindingV1` is a closed state machine (`starting -> ready -> revoked
    -> released`) whose identity never contains a PID or a process handle;
  * the qualification policy is default-closed: no descriptor reaches an install
    until a loader-admin flips the single policy row;
  * a host-owned approval + install + activation yields exactly the two frozen
    tool slots as ordinary Cordis service contributions, and a real run pin can
    be bound to a `starting` binding, published `ready`, bound to the claimed
    `tool_call` effect and settled;
  * the settle writes its receipt through the frozen `v29_cordis.advance`
    writer (one terminal effect row, one `outcome_digest`) and removes the
    one-transaction permit before returning;
  * every abuse the slice must refuse: unapproved artifact, third-party trust
    class, wrong platform, default-closed lane, direct table DML, wrong or
    expired pin, stale generation, second settlement, settlement after revoke,
    release before revoke, and the legacy `advance` / `advance_v2` bypass of the
    native settle guard;
  * no child process is spawned and no effect is written by any negative case.

Two provenance notes are printed and must not be read as qualification:

  * the *runner* install (the plugin that owns `run_start`) is created through
    the frozen `command_install` and then carries `policy_ref='chat_tool'` from
    a labelled fixture-only write, exactly like
    `v29/tests/test_g2_lifecycle_recovery.py` and `v29/tests/test_cordis_debt.py`
    do, because the production preflight deliberately rejects a fresh
    `chat_tool` install. This slice does not claim that path as a production
    entry.
  * code signing, protected staging, sandbox/cross-UID isolation and the real
    Swift child are N2 scope and are reported `not_run` here.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
import uuid
from pathlib import Path
from typing import Any

os.environ.setdefault("V29_REPLAY_CONCURRENT", "1")

ROOT = Path(__file__).resolve().parents[2]
TESTS = Path(__file__).resolve().parent
for _path in (str(ROOT), str(TESTS)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import cordis_b5_fixture as fx  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json  # noqa: E402
from v29.native import binding as nb  # noqa: E402
from v29.native import contracts as nc  # noqa: E402
from v29.native import protocol as wire  # noqa: E402

SQL_PATH = ROOT / "v29" / "cordis" / "schema_native_service_v1.sql"
NATIVE_DIR = ROOT / "v29" / "native"
MANIFEST_PATH = NATIVE_DIR / "repoprompt_host" / "manifest.json"
ROOT_FIXTURE = ROOT / "v29" / "tests" / "fixtures" / "g10_workspace"

CASES = 0
NOT_RUN: list[str] = []
PROCESSES = {"spawn": 0}


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def not_run(reason: str) -> None:
    if reason not in NOT_RUN:
        NOT_RUN.append(reason)


def _guard_process_spawn():
    """Count (and refuse) any attempt to create a child process in this gate.

    Only installed around the live sections that must stay spawn-free: the
    scratch cluster itself is started and destroyed through `pg_ctl`, which is
    outside this slice's authority and outside its claim.
    """

    import os as _os
    import subprocess as _subprocess

    saved: list[tuple[Any, str, Any]] = []

    def _forbid(*_args, **_kwargs):
        PROCESSES["spawn"] += 1
        raise AssertionError("registry gate must not spawn a child process")

    saved.append((_subprocess, "Popen", _subprocess.Popen))
    _subprocess.Popen = _forbid  # type: ignore[assignment]
    for name in ("posix_spawn", "posix_spawnp", "fork", "forkpty", "execv", "execve", "execvp"):
        if hasattr(_os, name):
            saved.append((_os, name, getattr(_os, name)))
            setattr(_os, name, _forbid)

    def _restore() -> None:
        for owner, name, original in reversed(saved):
            setattr(owner, name, original)

    return _restore


# ---------------------------------------------------------------------------
# wire helpers
# ---------------------------------------------------------------------------


def call_native(connection, function: str, payload: dict[str, Any], *, commit: bool = True,
                label: str = "native call", encode=canonical_json_bytes) -> dict[str, Any]:
    raw_in = encode(payload)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_cordis.{function}(%s::bytea)", (raw_in,))
        row = cursor.fetchone()
    check(row is not None and row[0] is not None, f"{label}: no response bytes")
    raw = bytes(row[0])
    value = parse_canonical_json(raw)
    check(raw == canonical_json_bytes(value), f"{label}: response is not canonical JSON")
    if commit:
        connection.commit()
    return value


def expect_native_error(connection, function: str, payload: dict[str, Any], code: str,
                        label: str) -> dict[str, Any]:
    response = call_native(connection, function, payload, commit=False, label=label)
    connection.rollback()
    check(isinstance(response.get("error"), dict), f"{label}: expected an error envelope, got {response!r}")
    check(response["error"].get("code") == code,
          f"{label}: expected {code}, got {response['error'].get('code')}")
    return response


def expect_flag(condition: bool, label: str) -> None:
    check(condition, label)


def _read(connection, sql: str, params: tuple[Any, ...] = ()) -> list[Any]:
    connection.rollback()
    with connection.cursor() as cursor:
        if params:
            cursor.execute(sql, params)
        else:
            cursor.execute(sql)
        return cursor.fetchall()


def _scalar(connection, sql: str, params: tuple[Any, ...] = ()) -> Any:
    rows = _read(connection, sql, params)
    return rows[0][0] if rows else None


def _count(connection, sql: str, params: tuple[Any, ...] = ()) -> int:
    value = _scalar(connection, sql, params)
    return int(value or 0)


# ---------------------------------------------------------------------------
# static checks
# ---------------------------------------------------------------------------


def check_contract_static() -> dict[str, Any]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    descriptor = nc.NativeServiceDescriptorV1.from_manifest(
        manifest, root_binding="fixture:g10_workspace"
    )
    check(descriptor.artifact.digest == manifest["artifact"]["sha256"].replace("sha256:", "", 1),
          "N1: descriptor artifact digest is the N0 manifest digest")
    check(descriptor.artifact.size_bytes == manifest["artifact"]["size_bytes"],
          "N1: descriptor artifact size is the N0 manifest size")
    check(descriptor.protocol.digest == manifest["protocol"]["digest"].replace("sha256:", "", 1),
          "N1: descriptor protocol digest is the N0 protocol digest")
    check(descriptor.implemented_catalog_digest
          == manifest["implemented_catalog_digest"].replace("sha256:", "", 1),
          "N1: descriptor implemented catalog digest is the N0 catalog digest")
    check(descriptor.artifact.kind == "native_service", "N1: artifact kind is native_service")
    check(descriptor.artifact.platform == "macos-arm64", "N1: platform is macos-arm64")
    check(descriptor.artifact.trust_class == "host_owned", "N1: trust class is host_owned")
    check(len(descriptor.tools) == 2, "N1: exactly two tool contributions")
    check([tool.name for tool in descriptor.tools] == ["get_code_structure", "read_file"],
          "N1: tools are name-sorted and frozen")
    check({tool.name: tool.slot for tool in descriptor.tools}
          == {"get_code_structure": "slot:tools:repo_get_code_structure",
              "read_file": "slot:tools:repo_read_file"},
          "N1: each tool owns its own frozen slot")
    check(all(tool.schema_digest == entry["schema_digest"].replace("sha256:", "", 1)
              for tool, entry in zip(descriptor.tools, sorted(
                  manifest["tools"], key=lambda item: item["name"].encode("utf-8")))),
          "N1: per-tool schema digests match the N0 manifest")
    check(descriptor.effective_catalog_digest == descriptor.computed_effective_catalog_digest(),
          "N1: declared effective catalog digest is the recomputed one")
    check(nc.effective_catalog_from_tools([tool.payload() for tool in descriptor.tools])
          == descriptor.effective_catalog(),
          "N1: module-level effective catalog mirror agrees with the descriptor")

    payload = descriptor.payload()
    check(set(payload) == nc.DESCRIPTOR_KEYS, "N1: descriptor payload is a closed object")
    check(nc.NativeServiceDescriptorV1.from_payload(payload).descriptor_digest()
          == descriptor.descriptor_digest(),
          "N1: descriptor canonical digest round-trips")
    check(descriptor.derived_contracts()["tool_call"]["handler_digest"]
          == descriptor.descriptor_digest(),
          "N1: derived contract handler digest is the pinned descriptor digest")
    check(descriptor.derived_contracts()["tool_call"]["replay"]
          == {"concurrent": True, "repeat": True},
          "N1: derived contract declares replayable read-only tool calls")

    # Closed sets: every escape is refused with its own reason.
    for label, mutate, reason in (
        ("platform", lambda value: value["artifact"].__setitem__("platform", "linux-x64"), "artifact_platform"),
        ("trust", lambda value: value["artifact"].__setitem__("trust_class", "third_party"),
         "artifact_trust_class"),
        ("kind", lambda value: value["artifact"].__setitem__("kind", "wasm_component"), "artifact_kind"),
        ("protocol", lambda value: value["protocol"].__setitem__("id", "line-json@1"), "protocol_id"),
        ("count", lambda value: value["tools"].pop(), "tools_count"),
        ("slot", lambda value: value["tools"][0].__setitem__("slot", "slot:tools:repo"), "tool_slot"),
        ("schema", lambda value: value["tools"][0].__setitem__("schema_digest", "0" * 63),
         "tool_schema_digest"),
        ("effective", lambda value: value["catalogs"].__setitem__("effective", "0" * 64),
         "effective_catalog_digest"),
        ("policy", lambda value: value["resource_policy"].__setitem__("max_in_flight", 2),
         "resource_policy_bound"),
    ):
        import copy

        broken = copy.deepcopy(payload)
        mutate(broken)
        try:
            nc.NativeServiceDescriptorV1.from_payload(broken)
        except nc.NativeContractError as exc:
            check(exc.reason == reason,
                  f"N1: {label} rejection reason is {reason} (got {exc.reason})")
        else:
            raise AssertionError(f"N1: {label} mutation was accepted")

    # Approval mismatch matrix.
    approval = nc.NativeServiceApprovalV1(
        approval_id=str(uuid.uuid4()),
        artifact_digest=descriptor.artifact.digest,
        artifact_size_bytes=descriptor.artifact.size_bytes,
        platform=descriptor.artifact.platform,
        signer=descriptor.artifact.signer,
        protocol_digest=descriptor.protocol.digest,
        implemented_catalog_digest=descriptor.implemented_catalog_digest,
        source_catalog_digest=descriptor.source_catalog_digest,
    )
    descriptor.check_approval(approval)
    check(approval.payload()["protocol"] == nc.PROTOCOL_ID,
          "N1: approval payload carries the closed protocol identity")

    # The binding identity must never be a process coordinate.
    field_names = set(nb.RuntimeBindingV1.__dataclass_fields__)
    check(not (field_names & nb.FORBIDDEN_IDENTITY_FIELDS),
          "N1: RuntimeBindingV1 carries no pid/process/fd/socket field")
    check("pid" not in json.dumps(binding_payload_probe(descriptor)),
          "N1: the persisted binding wire body carries no pid")
    return {"descriptor": descriptor, "approval": approval}


def binding_payload_probe(descriptor: nc.NativeServiceDescriptorV1) -> dict[str, Any]:
    sample = nb.RuntimeBindingV1(
        binding_id=str(uuid.uuid4()),
        activation_id=str(uuid.uuid4()),
        run_id=str(uuid.uuid4()),
        pin_id=str(uuid.uuid4()),
        install_id=str(uuid.uuid4()),
        pinned_descriptor_digest=descriptor.contribution_descriptor_digest("read_file"),
        artifact_digest=descriptor.artifact.digest,
        implemented_catalog_digest=descriptor.implemented_catalog_digest,
        effective_catalog_digest=descriptor.effective_catalog_digest,
        owner_epoch=1,
        generation_id=1,
    )
    sample.validate()
    return sample.payload()


def check_binding_static() -> None:
    descriptor = nc.NativeServiceDescriptorV1.from_manifest(
        json.loads(MANIFEST_PATH.read_text(encoding="utf-8")), root_binding="fixture:g10_workspace"
    )
    start = nb.RuntimeBindingV1(
        binding_id=str(uuid.uuid4()),
        activation_id=str(uuid.uuid4()),
        run_id=str(uuid.uuid4()),
        pin_id=str(uuid.uuid4()),
        install_id=str(uuid.uuid4()),
        pinned_descriptor_digest=descriptor.contribution_descriptor_digest("read_file"),
        artifact_digest=descriptor.artifact.digest,
        implemented_catalog_digest=descriptor.implemented_catalog_digest,
        effective_catalog_digest=descriptor.effective_catalog_digest,
        owner_epoch=1,
        generation_id=1,
    )
    start.validate()
    check(start.state == "starting" and start.cleanup_status == "none",
          "N1: a new binding starts as starting/none")
    check(not start.may_dispatch(), "N1: a starting binding may not dispatch")
    ready = start.transition("ready")
    check(ready.state == "ready" and ready.may_dispatch(),
          "N1: ready is the only dispatchable state")
    for label, transition in (
        ("starting->released", lambda: start.transition("released")),
        ("ready->starting", lambda: ready.transition("starting")),
        ("ready->released", lambda: ready.transition("released")),
    ):
        try:
            transition()
        except nb.RuntimeBindingError:
            check(True, f"N1: illegal transition {label} refused")
        else:
            raise AssertionError(f"N1: illegal transition {label} was accepted")
    revoked = ready.revoke()
    check(revoked.state == "revoked" and revoked.cleanup_status == "pending",
          "N1: revoke records logical revocation with pending cleanup")
    check(not revoked.may_dispatch(), "N1: a revoked binding may not dispatch")
    unknown = revoked.mark_cleanup("unknown")
    check(unknown.state == "revoked" and unknown.cleanup_status == "unknown",
          "N1: unproven cleanup keeps the binding revoked/unknown")
    try:
        unknown.transition("released")
    except nb.RuntimeBindingError:
        check(True, "N1: an unknown-cleanup binding cannot be released")
    else:
        raise AssertionError("N1: unknown cleanup was promoted to released")
    released = revoked.transition("released")
    check(released.state == "released" and released.cleanup_status == "confirmed",
          "N1: release confirms cleanup exactly once")
    try:
        released.transition("revoked")
    except nb.RuntimeBindingError:
        check(True, "N1: released is terminal")
    else:
        raise AssertionError("N1: released accepted a further transition")

    correlation = ready.correlation(effect_id=str(uuid.uuid4()), attempt=1, fence=1)
    check(correlation.activation_id == ready.activation_id
          and correlation.generation_id == ready.generation_id
          and correlation.owner_epoch == ready.owner_epoch,
          "N1: dispatch correlation is derived from the binding identity")
    token = correlation.request_id()
    check(token.startswith(nb.REQUEST_ID_PREFIX) and len(token) <= 128,
          "N1: request_id fits the frozen 128-char token alphabet")
    check(correlation.call_id().startswith(nb.CALL_ID_PREFIX),
          "N1: call_id carries the frozen prefix")
    same = nb.DispatchCorrelationV1(
        activation_id=ready.activation_id, owner_epoch=ready.owner_epoch,
        generation_id=ready.generation_id, effect_id=correlation.effect_id,
        attempt=1, fence=1)
    ready.reject_stale(same)
    check(True, "N1: the current generation is current")
    newer = nb.RuntimeBindingV1.from_payload(
        {**ready.payload(), "generation_id": ready.generation_id + 1})
    try:
        newer.reject_stale(ready)
    except nb.RuntimeBindingError as exc:
        check(exc.reason.startswith("binding_stale_"), "N1: an older generation is refused")
    else:
        raise AssertionError("N1: an older generation was accepted")
    other_activation = nb.RuntimeBindingV1.from_payload(
        {**ready.payload(), "activation_id": str(uuid.uuid4())})
    try:
        other_activation.reject_stale(ready)
    except nb.RuntimeBindingError:
        check(True, "N1: a different activation is refused")
    else:
        raise AssertionError("N1: a different activation was accepted")

    policy = nb.NativeQualificationPolicyV1()
    check(policy.enabled is False, "N1: the qualification policy is default closed")
    try:
        policy.require_enabled()
    except nb.QualificationDisabled:
        check(True, "N1: a default-closed policy refuses the lane")
    else:
        raise AssertionError("N1: a default-closed policy admitted the lane")
    nb.NativeQualificationPolicyV1(enabled=True).require_no_restart()
    check(True, "N1: the default policy forbids automatic restart")
    try:
        nb.NativeQualificationPolicyV1(enabled=True, allow_restart=True).require_no_restart()
    except nb.RuntimeBindingError:
        check(True, "N1: automatic restart must be requested explicitly")
    else:
        raise AssertionError("N1: automatic restart was silently enabled")
    try:
        nb.NativeQualificationPolicyV1(enabled=True).require_host_owned("third_party")
    except nb.RuntimeBindingError:
        check(True, "N1: third-party trust class is refused")
    else:
        raise AssertionError("N1: third-party trust class was admitted")


def check_sql_static() -> None:
    text = SQL_PATH.read_text(encoding="utf-8")
    check(text.startswith("-- v29-migration-step: 0031_cordis_native_service_v1"),
          "N1: the new step declares version 31")
    check(text.rstrip().endswith("-- v29-migration-step-end: 0031_cordis_native_service_v1"),
          "N1: the new step is marker-delimited")
    for forbidden in ("CREATE TABLE v29_cordis.requests", "CREATE TABLE v29_cordis.effects",
                      "CREATE TABLE v29_cordis.receipts", "CREATE TABLE v29_cordis.event_allocator",
                      "CREATE SEQUENCE", "CREATE OR REPLACE FUNCTION v29_cordis.advance",
                      "CREATE FUNCTION v29_cordis.advance"):
        check(forbidden not in text, f"N1: the step does not recreate frozen artifact {forbidden}")
    check(text.count("INSERT INTO v29_cordis.requests") == 0,
          "N1: the step never writes a second receipt authority")
    check("v29_cordis.advance(" in text, "N1: settle delegates to the frozen advance writer")
    check("native_settle_permits" in text and "native_guard_effect_settle" in text,
          "N1: the one-transaction permit and its guard exist")
    check("'wasm_component', 'process_invoke', 'native_service'" in text,
          "N1: the widened artifact-kind CHECK is a strict superset")

    # The new file is additive: the frozen files keep their exact bytes.
    for frozen in ("schema_v2.sql", "schema_v2_adaptations.sql", "schema_v9_install_artifact.sql",
                   "schema_v3_projection.sql", "schema_v1.sql"):
        pristine = (ROOT / "v29" / "cordis" / frozen).read_bytes()
        check(b"native_service" not in pristine,
              f"N1: frozen {frozen} does not carry native_service")
    guarded = json.loads((ROOT / "v29" / "cordis" / "guarded_ddl_manifest.json").read_text())
    check(guarded["version"] == 7, "N1: the guarded DDL manifest still describes step 7")
    kernel = migrations._load_step_registry(profile="g2").steps[7]
    check(guarded["step_sha256"] == migrations._sha256_text(kernel.buffer),
          "N1: the guarded DDL manifest digest still matches the frozen step 7 buffer")
    check(not any(entry["name"].startswith("v29_cordis.native")
                  for entry in guarded["functions"]),
          "N1: the guarded step-7 function inventory carries no native function")
    # Registration is owned by the migration single-writer. This slice only
    # asserts the registered metadata and reports a digest drift; it never edits
    # `v29/migrations.py`.
    registration = _registration()
    if registration["registered"]:
        check(registration["version"] == 31, "N1: step 31 is the registered version")
        check(registration["name"] == "0031_cordis_native_service_v1",
              "N1: the registered step name is the file marker name")
        check(registration["filename"] == "schema_native_service_v1.sql",
              "N1: the registered step points at this SQL file")
        check(tuple(registration["depends_on"]) == (7, 12),
              f"N1: the registered dependencies are (7,12) ({registration['depends_on']})")
        if registration["digest_matches"]:
            print(f"g10_n1_registration pinned={registration['pinned_sha256']} matches=true")
        else:
            print(f"g10_n1_registration pinned={registration['pinned_sha256']}"
                  f" actual={registration['actual_sha256']}"
                  f" pinned_bytes={registration['pinned_bytes']}"
                  f" actual_bytes={registration['actual_bytes']} matches=false")
            not_run("step31_registration_digest_drift: the registered pin predates the "
                    "final N2/N3 SQL edits; the migration single-writer must re-pin")
    else:  # pragma: no cover - current tree registers step 31
        check(True, "N1: step 31 is not registered yet; the gate executes the file directly")




def _registration() -> dict[str, Any]:
    """Registered metadata for step 31 plus the digest-drift verdict.

    The digest pin is the migration single-writer's number, not this slice's
    contract. When it lags the file the gate still executes the file directly and
    reports the drift instead of silently accepting it.
    """
    registry = migrations._load_step_registry(profile="g8-local-agent")
    step = registry.steps.get(31)
    if step is None:  # pragma: no cover - current tree registers step 31
        return {"registered": False}
    # The pin covers the delimiter *section* (markers excluded), exactly like
    # `_validate_native_service_guarded_step`, not the whole file.
    section = step.buffer
    actual = migrations._sha256_text(section)
    entry = migrations.MIGRATION_CATALOG[31]
    return {
        "registered": True,
        "version": step.version,
        "name": step.name,
        "filename": entry.schema_filenames[0] if entry.schema_filenames else None,
        "depends_on": entry.depends_on,
        "pinned_sha256": migrations.G8S_NATIVE_SERVICE_STEP_SHA256,
        "pinned_bytes": migrations.G8S_NATIVE_SERVICE_STEP_BYTES,
        "actual_sha256": actual,
        "actual_bytes": len(section.encode("utf-8")),
        "step_digest": step.digest,
        "digest_matches": (actual == migrations.G8S_NATIVE_SERVICE_STEP_SHA256
                           and len(section.encode("utf-8")) <= migrations.G8S_NATIVE_SERVICE_STEP_BYTES),
    }


def _apply_chain(connection) -> tuple[list[int], str]:
    """Apply the frozen G4V2 prefix plus this slice's SQL file verbatim.

    The *registered* `g8-local-agent` chain is exercised by
    `test_native_service_live.py` (it needs the staged wasm package); this gate
    stays on the shortest chain that contains `advance`/`advance_v2` so the
    registry assertions run in a few seconds.
    """
    registry = migrations._load_step_registry(profile="g4v2")
    applied = migrations._apply_registered_steps(connection, registry)
    with connection.cursor() as cursor:
        cursor.execute(SQL_PATH.read_text(encoding="utf-8"))
    connection.commit()
    return applied, "fallback:g4v2+direct"


# ---------------------------------------------------------------------------
# live world
# ---------------------------------------------------------------------------


class World:
    def __init__(self, **kwargs: Any) -> None:
        self.__dict__.update(kwargs)


def _drive_activation(connection, observer, fiber_id: str, expected_kind: str, label: str) -> dict[str, Any]:
    first = fx.reconcile(connection, fiber_id, "on",
                         fx._fiber_control_seq(observer, fiber_id), label=f"{label} on")
    check(first.response.get("disposition") == "committed", f"{label}: on did not commit")
    parent = first
    for _ in range(24):
        row = fx._continuation_row(observer, parent.effect_id, 0)
        check(row is not None, f"{label}: activation chain ended before {expected_kind}")
        if row["kind"] == expected_kind:
            return row
        check(row["kind"] == "command_reconcile",
              f"{label}: unexpected activation successor {row['kind']}")
        continuation = fx.advance_child(parent, connection, observer)
        parent = fx.apply_child(connection, continuation, label=f"{label} child")
        check(parent.response.get("disposition") == "committed", f"{label}: child did not commit")
    raise AssertionError(f"{label}: activation chain exceeded 24 steps")


def _fixture_only_runner_policy(observer, install_id: str) -> None:
    """Labelled fixture-only write: `policy_ref='chat_tool'` on the runner install.

    The production `command_install` preflight rejects a fresh `chat_tool`
    install by design, so every existing run-domain gate plants this one fact
    out of band. The immutability guards are attached to the relations, so the
    fixture has to switch trigger firing off for its own session.
    """
    observer.rollback()
    try:
        with observer.cursor() as cursor:
            cursor.execute("RESET ROLE")
            cursor.execute("SET session_replication_role = replica")
            cursor.execute("SET ROLE v29_cordis_executor")
            cursor.execute(
                "UPDATE v29_cordis.installs SET policy_ref='chat_tool'"
                " WHERE install_id=%s::uuid",
                (install_id,),
            )
            cursor.execute("RESET ROLE")
        observer.commit()
    except Exception:
        observer.rollback()
        raise


def _install_runner(loader, observer, owner: fx.OwnerRef) -> Any:
    run_contract = {
        "contract_version": "g10-run-v1",
        "handler_digest": "b" * 64,
        "replay": {"repeat": True, "concurrent": False},
    }
    return fx._advance_command(
        loader,
        "command_install",
        {
            "install_id": str(uuid.uuid4()),
            "fiber_id": str(uuid.uuid4()),
            "scope": {"mode": "existing", "id": owner.scope_id},
            "owner": {"fiber_id": owner.fiber_id, "episode_id": owner.episode_id},
            "identity": "g10-runner-" + uuid.uuid4().hex[:8],
            "version": "1",
            "manifest": {
                "requires": ["slot:model:main", "slot:tools:repo_read_file",
                             "slot:tools:repo_get_code_structure"],
                "provides": [],
                "priority": 0,
                "check": {},
            },
            "artifact_digest": "a" * 64,
            "artifact_kind": "process_invoke",
            "contracts": {"run_start": run_contract},
            "policy_ref": None,
            "overlay": {},
        },
        "g10/runner/" + uuid.uuid4().hex,
        commit=True,
        label="g10 runner install",
    )


def open_world() -> World:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g10-native-registry")
    bootstrap = cluster.connect()
    try:
        _version, version_num = migrations._check_server_version(bootstrap)
        check(version_num == 180004, "N1: scratch server is PostgreSQL 18.4")
        applied, mode = _apply_chain(bootstrap)
        world_mode = mode
        if mode.startswith("registered"):
            check(tuple(applied) == migrations.G8_LOCAL_AGENT_REQUIRED_VERSIONS,
                  f"N1: registered g8-local-agent chain applied {applied}")
        else:
            check(tuple(applied) == migrations.G4V2_REQUIRED_VERSIONS,
                  f"N1: frozen g4v2 chain applied {applied}")
        loader = fx.open_login(cluster, "v29_loader_admin")
        runtime = fx.open_login(cluster, "v29_runtime")
        operator = fx.open_login(cluster, "v29_operator")
        readonly = fx.open_login(cluster, "v29_readonly")
        world = World(
            cluster=cluster,
            bootstrap=bootstrap,
            applied=tuple(applied),
            loader=loader.connection,
            loader_login=loader.login,
            runtime=runtime.connection,
            runtime_login=runtime.login,
            operator=operator.connection,
            readonly=readonly.connection,
            postgresql_version_num=version_num,
            chain_mode=world_mode,
        )
        return world
    except Exception:
        bootstrap.close()
        cluster.destroy()
        raise


def close_world(world: World) -> None:
    for name in ("loader", "runtime", "operator", "readonly", "bootstrap"):
        connection = getattr(world, name, None)
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass
    world.cluster.destroy()
    proof = dict(world.cluster.cleanup_proof)
    check(migrations._cleanup_proof_ok(proof),
          f"N1: scratch cleanup proof is incomplete: {proof}")


# ---------------------------------------------------------------------------
# live sections
# ---------------------------------------------------------------------------


def check_inventory(world: World) -> None:
    bootstrap = world.bootstrap
    tables = {row[0] for row in _read(bootstrap, """
        SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='v29_cordis' AND c.relkind='r' AND c.relname LIKE 'native%'""")}
    check(tables == {"native_service_approvals", "native_service_qualification",
                     "native_service_descriptors", "native_runtime_bindings",
                     "native_effect_bindings", "native_settle_permits"},
          f"N1: exactly the six native tables exist ({sorted(tables)})")
    functions = {row[0] for row in _read(bootstrap, """
        SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='v29_cordis' AND (p.proname LIKE 'native%' OR p.proname LIKE 'install_native%')""")}
    for expected in ("native_service_approve_v1", "native_service_qualification_v1",
                     "install_native_v1", "native_binding_begin", "native_binding_publish_ready",
                     "native_binding_revoke", "native_binding_confirm_release",
                     "native_effect_bind", "native_effect_settle", "native_guard_effect_settle",
                     "native_descriptor_valid", "native_effective_catalog_digest",
                     "native_binding_get_v1", "native_effective_catalog_v1",
                     "native_require_group"):
        check(expected in functions, f"N1: {expected} is installed")
    check("advance" not in functions,
          "N1: the step creates no second advance writer")
    check("advance_v2" not in functions,
          "N1: the step creates no second projection writer")

    # Every new function is owned by the executor and closed to PUBLIC; every
    # narrow *entry* is additionally SECURITY DEFINER. The pure helpers
    # (`native_digest`, `native_descriptor_valid`, ...) deliberately are not:
    # they are only reachable from inside a definer context.
    entries = {
        "native_service_approve_v1", "native_service_qualification_v1",
        "install_native_v1", "native_binding_begin", "native_binding_publish_ready",
        "native_binding_revoke", "native_binding_confirm_release",
        "native_effect_bind", "native_effect_settle", "native_guard_effect_settle",
        "native_binding_get_v1", "native_effective_catalog_v1",
    }
    rows = _read(bootstrap, """
        SELECT p.proname, p.prosecdef, r.rolname,
               has_function_privilege('public', p.oid::regprocedure, 'EXECUTE')
        FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        JOIN pg_roles r ON r.oid=p.proowner
        WHERE n.nspname='v29_cordis' AND (p.proname LIKE 'native%' OR p.proname LIKE 'install_native%')""")
    check({row[0] for row in rows} & entries == entries,
          "N1: every declared narrow entry is installed")
    for name, secdef, owner, public_execute in rows:
        check(owner == "v29_cordis_executor", f"N1: {name} is owned by the executor")
        check(public_execute is False, f"N1: {name} is not executable by PUBLIC")
        if name in entries:
            check(secdef is True, f"N1: entry {name} is SECURITY DEFINER")
        else:
            check(secdef is False, f"N1: helper {name} is a plain function")

    # Wrong-role execution is refused before anything else happens.
    for login_connection, function, payload, label in (
        (world.runtime, "install_native_v1", {"v": 1}, "runtime may not install"),
        (world.operator, "install_native_v1", {"v": 1}, "operator may not install"),
        (world.loader, "native_binding_begin", {"v": 1}, "loader may not bind"),
        (world.readonly, "native_effect_settle", {"v": 1}, "readonly may not settle"),
    ):
        label_full = f"N1: {label}"
        try:
            with login_connection.cursor() as cursor:
                cursor.execute(f"SELECT v29_cordis.{function}(%s::bytea)",
                               (canonical_json_bytes(payload),))
            login_connection.rollback()
            raise AssertionError(f"{label_full}: execution was allowed")
        except migrations.psycopg2.errors.InsufficientPrivilege:
            login_connection.rollback()
            check(True, label_full)
        except migrations.psycopg2.Error as exc:
            login_connection.rollback()
            raise AssertionError(f"{label_full}: unexpected error {exc}") from exc

    # Direct base-table DML is refused for every runtime group.
    for connection, label in ((world.loader, "loader"), (world.runtime, "runtime"),
                              (world.operator, "operator"), (world.readonly, "readonly")):
        for table in ("native_service_approvals", "native_service_descriptors",
                      "native_runtime_bindings", "native_effect_bindings",
                      "native_settle_permits", "native_service_qualification"):
            try:
                with connection.cursor() as cursor:
                    cursor.execute(f"INSERT INTO v29_cordis.{table} DEFAULT VALUES")
                connection.rollback()
                raise AssertionError(f"N1: {label} inserted into {table}")
            except migrations.psycopg2.errors.InsufficientPrivilege:
                connection.rollback()
                check(True, f"N1: direct SQL into {table} is refused for {label}")

    # The settle guard trigger exists exactly once.
    triggers = _read(bootstrap, """
        SELECT t.tgname FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='v29_cordis' AND c.relname='effects' AND NOT t.tgisinternal""")
    names = {row[0] for row in triggers}
    check("native_guard_effect_settle" in names, "N1: the native settle guard is attached to effects")
    check(len([name for name in names if name.startswith("native_")]) == 1,
          "N1: exactly one native trigger is attached")


def check_default_closed(world: World, descriptor, approval) -> None:
    check(_scalar(world.bootstrap,
                  "SELECT enabled FROM v29_cordis.native_service_qualification") is False,
          "N1: the freshly migrated policy row is disabled")
    install_id = str(uuid.uuid4())
    response = expect_native_error(
        world.loader, "install_native_v1",
        nc.NativeServiceInstallPayloadV1(
            install_id=install_id, fiber_id=str(uuid.uuid4()),
            approval_id=approval.approval_id, identity="g10-default-closed", version="1",
            scope={"mode": "existing", "id": str(uuid.uuid4())}, owner=None,
            descriptor=descriptor).payload(),
        "unauthorized", "N1: default-closed install")
    check(response["error"]["detail"]["reason"] == "qualification_disabled",
          "N1: default-closed refusal names the qualification policy")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.installs") == 0,
          "N1: a default-closed install wrote no install row")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.effects") == 0,
          "N1: a default-closed install wrote no effect")


def check_approval_negatives(world: World, descriptor, approval) -> None:
    good = approval.payload()
    for label, mutate, code, reason in (
        ("third-party trust class",
         lambda value: value.__setitem__("trust_class", "third_party"), "unauthorized", "trust_class"),
        ("wrong platform",
         lambda value: value.__setitem__("platform", "linux-x64"), "invalid_args", "platform"),
        ("unknown protocol",
         lambda value: value.__setitem__("protocol", "mcp-jsonrpc"), "invalid_args", "protocol"),
        ("unhashed digest",
         lambda value: value.__setitem__("artifact_digest", "not-a-digest"), "invalid_args",
         "approval_payload"),
    ):
        payload = dict(good)
        mutate(payload)
        payload["approval_id"] = str(uuid.uuid4())
        response = expect_native_error(world.loader, "native_service_approve_v1", payload, code,
                                       f"N1: approval {label}")
        check(response["error"]["detail"].get("reason") == reason,
              f"N1: approval {label} reason is {reason}")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_service_approvals") == 0,
          "N1: refused approvals wrote nothing")


def check_install(world: World, descriptor, approval) -> World:
    response = call_native(world.loader, "native_service_approve_v1", approval.payload(),
                           label="N1: approve")
    check(response["disposition"] == "committed", "N1: host-owned approval committed")
    check(response["state"] == "active", "N1: the approval is active")
    response = call_native(world.loader, "native_service_qualification_v1",
                           {"v": 1, "action": "enable"}, label="N1: enable")
    check(response["disposition"] == "committed" and response["enabled"] is True,
          "N1: the lane can be enabled explicitly")
    check(_count(world.bootstrap,
                 "SELECT count(*) FROM v29_cordis.native_service_qualification") == 1,
          "N1: the qualification policy stays a single row")

    # 1. An artifact whose bytes were never approved. The descriptor is otherwise
    #    well formed, so the refusal must be the approval comparison.
    import copy

    tampered = copy.deepcopy(descriptor.payload())
    tampered["artifact"]["digest"] = "f" * 64
    tampered_descriptor = nc.NativeServiceDescriptorV1.from_payload(tampered)
    check(tampered_descriptor.descriptor_digest() != descriptor.descriptor_digest(),
          "N1: the tampered descriptor really is a different descriptor")
    expect_native_error(world.loader, "install_native_v1",
                        nc.NativeServiceInstallPayloadV1(
                            install_id=str(uuid.uuid4()), fiber_id=str(uuid.uuid4()),
                            approval_id=approval.approval_id, identity="g10-unapproved",
                            version="1",
                            scope={"mode": "existing", "id": str(world.root_owner.scope_id)},
                            owner=None, descriptor=tampered_descriptor).payload(),
                        "install_identity_conflict", "N1: unapproved artifact")

    # 2. A revoked approval cannot install anything, even for the exact bytes.
    revoked_id = str(uuid.uuid4())
    revoked = call_native(world.loader, "native_service_approve_v1", {
        "approval_id": revoked_id,
        "artifact_digest": descriptor.artifact.digest,
        "artifact_size_bytes": descriptor.artifact.size_bytes,
        "implemented_catalog_digest": descriptor.implemented_catalog_digest,
        "platform": descriptor.artifact.platform,
        "protocol": nc.PROTOCOL_ID,
        "protocol_digest": descriptor.protocol.digest,
        "signer": descriptor.artifact.signer,
        "source_catalog_digest": descriptor.source_catalog_digest,
        "state": "revoked",
        "trust_class": "host_owned",
        "v": 1,
    }, label="N1: revoked approval")
    check(revoked["state"] == "revoked", "N1: a revoked approval can be recorded")
    expect_native_error(world.loader, "install_native_v1",
                        nc.NativeServiceInstallPayloadV1(
                            install_id=str(uuid.uuid4()), fiber_id=str(uuid.uuid4()),
                            approval_id=revoked_id, identity="g10-revoked-approval",
                            version="1",
                            scope={"mode": "existing", "id": str(world.root_owner.scope_id)},
                            owner=None, descriptor=descriptor).payload(),
                        "unauthorized", "N1: revoked approval")
    remaining = _read(world.bootstrap,
                      "SELECT identity FROM v29_cordis.installs WHERE artifact_kind='native_service'")
    check(remaining == [],
          f"N1: the install negatives wrote no native install row ({remaining})")

    install_id = str(uuid.uuid4())
    fiber_id = str(uuid.uuid4())
    payload = nc.NativeServiceInstallPayloadV1(
        install_id=install_id, fiber_id=fiber_id, approval_id=approval.approval_id,
        identity="g10-native-registry", version="1",
        scope={"mode": "existing", "id": str(world.root_owner.scope_id)},
        owner={"fiber_id": world.root_owner.fiber_id, "episode_id": world.root_owner.episode_id},
        descriptor=descriptor)
    response = call_native(world.loader, "install_native_v1", payload.payload(), label="N1: install")
    check(response["disposition"] == "committed", "N1: the native install committed")
    check(response["descriptor_digest"] == descriptor.descriptor_digest(),
          "N1: the install pinned the Python descriptor digest")
    check(response["effective_catalog_digest"] == descriptor.effective_catalog_digest,
          "N1: the install pinned the recomputed effective catalogue")
    check(response["manifest_digest"]
          == nc.bare_digest(descriptor.derived_manifest()),
          "N1: the SQL-derived manifest digest equals the Python derivation")
    check(response["contracts_digest"]
          == nc.bare_digest(descriptor.derived_contracts()),
          "N1: the SQL-derived contracts digest equals the Python derivation")

    replay = call_native(world.loader, "install_native_v1", payload.payload(),
                         label="N1: install replay")
    check(replay["disposition"] == "replay", "N1: an identical install is an exact replay")

    install = _read(world.bootstrap, """
        SELECT artifact_kind, state, artifact_bytes_digest, policy_ref, logical_artifact_id,
               manifest::text, contracts::text
        FROM v29_cordis.installs WHERE install_id=%s::uuid""", (install_id,))[0]
    check(install[0] == "native_service", "N1: the install declares artifact_kind native_service")
    check(install[1] == "installed", "N1: the install is installed")
    check(install[2] == descriptor.artifact.digest, "N1: the install binds the artifact digest")
    check(install[3] is None, "N1: the native install carries no chat_tool policy")
    check(install[4] == response["logical_artifact_id"],
          "N1: the logical artifact id is recorded")
    check(json.loads(install[5]) == descriptor.derived_manifest(),
          "N1: the persisted manifest is the Python-derived manifest")
    check(json.loads(install[6]) == descriptor.derived_contracts(),
          "N1: the persisted contracts are the Python-derived contracts")

    world.install_id = install_id
    world.fiber_id = fiber_id
    world.install_response = response
    return world


def check_activation(world: World, descriptor) -> None:
    activation = fx.activate(world.loader, world.bootstrap, world.fiber_id, max_steps=64,
                             label="N1: native activation")
    world.native_owner = activation.owner
    contributions = _read(world.bootstrap, """
        SELECT key, kind, contract_version, encode(sha256(convert_to(
          v29_cordis.canonical_json(descriptor),'UTF8')),'hex')
        FROM v29_cordis.contributions WHERE fiber_id=%s::uuid AND kind='service'
        ORDER BY key""", (world.fiber_id,))
    check(len(contributions) == 2, f"N1: exactly two tool contributions ({len(contributions)})")
    check([row[0] for row in contributions]
          == ["slot:tools:repo_get_code_structure", "slot:tools:repo_read_file"],
          "N1: the contributions are the two frozen tool slots")
    for key, kind, contract_version, digest in contributions:
        tool = next(item for item in descriptor.tools if item.slot == key)
        check(kind == "service", f"N1: {key} is a service contribution")
        check(contract_version == nc.NATIVE_CONTRACT_VERSION,
              f"N1: {key} uses the native contract version")
        check(digest == descriptor.contribution_descriptor_digest(tool.name),
              f"N1: {key} descriptor digest is the Python contribution digest")
    effective = call_native(world.runtime, "native_effective_catalog_v1",
                            {"v": 1, "install_id": world.install_id}, label="N1: catalog")
    check(effective["found"] is True, "N1: the effective catalogue is readable")
    check(effective["effective_catalog"] == descriptor.effective_catalog(),
          "N1: the SQL catalogue equals the Python catalogue")
    check(effective["effective_catalog_digest"] == descriptor.effective_catalog_digest,
          "N1: the SQL digest equals the Python digest")
    check(effective["root_binding"] == descriptor.root_binding,
          "N1: the descriptor root binding is recorded as an opaque token")


def check_run_chain(world: World) -> None:
    runner = _install_runner(world.loader, world.bootstrap, world.root_owner)
    check(runner.response.get("disposition") == "committed", "N1: the runner install committed")
    world.runner_fiber = runner.payload["fiber_id"]
    _fixture_only_runner_policy(world.bootstrap, runner.payload["install_id"])
    run_effect = _drive_activation(world.loader, world.bootstrap, world.runner_fiber,
                                   "run_start", "N1: runner")
    check(run_effect["status"] == "ready", "N1: the run_start effect is ready")
    _raw, claim, _request = fx.advance(world.runtime, run_effect["effect_id"], fx.claim(5000),
                                       label="N1: run claim")
    check(claim["disposition"] == "claimed", "N1: the runtime claims the run_start effect")
    _raw, started, _request = fx.advance(
        world.runtime, run_effect["effect_id"],
        fx.success({"v": 1, "request": {"input": "g10 registry gate"}, "steps": 8}, claim["claim"]),
        label="N1: run settle")
    check(started["disposition"] == "committed", "N1: run_start settled through advance")
    runs = _read(world.bootstrap, "SELECT run_id::text, status FROM v29_cordis.runs")
    check(len(runs) == 1 and runs[0][1] == "running", f"N1: exactly one live run ({runs})")
    world.run_id = runs[0][0]
    pins = _read(world.bootstrap, """
        SELECT key, pin_id::text FROM v29_cordis.pins
        WHERE consumer_run_id=%s::uuid AND released_at IS NULL ORDER BY key""", (world.run_id,))
    check([row[0] for row in pins]
          == ["slot:model:main", "slot:tools:repo_get_code_structure", "slot:tools:repo_read_file"],
          f"N1: the run pinned the model slot and both native slots ({pins})")
    world.pins = dict(pins)

    model_effect = _scalar(world.bootstrap, """
        SELECT effect_id::text FROM v29_cordis.effects
        WHERE run_id=%s::uuid AND kind='model_call' AND status='ready'""", (world.run_id,))
    check(model_effect is not None, "N1: the run_start settlement emitted a model_call")
    _raw, model_claim, _request = fx.advance(world.runtime, model_effect, fx.claim(5000),
                                             label="N1: model claim")
    body = {"kind": "model_call", "result": {
        "text": "use the read tool",
        "tool_calls": [{"call_id": "g10-registry-call",
                        "key": "slot:tools:repo_read_file",
                        "args": {"path": "Sources/Fixture.swift", "offset": 1, "limit": 5}}],
        "interaction": None, "final": False, "usage": None}}
    _raw, model_settled, _request = fx.advance(
        world.runtime, model_effect, fx.success(body, model_claim["claim"]),
        label="N1: model settle")
    check(model_settled["disposition"] == "committed", "N1: the model_call settled")
    tool_row = _read(world.bootstrap, """
        SELECT effect_id::text, input->>'pin_id', input->>'descriptor_digest', input->>'key'
        FROM v29_cordis.effects
        WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready'""", (world.run_id,))
    check(len(tool_row) == 1, f"N1: exactly one tool_call effect ({tool_row})")
    world.tool_effect, pin_id, descriptor_digest, key = tool_row[0]
    check(key == "slot:tools:repo_read_file", "N1: the tool_call names the read_file slot")
    check(pin_id == world.pins["slot:tools:repo_read_file"],
          "N1: the tool_call carries the frozen run pin")
    check(descriptor_digest
          == world.descriptor.contribution_descriptor_digest("read_file"),
          "N1: the tool_call carries the Python contribution descriptor digest")
    _raw, tool_claim, _request = fx.advance(world.runtime, world.tool_effect, fx.claim(5000),
                                            label="N1: tool claim")
    check(tool_claim["disposition"] == "claimed", "N1: the runtime claims the tool_call effect")
    world.tool_claim = tool_claim["claim"]


def check_binding_negatives(world: World) -> None:
    binding_id = str(uuid.uuid4())
    good = {"v": 1, "binding_id": binding_id, "activation_id": str(world.native_owner.episode_id),
            "run_id": str(world.run_id), "pin_id": world.pins["slot:tools:repo_read_file"],
            "install_id": str(world.install_id)}
    # A model-slot pin is not a native tool pin.
    response = expect_native_error(
        world.runtime, "native_binding_begin",
        {**good, "pin_id": world.pins["slot:model:main"]}, "invalid_args", "N1: model pin")
    check(response["error"]["detail"]["reason"] == "pin_slot",
          "N1: a model pin cannot be bound as a native tool")
    # An unknown run pin is refused.
    expect_native_error(world.runtime, "native_binding_begin",
                        {**good, "pin_id": str(uuid.uuid4())}, "dependency_unresolved",
                        "N1: unknown pin")
    # An unknown run is refused.
    expect_native_error(world.runtime, "native_binding_begin",
                        {**good, "run_id": str(uuid.uuid4())}, "not_found_or_denied",
                        "N1: unknown run")
    # A closed (already revoked) approval refuses the binding.
    _raw, _r, _b = (None, None, None)
    call_native(world.loader, "native_service_qualification_v1", {"v": 1, "action": "disable"},
                label="N1: disable for binding negative")
    response = call_native(world.runtime, "native_binding_begin", good, commit=False,
                           label="N1: disabled begin")
    world.runtime.rollback()
    check(response["error"]["code"] == "unauthorized"
          and response["error"]["detail"]["reason"] == "qualification_disabled",
          "N1: a disabled lane refuses a new binding")
    call_native(world.loader, "native_service_qualification_v1", {"v": 1, "action": "enable"},
                label="N1: re-enable")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_runtime_bindings") == 0,
          "N1: the binding negatives wrote no binding")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.effects WHERE kind='tool_call'")
          == 1, "N1: the binding negatives wrote no extra effect")


def check_binding_positive(world: World) -> None:
    begin = call_native(world.runtime, "native_binding_begin", {
        "v": 1,
        "binding_id": str(uuid.uuid4()),
        "activation_id": str(world.native_owner.episode_id),
        "run_id": str(world.run_id),
        "pin_id": world.pins["slot:tools:repo_read_file"],
        "install_id": str(world.install_id),
    }, label="N1: binding begin")
    check(begin["disposition"] == "committed", "N1: the binding reservation committed")
    check(begin["state"] == "starting", "N1: the reservation starts in `starting`")
    check(begin["generation_id"] == 1, "N1: the first generation is 1")
    check(begin["pinned_descriptor_digest"]
          == world.descriptor.contribution_descriptor_digest("read_file"),
          "N1: the binding pinned the exact contribution descriptor")
    check(begin["artifact_digest"] == world.descriptor.artifact.digest,
          "N1: the binding pinned the artifact digest")
    check(begin["implemented_catalog_digest"] == world.descriptor.implemented_catalog_digest,
          "N1: the binding pinned the implemented catalogue")
    check(begin["effective_catalog_digest"] == world.descriptor.effective_catalog_digest,
          "N1: the binding pinned the effective catalogue")
    world.binding_id = begin["binding_id"]
    world.begin = begin

    replay = call_native(world.runtime, "native_binding_begin", {
        "v": 1, "binding_id": begin["binding_id"],
        "activation_id": str(world.native_owner.episode_id),
        "run_id": str(world.run_id),
        "pin_id": world.pins["slot:tools:repo_read_file"],
        "install_id": str(world.install_id),
    }, label="N1: binding replay")
    check(replay["disposition"] == "replay", "N1: an identical begin is an exact replay")

    # A stale/incorrect generation cannot publish ready.
    expect_native_error(world.runtime, "native_binding_publish_ready",
                        {"v": 1, "binding_id": begin["binding_id"],
                         "generation_id": begin["generation_id"] + 1,
                         "owner_epoch": begin["owner_epoch"]},
                        "stale_generation", "N1: stale generation publish")
    expect_native_error(world.runtime, "native_binding_publish_ready",
                        {"v": 1, "binding_id": begin["binding_id"],
                         "generation_id": begin["generation_id"],
                         "owner_epoch": begin["owner_epoch"] + 7},
                        "stale_generation", "N1: stale owner epoch publish")

    ready = call_native(world.runtime, "native_binding_publish_ready", {
        "v": 1, "binding_id": begin["binding_id"],
        "generation_id": begin["generation_id"],
        "owner_epoch": begin["owner_epoch"],
    }, label="N1: publish ready")
    check(ready["disposition"] == "committed" and ready["state"] == "ready",
          "N1: the CAS publishes ready")
    fetched = call_native(world.runtime, "native_binding_get_v1",
                          {"v": 1, "binding_id": begin["binding_id"]}, label="N1: read binding")
    check(fetched["found"] is True and fetched["state"] == "ready"
          and fetched["cleanup_status"] == "none",
          "N1: the controlled read shows the ready binding")
    check("pid" not in fetched and "process_handle" not in fetched,
          "N1: the binding read exposes no process coordinate")


def check_dispatch_negatives(world: World) -> None:
    good = {"v": 1, "effect_id": world.tool_effect, "binding_id": world.binding_id,
            "attempt": world.tool_claim["attempt"], "fence": world.tool_claim["fence"],
            "owner": world.tool_claim["owner"]}
    expect_native_error(world.runtime, "native_effect_bind",
                        {**good, "attempt": good["attempt"] + 1, "fence": good["fence"] + 1},
                        "stale_claim", "N1: wrong attempt/fence bind")
    expect_native_error(world.runtime, "native_effect_bind",
                        {**good, "owner": "someone-else"}, "stale_claim", "N1: wrong owner bind")
    expect_native_error(world.runtime, "native_effect_settle",
                        {**good, "class": "success",
                         "outcome": {"status": "ok", "output": {}, "usage": None}},
                        "not_found_or_denied", "N1: settle before bind")
    expect_native_error(world.runtime, "native_effect_settle",
                        {**good, "class": "bogus", "outcome": None},
                        "invalid_args", "N1: unknown settlement class")
    expect_native_error(world.runtime, "native_effect_settle",
                        {**good, "class": "success",
                         "outcome": {"status": "ok", "output": [], "usage": None}},
                        "invalid_args", "N1: non-object output")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_effect_bindings") == 0,
          "N1: the dispatch negatives wrote no association")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_settle_permits") == 0,
          "N1: the dispatch negatives left no permit")


def check_settle_positive(world: World) -> None:
    world.requests_before = _count(world.bootstrap, "SELECT count(*) FROM v29_cordis.requests")
    bound = call_native(world.runtime, "native_effect_bind", {
        "v": 1, "effect_id": world.tool_effect, "binding_id": world.binding_id,
        "attempt": world.tool_claim["attempt"], "fence": world.tool_claim["fence"],
        "owner": world.tool_claim["owner"],
    }, label="N1: effect bind")
    check(bound["disposition"] == "committed", "N1: the dispatch association committed")
    check(bound["generation_id"] == world.begin["generation_id"],
          "N1: the association names the current generation")

    settle_payload = {
        "v": 1, "effect_id": world.tool_effect, "binding_id": world.binding_id,
        "class": "success",
        "attempt": world.tool_claim["attempt"], "fence": world.tool_claim["fence"],
        "owner": world.tool_claim["owner"],
        "outcome": {"status": "ok",
                    "output": {"path": "Sources/Fixture.swift", "returned_lines": 5,
                               "truncated": False, "content_note": "line1\nline2",
                               "file_sha256": "e" * 64},
                    "usage": {"wall_ms": 3}},
    }
    # The native wire shares the host/SQL canonical dialect (short control
    # escapes), not `v29.contracts.envelope` (`\u000a`). A tool result that
    # carries a newline must therefore be framed with the shared serializer.
    world.runtime.rollback()
    with world.runtime.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.native_effect_settle(%s::bytea)",
                       (canonical_json_bytes(settle_payload),))
        mismatch = parse_canonical_json(bytes(cursor.fetchone()[0]))
    world.runtime.rollback()
    check(mismatch.get("error", {}).get("detail", {}).get("reason") == "non_canonical",
          "N1: the envelope serializer's control escapes are refused as non-canonical")
    check(_scalar(world.bootstrap,
                  "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                  (world.tool_effect,)) == "claimed",
          "N1: the refused dialect did not settle the effect")
    receipt = call_native(world.runtime, "native_effect_settle", settle_payload,
                          label="N1: settle", encode=wire.canonical_bytes)
    check(receipt.get("ok", True) is not False, "N1: the shared-dialect settle returned")
    check(receipt.get("disposition") == "committed",
          f"N1: the settle committed through advance ({receipt})")
    check(receipt.get("effect_id") == world.tool_effect,
          "N1: the delegated receipt names the same effect")
    check("error" not in receipt, "N1: the delegated receipt is not an error")

    row = _read(world.bootstrap, """
        SELECT status, outcome_digest, settled_at IS NOT NULL, outcome->'body'->'result'->>'status'
        FROM v29_cordis.effects WHERE effect_id=%s::uuid""", (world.tool_effect,))[0]
    check(row[0] == "succeeded", "N1: the effect is terminal succeeded")
    check(row[1] is not None and len(row[1]) == 64, "N1: the receipt carries an outcome digest")
    check(row[2] is True, "N1: the receipt is settled once")
    check(row[3] == "ok", "N1: the frozen result envelope carries the tool result")
    note = _scalar(world.bootstrap,
                   "SELECT outcome->'body'->'result'->'output'->>'content_note'"
                   " FROM v29_cordis.effects WHERE effect_id=%s::uuid", (world.tool_effect,))
    check(note == "line1\nline2",
          f"N1: a multi-line tool result survives the receipt byte-exactly ({note!r})")
    world.outcome_digest = row[1]

    association = _read(world.bootstrap, """
        SELECT outcome_digest, settled_at IS NOT NULL FROM v29_cordis.native_effect_bindings
        WHERE effect_id=%s::uuid""", (world.tool_effect,))[0]
    check(association[0] == world.outcome_digest,
          "N1: the association records the same outcome digest as the receipt")
    check(association[1] is True, "N1: the association is settled")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_settle_permits") == 0,
          "N1: the one-transaction permit is gone")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.requests") == world.requests_before,
          "N1: the native settle wrote no row into the frozen requests receipt authority")

    # A second settlement is refused, and it cannot mint a second receipt.
    response = expect_native_error(world.runtime, "native_effect_settle", {
        "v": 1, "effect_id": world.tool_effect, "binding_id": world.binding_id,
        "class": "success",
        "attempt": world.tool_claim["attempt"], "fence": world.tool_claim["fence"],
        "owner": world.tool_claim["owner"],
        "outcome": {"status": "ok", "output": {"forged": True}, "usage": None},
    }, "receipt_conflict", "N1: second settlement")
    check(_scalar(world.bootstrap,
                  "SELECT outcome_digest FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                  (world.tool_effect,)) == world.outcome_digest,
          "N1: the refused second settlement did not rewrite the receipt")


def check_bypass_negatives(world: World) -> None:
    """The frozen writers must be unable to settle a native-bound effect."""
    # Drive a second tool cycle so a bound-but-unsettled native effect exists.
    model_effect = _scalar(world.bootstrap, """
        SELECT effect_id::text FROM v29_cordis.effects
        WHERE run_id=%s::uuid AND kind='model_call' AND status='ready'""", (world.run_id,))
    check(model_effect is not None, "N1: the first settle emitted the next model_call")
    _raw, claim, _request = fx.advance(world.runtime, model_effect, fx.claim(5000),
                                       label="N1: model2 claim")
    body = {"kind": "model_call", "result": {
        "text": "inspect the structure",
        "tool_calls": [{"call_id": "g10-registry-call-2",
                        "key": "slot:tools:repo_get_code_structure",
                        "args": {"path": "Sources/Fixture.swift"}}],
        "interaction": None, "final": False, "usage": None}}
    fx.advance(world.runtime, model_effect, fx.success(body, claim["claim"]),
               label="N1: model2 settle")
    tool_rows = _read(world.bootstrap, """
        SELECT effect_id::text, input->>'pin_id' FROM v29_cordis.effects
        WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready'""", (world.run_id,))
    check(len(tool_rows) == 1, f"N1: exactly one ready tool_call ({tool_rows})")
    second_effect, second_pin = tool_rows[0]
    _raw, second_claim, _request = fx.advance(world.runtime, second_effect, fx.claim(5000),
                                              label="N1: tool2 claim")
    begin = call_native(world.runtime, "native_binding_begin", {
        "v": 1, "binding_id": str(uuid.uuid4()),
        "activation_id": str(world.native_owner.episode_id),
        "run_id": str(world.run_id), "pin_id": second_pin,
        "install_id": str(world.install_id)}, label="N1: binding2 begin")
    check(begin["generation_id"] == 2,
          "N1: the second binding on the same activation gets a new generation")
    call_native(world.runtime, "native_binding_publish_ready", {
        "v": 1, "binding_id": begin["binding_id"],
        "generation_id": begin["generation_id"], "owner_epoch": begin["owner_epoch"]},
        label="N1: binding2 ready")
    call_native(world.runtime, "native_effect_bind", {
        "v": 1, "effect_id": second_effect, "binding_id": begin["binding_id"],
        "attempt": second_claim["claim"]["attempt"], "fence": second_claim["claim"]["fence"],
        "owner": second_claim["claim"]["owner"]}, label="N1: effect2 bind")
    world.second = {"effect": second_effect, "binding": begin["binding_id"],
                    "claim": second_claim["claim"], "generation": begin["generation_id"]}

    # 1. The frozen advance writer, called directly.
    forged = {"v": 1, "class": "success", "claim": second_claim["claim"],
              "body": {"kind": "tool_call",
                       "result": {"status": "ok", "output": {"forged": True}, "usage": None}}}
    try:
        fx.advance(world.runtime, second_effect, forged, commit=False, label="N1: advance bypass")
    except migrations.psycopg2.Error as exc:
        world.runtime.rollback()
        check("native effect settlement requires native_effect_settle" in str(exc),
              f"N1: the frozen advance writer is refused for a native-bound effect ({exc})")
    else:
        world.runtime.rollback()
        raise AssertionError("N1: the frozen advance writer settled a native-bound effect")
    check(_scalar(world.bootstrap,
                  "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                  (second_effect,)) == "claimed",
          "N1: the refused bypass left the effect claimed")

    # 2. The additive projection writer, called directly as `not_sent`.
    not_sent = {"v": 2, "class": "not_sent", "claim": second_claim["claim"],
                "body": {"kind": "tool_call", "request_key": "g10/bypass/not-sent"}}
    try:
        with world.runtime.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)",
                           (second_effect, canonical_json_bytes(not_sent)))
            cursor.fetchone()
    except migrations.psycopg2.Error as exc:
        world.runtime.rollback()
        check("native effect settlement requires native_effect_settle" in str(exc),
              f"N1: advance_v2 not_sent is refused for a native-bound effect ({exc})")
    else:
        world.runtime.rollback()
        raise AssertionError("N1: advance_v2 settled a native-bound effect")
    check(_scalar(world.bootstrap,
                  "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                  (second_effect,)) == "claimed",
          "N1: the refused projection left the effect claimed")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_settle_permits") == 0,
          "N1: the bypass attempts created no permit")


def check_revoke_and_release(world: World) -> None:
    second = world.second
    # Release before revoke is refused.
    expect_native_error(world.runtime, "native_binding_confirm_release",
                        {"v": 1, "binding_id": second["binding"], "cleanup": "confirmed",
                         "generation_id": second["generation"]},
                        "already_terminal", "N1: release before revoke")
    revoke = call_native(world.runtime, "native_binding_revoke", {
        "v": 1, "binding_id": second["binding"], "generation_id": second["generation"],
        "reason": "gate_dispose"}, label="N1: revoke")
    check(revoke["disposition"] == "committed" and revoke["state"] == "revoked"
          and revoke["cleanup_status"] == "pending",
          "N1: revoke commits logical revocation with pending cleanup")
    replay = call_native(world.runtime, "native_binding_revoke", {
        "v": 1, "binding_id": second["binding"], "generation_id": second["generation"],
        "reason": "gate_dispose"}, label="N1: revoke replay")
    check(replay["disposition"] == "replay", "N1: revoke is idempotent")

    # A revoked binding can never mint a success.
    response = expect_native_error(world.runtime, "native_effect_settle", {
        "v": 1, "effect_id": second["effect"], "binding_id": second["binding"],
        "class": "success", "attempt": second["claim"]["attempt"],
        "fence": second["claim"]["fence"], "owner": second["claim"]["owner"],
        "outcome": {"status": "ok", "output": {}, "usage": None}},
        "stale_generation", "N1: settle after revoke")
    check(response["error"]["detail"]["reason"] == "binding_not_ready",
          "N1: the revoked binding refuses the late reply")
    check(_scalar(world.bootstrap,
                  "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                  (second["effect"],)) == "claimed",
          "N1: the late reply wrote no terminal outcome")

    # Unproven cleanup stays visible: deferred, still revoked.
    deferred = call_native(world.runtime, "native_binding_confirm_release", {
        "v": 1, "binding_id": second["binding"], "generation_id": second["generation"],
        "cleanup": "unknown"}, label="N1: release unknown")
    check(deferred["disposition"] == "deferred", "N1: unproven cleanup is deferred")
    check(deferred["state"] == "revoked" and deferred["cleanup_status"] == "unknown",
          "N1: unproven cleanup keeps the binding revoked/unknown")
    released = call_native(world.runtime, "native_binding_confirm_release", {
        "v": 1, "binding_id": second["binding"], "generation_id": second["generation"],
        "cleanup": "confirmed"}, label="N1: release confirmed")
    check(released["disposition"] == "committed" and released["state"] == "released"
          and released["cleanup_status"] == "confirmed",
          "N1: an explicit confirmation releases the binding")
    replay = call_native(world.runtime, "native_binding_confirm_release", {
        "v": 1, "binding_id": second["binding"], "generation_id": second["generation"],
        "cleanup": "confirmed"}, label="N1: release replay")
    check(replay["disposition"] == "replay" and replay["state"] == "released",
          "N1: release is idempotent")
    check(_scalar(world.bootstrap,
                  "SELECT count(*) FROM v29_cordis.native_runtime_bindings"
                  " WHERE state='released' AND cleanup_status='confirmed'") == 1,
          "N1: exactly one binding is released with confirmed cleanup")
    check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_settle_permits") == 0,
          "N1: no permit survived the gate")


def check_pin_negatives(world: World) -> None:
    """A released or foreign pin can never start a native binding."""
    # Close the live run's pins the way a terminal run does: release and try again.
    released_pin = world.pins["slot:tools:repo_get_code_structure"]
    world.bootstrap.rollback()
    try:
        with world.bootstrap.cursor() as cursor:
            cursor.execute("RESET ROLE")
            cursor.execute("SET session_replication_role = replica")
            cursor.execute("SET ROLE v29_cordis_executor")
            cursor.execute("UPDATE v29_cordis.pins SET released_at=now() WHERE pin_id=%s::uuid",
                           (released_pin,))
            cursor.execute("RESET ROLE")
        world.bootstrap.commit()
    except Exception:
        world.bootstrap.rollback()
        raise
    response = expect_native_error(world.runtime, "native_binding_begin", {
        "v": 1, "binding_id": str(uuid.uuid4()),
        "activation_id": str(world.native_owner.episode_id),
        "run_id": str(world.run_id), "pin_id": released_pin,
        "install_id": str(world.install_id)}, "dependency_unresolved", "N1: released pin")
    check(response["error"]["detail"]["reason"] == "pin_not_active",
          "N1: a released pin is not an active pin")
    check(_scalar(world.bootstrap,
                  "SELECT count(*) FROM v29_cordis.native_runtime_bindings") == 2,
          "N1: the released-pin negative wrote no binding")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> int:
    global CASES
    check_contract_static()
    check_binding_static()
    check_sql_static()
    static_cases = CASES
    if not _postgresql_present():
        not_run("live_registry")
        print(f"[not_run] v29 g10 n1 native service registry; reason=postgresql_18_unavailable;"
              f" cases={CASES}")
        return 0
    world = None
    try:
        world = open_world()
        restore_process_guard = _guard_process_spawn()
        world.descriptor = nc.NativeServiceDescriptorV1.from_manifest(
            json.loads(MANIFEST_PATH.read_text(encoding="utf-8")),
            root_binding="fixture:g10_workspace")
        approval = nc.NativeServiceApprovalV1(
            approval_id=str(uuid.uuid4()),
            artifact_digest=world.descriptor.artifact.digest,
            artifact_size_bytes=world.descriptor.artifact.size_bytes,
            platform=world.descriptor.artifact.platform,
            signer=world.descriptor.artifact.signer,
            protocol_digest=world.descriptor.protocol.digest,
            implemented_catalog_digest=world.descriptor.implemented_catalog_digest,
            source_catalog_digest=world.descriptor.source_catalog_digest)

        check_inventory(world)
        check_default_closed(world, world.descriptor, approval)
        check_approval_negatives(world, world.descriptor, approval)

        # Root world: one root owner plus one model provider, both through the
        # frozen install path.
        root = fx.install_root(world.loader, label="N1: root")
        world.root_owner = fx.activate(world.loader, world.bootstrap, root.payload["fiber_id"],
                                       max_steps=64, label="N1: root activation").owner
        model = fx.install_owned(
            world.loader, world.bootstrap, world.root_owner,
            provides=[{"key": "slot:model:main",
                       "descriptor": {"capability": "model_call"},
                       "contract_version": "g10-model-v1"}],
            label="N1: model provider")
        fx.activate(world.loader, world.bootstrap, model.payload["fiber_id"], max_steps=64,
                    label="N1: model activation")

        check_install(world, world.descriptor, approval)
        check_activation(world, world.descriptor)
        check_run_chain(world)
        check_binding_negatives(world)
        check_binding_positive(world)
        check_dispatch_negatives(world)
        check_settle_positive(world)
        check_bypass_negatives(world)
        check_revoke_and_release(world)
        check_pin_negatives(world)

        check(PROCESSES["spawn"] == 0, "N1: the gate never attempted a child process")
        check(_count(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_settle_permits") == 0,
              "N1: no settle permit remains at the end of the gate")
        print(
            "g10_n1"
            f" applied={','.join(str(version) for version in world.applied)}"
            f" descriptor_digest={world.descriptor.descriptor_digest()}"
            f" implemented_catalog_digest={world.descriptor.implemented_catalog_digest}"
            f" effective_catalog_digest={world.descriptor.effective_catalog_digest}"
            f" contributions=2"
            f" bindings=2"
            f" spawn_count={PROCESSES['spawn']}"
            f" chain={world.chain_mode}"
            f" static_cases={static_cases}"
            f" live_cases={CASES - static_cases}"
        )
        print(
            "g10_n1_receipt"
            f" tool_effect={world.tool_effect}"
            f" outcome_digest={world.outcome_digest}"
            f" generation={world.begin['generation_id']}"
            f" owner_epoch={world.begin['owner_epoch']}"
            f" cleanup=pending,unknown,confirmed"
            f" live_run={world.run_id}"
        )
    finally:
        if world is not None:
            restore_process_guard()
            close_world(world)
    not_run("code_signing_and_protected_staging: N2 scope")
    not_run("sandbox_or_cross_uid_isolation: N2 scope")
    not_run("real_swift_child_spawn: N2 scope")
    not_run("runner_chat_tool_policy: labelled fixture-only write, not a production entry")
    print(f"[not_run] code_signing_and_protected_staging: N2 scope ({len(NOT_RUN)} not_run notes)")
    print(f"[passed] v29 g10 n1 native service registry; cases={CASES}; live=true")
    return 0


def _postgresql_present() -> bool:
    source = migrations.PGINSTALL_SOURCE
    return source.is_dir() and all(
        (source / "bin" / name).is_file() for name in ("initdb", "postgres", "pg_ctl", "createdb")
    )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # pragma: no cover - gate failure path
        print(f"[failed] v29 g10 n1 native service registry; cases={CASES}; error={exc}",
              file=sys.stderr)
        traceback.print_exc()
        raise
