#!/usr/bin/env python3
"""Table-aware rewriter that ports v24_cordis SQL to the v29_cordis schema.

The rewrite is mechanical and deliberately conservative:

* every statically visible ``v24_cordis.`` reference becomes ``v29_cordis.``;
* table primary keys and outright column renames are resolved from the owning
  relation for the identifier occurrence, not from an unrelated statement;
* single-quoted strings (including dynamic SQL), quoted literals and comments
  are byte-preserved;
* anything the rewriter cannot resolve is reported, never guessed.

The database is the oracle for executable semantics.  Nothing here invents the
V29-only producers or rewrites dynamic SQL; those are semantic adaptations.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "v24/cordis/sql"

# Explicit table -> v29 primary key column.  The v29 names are singular, so a
# mechanical "<table>_id" rule is wrong; keep this table literal.
PK_COLUMNS = {
    "installs": "install_id",
    "fibers": "fiber_id",
    "episodes": "episode_id",
    "contributions": "contribution_id",
    "pins": "pin_id",
    "effects": "effect_id",
    "events": "event_id",
    "runs": "run_id",
    "scopes": "scope_id",
    "debts": "debt_id",
    "debt_resolutions": "resolution_id",
    "compensation_policies": "compensation_policy_id",
}

# Tables present in the v24 kernel input.  The extra PK entries above are kept
# only so an accidental future input cannot fall through silently.
PHYSICAL_TABLES = {
    "installs",
    "scopes",
    "fibers",
    "episodes",
    "contributions",
    "pins",
    "runs",
    "effects",
    "events",
    "requests",
}

PARENT_PK = {
    "effects": "parent_effect_id",
    "scopes": "parent_scope_id",
    # v24 contributions.prev_contribution_id has no v29 equivalent.  There is
    # deliberately no contributions entry here, and no parent_contribution_id
    # invention.
    "debts": "parent_debt_id",
}

TABLE_COLUMN_RENAMES: dict[str, dict[str, str]] = {
    table: {"id": pk} for table, pk in PK_COLUMNS.items()
}
for table, parent_column in PARENT_PK.items():
    TABLE_COLUMN_RENAMES.setdefault(table, {})["parent_id"] = parent_column
TABLE_COLUMN_RENAMES.setdefault("fibers", {})["owner_id"] = "owner_fiber_id"
TABLE_COLUMN_RENAMES.setdefault("installs", {})["artifact_digest"] = "artifact_bytes_digest"
TABLE_COLUMN_RENAMES.setdefault("requests", {}).update(
    {
        "principal_id": "principal",
        "request_bytes": "request_canonical_bytes",
        "response": "response_envelope",
        "kind": "verb",
    }
)
TABLE_COLUMN_RENAMES.setdefault("events", {})["seq"] = "entity_seq"

RENAME_CANDIDATES = {
    "id",
    "parent_id",
    "owner_id",
    "artifact_digest",
    "principal_id",
    "request_bytes",
    "response",
    "kind",
    "seq",
}

# Trigger guard -> table it runs on (from v24/cordis/sql/30_triggers.sql).
TRIGGER_TABLES = {
    "guard_scope_tree": "scopes",
    "guard_pin_epoch": "pins",
    "guard_contribution_release": "contributions",
    "guard_fiber_graph": "fibers",
    "guard_current_episode": "episodes",
    "guard_failure": "installs",
}

ROWTYPE_RE = re.compile(r"\b([a-z_][a-z0-9_]*)\s+v24_cordis\.(\w+)\s*%\s*ROWTYPE\b", re.I)
COMPOSITE_PARAM_RE = re.compile(r"\b([a-z_][a-z0-9_]*)\s+v24_cordis\.(\w+)\b(?!\s*%)", re.I)
CREATE_FUNCTION_RE = re.compile(r"CREATE\s+FUNCTION\s+v24_cordis\.(\w+)\s*\(", re.I)
RELATION_HEAD_RE = re.compile(r"\b(FROM|JOIN|UPDATE|INTO)\s+v24_cordis\.(\w+)\b", re.I)
INSERT_LIST_RE = re.compile(r"\bINSERT\s+INTO\s+v24_cordis\.(\w+)\s*\(", re.I)
QUALIFIED_RE = re.compile(
    r"\b([a-z_][a-z0-9_]*)\.(id|parent_id|owner_id|artifact_digest|principal_id|request_bytes|response|kind|seq)\b",
    re.I,
)
BARE_RE = re.compile(
    r"(?<![A-Za-z0-9_$.])(id|parent_id|owner_id|artifact_digest|principal_id|request_bytes|response|kind|seq)(?![A-Za-z0-9_])",
    re.I,
)
SCHEMA_RE = re.compile(r"\bv24_cordis(?=\.|,)", re.I)

ALIAS_STOP_WORDS = {
    "WHERE",
    "SET",
    "ON",
    "USING",
    "SELECT",
    "GROUP",
    "ORDER",
    "RETURNING",
    "VALUES",
    "AND",
    "OR",
    "AS",
    "LOOP",
    "BEGIN",
    "LIMIT",
    "OFFSET",
    "UNION",
    "EXCEPT",
    "INTERSECT",
    "FOR",
    "LEFT",
    "RIGHT",
    "INNER",
    "FULL",
    "CROSS",
    "NATURAL",
    "JOIN",
    "INTO",
}


@dataclass(frozen=True)
class Diagnostic:
    function: str
    kind: str
    detail: str

    def render(self) -> str:
        return f"{self.function}: {self.kind}: {self.detail}"


@dataclass
class ScopeNode:
    start: int
    end: int
    parent: "ScopeNode | None" = None
    children: list["ScopeNode"] | None = None

    def __post_init__(self) -> None:
        if self.children is None:
            self.children = []


@dataclass(frozen=True)
class RelationUse:
    table: str
    alias: str | None
    pos: int
    node: ScopeNode
    context: str


@dataclass(frozen=True)
class CteDefinition:
    name: str
    columns: frozenset[str]
    query_start: int
    query_end: int


@dataclass(frozen=True)
class RewriteResult:
    text: str
    diagnostics: tuple[Diagnostic, ...]


def mask_noncode(text: str) -> str:
    """Return *text* with strings, quoted identifiers and comments blanked.

    Newlines are preserved so positions and line numbers remain stable.  This
    intentionally treats dollar-quoted material as ordinary text; callers use
    it either inside an already extracted dollar-quoted body, or for lexical
    scans where no dollar literal is expected.
    """
    out = list(text)
    i = 0
    n = len(text)
    while i < n:
        if text.startswith("--", i):
            end = text.find("\n", i)
            if end == -1:
                end = n
            for j in range(i, end):
                out[j] = " "
            i = end
            continue
        if text.startswith("/*", i):
            end = text.find("*/", i + 2)
            end = n if end == -1 else end + 2
            for j in range(i, end):
                if text[j] != "\n":
                    out[j] = " "
            i = end
            continue
        ch = text[i]
        if ch == "'":
            out[i] = " "
            i += 1
            while i < n:
                if text[i] == "'":
                    if i + 1 < n and text[i + 1] == "'":
                        out[i] = out[i + 1] = " "
                        i += 2
                        continue
                    out[i] = " "
                    i += 1
                    break
                if text[i] != "\n":
                    out[i] = " "
                i += 1
            continue
        if ch == '"':
            out[i] = " "
            i += 1
            while i < n:
                if text[i] == '"':
                    if i + 1 < n and text[i + 1] == '"':
                        out[i] = out[i + 1] = " "
                        i += 2
                        continue
                    out[i] = " "
                    i += 1
                    break
                if text[i] != "\n":
                    out[i] = " "
                i += 1
            continue
        i += 1
    return "".join(out)


def split_statements(text: str) -> list[str]:
    """Split PL/pgSQL/SQL text on unprotected semicolons."""
    masked = mask_noncode(text)
    out: list[str] = []
    start = 0
    for index, ch in enumerate(masked):
        if ch == ";":
            out.append(text[start : index + 1])
            start = index + 1
    if text[start:].strip():
        out.append(text[start:])
    return out


def parenthesis_tree(masked: str) -> ScopeNode:
    root = ScopeNode(0, len(masked), None)
    stack = [root]
    for index, ch in enumerate(masked):
        if ch == "(":
            node = ScopeNode(index, len(masked), stack[-1])
            stack[-1].children.append(node)
            stack.append(node)
        elif ch == ")" and len(stack) > 1:
            stack[-1].end = index + 1
            stack.pop()
    for node in stack[1:]:
        node.end = len(masked)
    return root


def node_for(root: ScopeNode, pos: int) -> ScopeNode:
    node = root
    while True:
        child = next(
            (
                candidate
                for candidate in node.children or []
                if candidate.start <= pos < candidate.end
            ),
            None,
        )
        if child is None:
            return node
        node = child


def scope_chain(node: ScopeNode):
    current: ScopeNode | None = node
    while current is not None:
        yield current
        current = current.parent


def _skip_space(masked: str, pos: int) -> int:
    while pos < len(masked) and masked[pos].isspace():
        pos += 1
    return pos


def _read_word(masked: str, pos: int) -> tuple[str, int, int] | None:
    pos = _skip_space(masked, pos)
    match = re.match(r"[A-Za-z_][A-Za-z0-9_]*", masked[pos:])
    if match is None:
        return None
    word = match.group(0)
    return word, pos, pos + len(word)


def _matching_paren(root: ScopeNode, open_pos: int) -> ScopeNode | None:
    node = node_for(root, open_pos + 1)
    if node.start == open_pos:
        return node
    # The first token inside the parentheses can select the child; walk the
    # tree explicitly for the exact opener.
    stack = [root]
    while stack:
        current = stack.pop()
        if current.start == open_pos:
            return current
        stack.extend(current.children or [])
    return None


def relation_uses(masked: str, root: ScopeNode) -> list[RelationUse]:
    uses: list[RelationUse] = []
    for match in RELATION_HEAD_RE.finditer(masked):
        keyword = match.group(1).lower()
        table = match.group(2).lower()
        if table not in PHYSICAL_TABLES:
            continue
        alias: str | None = None
        pos = _skip_space(masked, match.end(2))
        maybe = _read_word(masked, pos)
        if maybe is not None:
            word, _word_start, word_end = maybe
            if word.upper() == "AS":
                maybe_alias = _read_word(masked, word_end)
                if maybe_alias is not None and maybe_alias[0].upper() not in ALIAS_STOP_WORDS:
                    alias = maybe_alias[0].lower()
            elif word.upper() not in ALIAS_STOP_WORDS:
                alias = word.lower()
        prefix = masked[: match.start(1)]
        preceding = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*$", prefix)
        context = "insert" if keyword == "into" and preceding and preceding.group(1).lower() == "insert" else "query"
        uses.append(RelationUse(table, alias, match.start(2), node_for(root, match.start(2)), context))
    return uses


def parse_ctes(masked: str, root: ScopeNode) -> list[CteDefinition]:
    """Parse simple WITH clauses enough to identify explicit output columns.

    This is not a general SQL parser.  It recognizes the deterministic v24 CTE
    shape ``WITH [RECURSIVE] name[(columns)] AS (<query>)`` and comma-separated
    siblings.  Unknown or partial constructs simply yield no CTE metadata.
    """
    result: list[CteDefinition] = []
    for with_match in re.finditer(r"\bWITH\b", masked, re.I):
        pos = _skip_space(masked, with_match.end())
        recursive = _read_word(masked, pos)
        if recursive is not None and recursive[0].upper() == "RECURSIVE":
            pos = _skip_space(masked, recursive[2])
        while True:
            name_part = _read_word(masked, pos)
            if name_part is None:
                break
            name, _name_start, pos = name_part[0].lower(), name_part[1], name_part[2]
            pos = _skip_space(masked, pos)
            columns: frozenset[str] = frozenset()
            if pos < len(masked) and masked[pos] == "(":
                open_node = _matching_paren(root, pos)
                if open_node is None:
                    break
                column_text = masked[pos + 1 : open_node.end - 1]
                columns = frozenset(
                    part.strip().lower()
                    for part in column_text.split(",")
                    if re.fullmatch(r"\s*[A-Za-z_][A-Za-z0-9_]*\s*", part)
                )
                pos = _skip_space(masked, open_node.end)
            as_part = _read_word(masked, pos)
            if as_part is None or as_part[0].upper() != "AS":
                break
            pos = _skip_space(masked, as_part[2])
            if pos >= len(masked) or masked[pos] != "(":
                break
            query_node = _matching_paren(root, pos)
            if query_node is None:
                break
            result.append(CteDefinition(name, columns, query_node.start, query_node.end))
            pos = _skip_space(masked, query_node.end)
            if pos < len(masked) and masked[pos] == ",":
                pos = _skip_space(masked, pos + 1)
                continue
            break
    return result


def parse_insert_column_lists(masked: str, root: ScopeNode) -> list[tuple[int, int, str]]:
    spans: list[tuple[int, int, str]] = []
    for match in INSERT_LIST_RE.finditer(masked):
        table = match.group(1).lower()
        if table not in PHYSICAL_TABLES:
            continue
        open_pos = masked.find("(", match.start(0), match.end(0))
        node = _matching_paren(root, open_pos)
        if node is not None:
            spans.append((open_pos + 1, node.end - 1, table))
    return spans


def parse_record_types(function_text: str, function_name: str) -> dict[str, str]:
    records: dict[str, str] = {}
    for match in ROWTYPE_RE.finditer(function_text):
        table = match.group(2).lower()
        if table in PHYSICAL_TABLES:
            records[match.group(1).lower()] = table
    # Composite parameters appear in the function header.  Limiting the scan
    # to the text before AS/ BEGIN avoids treating body declarations twice,
    # although duplicate agreement is harmless.
    header_end = function_text.find("$$")
    if header_end == -1:
        header_end = function_text.upper().find("BEGIN ATOMIC")
    header = function_text[: header_end if header_end != -1 else len(function_text)]
    for match in COMPOSITE_PARAM_RE.finditer(header):
        table = match.group(2).lower()
        if table in PHYSICAL_TABLES:
            records[match.group(1).lower()] = table
    trigger_table = TRIGGER_TABLES.get(function_name)
    if trigger_table is not None:
        records["new"] = trigger_table
        records["old"] = trigger_table
    return records


def mapped_column(table: str, column: str) -> str | None:
    return TABLE_COLUMN_RENAMES.get(table, {}).get(column.lower())


def _previous_word(masked: str, pos: int) -> str | None:
    match = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*$", masked[:pos])
    return None if match is None else match.group(1).lower()


def _positions_overlap(pos: int, spans: list[tuple[int, int]]) -> bool:
    return any(start <= pos < end for start, end in spans)


def _apply_replacements(text: str, replacements: list[tuple[int, int, str]]) -> str:
    result = text
    occupied: list[tuple[int, int]] = []
    for start, end, replacement in sorted(replacements, key=lambda item: (item[0], item[1]), reverse=True):
        if any(start < taken_end and end > taken_start for taken_start, taken_end in occupied):
            continue
        result = result[:start] + replacement + result[end:]
        occupied.append((start, end))
    return result


def rewrite_statement(statement: str, records: dict[str, str], function: str) -> RewriteResult:
    """Rewrite one lexical statement fragment using local relation ownership."""
    diagnostics: list[Diagnostic] = []
    masked = mask_noncode(statement)
    root = parenthesis_tree(masked)
    uses = relation_uses(masked, root)
    ctes = parse_ctes(masked, root)
    replacements: list[tuple[int, int, str]] = []

    def uses_in_scope(scope: ScopeNode, *, include_insert: bool) -> list[RelationUse]:
        return [use for use in uses if use.node is scope and (include_insert or use.context != "insert")]

    def visible_relation_for_qualifier(pos: int, qualifier: str) -> str | None:
        occurrence_scope = node_for(root, pos)
        qualifier = qualifier.lower()
        for scope in scope_chain(occurrence_scope):
            candidates: dict[str, set[str]] = {}
            for use in uses_in_scope(scope, include_insert=True):
                names = {use.alias} if use.alias is not None else {use.table}
                if qualifier in names:
                    candidates.setdefault(qualifier, set()).add(use.table)
            if candidates:
                tables = next(iter(candidates.values()))
                if len(tables) == 1:
                    return next(iter(tables))
                diagnostics.append(
                    Diagnostic(function, "ambiguous_alias", f"{qualifier} maps to {sorted(tables)}")
                )
                return None
        return records.get(qualifier)

    def visible_relation_for_bare(pos: int) -> tuple[str | None, str | None]:
        """Return (table, ambiguity); INSERT targets are not value expressions."""
        occurrence_scope = node_for(root, pos)
        for scope in scope_chain(occurrence_scope):
            sources = uses_in_scope(scope, include_insert=False)
            if not sources:
                continue
            tables = {use.table for use in sources}
            if len(sources) == 1 and len(tables) == 1:
                return sources[0].table, None
            return None, f"{len(sources)} row sources {sorted(tables)}"
        return None, None

    # 1. INSERT column lists are owned by the local target relation.  This is
    # the highest-precedence rule and is independent of SELECT/VALUES sources.
    insert_column_spans: list[tuple[int, int]] = []
    for start, end, table in parse_insert_column_lists(masked, root):
        insert_column_spans.append((start, end))
        columns = TABLE_COLUMN_RENAMES.get(table, {})
        for column, replacement in columns.items():
            pattern = re.compile(rf"(?<![A-Za-z0-9_$.]){re.escape(column)}(?![A-Za-z0-9_])", re.I)
            for match in pattern.finditer(masked, start, end):
                replacements.append((match.start(), match.end(), replacement))

    # 2. Qualified row/alias references.  Unknown qualifiers are left alone:
    # they may be CTEs, jsonb records, or derived rows rather than database
    # relations, and guessing across that boundary is exactly the old failure.
    for match in QUALIFIED_RE.finditer(masked):
        qualifier, column = match.group(1), match.group(2).lower()
        if match.start(0) > 0 and masked[match.start(0) - 1] == ".":
            continue
        table = visible_relation_for_qualifier(match.start(1), qualifier)
        if table is None:
            continue
        replacement = mapped_column(table, column)
        if replacement is not None and replacement != column:
            replacements.append((match.start(2), match.end(2), replacement))

    # 3. Bare identifiers.  Explicit output aliases and CTE output-column
    # declarations are logical names, not physical row references.
    explicit_cte_columns = {
        column
        for cte in ctes
        for column in cte.columns
    }
    for match in BARE_RE.finditer(masked):
        column = match.group(1).lower()
        if _positions_overlap(match.start(), insert_column_spans):
            continue
        if _previous_word(masked, match.start()) == "as":
            continue
        if column in explicit_cte_columns:
            # Outside the defining query this is the CTE's logical output name.
            # Inside the query, physical references are normally qualified in
            # the v24 source; skipping here is preferable to renaming a logical
            # recursive column such as a.parent_id.
            continue
        table, ambiguity = visible_relation_for_bare(match.start())
        if table is None:
            if ambiguity is not None:
                diagnostics.append(
                    Diagnostic(function, "ambiguous_bare_identifier", f"{column}: {ambiguity}")
                )
            continue
        replacement = mapped_column(table, column)
        if replacement is not None and replacement != column:
            replacements.append((match.start(), match.end(), replacement))

    # 4. Static schema references.  v24 and v29 have the same length, but the
    # replacement still goes through the protected mask so dynamic SQL strings
    # remain byte-identical for the semantic-adaptation stage.
    for match in SCHEMA_RE.finditer(masked):
        replacements.append((match.start(), match.end(), "v29_cordis"))

    return RewriteResult(_apply_replacements(statement, replacements), tuple(diagnostics))


def _find_dollar_body(definition: str) -> tuple[int, int, str] | None:
    open_match = re.search(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$", definition)
    if open_match is None:
        return None
    tag = open_match.group(0)
    close = definition.find(tag + ";", open_match.end())
    if close == -1:
        return None
    return open_match.end(), close, tag


def rewrite_function(definition: str, name: str) -> RewriteResult:
    records = parse_record_types(definition, name)
    diagnostics: list[Diagnostic] = []
    dollar = _find_dollar_body(definition)
    if dollar is not None:
        body_start, body_end, _tag = dollar
        header = definition[:body_start]
        inner = definition[body_start:body_end]
        tail = definition[body_end:]
        rewritten_parts: list[str] = []
        for fragment in split_statements(inner):
            part = rewrite_statement(fragment, records, name)
            rewritten_parts.append(part.text)
            diagnostics.extend(part.diagnostics)
        header_result = rewrite_statement(header, records, name)
        tail_result = rewrite_statement(tail, records, name)
        diagnostics.extend(header_result.diagnostics)
        diagnostics.extend(tail_result.diagnostics)
        return RewriteResult(header_result.text + "".join(rewritten_parts) + tail_result.text, tuple(diagnostics))

    atomic_match = re.search(r"\bBEGIN\s+ATOMIC\b", definition, re.I)
    if atomic_match is not None:
        body_tail = definition[atomic_match.end() :]
        end_matches = list(re.finditer(r"\bEND\s*;", mask_noncode(body_tail), re.I))
        if end_matches:
            end_match = end_matches[-1]
            body_start = atomic_match.end()
            body_end = atomic_match.end() + end_match.start()
            header_result = rewrite_statement(definition[:body_start], records, name)
            body_result = rewrite_statement(definition[body_start:body_end], records, name)
            tail_result = rewrite_statement(definition[body_end:], records, name)
            diagnostics.extend(header_result.diagnostics)
            diagnostics.extend(body_result.diagnostics)
            diagnostics.extend(tail_result.diagnostics)
            return RewriteResult(header_result.text + body_result.text + tail_result.text, tuple(diagnostics))

    # A malformed or unfamiliar function is still schema-ported, but the lack
    # of a recognized body boundary is reported rather than silently accepted.
    result = rewrite_statement(definition, records, name)
    diagnostics.extend(result.diagnostics)
    diagnostics.append(Diagnostic(name, "unrecognized_function_body", "no dollar or BEGIN ATOMIC boundary"))
    return RewriteResult(result.text, tuple(diagnostics))


def load_functions() -> dict[str, dict]:
    defs: dict[str, dict] = {}
    for path in sorted(SQL_DIR.glob("*.sql")):
        text = path.read_text()
        matches = list(CREATE_FUNCTION_RE.finditer(text))
        for index, match in enumerate(matches):
            start = match.start()
            fragment = text[start:]
            dollar = _find_dollar_body(fragment)
            atomic_match = re.search(r"\bBEGIN\s+ATOMIC\b", fragment, re.I)
            dollar_in_header = dollar is not None and not (
                atomic_match is not None and atomic_match.start() < dollar[0]
            )
            if dollar_in_header:
                _body_start, body_end, tag = dollar
                end = start + body_end + len(tag) + 1
            else:
                boundary = matches[index + 1].start() if index + 1 < len(matches) else len(text)
                body_tail = text[match.end() : boundary]
                end_matches = list(re.finditer(r"\bEND\s*;", mask_noncode(body_tail), re.I))
                if end_matches:
                    end = match.end() + end_matches[-1].end()
                else:
                    end = boundary
            defs[match.group(1)] = {"file": path.name, "body": text[start:end]}
    return defs


def order_selected(defs: dict[str, dict], names: list[str]) -> tuple[list[str], list[str]]:
    """Topologically order selected SQL-language functions deterministically."""
    notes: list[str] = []
    selected = set(names)
    missing = sorted(selected - set(defs))
    for name in missing:
        notes.append(f"missing definition: {name}")
    calls = {
        name: (set(re.findall(r"v24_cordis\.(\w+)\s*\(", mask_noncode(defs[name]["body"]))) & selected) - {name}
        for name in selected
        if name in defs
    }
    ordered: list[str] = []
    done: set[str] = set()
    pending = sorted(name for name in names if name in defs)
    while pending:
        progressed = False
        for name in list(pending):
            if calls.get(name, set()) <= done:
                ordered.append(name)
                done.add(name)
                pending.remove(name)
                progressed = True
        if not progressed:
            ordered.extend(pending)
            notes.append(f"dependency cycle among {sorted(pending)[:5]}")
            break
    return ordered, notes


def rewrite_selection(defs: dict[str, dict], names: list[str]) -> tuple[list[str], dict[str, str], list[Diagnostic], list[str]]:
    ordered, ordering_notes = order_selected(defs, names)
    blocks: dict[str, str] = {}
    diagnostics: list[Diagnostic] = []
    for name in ordered:
        entry = defs.get(name)
        if entry is None:
            continue
        rewritten = rewrite_function(entry["body"], name)
        blocks[name] = rewritten.text
        diagnostics.extend(rewritten.diagnostics)
    return ordered, blocks, diagnostics, ordering_notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="comma separated function names")
    parser.add_argument("--out", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--emit-acl", action="store_true")
    args = parser.parse_args(argv)

    defs = load_functions()
    names = args.only.split(",") if args.only else sorted(defs)
    ordered, blocks, diagnostics, ordering_notes = rewrite_selection(defs, names)
    text = "".join(blocks[name] for name in ordered if name in blocks)
    if args.emit_acl:
        found = re.findall(r"CREATE FUNCTION (v29_cordis\.\w+)\(([^)]*)\)", text)
        lines = ["\n-- generated ports: ownership and PUBLIC revocation\n"]
        for fname, argsrc in found:
            types = []
            for part in argsrc.split(","):
                part = part.strip()
                if part:
                    types.append(part.split()[1].lower())
            sig = f"{fname}({','.join(types)})"
            lines.append(f"ALTER FUNCTION {sig} OWNER TO v29_cordis_executor;\n")
            lines.append(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;\n")
        text += "".join(lines)
    Path(args.out).write_text(text)
    rendered = [diagnostic.render() for diagnostic in diagnostics]
    notes = ordering_notes + rendered
    Path(args.report).write_text(
        json.dumps(
            {
                "functions": len(blocks),
                "statements": len(blocks),
                "notes": notes[:200],
                "note_count": len(notes),
                "diagnostics": [
                    {"function": item.function, "kind": item.kind, "detail": item.detail}
                    for item in diagnostics
                ],
            },
            indent=1,
        )
        + "\n"
    )
    print(json.dumps({"functions": len(blocks), "statements": len(blocks), "notes": len(notes)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
