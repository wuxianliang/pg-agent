#!/usr/bin/env python3
"""V29 G8-F F2a: security and resource matrix.

This gate adds only tests.  It is offline: no network, no provider, no
production write.  It re-executes the trust-root refusal matrix on the real
native admission library, proves the measured mode/ownership semantics, scans
the tracked public surface for credential leakage, checks that the child
descriptor strips provider credentials, bounds the agent loop, and covers the
truncated-CAS fail-closed path.

Rows that a separate gate already owns are recorded as ``reused`` with their
``source`` and are not counted as cases here (``F2-SEC-004``, ``F2-SEC-005``,
``F2-SEC-006``, ``F2-RES-001`` .. ``F2-RES-004``, ``F2-RES-006``).

``F2-SEC-002`` (admission-verified-then-replaced, i.e. the *use-point* replace
window) is ``NOT_RUN: use_point_not_observable`` with zero cases: the Python
binding exposes only the one-shot ``admit()`` probe, the real launch path
(``admit_launch_path`` in Rust) has no Python observation surface, and a
dev/ino comparison cannot detect same-inode content replacement.  The
per-call re-evaluation checks below are supplementary evidence only and are
**not** counted as a PASS for that row (Oracle change-control 2026-12-31,
sha256 ``799e3781…``).

Exit 0 on success.  Run as ``uv run --frozen python v29/tests/test_security_matrix.py``.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.exec.process import TrustedRoots, admit, make_process_descriptor, require_admitted  # noqa: E402
from v29.runtime.gateway import ExecutionResult  # noqa: E402
from v29.runtime.worker import DriverStep, RunObservation, RuntimeWorker  # noqa: E402
from v29.streams.payload_store import ImmutableByteStore, PayloadUnavailable  # noqa: E402

CASES = 0
VECTORS: dict[str, dict[str, Any]] = {}


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def supplementary(value: bool, detail: str) -> None:
    """Assert a supporting fact without counting it as a matrix case.

    Used by ``F2-SEC-002``, whose row is ``NOT_RUN`` and therefore must not add
    cases (a NOT_RUN row never counts toward the matrix denominator).
    """

    if not value:
        raise AssertionError(detail)


def record(vector: str, verdict: str, **detail: Any) -> None:
    VECTORS[vector] = {"verdict": verdict, **detail}


def reused(vector: str, source: str, detail: str) -> None:
    VECTORS[vector] = {"verdict": "reuse", "source": source, "detail": detail}


def _script(directory: str, name: str = "run.sh", mode: int = 0o600) -> str:
    path = os.path.join(directory, name)
    Path(path).write_text("#!/bin/sh\nexit 0\n")
    os.chmod(path, mode)
    return path


# ---------------------------------------------------------------------------
# F2-SEC-001: the eleven numbered trust-root scenarios
# ---------------------------------------------------------------------------


def trust_root_matrix() -> None:
    uid = os.getuid()
    with tempfile.TemporaryDirectory(prefix="g8f-sec-") as base:
        root = os.path.join(base, "root")
        os.mkdir(root, 0o700)
        roots = TrustedRoots.from_paths([root], uid)

        good = _script(root)
        check(admit(good, roots).admitted, "SEC-001/1 a clean script inside the root is admitted")
        check(require_admitted(good, roots).admitted, "SEC-001/1 require_admitted returns the decision")

        check(admit("run.sh", roots).code == "not_absolute",
              "SEC-001/2 a relative path is refused before any filesystem work")
        check(admit(os.path.join(root, "..", "root", "run.sh"), roots).code == "unclean_path",
              "SEC-001/3 a path containing .. is refused")

        outside = os.path.join(base, "outside")
        os.mkdir(outside, 0o700)
        escaped = _script(outside)
        link = os.path.join(root, "link.sh")
        os.symlink(escaped, link)
        check(admit(link, roots).code == "escape",
              "SEC-001/4 a symlink out of the root is refused after canonicalization")

        inside_target = _script(root, "target.sh")
        inside_link = os.path.join(root, "inside.sh")
        os.symlink(inside_target, inside_link)
        check(admit(inside_link, roots).admitted,
              "SEC-001/5 a symlink that stays inside the root is admitted")

        writable = _script(root, "writable.sh", mode=0o666)
        check(admit(writable, roots).code == "writable_by_group_or_world",
              "SEC-001/6 a world-writable script is refused")
        group_writable = _script(root, "group.sh", mode=0o660)
        check(admit(group_writable, roots).code == "writable_by_group_or_world",
              "SEC-001/6 a group-writable script is refused")

        check(admit(os.path.join(root, "absent.sh"), roots).code == "missing",
              "SEC-001/7 a missing script is refused, not skipped")
        check(admit(root, roots).code == "not_regular_file", "SEC-001/8 a directory is refused")

        loose = os.path.join(base, "loose")
        os.mkdir(loose, 0o777)
        os.chmod(loose, 0o777)
        loose_script = _script(loose)
        check(admit(loose_script, TrustedRoots.from_paths([loose], uid)).code
              == "writable_by_group_or_world",
              "SEC-001/9 a world-writable root is refused")
        check(admit(good, TrustedRoots.from_paths([], uid)).code == "escape",
              "SEC-001/10 no trusted root means no admission")
        try:
            require_admitted(os.path.join(root, "absent.sh"), roots)
            check(False, "SEC-001/11 require_admitted must raise on refusal")
        except PermissionError as exc:
            check("missing" in str(exc), "SEC-001/11 the refusal names its reason")

        record("F2-SEC-001", "pass", admission_codes=[
            "not_absolute", "unclean_path", "escape", "writable_by_group_or_world",
            "missing", "not_regular_file", "permission_error"],
            source="test_g3_process_security.py (13 cases, re-executed here)")


# ---------------------------------------------------------------------------
# F2-SEC-002: admission verified then replaced at the use point
# ---------------------------------------------------------------------------


def use_point_replace_matrix() -> None:
    uid = os.getuid()
    with tempfile.TemporaryDirectory(prefix="g8f-sec2-") as base:
        root = os.path.join(base, "root")
        os.mkdir(root, 0o700)
        roots = TrustedRoots.from_paths([root], uid)
        target = _script(root, "swap.sh", mode=0o600)
        first = admit(target, roots)
        supplementary(first.admitted, "SEC-002S the first admission succeeds")

        # Supplementary: the decision is re-evaluated per call, so a replacement
        # that violates a boundary is refused on the next use.
        replacement = _script(root, "swap.sh", mode=0o666)
        second = admit(replacement, roots)
        supplementary(second.refused and second.code == "writable_by_group_or_world",
                      f"SEC-002S a replaced file is re-checked and refused: {second}")

        # Supplementary: deleting the admitted target is refused on the next use.
        os.unlink(target)
        third = admit(target, roots)
        supplementary(third.refused and third.code == "missing",
                      f"SEC-002S a vanished target is refused, not cached: {third}")

        # Supplementary: retargeting the path to an out-of-root file is refused.
        outside = os.path.join(base, "outside2")
        os.mkdir(outside, 0o700)
        escaped = _script(outside, "outside.sh")
        os.symlink(escaped, target)
        fourth = admit(target, roots)
        supplementary(fourth.refused and fourth.code == "escape",
                      f"SEC-002S a retargeted symlink is refused: {fourth}")

    # The use-point replace window itself has no Python observation surface.
    record("F2-SEC-002", "not_run", reason="use_point_not_observable", cases=0,
           supplementary="per-call re-evaluation only; not a PASS for this row",
           detail=("v29_process_admit exposes one-shot admit(); open_admitted has no "
                   "caller; admit_launch_path (process_executor.rs:189-193) performs the "
                   "dev/ino check with no Python binding"))


# ---------------------------------------------------------------------------
# F2-SEC-003: measured mode / ownership semantics (and the plan's mismatch)
# ---------------------------------------------------------------------------


def mode_matrix() -> None:
    uid = os.getuid()
    with tempfile.TemporaryDirectory(prefix="g8f-sec3-") as base:
        root = os.path.join(base, "root")
        os.mkdir(root, 0o700)
        roots = TrustedRoots.from_paths([root], uid)

        for mode in (0o600, 0o640, 0o644, 0o700, 0o750, 0o755):
            path = _script(root, f"m{mode:o}.sh", mode=mode)
            check(admit(path, roots).admitted,
                  f"SEC-003 a {mode:04o} script without group/world write is admitted")

        for mode in (0o620, 0o602, 0o660, 0o606, 0o666, 0o777):
            path = _script(root, f"r{mode:o}.sh", mode=mode)
            check(admit(path, roots).code == "writable_by_group_or_world",
                  f"SEC-003 a {mode:04o} script is refused")

        # The directory mode gate is the same group/world-write bit, not "0700".
        for mode, admitted in ((0o700, True), (0o750, True), (0o755, True), (0o770, False)):
            directory = os.path.join(base, f"d{mode:o}")
            os.mkdir(directory, mode)
            os.chmod(directory, mode)
            script = _script(directory)
            decision = admit(script, TrustedRoots.from_paths([directory], uid))
            check(decision.admitted is admitted,
                  f"SEC-003 a {mode:04o} root is admitted={admitted}: {decision}")
            os.unlink(script)

        # A root owned by another uid cannot be trusted.
        foreign = os.path.join(base, "foreign")
        os.mkdir(foreign, 0o700)
        foreign_script = _script(foreign)
        decision = admit(foreign_script, TrustedRoots.from_paths([foreign], uid + 1))
        check(decision.code == "wrong_owner",
              f"SEC-003 a root with the wrong owner is refused: {decision}")

        record("F2-SEC-003", "pass",
               mode_bits="group/world-write gate (0o022), not an exact 0600/0700 gate",
               deviation=("the plan's 'non-0700 dir / non-0600 script must be refused' does not "
                          "match the frozen implementation; the actual rule is owner match + "
                          "no group/world write"))
        record("F2-SEC-003N", "not_run", reason="launch_admission_not_exposed_to_python", cases=0,
               detail=("the native artifact/launch path is admitted by Rust admit_launch_path, which"
                       " has no Python binding; not counted as a PASS for the artifact half"))


# ---------------------------------------------------------------------------
# F2-CRED-001: no credential or reasoning material on the public surface
# ---------------------------------------------------------------------------


SECRET_PATTERNS = (
    ("openai_style_key", re.compile(r"sk-[A-Za-z0-9_-]{24,}")),
    ("authorization_header", re.compile(r"Authorization\s*:\s*Bearer\s+[A-Za-z0-9._-]{20,}", re.I)),
    ("reasoning_blob", re.compile(r"\"reasoning_content\"\s*:\s*\"[^\"]{40,}")),
    ("resume_token", re.compile(r"resume[_-]?token\"?\s*[:=]\s*\"?[A-Za-z0-9_-]{32,}", re.I)),
    ("provider_key_assignment", re.compile(r"(DEEPSEEK|OPENAI|STEPFUN)_API_KEY\s*=\s*[A-Za-z0-9_-]{20,}")),
)

# The red line is about the *published evidence surface* this track owns, not
# about every historical document that names a contract field.
EVIDENCE_ARTIFACTS = (
    "v29/README.md",
    "docs/reviews/v29-conformance-matrix.md",
    "docs/reviews/v29-deviation-ledger.md",
    "docs/reviews/v29-final-review.md",
    "docs/reviews/v29-g8s-conformance-matrix.md",
    "docs/reviews/v29-g8s-deviation-ledger.md",
    "docs/reviews/v29-g8s-authority-addendum.md",
    "docs/reviews/v29-g8s-retention-addendum.md",
    "docs/tutorials/v29-plugin-authoring.md",
    "docs/runbooks/v29-operations.md",
    "v29/tests/test_crash_matrix.py",
    "v29/tests/test_observer_isolation.py",
    "v29/tests/test_security_matrix.py",
    "v29/tests/test_restore.py",
    "v29/tests/stream_restore_fixture.py",
)


def credential_scan() -> None:
    tracked = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.split("\0")
    files = [item for item in tracked if item]
    check(len(files) > 200, f"SEC-CRED the tracked file set is populated: {len(files)}")
    forbidden_names = [item for item in files
                       if re.search(r"(^|/)(\.env(\..*)?|id_rsa|id_ed25519|credentials\.json)$", item)
                       or item.endswith((".pem", ".p12", ".keystore"))]
    check(not forbidden_names, f"SEC-CRED no key-like file is tracked: {forbidden_names}")

    scanned = 0
    hits: list[str] = []
    for relative in EVIDENCE_ARTIFACTS:
        path = ROOT / relative
        if not path.is_file():
            continue
        scanned += 1
        text = path.read_text(encoding="utf-8", errors="strict")
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                hits.append(f"{relative}:{name}")
    check(scanned >= 8, f"SEC-CRED the published evidence surface is actually present: {scanned}")
    check(not hits, f"SEC-CRED the published evidence carries no secret pattern: {hits}")

    # The child descriptor never inherits a provider credential.
    os.environ["V29_G8F_CRED_SENTINEL"] = "not-a-key"
    try:
        descriptor = make_process_descriptor(
            artifact_path="/bin/echo", argv0="/bin/echo", cwd="/tmp",
            approval_id="g8f-cred", tool="read",
        )
    finally:
        os.environ.pop("V29_G8F_CRED_SENTINEL", None)
    child_env = descriptor.get("env") or {}
    check(isinstance(child_env, dict), "SEC-CRED the descriptor carries a child env map")
    check(set(child_env) == {"LANG", "PATH", "PYTHONIOENCODING"},
          f"SEC-CRED the child env is a closed allowlist: {sorted(child_env)}")
    joined = json.dumps(child_env)
    check("V29_G8F_CRED_SENTINEL" not in joined and "API_KEY" not in joined,
          "SEC-CRED the child env does not inherit provider credentials")

    # Private evidence stays private and gitignored.
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    check("prompt-exports/" in ignored, "SEC-CRED prompt-exports stays gitignored")
    # This track's own raw evidence must be 0600.  Historical files written by
    # earlier milestones are outside the G8-F write set and are only counted.
    private = ROOT / "prompt-exports"
    pre_existing_loose = 0
    if private.is_dir():
        own = list((private / "f0-gates").rglob("*")) if (private / "f0-gates").is_dir() else []
        own += list(private.glob("oracle-chat-2026-12-31-*.md"))
        own += list(private.glob("g8f-round*"))
        loose = [str(path.relative_to(ROOT)) for path in own
                 if path.is_file() and stat.S_IMODE(path.stat().st_mode) & 0o077]
        check(not loose, f"SEC-CRED this track's raw evidence is 0600: {loose[:5]}")
        check(bool(own), "SEC-CRED this track has raw evidence to check")
        pre_existing_loose = sum(
            1 for path in private.glob("*")
            if path.is_file() and stat.S_IMODE(path.stat().st_mode) & 0o077)
    record_info = {"pre_existing_loose_files": pre_existing_loose}
    record("F2-CRED-001", "pass", credential_scan="clean",
           files_scanned=scanned, child_env="allowlist", private_evidence="0600+ignored",
           pre_existing_loose_files=pre_existing_loose,
           residual=("prompt-exports/ holds historical 0644 files from earlier milestones; "
                     "they are gitignored and outside the G8-F write set (disclosed, not fixed)"))


# ---------------------------------------------------------------------------
# F2-RES-005: agent-loop bound (run level), separated from the wasm step budget
# ---------------------------------------------------------------------------


class _LoopDriver:
    """A duck-typed DriverPort that always has another effect to serve."""

    def __init__(self) -> None:
        self.settle_calls = 0
        self.steps_served = 0
        self.refresh_calls = 0

    def refresh(self, run_id: str) -> dict[str, Any]:
        self.refresh_calls += 1
        return {"run_id": run_id}

    def observe(self, run_id: str) -> RunObservation:
        return RunObservation(run_id=run_id, status="running", terminal=False,
                              blocked_unknown=False)

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None:
        if self.steps_served >= 10:
            return None
        self.steps_served += 1
        return DriverStep(effect_id=f"g8f-eff-{self.steps_served}",
                          token={"owner": "g8f", "attempt": 1, "fence": 1},
                          kind="tool_call", input={"kind": "tool_call"}, context={})

    def settle(self, run_id: str, effect_id: str, token: Any, outcome: Any) -> dict[str, Any]:
        self.settle_calls += 1
        return {"disposition": "committed", "effect_id": effect_id}


class _OkGateway:
    def __init__(self) -> None:
        self.sends = 0

    def start(self, run_id: str, identity: Any, fence: Any) -> dict[str, Any]:
        return {"run_id": run_id}

    def send(self, owner: Any, dispatch: Any) -> ExecutionResult:
        self.sends += 1
        return ExecutionResult("responded_ok", value={"status": "ok", "output": {"value": 1}},
                               settlement="eligible")

    def close(self, owner: Any) -> None:
        return None


def agent_loop_budget() -> None:
    for max_steps in (1, 2, 5):
        driver = _LoopDriver()
        gateway = _OkGateway()
        worker = RuntimeWorker(driver, gateway, max_steps=max_steps)
        result = worker.drive("g8f-loop-run")
        check(result["steps"] == max_steps,
              f"RES-005 max_steps={max_steps} bounds the run loop: {result['steps']}")
        check(driver.settle_calls == max_steps,
              f"RES-005 one settle per served effect at max_steps={max_steps}: {driver.settle_calls}")
        check(gateway.sends == max_steps,
              f"RES-005 one send per served effect at max_steps={max_steps}: {gateway.sends}")
        check(driver.steps_served == max_steps,
              f"RES-005 the loop asks for no extra effect after the bound: {driver.steps_served}")
        check(result["terminal"] is False,
              f"RES-005 exhausting the run bound is not a terminal success: {result['terminal']}")
        check(result["status"] == "running",
              f"RES-005 the run stays non-terminal instead of fabricating success: {result['status']}")
    record("F2-RES-005", "pass", run_level_bound="max_steps", step_level_bound="reused F2-RES-001",
           separation="run bound never consumes wasm fuel; the wasm budget is per step",
           terminal_claim="none (budget exhaustion is not success)")
    record("F2-RES-005T", "not_run", reason="token_and_wall_clock_budget_absent", cases=0,
           detail="this profile carries only budget={'steps':N}; no token or wall-clock run budget exists")
    record("F2-RES-005R", "not_run", reason="loop_budget_stop_recovery_not_emitted", cases=0,
           detail="worker stops at max_steps without a stop_recovery marker; not claimed as covered")


# ---------------------------------------------------------------------------
# F2-RES-007: truncated CAS bytes fail closed (no synthetic text, no resend)
# ---------------------------------------------------------------------------


def truncated_cas() -> None:
    with tempfile.TemporaryDirectory(prefix="g8f-cas-") as base:
        store = ImmutableByteStore(base, run_id="00000000-0000-0000-0000-000000000001")
        payload = b"truncated-cas-alpha"
        chunk = store.put(payload)
        check(Path(chunk.path).stat().st_size == len(payload), "RES-007 the chunk is durable")
        check(store.read(chunk.payload_ref) == payload, "RES-007 the intact chunk reads back")
        original = Path(chunk.path).read_bytes()
        Path(chunk.path).write_bytes(original[: len(original) // 2])
        refused_reason: str | None = None
        returned: Any = None
        try:
            returned = store.read(chunk.payload_ref)
        except (PayloadUnavailable, Exception) as exc:  # noqa: BLE001 - fail-closed shape
            refused_reason = f"{type(exc).__name__}:{getattr(exc, 'reason', '')}".strip(":")
        check(returned is None, "RES-007 a truncated chunk never returns partial bytes")
        check(refused_reason is not None
              and refused_reason.split(":")[0] in {"PayloadUnavailable", "PayloadIntegrityError"},
              f"RES-007 a truncated chunk is refused fail-closed: {refused_reason}")
        record("F2-RES-007", "pass", truncated_cas_reason=refused_reason,
               synthetic_text=0, resends=0,
               stream_level="reused G8S-RR-003 / G8S-RESTORE-001 (test_stream_restore.py 28 cases)")


def reuse_rows() -> None:
    reused("F2-SEC-004", "test_g8_read_http.py",
           "forged principal/run/generation/binding is refused with zero drive (300 cases)")
    reused("F2-SEC-005", "test_cordis_role_audit.py + test_g5_role_audit.py "
           "+ test_g5_executor_role_audit.py + test_g3_sql_role_audit.py",
           "role/ACL regression across the consumed paths (4565 / 542 / 114 cases)")
    reused("F2-SEC-006", "test_g8_model_adapter.py",
           "redirect/non-flash model/missing [DONE] are refused (684 cases)")
    reused("F2-RES-001", "test_g5_executor_budget.py",
           "six hard wasm budgets fail closed with no ok receipt (264 cases)")
    reused("F2-RES-002", "test_g5_executor_firewall.py",
           "trap/cancel/rollback/FATAL never produce an ok receipt (221 cases)")
    reused("F2-RES-003", "test_g5_executor_trust_chain.py",
           "pre-guest trust chain, placeholder cwasm refused, entered=0 (133 cases)")
    reused("F2-RES-004", "test_g5_trust_chain_matrix.py --live",
           "live trust-chain matrix (92 cases)")
    reused("F2-RES-006", "test_cleanup_debt.py + test_native_service_live.py",
           "cleanup failure leaves pending/unknown debt with no finalize_dispose (924 / 118 cases)")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> int:
    global CASES
    CASES = 0
    trust_root_matrix()
    use_point_replace_matrix()
    mode_matrix()
    credential_scan()
    agent_loop_budget()
    truncated_cas()
    reuse_rows()
    executed = sum(1 for item in VECTORS.values() if item["verdict"] == "pass")
    not_run = sum(1 for item in VECTORS.values() if item["verdict"] == "not_run")
    reused_rows = sum(1 for item in VECTORS.values() if item["verdict"] == "reuse")
    print(json.dumps({
        "slice": "g8f-security-matrix",
        "cases": CASES,
        "vectors": VECTORS,
        "executed_vectors": executed,
        "not_run_vectors": not_run,
        "reused_vectors": reused_rows,
    }, sort_keys=True, separators=(",", ":")))
    print(f"[passed] v29 g8f security matrix; cases={CASES}; live=false")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as error:
        print(f"[failed] v29 g8f security matrix; cases={CASES}; error={error}", file=sys.stderr)
        raise SystemExit(1)
