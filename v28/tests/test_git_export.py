#!/usr/bin/env python3
"""V28 M3 one-way Git/worktree export vectors on scratch PG only."""
from __future__ import annotations

import hashlib
import multiprocessing
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.s1.setup_db import server_helper_scope
from v28.contracts import EpicPauseRequest, ExportEosRequest
from v28.control.exporting import EosExporter, render_markdown
from v28.tests.harness import n1_harness, scratch_pg
from v28.tests import test_vertical_slice as vertical
from v28.tests.test_vertical_slice import (
    REPO, Slice, check, code, ctx, ok, recomposed_slice, req, review_evidence, scalar, uid,
)


class SimulatedCrash(BaseException):
    pass


def _projection(s, export_id):
    return scalar(s.scratch, "SELECT projection FROM v28.export_receipts WHERE export_id=%s", (export_id,))


def _competing_publish(root, repo, epic_id, revision, watermark, epic_row, start, queue):
    exporter = EosExporter({repo: root})
    _body, digest = render_markdown(epic_row, watermark, revision, epic_id)
    start.wait()
    try:
        exporter.publish(export_id=str(uuid.uuid4()), epic_id=epic_id, epic_revision=4,
            export_revision=revision, event_watermark=watermark, content_hash=digest,
            target_repo=repo, target_worktree=".", epic_row=epic_row)
    except Exception as exc:
        queue.put(("error", revision, getattr(exc, "code", "unknown")))
    else:
        queue.put(("ok", revision, digest))


def export_value(card, revision, target_repo=REPO, target_worktree="."):
    return req(ExportEosRequest, request_key=uid(), epic_id=card["epic"],
               expected_epic_revision=revision, target_repo=target_repo,
               target_worktree=target_worktree)


def run(s):
    with tempfile.TemporaryDirectory(prefix="v28-export-") as td:
        root = Path(td).resolve()
        fresh = recomposed_slice(s, "git-export", export_targets={REPO: root})
        service = fresh.composition.export_service
        check(service is not None, "export service composed")
        card = fresh.card()
        destination = root / "_eos" / f"epic-{card['epic']}.md"
        expected_watermark = int(scalar(s.scratch,
            "SELECT coalesce(max(e.event_id),0) FROM v28.events e LEFT JOIN v28.cards c ON e.aggregate_type='card' AND c.card_id=e.aggregate_id WHERE (e.aggregate_type='epic' AND e.aggregate_id=%s) OR c.epic_id=%s",
            (card["epic"], card["epic"])))
        value = export_value(card, 3)
        result = service.execute("export_eos", value, ctx("coordinator"))
        payload = ok(result, "export")
        check(payload["target_ref"] == f"_eos/epic-{card['epic']}.md", "relative target_ref")
        check(payload["event_watermark"] == expected_watermark, "export watermark")
        check(destination.is_file(), "export destination created")
        raw = destination.read_bytes()
        marker = f"<!-- content_hash: {payload['content_hash']} -->\n".encode("ascii")
        check(raw.endswith(marker), "hash metadata trailer")
        check(hashlib.sha256(raw[:-len(marker)]).hexdigest() == payload["content_hash"],
              "independent exported byte hash")
        check(scalar(s.scratch, "SELECT encode(content_hash,'hex') FROM v28.export_receipts WHERE export_id=%s",
                     (payload["export_id"],)) == payload["content_hash"], "receipt content hash")
        check(scalar(s.scratch, "SELECT event_watermark FROM v28.export_receipts WHERE export_id=%s",
                     (payload["export_id"],)) == expected_watermark, "receipt watermark")
        body = [payload["principal"] if "principal" in payload else s.identities["subject-coordinator"].principal,
                value["request_key"], card["epic"], scalar(s.scratch,
                    "SELECT encode(request_digest,'hex') FROM v28.command_receipts WHERE principal=%s AND request_key=%s",
                    (s.identities["subject-coordinator"].principal, value["request_key"]))]
        import json
        canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
        expected_id = str(uuid.uuid5(uuid.NAMESPACE_URL,
            "v28/export/" + hashlib.sha256(canonical).hexdigest()))
        check(payload["export_id"] == expected_id, "deterministic export id")
        projection = _projection(s, payload["export_id"])
        first_render, first_hash = render_markdown(projection, expected_watermark, 1, card["epic"])
        second_render, second_hash = render_markdown(projection, expected_watermark, 1, card["epic"])
        check(first_render == second_render and first_hash == second_hash == payload["content_hash"],
              "byte-stable fixed-snapshot render")
        check(not (ROOT / "_eos").exists(), "export does not write implementation repository")
        review_evidence(fresh, card, 3)
        replay = service.execute("export_eos", value, ctx("coordinator"))
        check(replay.envelope.ok and replay.envelope.disposition == "replay",
              "export same-key replay after projection change")
        check(destination.read_bytes() == raw, "export replay preserves published bytes")
        destination.unlink()
        replay_after_delete = service.execute("export_eos", value, ctx("coordinator"))
        check(replay_after_delete.envelope.ok and replay_after_delete.envelope.disposition == "replay",
              "export replay after deletion")
        check(destination.read_bytes() == raw, "deleted replay rebuilds original receipt snapshot")
        restarted = recomposed_slice(s, "export-restart", export_targets={REPO: root})
        destination.unlink()
        restarted_replay = restarted.composition.export_service.execute(
            "export_eos", value, ctx("coordinator"))
        check(restarted_replay.envelope.ok and restarted_replay.envelope.disposition == "replay",
              "restarted export replay uses persisted receipt")
        check(destination.read_bytes() == raw, "restart recovery restores original bytes")
        before = scalar(s.scratch, "SELECT count(*) FROM v28.export_receipts")
        unknown = service.execute("export_eos", export_value(card, 3, target_repo="unknown"),
                                  ctx("coordinator"))
        check(code(unknown) == "config_unknown", "unregistered target rejected")
        escaping = service.execute("export_eos", export_value(card, 3, target_worktree="../escape"),
                                   ctx("coordinator"))
        check(code(escaping) == "permission_denied", "escaping target rejected")
        check(scalar(s.scratch, "SELECT count(*) FROM v28.export_receipts") == before,
              "target rejection creates no receipt")
        # Crash after PostgreSQL authorization but before publication leaves no file.
        old_publish = service.publisher.publish
        def crash_publish(**kwargs):
            raise SimulatedCrash("before file publication")
        service.publisher.publish = crash_publish
        try:
            try:
                service.execute("export_eos", export_value(card, 3), ctx("coordinator"))
            except SimulatedCrash:
                pass
            else:
                raise AssertionError("export crash did not propagate")
        finally:
            service.publisher.publish = old_publish
        check(scalar(s.scratch, "SELECT count(*) FROM v28.export_receipts") == before + 1,
              "crash leaves planned export receipt")
        check(destination.read_bytes() == raw, "crash preserves prior file")
        check(not list((root / "_eos").glob("*.tmp")), "crash leaves no temporary file")
        rebuilt = ok(service.execute("export_eos", export_value(card, 3), ctx("coordinator")),
                     "rebuild after crash")
        check(rebuilt["export_revision"] == 3, "new explicit export allocates next revision")
        # Atomic replacement failure preserves the old complete file.
        ok(fresh.execute("epic_pause", req(EpicPauseRequest, request_key=uid(), epic_id=card["epic"],
            expected_epic_revision=3, reason="replace"), "coordinator"), "pause for replacement")
        old_bytes = destination.read_bytes()
        old_replace = service.publisher.publish
        import v28.control.exporting as exporting
        original_replace = exporting.os.replace
        def crash_replace(*args, **kwargs):
            raise SimulatedCrash("before atomic replace")
        exporting.os.replace = crash_replace
        try:
            try:
                service.execute("export_eos", export_value(card, 4), ctx("coordinator"))
            except SimulatedCrash:
                pass
            else:
                raise AssertionError("replace crash did not propagate")
        finally:
            exporting.os.replace = original_replace
            service.publisher.publish = old_publish
        check(destination.read_bytes() == old_bytes, "failed replacement preserves old bytes")
        check(not list((root / "_eos").glob("*.tmp")), "failed replacement cleans temporary file")
        replaced = ok(service.execute("export_eos", export_value(card, 4), ctx("coordinator")),
                      "replacement retry")
        check(replaced["export_revision"] == 5, "replacement retry revision")
        check(destination.read_bytes() != old_bytes, "replacement publishes new bytes")
        # Deletion is rebuilt only by a new explicit export.
        destination.unlink()
        rebuilt_again = ok(service.execute("export_eos", export_value(card, 4), ctx("coordinator")),
                           "deletion rebuild")
        check(rebuilt_again["export_revision"] == 6 and destination.is_file(),
              "deletion rebuild creates complete file")
        _older_body, older_hash = render_markdown(projection, expected_watermark, 1, card["epic"])
        try:
            service.publisher.publish(export_id=uid(), epic_id=card["epic"], epic_revision=4,
                export_revision=1, event_watermark=expected_watermark, content_hash=older_hash,
                target_repo=REPO, target_worktree=".", epic_row=projection)
        except Exception as exc:
            check(getattr(exc, "code", None) == "stale_revision", "older publication rejected")
        else:
            raise AssertionError("older publication accepted")
        # Compete across processes: regardless of lock acquisition order, the
        # older revision must never be the final publication.
        context = multiprocessing.get_context("fork")
        start = context.Event()
        queue = context.Queue()
        current_projection = _projection(s, rebuilt_again["export_id"])
        processes = [context.Process(target=_competing_publish,
            args=(str(root), REPO, card["epic"], revision, rebuilt_again["event_watermark"],
                  current_projection, start, queue)) for revision in (7, 8)]
        for process in processes:
            process.start()
        start.set()
        for process in processes:
            process.join(10)
        check(all(not process.is_alive() for process in processes), "cross-process exporters finish")
        outcomes = [queue.get(timeout=5) for _ in processes]
        check(any(item[0] == "ok" for item in outcomes), "cross-process export has a winner")
        _newer_body, newer_hash = render_markdown(current_projection,
            rebuilt_again["event_watermark"], 8, card["epic"])
        check(destination.read_bytes() == _newer_body, "older process cannot overwrite newer revision")
        check(newer_hash in destination.read_bytes().decode("ascii"), "newer cross-process hash published")
        replay_newer = service.execute("export_eos", value, ctx("coordinator"))
        check(replay_newer.envelope.ok and replay_newer.envelope.disposition == "replay",
              "exact replay preserves original result after newer replacement")
        check(destination.read_bytes() == _newer_body, "replay does not regress newer publication")
    print(f"[passed] git_export; cases={vertical.CASES}")
    return 0


def main():
    with server_helper_scope(), scratch_pg() as scratch:
        with n1_harness(scratch, "export", [{"kind": "final", "text": "done"}]) as n1:
            return run(Slice(scratch, n1, "export"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
