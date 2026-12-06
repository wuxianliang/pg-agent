#!/usr/bin/env python3
"""C2 narrow temp-root rehearsal: preflight-red gate integration writes no handoff and index last."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.gate import run_gate_skeleton  # noqa: E402


def main(t) -> None:
    with tempfile.TemporaryDirectory(prefix="w5-c2-red-rehearsal-") as tmp_text:
        root = Path(tmp_text)
        fake_w5 = root / "v26" / "w5"
        fake_w5.mkdir(parents=True)
        result = run_gate_skeleton(w5_dir=fake_w5, repo_root=root)
        index_path = result.index_path
        t.check(
            "red_rehearsal_result",
            "temp-root missing-preflight rehearsal remains fail with summary/index written",
            result.result_pass is False and result.summary.get("result") == "fail" and result.summary_written and result.index_written and index_path is not None,
            run_dir=str(result.run_dir),
            evidence_errors=result.evidence_write_errors,
        )
        handoff_root = fake_w5 / "handoff"
        handoff_files = list(handoff_root.glob("**/w5-to-w7.json")) if handoff_root.exists() else []
        t.check(
            "red_rehearsal_no_handoff",
            "red rehearsal writes no authoritative-shaped handoff even in the temp root",
            result.summary.get("handoff", {}).get("written") is False and handoff_files == [],
            handoff=result.summary.get("handoff"),
        )
        index = json.loads(index_path.read_text()) if index_path else {}
        write_order = [row.get("path") for row in getattr(result, "evidence_write_log", [])]
        t.check(
            "index_last_and_support_artifacts",
            "index is present/last-shaped and support artifacts were written before it",
            index.get("index_written_last") is True and index.get("handoff_written") is False and "artifacts/write-surface-audit.json" in index.get("files", {}) and "artifacts/fact-derivation.json" in index.get("files", {}),
            files=sorted(index.get("files", {})),
            write_order=write_order,
        )
        t.check(
            "rehearsal_temp_root_only",
            "rehearsal evidence root is outside authoritative v26/w5/evidence and handoff paths",
            str(result.run_dir).startswith(tmp_text) and not str(result.run_dir).startswith(str((Path.cwd() / "v26" / "w5" / "evidence").resolve())),
            run_dir=str(result.run_dir),
        )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c2_temp_red_rehearsal", main))
