"""Explicit real-provider V24 smoke through LiteLLM (step-5-preview).

This is a controlled, user-requested probe, not a default gate.  It opens one
short V24 session against a disposable PostgreSQL fixture, asks the real
LiteLLM model to call ``cogcode_skeleton`` and ``cogcode_analyze``, and prints
only status/counts.  It never prints prompts, model content, reasoning,
credentials or the journal body.

Usage:
    STEPFUN_API_KEY=... STEPFUN_CODING_PLAN_API=https://... \
      v24/ui/.venv/bin/python v24/ui/litellm_session.py --real-provider-smoke

No flag prints ``not_requested`` and exits 0.  Missing credentials print
``credentials_absent`` and exit 2 without constructing an adapter or database.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

IR = {
    "schema_version": 1,
    "skeleton_key": "litellm-step5-smoke",
    "modules": [{
        "module": "task_system.priority",
        "path": "src/task_system/priority.py",
        "stub_path": "skeleton/task_system/priority.pyi",
        "symbols": [{
            "symbol_key": "task_system.priority:prioritize:function",
            "kind": "function",
            "qualname": "prioritize",
            "params": [{"name": "now", "kind": "keyword_only",
                        "annotation": "int", "default": "REQUIRED"}],
            "returns": "int",
        }],
    }],
}

SOURCE = '''"""Priority smoke source."""


def prioritize(*, now: int) -> int:
    return now + 1
'''

PROMPT = (
    "You are testing two read-only tools. "
    "First call cogcode_skeleton exactly once with this JSON object as `ir`: "
    + json.dumps(IR, ensure_ascii=False, separators=(",", ":"))
    + ". Then call cogcode_analyze exactly once with paths "
    '["src/task_system/priority.py"]. Do not call any other tool. '
    'After both tools return, answer with the single word "done".'
)


def _popen_without_uv(real):
    def popen(cmd, *args, **kwargs):
        if isinstance(cmd, list) and cmd[:2] == ["uv", "run"]:
            cmd = [sys.executable, *cmd[3:]]
        return real(cmd, *args, **kwargs)
    return popen


def _credentials():
    model = os.environ.get("V24_LITELLM_MODEL", "step-5-preview")
    api_base = (os.environ.get("V24_LITELLM_API_BASE")
                or os.environ.get("STEPFUN_CODING_PLAN_API"))
    api_key = (os.environ.get("V24_LITELLM_API_KEY")
               or os.environ.get("STEPFUN_API_KEY"))
    return model, api_base, api_key


def _env(db, work: Path):
    root = work.resolve()
    for name in ("workspace", "spawn", "spill", "skills"):
        (root / name).mkdir(exist_ok=True)
    return type("LitellmSessionEnv", (), {
        "repo_root": ROOT, "data_dir": root, "db_name": db.name,
        "socket_dir": Path("/tmp"), "port": 0,
        "maintenance_dsn": db.maintenance_dsn,
        "admin_dsn": db.role_dsn("admin"),
        "service_dsn": db.role_dsn("service"),
        "journal_path": root / "journal.jsonl",
        "spawn_dir": root / "spawn",
        "workspace_root": root / "workspace",
        "spill_root": root / "spill",
        "skills_root": root / "skills",
    })()


def _run(db, work: Path, *, model: str, api_base: str, api_key: str) -> dict:
    from v24.host.litellm_provider import LiteLLMAdapter
    from v24.host.tool_results import join_content
    from v24.ui import catalog
    from v24.ui.control import AgentRuntime

    env = _env(db, work)
    (env.workspace_root / "src" / "task_system").mkdir(parents=True)
    (env.workspace_root / "src" / "task_system" / "priority.py").write_text(
        SOURCE, encoding="utf-8")
    adapter = LiteLLMAdapter(
        model=model, api_base=api_base, api_key=api_key, timeout_s=180.0,
        body_byte_ceiling=catalog.REAL_UI_LIMITS.body_byte_ceiling)
    rt = AgentRuntime(env, mode="real", adapter=adapter)
    try:
        realm = "litellm-" + uuid.uuid4().hex[:8]
        scope = rt.create_scope(realm)
        families = catalog.families(realm, "cogcode")
        rt.install_tools(scope, families)
        run, _ = rt.start_run(
            scope, rt.fiber_for(scope, "v24.ui.pi_tools"),
            [{"role": "user", "content": PROMPT}], toolset="cogcode",
            budget={"steps": 8, "tool_calls": 4, "tokens": 30000,
                    "wall_ms": 300000},
            key="litellm-smoke-" + uuid.uuid4().hex)
        timeline = []
        report = rt.drive(scope, on_effect=timeline.append)
        pins = rt.db.host_run_pins(run, None, 64).get("items", [])
        tools = [effect for effect in timeline
                 if effect.get("kind") == "tool_call"]
        keys = []
        statuses = {}
        for effect in tools:
            request = effect.get("request") or {}
            key = request.get("key")
            if isinstance(key, str):
                keys.append(key)
            content = (effect.get("outcome", {}).get("body", {})
                       .get("result", {}).get("output", {}).get("content"))
            text = join_content(content) if isinstance(content, list) else ""
            try:
                parsed = json.loads(text) if text else {}
            except (TypeError, json.JSONDecodeError):
                parsed = {}
            statuses[key] = (parsed.get("status")
                             if key == "cogcode_skeleton"
                             else parsed.get("mode")
                             if key == "cogcode_analyze" else None)
        dispatch = [row for row in rt.journal.records
                    if row.get("event_type") == "dispatch_started"]
        summary_ok = (report.status == "completed"
                   and report.final_text == "done"
                   and "cogcode_skeleton" in keys
                   and "cogcode_analyze" in keys
                   and statuses.get("cogcode_skeleton") == "pass"
                   and statuses.get("cogcode_analyze") == "cpython_only"
                   and all(effect.get("status") == "succeeded"
                           for effect in tools))
        summary = {
            "ok": summary_ok,
            "status": report.status,
            "final_text": report.final_text,
            "pins": len(pins),
            "provider_calls": sum(1 for row in rt.journal.records
                                  if row.get("event_type") == "dispatch_started"
                                  and row.get("payload", {}).get("kind")
                                  == "model_call"),
            "tool_keys": keys,
            "skeleton_status": statuses.get("cogcode_skeleton"),
            "analysis_mode": statuses.get("cogcode_analyze"),
            "tool_effects": len(tools),
            "effect_count": len(timeline),
            "dispatch_pairs": len(dispatch),
            "workspace": str(env.workspace_root) if not summary_ok else None,
            "journal": str(env.journal_path) if not summary_ok else None,
        }
        return summary
    finally:
        rt.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--real-provider-smoke", action="store_true")
    args = parser.parse_args(argv)
    if not args.real_provider_smoke:
        print("not_requested")
        return 0
    model, api_base, api_key = _credentials()
    if not api_base or not api_key:
        print("credentials_absent")
        return 2
    import v24.s1.setup_db as setup_module
    real_popen = setup_module.subprocess.Popen
    work = Path(tempfile.mkdtemp(prefix="v24-litellm-session-"))
    os.chmod(work, 0o700)
    summary = None
    try:
        with patch.object(setup_module.subprocess, "Popen",
                          _popen_without_uv(real_popen)):
            with setup_module.setup_db() as db:
                summary = _run(db, work, model=model, api_base=api_base,
                               api_key=api_key)
    finally:
        # Keep the private journal/workspace only when the smoke failed.
        if summary is not None and summary.get("ok"):
            shutil.rmtree(work, ignore_errors=True)
        elif summary is not None:
            print(f"evidence_dir={work}", flush=True)
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0 if summary and summary.get("ok") else 3


if __name__ == "__main__":
    raise SystemExit(main())
