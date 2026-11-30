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

DATA_CONTEXT_PROMPT = (
    "You are testing the context tools. First call manage_selection exactly "
    "once with op \"set\", paths [\"src/task_system/priority.py\"] and mode "
    "\"full\". Then call get_code_structure exactly once. Then call "
    "workspace_context exactly once with include [\"prompt\", \"selection\", "
    "\"code\", \"tokens\"]. Do not call any other tool. After all three "
    "tools return, answer with the single word \"done\"."
)

PROMPT = (
    "You are testing three read-only data-analysis tools. "
    "First call cogcode_data_register exactly once with run_id \"smoke\", "
    "source \"range(5)\" and view \"src\". Then call cogcode_data_query "
    "exactly once with run_id \"smoke\", sql "
    "\"SELECT count(*) AS n FROM src\" and view \"cnt\". Then call "
    "cogcode_data_list exactly once with run_id \"smoke\". Do not call any "
    "other tool. After all three tools return, answer with the single word "
    "\"done\"."
)

CONTEXT_PROMPT = (
    "You are testing the context tools. First call manage_selection exactly "
    "once with op \"set\", paths [\"src/task_system/priority.py\"] and mode "
    "\"full\". Then call get_code_structure exactly once. Then call "
    "workspace_context exactly once with include [\"prompt\", \"selection\", "
    "\"code\", \"tokens\"]. Do not call any other tool. After all three "
    "tools return, answer with the single word \"done\"."
)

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


def _run(db, work: Path, *, model: str, api_base: str, api_key: str,
         toolset: str = "cogcode") -> dict:
    from v24.host.litellm_provider import LiteLLMAdapter
    from v24.host.tool_results import join_content
    from v24.ui import catalog
    from v24.ui.control import AgentRuntime

    env = _env(db, work)
    if toolset == "cogcode_context":
        (env.workspace_root / "src" / "task_system").mkdir(parents=True)
        (env.workspace_root / "src" / "task_system" / "priority.py").write_text(
            SOURCE, encoding="utf-8")
        prompt = CONTEXT_PROMPT
    elif toolset == "cogcode_data":
        (env.workspace_root / "data").mkdir(parents=True)
        (env.workspace_root / "data" / "sales.csv").write_text(
            "id,amount\n1,10\n2,20\n3,30\n", encoding="utf-8")
        prompt = DATA_PROMPT
    else:
        (env.workspace_root / "src" / "task_system").mkdir(parents=True)
        (env.workspace_root / "src" / "task_system" / "priority.py").write_text(
            SOURCE, encoding="utf-8")
        prompt = PROMPT
    adapter = LiteLLMAdapter(
        model=model, api_base=api_base, api_key=api_key, timeout_s=180.0,
        body_byte_ceiling=catalog.REAL_UI_LIMITS.body_byte_ceiling)
    rt = AgentRuntime(env, mode="real", adapter=adapter)
    previous_spill = os.environ.get("V24_SPILL_ROOT")
    previous_context = os.environ.get("V24_CONTEXT_ROOT")
    try:
        realm = "litellm-" + uuid.uuid4().hex[:8]
        scope = rt.create_scope(realm)
        os.environ["V24_SPILL_ROOT"] = str(env.spill_root)
        if toolset == "cogcode_context":
            context_root = env.data_dir / "context" / scope
            context_root.mkdir(mode=0o700, parents=True)
            os.environ["V24_CONTEXT_ROOT"] = str(context_root)
        families = catalog.families(realm, toolset)
        rt.install_tools(scope, families)
        run, _ = rt.start_run(
            scope, rt.fiber_for(scope, "v24.ui.pi_tools"),
            [{"role": "user", "content": prompt}], toolset=toolset,
            budget={"steps": 8, "tool_calls": 4, "tokens": 30000,
                    "wall_ms": 300000},
            key="litellm-smoke-" + uuid.uuid4().hex)
        timeline = []
        report = rt.drive(scope, on_effect=timeline.append)
        pins = rt.db.host_run_pins(run, None, 64).get("items", [])
        tools = [effect for effect in timeline
                 if effect.get("kind") == "tool_call"]
        keys = []
        parsed_by_key = {}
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
            parsed_by_key[key] = parsed
        dispatch = [row for row in rt.journal.records
                    if row.get("event_type") == "dispatch_started"]
        registered = parsed_by_key.get("cogcode_data_register") or {}
        queried = parsed_by_key.get("cogcode_data_query") or {}
        listed = parsed_by_key.get("cogcode_data_list") or {}
        list_names = {row[1] for row in (listed.get("rows") or [])
                      if isinstance(row, list) and len(row) > 1}
        if toolset == "cogcode_context":
            selection = parsed_by_key.get("manage_selection") or {}
            codemap = parsed_by_key.get("get_code_structure") or {}
            view = parsed_by_key.get("workspace_context") or {}
            summary_ok = (report.status == "completed"
                          and report.final_text == "done"
                          and {"manage_selection", "get_code_structure",
                               "workspace_context"} <= set(keys)
                          and selection.get("revision") == 2
                          and selection.get("entry_count") == 1
                          and any(item.get("qualname") == "prioritize"
                                  for item in (codemap.get("symbols") or []))
                          and isinstance(view.get("context_id"), str)
                          and view.get("token_estimate", 0) >= 1
                          and all(effect.get("status") == "succeeded"
                                  for effect in tools))
        elif toolset == "cogcode_data":
            summary_ok = (report.status == "completed"
                          and report.final_text == "done"
                          and {"cogcode_data_register",
                               "cogcode_data_query",
                               "cogcode_data_list"} <= set(keys)
                          and registered.get("row_count") == 5
                          and queried.get("rows") == [[5]]
                          and queried.get("view") == "wb.cnt"
                          and {"src", "cnt"} <= list_names
                          and all(effect.get("status") == "succeeded"
                                  for effect in tools))
        else:
            summary_ok = (report.status == "completed"
                          and report.final_text == "done"
                          and "cogcode_skeleton" in keys
                          and "cogcode_analyze" in keys
                          and (parsed_by_key.get("cogcode_skeleton") or {}).get(
                              "status") == "pass"
                          and (parsed_by_key.get("cogcode_analyze") or {}).get(
                              "mode") == "cpython_only"
                          and all(effect.get("status") == "succeeded"
                                  for effect in tools))
        summary = {
            "ok": summary_ok,
            "toolset": toolset,
            "status": report.status,
            "final_text": report.final_text,
            "pins": len(pins),
            "provider_calls": sum(1 for row in rt.journal.records
                                  if row.get("event_type") == "dispatch_started"
                                  and row.get("payload", {}).get("kind")
                                  == "model_call"),
            "tool_keys": keys,
            "skeleton_status": (parsed_by_key.get("cogcode_skeleton") or {}).get(
                "status") if toolset != "cogcode_data" else None,
            "analysis_mode": (parsed_by_key.get("cogcode_analyze") or {}).get(
                "mode") if toolset != "cogcode_data" else None,
            "data_register_rows": registered.get("row_count"),
            "data_query_rows": queried.get("rows"),
            "data_list_names": sorted(list_names),
            "context_revision": (parsed_by_key.get("manage_selection") or {}).get("revision")
            if toolset == "cogcode_context" else None,
            "context_id": (parsed_by_key.get("workspace_context") or {}).get("context_id")
            if toolset == "cogcode_context" else None,
            "codemap_symbols": len((parsed_by_key.get("get_code_structure") or {}).get("symbols") or [])
            if toolset == "cogcode_context" else None,
            "tool_effects": len(tools),
            "effect_count": len(timeline),
            "dispatch_pairs": len(dispatch),
            "workspace": str(env.workspace_root) if not summary_ok else None,
            "journal": str(env.journal_path) if not summary_ok else None,
        }
        return summary
    finally:
        if previous_spill is None:
            os.environ.pop("V24_SPILL_ROOT", None)
        else:
            os.environ["V24_SPILL_ROOT"] = previous_spill
        if previous_context is None:
            os.environ.pop("V24_CONTEXT_ROOT", None)
        else:
            os.environ["V24_CONTEXT_ROOT"] = previous_context
        rt.close()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--real-provider-smoke", action="store_true")
    parser.add_argument("--toolset", choices=("cogcode", "cogcode_data",
                                               "cogcode_context"),
                        default="cogcode")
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
                               api_key=api_key, toolset=args.toolset)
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
