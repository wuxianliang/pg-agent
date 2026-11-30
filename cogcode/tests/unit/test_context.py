"""C1 context-plane model and CAS store."""
from __future__ import annotations

import json
import os
import stat
import tempfile
import uuid
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.context import (
    CodeEdge,
    CodeSymbol,
    Codemap,
    CognitionCard,
    ContextConflict,
    ContextCorrupt,
    ContextItem,
    ContextPack,
    ContextStore,
    LineRange,
    Selection,
    SelectionEntry,
)
from tests.support.check import case, check, equal, main, raises

SHA = "a" * 64
SHA2 = "b" * 64


def _entry(path="src/a.py", mode="full", ranges=(), digest=SHA):
    return SelectionEntry(path=path, mode=mode, ranges=ranges,
                          blob_sha256=digest, reason="test")


def _selection(revision=1, entries=None):
    return Selection(revision=revision,
                     entries=tuple(entries or [_entry()]))


def _pack(root: Path, *, revision=1, selection=None, parent=None):
    return ContextPack(
        scope_id=str(uuid.uuid4()), revision=revision,
        workspace_root=str(root), workspace_digest=SHA2,
        selection=selection or _selection(revision),
        cognition_digest=SHA,
        parent_context_id=parent,
        items=(ContextItem(item_id="file:src/a.py", kind="file",
                           content_digest=SHA, token_estimate=8,
                           score=1.0, reason="explicit selection",
                           path="src/a.py"),),
        token_estimate=8, token_budget=6000,
    )


def test_selection():
    a = _entry("src/a.py")
    b = _entry("src/b.py")
    one = Selection(entries=(b, a))
    two = Selection(entries=(a, b))
    equal(one.digest, two.digest, "order-independent digest")
    equal([entry.path for entry in one.entries], ["src/a.py", "src/b.py"])
    raises(ValueError, lambda: Selection(entries=(a, a)), "duplicate path")
    raises(ValueError, lambda: _entry("../etc/passwd"), "path traversal")
    raises(ValueError, lambda: _entry("/etc/passwd"), "absolute path")
    raises(ValueError, lambda: _entry("src/a.py", mode="slices"), "empty slices")
    raises(ValueError, lambda: _entry("src/a.py", mode="full",
                                      ranges=(LineRange(1, 2),)), "full with ranges")
    raises(ValueError, lambda: _entry("src/a.py", mode="slices",
                                      ranges=(LineRange(1, 5), LineRange(4, 8))),
           "overlap")
    slices = _entry("src/a.py", mode="slices",
                    ranges=(LineRange(10, 20), LineRange(1, 3)))
    equal([(item.start_line, item.end_line) for item in slices.ranges],
          [(1, 3), (10, 20)])
    check(slices.to_dict()["mode"] == "slices")


def test_codemap():
    symbol = CodeSymbol("m:f:function", "function", "f", "src/a.py",
                        signature="def f() -> int:", start_line=1,
                        end_line=2, body_hash=SHA)
    edge = CodeEdge("m:f:function", "m:g:function", "calls", "strong",
                    "direct call")
    one = Codemap(files=({"path": "src/a.py", "language": "python"},
                         {"path": "src/b.py", "language": "python"}),
                  symbols=(symbol,), edges=(edge,))
    two = Codemap(files=({"path": "src/b.py", "language": "python"},
                         {"path": "src/a.py", "language": "python"}),
                  symbols=(symbol,), edges=(edge,))
    equal(one.digest, two.digest, "codemap order-independent digest")
    equal([item["path"] for item in one.files], ["src/a.py", "src/b.py"])
    equal(one.symbols[0].symbol_key, "m:f:function")
    raises(ValueError, lambda: CodeSymbol("k", "function", "f", "../x"),
           "symbol path traversal")
    raises(ValueError, lambda: CodeEdge("a", "b", "calls", "certain"),
           "invalid edge confidence")


def test_cards_and_pack():
    card = CognitionCard(
        card_id="card:review:1", kind="review_finding", title="Review finding",
        status="contested", summary="public contract missing evidence",
        source_hash=SHA, evidence_refs=("review:1",), token_estimate=12,
        priority=90, confidence=0.8)
    check(card.to_dict()["status"] == "contested")
    raises(ValueError, lambda: CognitionCard("c", "bogus", "t", "pass", "s"),
           "invalid card kind")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        pack = _pack(root)
        check(pack.context_id == pack.digest)
        check(len(pack.context_id) == 64)
        again = ContextPack.from_dict(pack.to_dict())
        equal(again.context_id, pack.context_id, "pack round-trip")
        # Item order does not change identity.
        item = pack.items[0]
        other = ContextItem(item_id="z", kind="cognition", content_digest=SHA,
                            token_estimate=2, score=0.5, reason="r",
                            card_id="card:review:1")
        reordered = ContextPack(
            scope_id=pack.scope_id, revision=pack.revision,
            workspace_root=pack.workspace_root,
            workspace_digest=pack.workspace_digest, selection=pack.selection,
            cognition_digest=pack.cognition_digest, items=(other, item),
            token_estimate=10, token_budget=6000)
        check(reordered.context_id != pack.context_id)


def test_store_cas_and_tamper():
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp) / "context"
        root.mkdir(mode=0o700)
        store = ContextStore(root)
        scope = str(uuid.uuid4())
        pack1 = _pack(root)
        pack1 = ContextPack(
            scope_id=scope, revision=1, workspace_root=pack1.workspace_root,
            workspace_digest=pack1.workspace_digest,
            selection=pack1.selection, cognition_digest=pack1.cognition_digest,
            items=pack1.items, token_estimate=pack1.token_estimate,
            token_budget=pack1.token_budget)
        store.commit(pack1)
        loaded = store.load(scope)
        equal(loaded.context_id, pack1.context_id)
        head = store.head(scope)
        equal(head["revision"], 1)
        # CAS: stale expected revision is refused.
        pack2 = ContextPack(
            scope_id=scope, revision=2, workspace_root=pack1.workspace_root,
            workspace_digest=pack1.workspace_digest,
            selection=_selection(2), cognition_digest=SHA,
            parent_context_id=pack1.context_id, items=pack1.items,
            token_estimate=8, token_budget=6000)
        raises(ContextConflict, lambda: store.commit(pack2, expected_revision=9),
               "stale CAS")
        equal(store.head(scope)["revision"], 1)
        store.commit(pack2, expected_revision=1)
        equal(store.load(scope).revision, 2)
        # Revision must be the next one.
        pack3 = ContextPack(
            scope_id=scope, revision=4, workspace_root=pack1.workspace_root,
            workspace_digest=pack1.workspace_digest,
            selection=_selection(4), cognition_digest=SHA,
            parent_context_id=pack2.context_id, items=pack1.items,
            token_estimate=8, token_budget=6000)
        raises(ContextConflict, lambda: store.commit(pack3, expected_revision=2),
               "revision gap")
        # Tamper with the head: load must fail closed.
        head_path = root / scope / "head.json"
        head_data = json.loads(head_path.read_text())
        head_data["context_id"] = "c" * 64
        head_path.write_text(json.dumps(head_data))
        raises(ContextCorrupt, lambda: store.load(scope), "tampered head")
        # Restore and tamper with the pack itself.
        head_data["context_id"] = pack2.context_id
        head_path.write_text(json.dumps(head_data))
        pack_path = root / scope / "packs" / f"{pack2.context_id}.json"
        pack_path.write_text("{}")
        raises(ContextCorrupt, lambda: store.load(scope), "tampered pack")
        # Missing scope is a stable not-found, not an exception leak.
        from cogcode.context import ContextNotFound
        raises(ContextNotFound, lambda: store.load(str(uuid.uuid4())),
               "missing scope")
        # Files are private.
        equal(stat.S_IMODE((root / scope).stat().st_mode), 0o700)
        equal(stat.S_IMODE(head_path.stat().st_mode), 0o600)


def main_() -> None:
    for name, fn in [
        ("selection", test_selection),
        ("codemap", test_codemap),
        ("cards_and_pack", test_cards_and_pack),
        ("store_cas_and_tamper", test_store_cas_and_tamper),
    ]:
        case(name, fn)
    main("U-CTX context model/store")


if __name__ == "__main__":
    main_()
