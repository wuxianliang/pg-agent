"""C4: export cognition cards from authoritative PostgreSQL facts.

The exporter reads the existing ``cogcode`` schema; it never copies or edits
those rows.  A card is a bounded, structured projection with a source revision
and hash, so a stale or missing projection can fail closed instead of becoming
an invented instruction.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Iterable

from ..domain.canonical import content_hash
from .model import CognitionCard

__all__ = [
    "CognitionBundle",
    "export_cards",
    "rank_cards",
    "render_cards",
]

_STATUS_PRIORITY = {
    "fail": 100, "unknown": 95, "contested": 90, "escalated": 90,
    "proposed_fix": 85, "declined": 70, "active": 60, "deferred": 50,
    "pass": 30, "not_applicable": 20, "stale": 10,
}
_KIND_PRIORITY = {
    "verification_failure": 40, "analysis_fact": 35,
    "alignment_drift": 35, "review_finding": 30,
    "cognition_node": 20, "design_row": 15, "skeleton_symbol": 10,
    "snapshot": 5,
}


@dataclass(frozen=True)
class CognitionBundle:
    project_id: str
    cards: tuple[CognitionCard, ...]
    source_hashes: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "cards": [card.to_dict() for card in self.cards],
            "source_hashes": dict(sorted(self.source_hashes.items())),
            "digest": content_hash([card.to_dict() for card in self.cards]),
        }


def _evidence(items) -> tuple[str, ...]:
    if not isinstance(items, list):
        return ()
    result = []
    for item in items[:8]:
        if isinstance(item, dict):
            result.append(json.dumps(item, ensure_ascii=False, sort_keys=True)[:200])
        else:
            result.append(str(item)[:200])
    return tuple(result)


def _card(*, card_id: str, kind: str, title: str, status: str,
          summary: str, revision: object, source_hash: object,
          evidence=(), priority: int = 0,
          confidence: float | None = None) -> CognitionCard:
    summary = summary[:2000]
    return CognitionCard(
        card_id=card_id, kind=kind, title=title[:256], status=status,
        summary=summary,
        source_revision_id=None if revision is None else str(revision),
        source_hash=None if source_hash is None else str(source_hash),
        evidence_refs=_evidence(evidence),
        confidence=confidence,
        token_estimate=max(1, len(summary.encode("utf-8")) // 4),
        priority=min(100, max(0, _STATUS_PRIORITY.get(status, 40)
                              + _KIND_PRIORITY.get(kind, 0) + priority)),
    )


def _cursor(conn):
    from psycopg2.extras import RealDictCursor
    return conn.cursor(cursor_factory=RealDictCursor)


def _latest(cur, sql: str, params=()):
    cur.execute(sql, params)
    return cur.fetchone()


def export_cards(conn, project_id: str, *,
                 cognition_revision_id: str | None = None,
                 design_revision_id: str | None = None,
                 skeleton_revision_id: str | None = None,
                 snapshot_id: str | None = None,
                 analysis_run_id: str | None = None,
                 verification_run_id: str | None = None,
                 alignment_plan_id: str | None = None) -> CognitionBundle:
    """Read one coherent-ish projection; missing layers simply add no cards."""
    cards: list[CognitionCard] = []
    sources: dict[str, str] = {}
    with _cursor(conn) as cur:
        if cognition_revision_id:
            cognition = _latest(cur, "SELECT * FROM cognition_revisions WHERE revision_id=%s",
                                (cognition_revision_id,))
        else:
            cognition = _latest(cur,
                "SELECT * FROM cognition_revisions WHERE project_id=%s AND status='approved' "
                "ORDER BY revision_no DESC LIMIT 1", (project_id,))
        if cognition:
            revision = cognition["revision_id"]
            sources["cognition"] = str(revision)
            content = cognition["content"] or {}
            for node in content.get("nodes") or []:
                if not isinstance(node, dict):
                    continue
                key = str(node.get("concept_key") or "unknown")
                summary = "; ".join(str(item) for item in (
                    [node.get("responsibility")] + list(node.get("constraints") or [])) if item)
                cards.append(_card(
                    card_id=f"cog:{revision}:{key}", kind="cognition_node",
                    title=str(node.get("title") or key),
                    status="active" if node.get("status") != "deprecated" else "stale",
                    summary=summary or key, revision=revision,
                    source_hash=cognition.get("content_hash"),
                    evidence=node.get("evidence"),
                    confidence=node.get("confidence")))
            if cognition.get("candidate_id"):
                cur.execute(
                    "SELECT * FROM review_reports WHERE candidate_id=%s "
                    "ORDER BY created_at DESC LIMIT 8", (cognition["candidate_id"],))
                for report in cur.fetchall():
                    status = {"CONTEST": "contested", "ESCALATE": "escalated",
                              "PROPOSE_FIX": "proposed_fix",
                              "DECLINE": "declined"}.get(report["decision"], "unknown")
                    findings = report.get("findings") or []
                    summary = "; ".join(
                        str(item.get("message") or item.get("summary") or item)
                        for item in findings[:6]) or str(report["decision"])
                    cards.append(_card(
                        card_id=f"review:{report['report_id']}:{report['decision']}",
                        kind="review_finding",
                        title=f"Review {report['decision']}",
                        status=status, summary=summary,
                        revision=revision, source_hash=report.get("report_hash"),
                        evidence=findings))
        if cognition is None and not any((
                design_revision_id, skeleton_revision_id, snapshot_id,
                analysis_run_id, verification_run_id, alignment_plan_id)):
            # design/skeleton are global tables; without a project-scoped
            # cognition or snapshot coordinate they cannot be attributed.
            return CognitionBundle(project_id=str(project_id), cards=(),
                                   source_hashes={})
        if design_revision_id:
            design = _latest(cur, "SELECT * FROM design_revisions WHERE revision_id=%s",
                             (design_revision_id,))
        else:
            design = _latest(cur, "SELECT * FROM design_revisions WHERE status='approved' "
                                  "ORDER BY created_at DESC LIMIT 1")
        if design:
            revision = design["revision_id"]
            sources["design"] = str(revision)
            content = design["content"] or {}
            for section in content.get("sections") or []:
                if not isinstance(section, dict):
                    continue
                key = str(section.get("section_key") or section.get("key") or "section")
                cards.append(_card(
                    card_id=f"design:{revision}:{key}", kind="design_row",
                    title=str(section.get("title") or key),
                    status="active", summary=str(section.get("module") or key),
                    revision=revision, source_hash=design.get("content_hash")))
        if skeleton_revision_id:
            skeleton = _latest(cur, "SELECT * FROM skeleton_revisions WHERE revision_id=%s",
                               (skeleton_revision_id,))
        else:
            skeleton = _latest(cur, "SELECT * FROM skeleton_revisions WHERE status='approved' "
                                    "ORDER BY created_at DESC LIMIT 1")
        if skeleton:
            revision = skeleton["revision_id"]
            sources["skeleton"] = str(revision)
            content = skeleton["content"] or {}
            for module in content.get("modules") or []:
                for symbol in module.get("symbols") or []:
                    key = str(symbol.get("symbol_key") or "symbol")
                    cards.append(_card(
                        card_id=f"skel:{revision}:{key}", kind="skeleton_symbol",
                        title=str(symbol.get("qualname") or key), status="active",
                        summary=str(symbol.get("kind") or ""),
                        revision=revision, source_hash=skeleton.get("content_hash")))
        if snapshot_id:
            snapshot = _latest(cur, "SELECT * FROM code_snapshots WHERE snapshot_id=%s",
                               (snapshot_id,))
        else:
            snapshot = _latest(cur, "SELECT * FROM code_snapshots WHERE project_id=%s "
                                    "ORDER BY created_at DESC LIMIT 1", (project_id,))
        if snapshot:
            sources["snapshot"] = str(snapshot["snapshot_id"])
            cards.append(_card(
                card_id=f"snapshot:{snapshot['snapshot_id']}", kind="snapshot",
                title="Code snapshot", status="active",
                summary=f"snapshot_hash={snapshot.get('snapshot_hash')} "
                        f"publish={snapshot.get('publish_status')}",
                revision=snapshot["snapshot_id"],
                source_hash=snapshot.get("snapshot_hash")))
        if snapshot:
            if analysis_run_id:
                analysis = _latest(cur, "SELECT * FROM analysis_runs WHERE analysis_run_id=%s",
                                   (analysis_run_id,))
            else:
                analysis = _latest(cur, "SELECT * FROM analysis_runs WHERE snapshot_id=%s "
                                        "AND status='succeeded' ORDER BY created_at DESC LIMIT 1",
                                   (snapshot["snapshot_id"],))
            if analysis:
                sources["analysis"] = str(analysis["analysis_run_id"])
                cur.execute("SELECT * FROM structural_checks WHERE analysis_run_id=%s "
                            "AND status IN ('fail','unknown') ORDER BY subject_key LIMIT 32",
                            (analysis["analysis_run_id"],))
                for row in cur.fetchall():
                    cards.append(_card(
                        card_id=f"analysis:{analysis['analysis_run_id']}:{row['subject_key']}",
                        kind="analysis_fact", title=str(row["subject_key"]),
                        status=row["status"], summary=str(row.get("reason") or "structural check"),
                        revision=analysis["analysis_run_id"],
                        source_hash=analysis.get("bundle_sha256"),
                        evidence=row.get("evidence")))
            if verification_run_id:
                verification = _latest(cur, "SELECT * FROM verification_runs WHERE verification_run_id=%s",
                                       (verification_run_id,))
            else:
                verification = _latest(cur, "SELECT * FROM verification_runs WHERE snapshot_id=%s "
                                            "ORDER BY created_at DESC LIMIT 1",
                                       (snapshot["snapshot_id"],))
            if verification:
                sources["verification"] = str(verification["verification_run_id"])
                cur.execute("SELECT * FROM verification_cases WHERE verification_run_id=%s "
                            "AND status NOT IN ('passed','pass') ORDER BY testcase_id LIMIT 32",
                            (verification["verification_run_id"],))
                for row in cur.fetchall():
                    status = "unknown" if str(row["status"]).startswith("unknown") else "fail"
                    cards.append(_card(
                        card_id=f"verify:{verification['verification_run_id']}:{row['testcase_id']}",
                        kind="verification_failure", title=str(row["testcase_id"]),
                        status=status, summary=str(row.get("status")),
                        revision=verification["verification_run_id"],
                        source_hash=verification.get("bundle_sha256"),
                        evidence=row.get("evidence")))
            if alignment_plan_id:
                alignment = _latest(cur, "SELECT * FROM alignment_plans WHERE plan_id=%s",
                                    (alignment_plan_id,))
            else:
                alignment = _latest(cur, "SELECT * FROM alignment_plans WHERE new_snapshot_id=%s "
                                         "ORDER BY created_at DESC LIMIT 1",
                                    (snapshot["snapshot_id"],))
            if alignment:
                sources["alignment"] = str(alignment["plan_id"])
                impact = alignment.get("impact") or {}
                cards.append(_card(
                    card_id=f"align:{alignment['plan_id']}", kind="alignment_drift",
                    title="Alignment plan", status="stale",
                    summary=json.dumps(impact, ensure_ascii=False, sort_keys=True)[:2000],
                    revision=alignment["plan_id"],
                    source_hash=alignment.get("plan_hash")))
    return CognitionBundle(project_id=str(project_id), cards=tuple(cards),
                           source_hashes=sources)


def rank_cards(cards: Iterable[CognitionCard], *, paths: Iterable[str] = (),
               query: str = "", token_budget: int = 2000) -> tuple[list[CognitionCard], list[dict]]:
    if type(token_budget) is not int or token_budget < 1:
        raise ValueError("token_budget")
    path_set = tuple(str(item) for item in paths)
    terms = [term.lower() for term in query.split() if term.strip()]
    scored = []
    for card in cards:
        score = float(card.priority)
        haystack = f"{card.title} {card.summary}".lower()
        score += sum(2.0 for path in path_set if path and path.lower() in haystack)
        score += sum(1.0 for term in terms if term in haystack)
        scored.append((score, card))
    scored.sort(key=lambda item: (-item[0], item[1].card_id))
    selected, omitted, used = [], [], 0
    for score, card in scored:
        if used + card.token_estimate <= token_budget:
            selected.append(card)
            used += card.token_estimate
        else:
            omitted.append({"card_id": card.card_id, "reason": "token_budget",
                            "score": score})
    return selected, omitted


def render_cards(cards: Iterable[CognitionCard]) -> str:
    lines = ["## Cognition context"]
    for card in cards:
        lines.append(f"- [{card.kind}/{card.status}] {card.title}: {card.summary}")
    return "\n".join(lines)
