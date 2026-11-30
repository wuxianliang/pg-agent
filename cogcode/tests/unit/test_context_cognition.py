"""C4: cognition cards from PostgreSQL facts + deterministic ranking."""
from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.context.cognition import (
    export_cards, rank_cards, render_cards,
)
from cogcode.context.model import CognitionCard
from tests.support.check import case, check, equal, main, raises
from tests.support.pg import fresh_database

PROJECT = "11111111-1111-4111-8111-111111111111"
REVISION = "22222222-2222-4222-8222-222222222222"
DESIGN = "33333333-3333-4333-8333-333333333333"
SKELETON = "44444444-4444-4444-8444-444444444444"
SNAPSHOT = "55555555-5555-4555-8555-555555555555"
ANALYSIS = "66666666-6666-4666-8666-666666666666"
VERIFY = "77777777-7777-4777-8777-777777777777"
PLAN = "88888888-8888-4888-8888-888888888888"
H = "a" * 64


def _insert(cur, sql, params):
    cur.execute(sql, params)


def _seed(conn) -> None:
    with conn.cursor() as cur:
        _insert(cur, "insert into projects(project_id,name) values (%s,'p')", (PROJECT,))
        cognition = {"nodes": [{
            "concept_key": "task.priority", "kind": "domain_rule",
            "title": "Priority", "responsibility": "blocked tasks rank lower",
            "constraints": ["now must be injected"], "status": "active",
            "evidence": [{"kind": "source", "path": "src/p.py"}],
            "confidence": 0.8}, {
            "concept_key": "old.rule", "kind": "domain_rule",
            "title": "Old rule", "responsibility": "deprecated", "status": "deprecated"}]}
        _insert(cur, "insert into cognition_revisions(revision_id,project_id,revision_no,"
                     "content_hash,content,status) values (%s,%s,1,%s,%s::jsonb,'approved')",
                (REVISION, PROJECT, H, json.dumps(cognition)))
        design = {"sections": [{"section_key": "priority.rules", "title": "Priority rules",
                                "module": "p"}]}
        _insert(cur, "insert into design_revisions(revision_id,content_hash,content,status) "
                     "values (%s,%s,%s::jsonb,'approved')",
                (DESIGN, "b" * 64, json.dumps(design)))
        skeleton = {"modules": [{"module": "p", "symbols": [
            {"symbol_key": "p:f:function", "qualname": "f", "kind": "function"}]}]}
        _insert(cur, "insert into skeleton_revisions(revision_id,content_hash,content,status) "
                     "values (%s,%s,%s::jsonb,'approved')",
                (SKELETON, "c" * 64, json.dumps(skeleton)))
        _insert(cur, "insert into code_snapshots(snapshot_id,project_id,snapshot_hash) "
                     "values (%s,%s,%s)", (SNAPSHOT, PROJECT, "d" * 64))
        _insert(cur, "insert into analysis_runs(analysis_run_id,snapshot_id,snapshot_hash,"
                     "run_key,config_hash,status,bundle_sha256) values (%s,%s,%s,%s,%s,"
                     "'succeeded',%s)", (ANALYSIS, SNAPSHOT, "d" * 64, "run-a", "e" * 64, "f" * 64))
        _insert(cur, "insert into structural_checks(analysis_run_id,snapshot_id,subject_key,"
                     "status,reason) values (%s,%s,'calls:missing','fail','unresolved call')",
                (ANALYSIS, SNAPSHOT))
        _insert(cur, "insert into verification_runs(verification_run_id,snapshot_id,"
                     "snapshot_hash,run_key,config_hash,status,bundle_sha256) "
                     "values (%s,%s,%s,%s,%s,'failed',%s)",
                (VERIFY, SNAPSHOT, "d" * 64, "run-v", "e" * 64, "1" * 64))
        _insert(cur, "insert into verification_cases(verification_run_id,testcase_id,status) "
                     "values (%s,'test_priority','failed')", (VERIFY,))
        _insert(cur, "insert into alignment_plans(plan_id,new_snapshot_id,new_snapshot_hash,"
                     "candidate_revision_id,impact,status,plan_hash) "
                     "values (%s,%s,%s,%s,%s::jsonb,'draft',%s)",
                (PLAN, SNAPSHOT, "d" * 64, REVISION,
                 json.dumps({"file_drift": ["src/p.py"], "impact": ["p:f"]}),
                 "2" * 64))
    conn.commit()


def test_rank_and_render():
    cards = (
        CognitionCard("a", "cognition_node", "Priority", "active",
                      "blocked tasks rank lower", token_estimate=10, priority=60),
        CognitionCard("b", "verification_failure", "test_x", "fail",
                      "assertion failed", token_estimate=10, priority=95),
        CognitionCard("c", "analysis_fact", "calls", "unknown",
                      "unresolved call", token_estimate=10, priority=95),
    )
    selected, omitted = rank_cards(cards, paths=("src/p.py",),
                                   query="priority", token_budget=25)
    equal([card.card_id for card in selected], ["b", "c"])
    equal(omitted[0]["reason"], "token_budget")
    check("Priority" in render_cards(cards))
    raises(ValueError, lambda: rank_cards(cards, token_budget=0), "budget")


def test_export_from_pg():
    with fresh_database() as db:
        _seed(db["conn"])
        bundle = export_cards(db["conn"], PROJECT)
        kinds = {card.kind for card in bundle.cards}
        check({"cognition_node", "design_row", "skeleton_symbol", "snapshot",
               "analysis_fact", "verification_failure", "alignment_drift"} <= kinds,
              kinds)
        equal(bundle.source_hashes["cognition"], REVISION)
        equal(bundle.source_hashes["snapshot"], SNAPSHOT)
        failed = [card for card in bundle.cards if card.kind == "verification_failure"]
        equal(len(failed), 1)
        equal(failed[0].status, "fail")
        selected, omitted = rank_cards(bundle.cards, token_budget=10)
        check(selected and omitted)
        equal(selected[0].status in ("fail", "unknown"), True)
        # A missing project yields no cards rather than a fabricated one.
        empty = export_cards(db["conn"], str(uuid.uuid4()))
        equal(empty.cards, ())


def main_entry() -> None:
    for name, fn in [("rank_and_render", test_rank_and_render),
                     ("export_from_pg", test_export_from_pg)]:
        case(name, fn)
    main("U-CTXCog cognition cards")


if __name__ == "__main__":
    main_entry()
