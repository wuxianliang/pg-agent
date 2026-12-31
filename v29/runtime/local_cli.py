"""V29 G8-A offline diagnostic CLI for the local prefabricated agent.

Usage::

    uv run --frozen python -m v29.runtime.local_cli --offline --prompt "..."

The CLI owns one disposable scratch cluster, provisions the frozen ``g4v2``
profile, starts exactly one run, drives it through the production offline
model/tool loop, prints one JSON summary (status, run id, effect counts, step
counts), then closes every connection and destroys the cluster.

Exit codes: ``0`` the run reached ``terminal_success``; ``1`` the run or an
internal step did not succeed; ``2`` a precondition is missing (offline flag,
prompt, or the relocatable PostgreSQL install).
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from typing import Any

import v29.migrations as migrations

from v29.runtime.local_agent import LocalAgent, PROFILE, ProvisioningError, provision
from v29.runtime.local_control import LocalControl

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_PRECONDITION = 2
DEFAULT_CLIENT_SESSION_KEY = "g8-local-cli-session"


def _emit(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))


def _finalize(agent: LocalAgent | None, cluster: Any) -> bool:
    """Close every connection and destroy the disposable cluster."""
    if agent is not None:
        agent.close()
    try:
        cluster.destroy()
    except BaseException:  # noqa: BLE001 - reported through the cleanup proof
        return False
    return migrations._cleanup_proof_ok(cluster.cleanup_proof)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m v29.runtime.local_cli",
        description="Offline V29 G8-A local agent diagnostic (no provider socket).",
    )
    parser.add_argument("--offline", action="store_true",
                        help="required: A1 supports only the socket-free fake provider")
    parser.add_argument("--prompt", required=True, help="local prompt text for the run")
    parser.add_argument("--client-session-key", default=DEFAULT_CLIENT_SESSION_KEY)
    parser.add_argument("--request-key", default=None)
    args = parser.parse_args(argv)

    if not args.offline:
        _emit({"status": "not_requested", "reason": "offline_required",
               "detail": "A1 has no live provider path; pass --offline"})
        return EXIT_PRECONDITION
    prompt = args.prompt
    if not isinstance(prompt, str) or not prompt:
        _emit({"status": "not_run", "reason": "prompt_absent"})
        return EXIT_PRECONDITION

    try:
        cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g8-local-cli")
    except migrations.PostgreSQLUnavailable:
        _emit({"status": "not_run", "reason": "postgresql_unavailable"})
        return EXIT_PRECONDITION

    agent: LocalAgent | None = None
    exit_code = EXIT_FAILED
    summary: dict[str, Any] = {"status": "failed", "reason": "unexpected"}
    try:
        provisioned = provision(cluster)
        agent = LocalAgent(provisioned)
        control = LocalControl(agent, authorized_principals=(provisioned.runtime.login,))
        request_key = args.request_key or ("g8-cli-" + uuid.uuid4().hex)
        start = control.start({
            "v": 1,
            "principal": provisioned.runtime.login,
            "client_session_key": args.client_session_key,
            "request_key": request_key,
            "text": prompt,
        })
        if not start["ok"]:
            summary = {"status": "start_rejected", "start": start}
        else:
            drives = control.run_pending()
            snapshot = control.snapshot({
                "v": 1,
                "principal": provisioned.runtime.login,
                "session_id": start["session_id"],
                "run_id": start["run_id"],
                "generation": start["generation"],
            })
            summary = {
                "status": snapshot["status"] if snapshot["ok"] else "snapshot_rejected",
                "offline": True,
                "profile": PROFILE,
                "prompt": prompt,
                "session_id": start["session_id"],
                "run_id": start["run_id"],
                "generation": start["generation"],
                "start_disposition": start["disposition"],
                "wake": start["wake"],
                "drives": drives,
                "snapshot": snapshot,
                "steps": {
                    "settled": snapshot["steps_settled"] if snapshot["ok"] else None,
                    "remaining": snapshot["remaining_steps"] if snapshot["ok"] else None,
                },
                "effects": snapshot["effects"] if snapshot["ok"] else None,
            }
            exit_code = EXIT_OK if snapshot["ok"] and snapshot["status"] == "terminal_success" else EXIT_FAILED
    except ProvisioningError:
        summary = {"status": "provisioning_failed", "reason": "provisioning_failed"}
        exit_code = EXIT_FAILED
    except Exception as exc:  # noqa: BLE001 - the CLI reports, never hides
        summary = {"status": "failed", "reason": type(exc).__name__}
        exit_code = EXIT_FAILED
    finally:
        cleanup_ok = _finalize(agent, cluster)
    summary["cleanup"] = "complete" if cleanup_ok else "incomplete"
    if not cleanup_ok:
        exit_code = EXIT_FAILED
    _emit(summary)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
