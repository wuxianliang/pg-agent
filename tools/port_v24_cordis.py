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
    "guard_failure": "fibers",
    "guard_pin_epoch": "pins",
    "guard_contribution_release": "contributions",
    "guard_fiber_graph": "fibers",
    "guard_current_episode": "episodes",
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
    # A guard that branches on TG_TABLE_NAME is handled per branch later; a single
    # table-wide NEW/OLD map would rewrite the other branches' columns wrongly.
    if trigger_table is not None and "TG_TABLE_NAME" not in function_text:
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


def _split_top_level_commas(text: str) -> list[str]:
    masked = mask_noncode(text)
    parts: list[str] = []
    depth = 0
    start = 0
    for index, ch in enumerate(masked):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append(text[start:index])
            start = index + 1
    parts.append(text[start:])
    return parts


def _select_list_text(query: str) -> str | None:
    masked = mask_noncode(query)
    match = re.match(r"\s*SELECT\b(?:\s+DISTINCT\b)?", masked, re.I)
    if match is None:
        return None
    depth = 0
    end = len(query)
    pos = match.end()
    terminators = {
        "INTO", "FROM", "WHERE", "GROUP", "ORDER", "LIMIT", "OFFSET",
        "UNION", "EXCEPT", "INTERSECT", "FETCH", "LOOP",
    }
    while pos < len(masked):
        ch = masked[pos]
        if ch == "(":
            depth += 1
            pos += 1
            continue
        if ch == ")":
            depth = max(0, depth - 1)
            pos += 1
            continue
        if depth == 0 and (ch.isalpha() or ch == "_"):
            word = re.match(r"[A-Za-z_][A-Za-z0-9_]*", masked[pos:])
            if word is not None:
                token = word.group(0).upper()
                if token in terminators:
                    end = pos
                    break
                pos += len(word.group(0))
                continue
        pos += 1
    return query[match.end() : end]


def _simple_column_reference(expression: str) -> tuple[str | None, str, str] | None:
    core = expression.strip()
    output: str | None = None
    explicit = re.search(r"\bAS\s+([A-Za-z_][A-Za-z0-9_]*)\s*$", core, re.I)
    if explicit is not None:
        output = explicit.group(1).lower()
        core = core[: explicit.start()].strip()
    else:
        pieces = core.rsplit(None, 1)
        if (
            len(pieces) == 2
            and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", pieces[1])
            and re.search(r"[A-Za-z0-9_)\]]$", pieces[0].strip())
        ):
            candidate = pieces[0].strip()
            if re.fullmatch(r"(?:[A-Za-z_][A-Za-z0-9_]*\.)?[A-Za-z_][A-Za-z0-9_]*", candidate):
                output = pieces[1].lower()
                core = candidate
    match = re.fullmatch(
        r"(?:([A-Za-z_][A-Za-z0-9_]*)\.)?([A-Za-z_][A-Za-z0-9_]*)", core
    )
    if match is None:
        return None
    qualifier = match.group(1).lower() if match.group(1) is not None else None
    column = match.group(2).lower()
    return qualifier, column, (output or column).lower()


def _relation_aliases(query: str) -> dict[str, str]:
    masked = mask_noncode(query)
    aliases: dict[str, str] = {}
    pattern = re.compile(r"\b(?:FROM|JOIN|UPDATE|INTO)\s+v29_cordis\.(\w+)\b", re.I)
    for match in pattern.finditer(masked):
        table = match.group(1).lower()
        if table not in PHYSICAL_TABLES:
            continue
        aliases.setdefault(table, table)
        pos = _skip_space(masked, match.end(1))
        maybe = _read_word(masked, pos)
        if maybe is None:
            continue
        word, _start, word_end = maybe
        alias: str | None = None
        if word.upper() == "AS":
            maybe_alias = _read_word(masked, word_end)
            if maybe_alias is not None and maybe_alias[0].upper() not in ALIAS_STOP_WORDS:
                alias = maybe_alias[0].lower()
        elif word.upper() not in ALIAS_STOP_WORDS:
            alias = word.lower()
        if alias is not None:
            aliases.setdefault(alias, table)
    return aliases


def _cte_row_projection_table(query: str) -> str | None:
    select_list = _select_list_text(query)
    if select_list is None or select_list.strip() != "*":
        return None
    masked = mask_noncode(query)
    row_tokens = list(re.finditer(r"\b(?:FROM|JOIN)\b", masked, re.I))
    if len(row_tokens) != 1 or row_tokens[0].group(0).upper() != "FROM":
        return None
    match = re.match(r"\s*SELECT\s+\*\s+FROM\s+v24_cordis\.(\w+)\b", masked, re.I)
    if match is None:
        return None
    table = match.group(1).lower()
    return table if table in PHYSICAL_TABLES else None


def _proven_projection_source(query: str) -> tuple[str, str] | None:
    select_list = _select_list_text(query)
    if select_list is None:
        return None
    items = _split_top_level_commas(select_list)
    if len(items) != 1 and not items[0].strip():
        return None
    reference = _simple_column_reference(items[0])
    if reference is None:
        return None
    qualifier, column, output = reference
    aliases = _relation_aliases(query)
    if qualifier is not None:
        table = aliases.get(qualifier)
    else:
        tables = set(aliases.values())
        table = next(iter(tables)) if len(tables) == 1 else None
    if table is None:
        return None
    for source, renamed in TABLE_COLUMN_RENAMES.get(table, {}).items():
        if renamed == column and output != source:
            return output, source
    return None


def _statement_spans(text: str) -> list[tuple[int, int]]:
    masked = mask_noncode(text)
    spans: list[tuple[int, int]] = []
    start = 0
    for index, ch in enumerate(masked):
        if ch == ";":
            spans.append((start, index + 1))
            start = index + 1
    if text[start:].strip():
        spans.append((start, len(text)))
    return spans


def _rewrite_cte_projection_consumers(text: str) -> str:
    replacements: list[tuple[int, int, str]] = []
    for span_start, span_end in _statement_spans(text):
        fragment = text[span_start:span_end]
        masked = mask_noncode(fragment)
        root = parenthesis_tree(masked)
        for cte in parse_ctes(masked, root):
            if cte.columns:
                continue
            query = fragment[cte.query_start + 1 : cte.query_end - 1]
            proof = _proven_projection_source(query)
            if proof is None:
                continue
            output, source = proof
            qualifiers = {cte.name}
            use_pattern = re.compile(rf"\b(?:FROM|JOIN)\s+{re.escape(cte.name)}\b", re.I)
            for use in use_pattern.finditer(masked, cte.query_end):
                pos = _skip_space(masked, use.end())
                maybe = _read_word(masked, pos)
                if maybe is None:
                    continue
                word, _word_start, word_end = maybe
                if word.upper() == "AS":
                    maybe_alias = _read_word(masked, word_end)
                    if maybe_alias is not None and maybe_alias[0].upper() not in ALIAS_STOP_WORDS:
                        qualifiers.add(maybe_alias[0].lower())
                elif word.upper() not in ALIAS_STOP_WORDS:
                    qualifiers.add(word.lower())
            qualifier_pattern = "|".join(re.escape(item) for item in sorted(qualifiers))
            consumer_re = re.compile(
                rf"\b({qualifier_pattern})\.({re.escape(source)})(?![A-Za-z0-9_])", re.I
            )
            for match in consumer_re.finditer(masked, cte.query_end):
                replacements.append(
                    (span_start + match.start(2), span_start + match.end(2), output)
                )
    return _apply_replacements(text, replacements)


def _union_projection_renames(query: str) -> tuple[str, str] | None:
    """Prove one UNION output column is the same physical column in every arm.

    The output name comes from the first arm.  An outer reference to that name
    must use the v29 physical name when every arm projects the same source
    column after the mechanical table rename (for example ``p.id`` becoming
    ``p.effect_id``).  Mixed, aliased, or unresolvable projections are rejected.
    """
    masked = mask_noncode(query)
    arms = re.split(r"\bUNION\b(?:\s+ALL\b)?", masked, flags=re.I)
    if len(arms) < 2:
        return None
    proven: tuple[str, str] | None = None
    for arm in arms:
        select_list = _select_list_text(arm)
        if select_list is None:
            return None
        items = _split_top_level_commas(select_list)
        if len(items) != 1:
            return None
        reference = _simple_column_reference(items[0])
        if reference is None:
            return None
        qualifier, column, output = reference
        aliases = _relation_aliases(arm)
        if qualifier is not None:
            table = aliases.get(qualifier)
        else:
            tables = set(aliases.values())
            table = next(iter(tables)) if len(tables) == 1 else None
        if table is None:
            return None
        renamed = mapped_column(table, column)
        original = column
        if renamed is None:
            # Projection consumers are rewritten after physical columns have
            # already been ported.  Accept an already-v29 column only when it
            # is a proven rename target for this relation.
            inverse = [source for source, target in TABLE_COLUMN_RENAMES.get(table, {}).items()
                       if target == column]
            if len(inverse) != 1:
                return None
            renamed = column
            original = inverse[0]
        if output != column:
            # An explicit UNION output alias is a stable logical name, not a
            # physical column that outer consumers should have rewritten.
            return None
        current = (renamed, original)
        if proven is None:
            proven = current
        elif proven != current:
            return None
    return proven


def _rewrite_derived_projection_consumers(text: str) -> str:
    replacements: list[tuple[int, int, str]] = []
    for span_start, span_end in _statement_spans(text):
        fragment = text[span_start:span_end]
        masked = mask_noncode(fragment)
        root = parenthesis_tree(masked)
        for from_match in re.finditer(r"\bFROM\s*\(", masked, re.I):
            open_pos = masked.find("(", from_match.start(), from_match.end())
            node = _matching_paren(root, open_pos)
            if node is None:
                continue
            inner = fragment[open_pos + 1 : node.end - 1]
            # UNION derives its output names from the first arm.  When every
            # arm proves the same physical rename, outer consumers must follow
            # that renamed physical column rather than the old output name.
            proof = _union_projection_renames(inner)
            if proof is not None:
                output, source = proof
            else:
                if re.search(r"\bUNION\b", mask_noncode(inner), re.I):
                    # A single-arm proof is not evidence for a UNION's output
                    # contract; mixed or unresolvable arms must fail closed.
                    continue
                proof = _proven_projection_source(inner)
                if proof is None:
                    continue
                output, source = proof
            outer_node = node.parent
            if outer_node is None:
                continue
            select_candidates = [
                match.start()
                for match in re.finditer(r"\bSELECT\b", masked[: from_match.start()], re.I)
                if node_for(root, match.start()) is outer_node
            ]
            if not select_candidates:
                continue
            # The derived table's own alias is visible throughout the outer
            # query.  Handle both ``alias.source`` and unqualified references;
            # the latter are safe only in the existing scoped projection proof.
            alias = _read_word(masked, _skip_space(masked, node.end))
            outer_aliases: set[str] = set()
            if alias is not None:
                word, _word_start, word_end = alias
                if word.upper() == "AS":
                    alias_name = _read_word(masked, word_end)
                    if alias_name is not None and alias_name[0].upper() not in ALIAS_STOP_WORDS:
                        outer_aliases.add(alias_name[0].lower())
                elif word.upper() not in ALIAS_STOP_WORDS:
                    outer_aliases.add(word.lower())
            ranges = [(select_candidates[-1], open_pos), (node.end, len(fragment))]
            for range_start, range_end in ranges:
                for derived_alias in outer_aliases:
                    qualified = re.compile(
                        rf"\b{re.escape(derived_alias)}\.({re.escape(source)})(?![A-Za-z0-9_])", re.I
                    )
                    for match in qualified.finditer(masked, range_start, range_end):
                        replacements.append(
                            (span_start + match.start(1), span_start + match.end(1), output)
                        )
                bare = re.compile(
                    rf"(?<![A-Za-z0-9_$.]){re.escape(source)}(?![A-Za-z0-9_])", re.I
                )
                for match in bare.finditer(masked, range_start, range_end):
                    if _previous_word(masked, match.start()) == "as":
                        continue
                    replacements.append(
                        (span_start + match.start(), span_start + match.end(), output)
                    )
    return _apply_replacements(text, replacements)


def _rewrite_record_projection_consumers(text: str) -> str:
    masked = mask_noncode(text)
    record_vars = {
        match.group(1).lower()
        for match in re.finditer(r"\b([A-Za-z_][A-Za-z0-9_]*)\s+record\b", masked, re.I)
    }
    events: list[tuple[int, str, str | None, str | None]] = []
    loop_re = re.compile(
        r"\bFOR\s+([A-Za-z_][A-Za-z0-9_]*)\s+IN\s+(SELECT\b.*?)\bLOOP\b", re.I | re.S
    )
    for match in loop_re.finditer(masked):
        variable = match.group(1).lower()
        if variable not in record_vars:
            continue
        proof = _proven_projection_source(text[match.start(2) : match.end(2)])
        if proof is None:
            events.append((match.end(), variable, None, None))
        else:
            output, source = proof
            events.append((match.end(), variable, output, source))
    into_re = re.compile(
        r"\bSELECT\s+([^;]*?)\bINTO\s+([A-Za-z_][A-Za-z0-9_]*)\b", re.I | re.S
    )
    for match in into_re.finditer(masked):
        variable = match.group(2).lower()
        if variable not in record_vars:
            continue
        pos = _skip_space(masked, match.end(2))
        if pos < len(masked) and masked[pos] == ",":
            continue
        semicolon = masked.find(";", match.end(2))
        statement_end = len(text) if semicolon == -1 else semicolon
        event_pos = len(text) if semicolon == -1 else semicolon + 1
        proof = _proven_projection_source(text[match.start() : statement_end])
        if proof is None:
            events.append((event_pos, variable, None, None))
        else:
            output, source = proof
            events.append((event_pos, variable, output, source))
    replacements: list[tuple[int, int, str]] = []
    by_variable: dict[str, list[tuple[int, str | None, str | None]]] = {}
    for pos, variable, output, source in events:
        by_variable.setdefault(variable, []).append((pos, output, source))
    for variable, items in by_variable.items():
        items.sort(key=lambda item: item[0])
        for index, (start, output, source) in enumerate(items):
            if output is None or source is None:
                continue
            end = items[index + 1][0] if index + 1 < len(items) else len(text)
            pattern = re.compile(
                rf"\b{re.escape(variable)}\.({re.escape(source)})(?![A-Za-z0-9_])", re.I
            )
            for match in pattern.finditer(masked, start, end):
                replacements.append((match.start(1), match.end(1), output))
    return _apply_replacements(text, replacements)


def rewrite_projection_consumers(text: str) -> str:
    text = _rewrite_cte_projection_consumers(text)
    text = _rewrite_derived_projection_consumers(text)
    return _rewrite_record_projection_consumers(text)


def rewrite_statement(statement: str, records: dict[str, str], function: str) -> RewriteResult:
    """Rewrite one lexical statement fragment using local relation ownership."""
    diagnostics: list[Diagnostic] = []
    masked = mask_noncode(statement)
    root = parenthesis_tree(masked)
    uses = relation_uses(masked, root)
    ctes = parse_ctes(masked, root)
    cte_row_tables: dict[str, str] = {}
    for cte in ctes:
        table = _cte_row_projection_table(statement[cte.query_start + 1 : cte.query_end - 1])
        if table is not None:
            cte_row_tables[cte.name] = table
    replacements: list[tuple[int, int, str]] = []

    def uses_in_scope(scope: ScopeNode, *, include_insert: bool) -> list[RelationUse]:
        return [use for use in uses if use.node is scope and (include_insert or use.context != "insert")]

    def has_logical_row_source(scope: ScopeNode) -> bool:
        for match in re.finditer(r"\b(?:FROM|JOIN)\s+v24_cordis\.dispose_subtree\b", masked, re.I):
            if node_for(root, match.start()) is scope:
                return True
        return False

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
        if qualifier in cte_row_tables:
            return cte_row_tables[qualifier]
        return records.get(qualifier)

    def visible_relation_for_bare(pos: int) -> tuple[str | None, str | None]:
        """Return (table, ambiguity); INSERT targets are not value expressions."""
        occurrence_scope = node_for(root, pos)
        for scope in scope_chain(occurrence_scope):
            sources = uses_in_scope(scope, include_insert=False)
            if has_logical_row_source(scope):
                return None, None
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



# Multi-table trigger guards branch on TG_TABLE_NAME, so NEW./OLD. columns must be
# rewritten per branch rather than with one table-wide map.
GUARD_BRANCH_COLUMNS = {
    "installs": {"id": "install_id", "artifact_digest": "artifact_bytes_digest"},
    "fibers": {"id": "fiber_id", "owner_id": "owner_fiber_id"},
    "episodes": {"id": "episode_id"},
    "contributions": {"id": "contribution_id"},
    "runs": {"id": "run_id"},
    "pins": {"id": "pin_id"},
    "effects": {"id": "effect_id", "parent_id": "parent_effect_id"},
    "scopes": {"id": "scope_id", "parent_id": "parent_scope_id"},
    "requests": {"id": "request_key"},
}
GUARD_BRANCH_RE = re.compile(r"TG_TABLE_NAME\s*=\s*'(\w+)'")


# Guards whose ELSE branch is a single known table (the IF branch is the other one).
GUARD_ELSE_COLUMNS = {
    "guard_current_episode": {"id": "episode_id", "fiber_id": "fiber_id"},
}
GUARD_BRANCH_END_RE = re.compile(r"\b(ELSIF|ELSE|END\s+IF)\b", re.IGNORECASE)


def rewrite_guard_branches(body: str, notes: list[str], function: str) -> str:
    """Rewrite NEW./OLD. columns inside each TG_TABLE_NAME branch.

    A branch runs from its `TG_TABLE_NAME='x'` marker to the next ELSIF / ELSE /
    END IF, which keeps the ELSE (single-table) branch from inheriting the
    preceding branch's column map.
    """
    marks = [(m.start(), m.group(1)) for m in GUARD_BRANCH_RE.finditer(body)]
    if not marks:
        return body
    out: list[str] = []
    cursor = 0
    for index, (start, table) in enumerate(marks):
        limit = marks[index + 1][0] if index + 1 < len(marks) else len(body)
        end_match = GUARD_BRANCH_END_RE.search(body, start, limit)
        end = end_match.start() if end_match is not None else limit
        segment = body[cursor:end]
        mapping = GUARD_BRANCH_COLUMNS.get(table)
        if mapping is None:
            notes.append(f"no column map for guard branch {table}")
        else:
            for old_col, new_col in mapping.items():
                segment = re.sub(rf"\b(NEW|OLD)\.{old_col}\b", rf"\1.{new_col}", segment)
        out.append(segment)
        cursor = end
    out.append(body[cursor:])
    result = "".join(out)
    else_map = GUARD_ELSE_COLUMNS.get(function)
    if else_map:
        else_match = re.search(r"\bELSE\b", result, re.IGNORECASE)
        if else_match is not None:
            head, tail = result[: else_match.end()], result[else_match.end():]
            for old_col, new_col in else_map.items():
                tail = re.sub(rf"\b(NEW|OLD)\.{old_col}\b", rf"\1.{new_col}", tail)
            result = head + tail
    return result


# v29 closes an episode by moving `closing -> closed` and stamping `closed_at` in one
# statement (`episode_complete_close`).  The v24 predicate forbids any state change
# while OLD.state='closing', which contradicts that path.  The adaptation admits
# exactly that completion and keeps every other prohibition: no reopening, no
# outcome/iterator rewrite, no second close stamp.
EPISODE_GUARD_V24 = """IF (OLD.state='closing' AND (NEW.state IS DISTINCT FROM OLD.state OR NEW.outcome IS DISTINCT FROM OLD.outcome
       OR NEW.iterator IS DISTINCT FROM OLD.iterator))
       OR (OLD.state='active' AND NEW.state='reloading')
       OR (OLD.closed_at IS NOT NULL AND ROW(NEW.state,NEW.outcome,NEW.iterator)
         IS DISTINCT FROM ROW(OLD.state,OLD.outcome,OLD.iterator)) THEN"""
EPISODE_GUARD_V29 = """IF (OLD.state='closing'
       AND NOT (NEW.state='closed' AND OLD.closed_at IS NULL AND NEW.closed_at IS NOT NULL)
       AND (NEW.state IS DISTINCT FROM OLD.state OR NEW.outcome IS DISTINCT FROM OLD.outcome
         OR NEW.iterator IS DISTINCT FROM OLD.iterator))
       OR (OLD.state='closing' AND (NEW.outcome IS DISTINCT FROM OLD.outcome
         OR NEW.iterator IS DISTINCT FROM OLD.iterator))
       OR (OLD.state='active' AND NEW.state='reloading')
       OR (OLD.closed_at IS NOT NULL AND ROW(NEW.state,NEW.outcome,NEW.iterator)
         IS DISTINCT FROM ROW(OLD.state,OLD.outcome,OLD.iterator)) THEN"""


def adapt_guard_predicates(text: str, function: str, notes: list[str]) -> str:
    """Apply the documented v29 predicate adaptations to a guard body."""
    if function != "guard_immutable":
        return text
    if EPISODE_GUARD_V24 not in text:
        notes.append("episode guard predicate not found; adaptation skipped")
        return text
    # Applied deliberately; recorded in the ledger, not as a rewriter diagnostic.
    return text.replace(EPISODE_GUARD_V24, EPISODE_GUARD_V29)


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
        combined = header_result.text + "".join(rewritten_parts) + tail_result.text
        if "TG_TABLE_NAME" in definition:
            notes: list[str] = []
            combined = rewrite_guard_branches(combined, notes, name)
            combined = adapt_guard_predicates(combined, name, notes)
            diagnostics.extend(Diagnostic(name, "guard_branch_note", note) for note in notes)
        return RewriteResult(rewrite_projection_consumers(combined), tuple(diagnostics))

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
            combined = header_result.text + body_result.text + tail_result.text
            return RewriteResult(rewrite_projection_consumers(combined), tuple(diagnostics))

    # A malformed or unfamiliar function is still schema-ported, but the lack
    # of a recognized body boundary is reported rather than silently accepted.
    result = rewrite_statement(definition, records, name)
    diagnostics.extend(result.diagnostics)
    diagnostics.append(Diagnostic(name, "unrecognized_function_body", "no dollar or BEGIN ATOMIC boundary"))
    return RewriteResult(rewrite_projection_consumers(result.text), tuple(diagnostics))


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


def strongly_connected_components(nodes: set[str], calls: dict[str, set[str]]) -> list[list[str]]:
    """Deterministic Tarjan SCC decomposition of the remaining call graph."""
    index = 0
    indices: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    def visit(name: str) -> None:
        nonlocal index
        indices[name] = low[name] = index
        index += 1
        stack.append(name)
        on_stack.add(name)
        for dependency in sorted(calls.get(name, set()) & nodes):
            if dependency not in indices:
                visit(dependency)
                low[name] = min(low[name], low[dependency])
            elif dependency in on_stack:
                low[name] = min(low[name], indices[dependency])
        if low[name] == indices[name]:
            component: list[str] = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == name:
                    break
            components.append(sorted(component))

    for name in sorted(nodes):
        if name not in indices:
            visit(name)
    return sorted(components, key=lambda component: component[0])


def order_selected(defs: dict[str, dict], names: list[str]) -> tuple[list[str], list[str]]:
    """Topologically order functions and report real residual SCCs, not guesses."""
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
            remaining = set(pending)
            emitted_cycle = False
            for component in strongly_connected_components(remaining, calls):
                cyclic = len(component) > 1 or component[0] in calls.get(component[0], set())
                if not cyclic:
                    continue
                emitted_cycle = True
                languages = [
                    "plpgsql" if re.search(r"\bLANGUAGE\s+plpgsql\b", defs[name]["body"], re.I)
                    else "sql" if re.search(r"\bLANGUAGE\s+sql\b", defs[name]["body"], re.I)
                    else "unknown"
                    for name in component
                ]
                if any(language != "plpgsql" for language in languages):
                    notes.append(f"unresolved SQL-language dependency SCC {component}")
                else:
                    notes.append(f"PL/pgSQL dependency SCC {component}")
                ordered.extend(component)
                done.update(component)
                pending = [name for name in pending if name not in component]
            if not emitted_cycle:
                notes.append(f"unresolved acyclic dependency group {sorted(pending)}")
                ordered.extend(pending)
                break
            # PL/pgSQL call targets are resolved at execution, so the residual
            # SCC is creation-order independent.  Resume topological placement
            # of every downstream SQL-language function normally.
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
