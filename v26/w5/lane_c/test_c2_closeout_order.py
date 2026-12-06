#!/usr/bin/env python3
"""C2 narrow test: temp-root green handoff construction and red index-last ordering."""
from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.assertions import HARD_ASSERTIONS  # noqa: E402
from lane_c.closeout import build_w5_handoff_document, handoff_evidence_hashes  # noqa: E402
from lane_c.evidence import EvidenceWriteError, EvidenceWriter, prepare_run_dir, sha256_file  # noqa: E402
from lane_c.handoff import HANDOFF_FILENAME, validate_w5_to_w7_handoff, write_run_scoped_handoff  # noqa: E402
from lane_c.inventory import AUTHORIZATION_BOUNDARY  # noqa: E402
from lane_c.schema import INDEX_SCHEMA  # noqa: E402


def green_summary(run_id: str) -> dict:
    return {
        "run_id": run_id,
        "result": "pass",
        "hard_assertions": {spec.name: {"state": "pass"} for spec in HARD_ASSERTIONS},
        "cells": [],
    }


def main(t) -> None:
    digest_a = "a" * 64
    digest_b = "b" * 64
    with tempfile.TemporaryDirectory(prefix="w5-c2-closeout-") as tmp_text:
        tmp = Path(tmp_text)
        run_id = "w5-c2-green-order-test"
        hashes = {"summary.json": digest_a, "cells/W5-01a/primary.json": digest_b, "artifacts/write-surface-audit.json": "c" * 64, "index.json": "d" * 64}
        selected = handoff_evidence_hashes(hashes)
        summary = green_summary(run_id)
        audit = {"audit_complete": True, "audit_version": "test", "unauthorized_committed_rows": [], "unapproved_write_surfaces": [], "unexplained_committed_rows": []}
        document = build_w5_handoff_document(run_id=run_id, summary=summary, write_surface_audit=audit, evidence_hashes=selected)
        t.check(
            "handoff_hash_scope_exact",
            "handoff evidence hashes contain summary/cell artifacts only, never index/artifact/self hashes",
            selected == {"summary.json": digest_a, "cells/W5-01a/primary.json": digest_b} and "index_sha256" not in document and validate_w5_to_w7_handoff(document, summary_document=summary) == [],
            selected=selected,
        )
        handoff_root = tmp / "handoff"
        path = write_run_scoped_handoff(handoff_root, run_id, document, summary_document=summary, allow_non_authoritative_root=True)
        t.check(
            "green_handoff_temp_root_modes",
            "green handoff writes O_EXCL immutable file in temp root with 0600 file and 0700 directory modes",
            path.name == HANDOFF_FILENAME and (path.stat().st_mode & 0o777) == 0o600 and (path.parent.stat().st_mode & 0o777) == 0o700,
            path=str(path),
        )
        t.check(
            "handoff_hash_written_file",
            "written handoff can be hashed afterwards for the later index without embedding self-hash",
            len(sha256_file(path)) == 64 and validate_w5_to_w7_handoff(document, summary_document=summary) == [],
        )

        red_run = "w5-c2-red-index-last"
        run_dir = prepare_run_dir(tmp / "evidence", red_run, label="evidence")
        writer = EvidenceWriter(run_dir)
        writer.write_json_exclusive(Path("cells") / "synthetic.json", {"red": True})
        index = {
            "schema_version": INDEX_SCHEMA,
            "run_id": red_run,
            "generated_at": "2026-01-01T00:00:00Z",
            "result": "fail",
            "files": {"cells/synthetic.json": sha256_file(run_dir / "cells" / "synthetic.json")},
            "summary_written": False,
            "handoff_written": False,
            "handoff_path": None,
            "handoff_sha256": None,
            "handoff_not_generated_reason": "synthetic red path test",
            "evidence_write_errors": [],
            "index_written_last": True,
            "boundary": AUTHORIZATION_BOUNDARY,
        }
        writer.write_index(index)
        refused = False
        try:
            writer.write_json_exclusive(Path("late.json"), {"too_late": True})
        except EvidenceWriteError:
            refused = True
        t.check(
            "red_path_no_handoff_index_last",
            "red path writes no handoff and the writer enforces index as final artifact",
            refused and not (tmp / "handoff" / red_run).exists() and (run_dir / "index.json").exists(),
            refused_post_index_write=refused,
        )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c2_closeout_order", main))
