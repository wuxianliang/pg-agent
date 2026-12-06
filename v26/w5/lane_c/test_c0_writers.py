#!/usr/bin/env python3
"""C0 narrow test: run-scoped evidence and handoff writer discipline.

NON_AUTHORITATIVE_NARROW_TEST — writes only temporary test artifacts outside
``v26/w5/evidence`` and ``v26/w5/handoff``; it does not run the authoritative
gate or emit authoritative evidence/handoff.
"""
from __future__ import annotations

import os
from pathlib import Path
import stat
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_c.evidence import EvidenceWriteError, EvidenceWriter, FakeConnectionForTest, prepare_run_dir  # noqa: E402
from lane_c.handoff import HANDOFF_FILENAME, validate_w5_to_w7_handoff, write_run_scoped_handoff  # noqa: E402
from lane_c.inventory import AUTHORIZATION_BOUNDARY  # noqa: E402
from lane_c.miss import miss_rows_as_dicts  # noqa: E402
from lane_c.pins import EXPECTED_FORBIDDEN_DEPENDENCIES  # noqa: E402
from lane_c.schema import INDEX_SCHEMA, SUMMARY_SCHEMA  # noqa: E402


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def handoff_document(run_id: str) -> dict[str, object]:
    return {
        "schema_version": "w5-to-w7-v1",
        "run_id": run_id,
        "result": "pass_green_spike_only",
        "boundary": AUTHORIZATION_BOUNDARY,
        "w4_pins": {
            "run_id": "w4-20261205T203321Z-59514x324000",
            "summary_sha256": "db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f",
            "handoff_sha256": "f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9",
        },
        "write_surface_closure": {"unauthorized_committed_rows": []},
        "hard_assertion_summaries": {
            "retirement": {"state": "pass"},
            "inverse": {"state": "pass"},
            "compensation": {"state": "pass"},
            "observation": {"state": "pass"},
            "admission": {"state": "pass"},
        },
        "missing_dispositions": miss_rows_as_dicts(),
        "forbidden_dependencies": list(EXPECTED_FORBIDDEN_DEPENDENCIES),
        "direct_overlap_labels": {"W4-MISS-17": "drain_chain_only", "W4-MISS-18": "drain_chain_only"},
        "evidence_hashes": {"summary.json": "0" * 64},
    }


def main() -> int:
    print("NON_AUTHORITATIVE_NARROW_TEST")
    with tempfile.TemporaryDirectory(prefix="w5-c0-writer-test-") as tmp:
        root = Path(tmp)
        run_dir = prepare_run_dir(root / "evidence", "w5-c0-writer-test-run")
        assert mode(run_dir) == 0o700, oct(mode(run_dir))

        idle = FakeConnectionForTest()
        writer = EvidenceWriter(run_dir, connections=[idle])
        summary_path = writer.write_summary({"schema_version": SUMMARY_SCHEMA, "run_id": "w5-c0-writer-test-run"})
        assert mode(summary_path) == 0o600, oct(mode(summary_path))
        try:
            writer.write_summary({"schema_version": SUMMARY_SCHEMA, "run_id": "w5-c0-writer-test-run"})
        except FileExistsError:
            pass
        else:
            raise AssertionError("O_EXCL summary rewrite did not fail")

        index = {
            "schema_version": INDEX_SCHEMA,
            "run_id": "w5-c0-writer-test-run",
            "files": {"summary.json": "0" * 64},
            "index_written_last": True,
            "boundary": AUTHORIZATION_BOUNDARY,
        }
        writer.write_index(index)
        assert writer.index_written
        try:
            writer.write_json_exclusive(Path("after-index.json"), {"x": 1})
        except EvidenceWriteError as exc:
            assert "index must be last" in str(exc)
        else:
            raise AssertionError("writer accepted a file after index.json")

        busy_run = prepare_run_dir(root / "evidence", "w5-c0-writer-busy-run")
        busy = FakeConnectionForTest(status=1, status_name="PQTRANS_ACTIVE")
        busy_writer = EvidenceWriter(busy_run, connections=[busy])
        try:
            busy_writer.write_summary({"schema_version": SUMMARY_SCHEMA})
        except EvidenceWriteError as exc:
            assert "PQTRANS_IDLE" in str(exc)
        else:
            raise AssertionError("busy transaction did not block evidence write")

        broken_run = prepare_run_dir(root / "evidence", "w5-c0-writer-broken-run")
        broken = FakeConnectionForTest(broken=True)
        broken_writer = EvidenceWriter(broken_run, connections=[broken])
        try:
            broken_writer.write_summary({"schema_version": SUMMARY_SCHEMA})
        except EvidenceWriteError as exc:
            assert "broken without confirmed backend exit" in str(exc)
        else:
            raise AssertionError("unconfirmed broken backend did not block evidence write")

        handoff_run_id = "w5-c0-handoff-test-run"
        document = handoff_document(handoff_run_id)
        assert validate_w5_to_w7_handoff(document) == []
        handoff_path = write_run_scoped_handoff(root / "handoff", handoff_run_id, document, connections=[idle], allow_non_authoritative_root=True)
        assert handoff_path.name == HANDOFF_FILENAME
        assert mode(handoff_path) == 0o600
        assert mode(handoff_path.parent) == 0o700
        try:
            write_run_scoped_handoff(root / "handoff", handoff_run_id, document, connections=[idle], allow_non_authoritative_root=True)
        except EvidenceWriteError:
            pass
        else:
            raise AssertionError("run-scoped handoff overwrite did not fail")

        bad_document = handoff_document("w5-c0-handoff-bad-run")
        bad_document["handoff_sha256"] = "2" * 64
        errors = validate_w5_to_w7_handoff(bad_document)
        assert any("self-hash" in error for error in errors), errors

    print("evidence_writer: O_EXCL/0600/0700/index-last/idle-guard verified")
    print("handoff_writer: run-scoped immutable writer validated; no authoritative handoff written")
    print("NARROW TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
