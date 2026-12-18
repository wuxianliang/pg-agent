#!/usr/bin/env python3
"""Table-aware rewriter that ports v24_cordis SQL to the v29_cordis schema.

The rewrite is mechanical and deliberately conservative:

* every ``v24_cordis.`` reference becomes ``v29_cordis.``;
* ``<alias>.id`` becomes ``<alias>.<table>_id`` using the alias/table pairs that
  appear in the same statement's FROM/JOIN/UPDATE/INTO clauses;
* a small frozen rename table covers the columns v29 renamed outright;
* anything the rewriter cannot resolve is reported, never guessed.

The database is the oracle: run the output, collect the errors, fix the rewriter
or the inputs.  Nothing here is allowed to invent semantics.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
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
PK_TABLES = set(PK_COLUMNS)

# Column renames that are independent of the table alias.
COLUMN_RENAMES = {
    # effects / scopes / fibers / contributions
    "parent_id": "__PARENT_ID__",  # resolved per table below
    "owner_id": "owner_fiber_id",
    "prev_contribution_id": "__DROP__",  # v29 has no equivalent yet
    "artifact_digest": "artifact_bytes_digest",
    # requests
    "principal_id": "principal",
    "request_bytes": "request_canonical_bytes",
    "response": "response_envelope",
    "kind": "verb",  # only inside requests; handled contextually below
}

PARENT_PK = {
    "effects": "parent_effect_id",
    "scopes": "parent_scope_id",
    "contributions": "parent_contribution_id",
    "debts": "parent_debt_id",
}

STMT_RE = re.compile(r"(?:FROM|JOIN|UPDATE|INTO)\s+v24_cordis\.(\w+)(?:\s+(?:AS\s+)?([a-z_][a-z0-9_]*))?", re.I)


def split_statements(text: str) -> list[str]:
    out, cur, i, n = [], [], 0, len(text)
    state = "code"
    dollar = ""
    while i < n:
        ch = text[i]
        if state == "code":
            if text.startswith("$$", i):
                state, dollar = "dollar", "$$"
                cur.append("$$"); i += 2; continue
            if ch == "'":
                state = "single"
            elif ch == ";":
                cur.append(ch); out.append("".join(cur)); cur = []
                i += 1; continue
        elif state == "dollar":
            if text.startswith(dollar, i):
                cur.append(dollar); i += len(dollar); state = "code"; continue
        elif state == "single":
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    cur.append("''"); i += 2; continue
                state = "code"
        cur.append(ch); i += 1
    if "".join(cur).strip():
        out.append("".join(cur))
    return out


def aliases_in(statement: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    tables = re.findall(r"(?:FROM|JOIN|UPDATE|INTO)\s+v24_cordis\.(\w+)", statement, re.I)
    for match in STMT_RE.finditer(statement):
        table, alias = match.group(1), match.group(2)
        if alias is None:
            continue
        if alias.upper() in {"WHERE", "SET", "ON", "USING", "SELECT", "GROUP", "ORDER", "RETURNING", "VALUES", "AND", "OR", "AS"}:
            continue
        mapping[alias] = table
    if len(tables) == 1 and not mapping:
        mapping[""] = tables[0]
    return mapping


# Trigger guard -> table it runs on (from v24/cordis/sql/30_triggers.sql).
TRIGGER_TABLES = {
    "guard_scope_tree": "scopes",
    "guard_pin_epoch": "pins",
    "guard_contribution_release": "contributions",
    "guard_fiber_graph": "fibers",
    "guard_current_episode": "episodes",
    "guard_failure": "installs",
}


ROWTYPE_RE = re.compile(r"([a-z_][a-z0-9_]*)\s+v24_cordis\.(\w+)%ROWTYPE", re.I)


def body_alias_map(body: str, notes: list[str], function: str) -> dict[str, str]:
    """Union of every alias/table pair in the function body.

    plpgsql bodies cannot be split reliably on `;` (IF/END IF), so aliases are
    resolved once per function.  A conflicting reuse of the same alias for two
    different tables is reported and that alias is left untouched.
    """
    mapping: dict[str, str] = {}
    conflicts: set[str] = set()
    for match in STMT_RE.finditer(body):
        table, alias = match.group(1), match.group(2)
        if alias is None:
            continue
        if alias.upper() in {"WHERE", "SET", "ON", "USING", "SELECT", "GROUP", "ORDER",
                             "RETURNING", "VALUES", "AND", "OR", "AS", "LOOP", "BEGIN"}:
            continue
        if alias in mapping and mapping[alias] != table:
            conflicts.add(alias)
        mapping[alias] = table
    # %ROWTYPE variables behave exactly like aliases in the ported SQL.
    for match in ROWTYPE_RE.finditer(body):
        var, table = match.group(1), match.group(2)
        if var in mapping and mapping[var] != table:
            conflicts.add(var)
        mapping[var] = table
    for alias in sorted(conflicts):
        notes.append(f"{function}: alias {alias} maps to more than one table")
        mapping.pop(alias, None)
    return mapping


def rewrite_statement(statement: str, notes: list[str], mapping: dict[str, str] | None = None, function: str = "") -> str:
    text = statement
    if mapping is None:
        mapping = aliases_in(text)
    single = next(iter(set(mapping.values()))) if len(set(mapping.values())) == 1 else None

    def pk_for(alias: str) -> str | None:
        return PK_COLUMNS.get(mapping.get(alias, ""))

    # alias.id -> alias.<table>_id
    def repl_qualified(match: re.Match[str]) -> str:
        alias = match.group(1)
        pk = pk_for(alias)
        if pk is None:
            notes.append(f"unresolved alias id: {alias}.id")
            return match.group(0)
        return f"{alias}.{pk}"

    text = re.sub(r"\b([a-z_][a-z0-9_]*)\.id\b", repl_qualified, text)

    # bare id in INSERT column lists and single-table predicates
    if single in PK_COLUMNS:
        pk = PK_COLUMNS[single]
        text = re.sub(r"(INSERT\s+INTO\s+v24_cordis\.\w+\s*\(\s*)id\b", r"\g<1>" + pk, text, flags=re.I)
        text = re.sub(r"(RETURNING\s+)id\b", r"\g<1>" + pk, text, flags=re.I)
        text = re.sub(r"(?<![A-Za-z0-9_.])id(?=\s*(?:=|IS\b|,|\)))", pk, text)

    # qualified column renames
    for alias, table in mapping.items():
        prefix = f"{alias}." if alias else ""
        if table in PARENT_PK:
            text = text.replace(f"{prefix}parent_id", f"{prefix}{PARENT_PK[table]}")
        if table == "fibers":
            text = text.replace(f"{prefix}owner_id", f"{prefix}owner_fiber_id")
        if table == "installs":
            text = text.replace(f"{prefix}artifact_digest", f"{prefix}artifact_bytes_digest")
        if table == "requests":
            for old_col, new_col in (("principal_id", "principal"), ("request_bytes", "request_canonical_bytes"),
                                     ("response", "response_envelope"), ("kind", "verb")):
                text = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(prefix)}{old_col}(?![A-Za-z0-9_])",
                              f"{prefix}{new_col}", text)
        if table == "events":
            text = re.sub(rf"(?<![A-Za-z0-9_]){re.escape(prefix)}seq(?![A-Za-z0-9_])",
                          f"{prefix}entity_seq", text)

    table = TRIGGER_TABLES.get(function)
    if table is not None:
        for rec in ("NEW", "OLD"):
            if table in PARENT_PK:
                text = re.sub(rf"\b{rec}\.parent_id\b", f"{rec}.{PARENT_PK[table]}", text)
            if table == "fibers":
                text = re.sub(rf"\b{rec}\.owner_id\b", f"{rec}.owner_fiber_id", text)
            if table in PK_COLUMNS:
                text = re.sub(rf"\b{rec}\.id\b", f"{rec}.{PK_COLUMNS[table]}", text)
    # A bare parent_id/seq inside a function whose only parent-bearing table is
    # known can be resolved safely; otherwise it is reported, never guessed.
    tables = set(mapping.values())
    parent_tables = {t for t in tables if t in PARENT_PK}
    if len(parent_tables) == 1:
        only = next(iter(parent_tables))
        text = re.sub(r"(?<![A-Za-z0-9_.])parent_id(?![A-Za-z0-9_])", PARENT_PK[only], text)
    elif re.search(r"(?<![A-Za-z0-9_.])parent_id(?![A-Za-z0-9_])", text):
        notes.append(f"{function}: bare parent_id with ambiguous table {sorted(parent_tables)}")
    text = text.replace("v24_cordis.", "v29_cordis.")
    text = text.replace("v24_cordis,", "v29_cordis,")
    if "__DROP__" in text:
        notes.append("prev_contribution_id has no v29 equivalent")
    return text


def load_functions() -> dict[str, dict]:
    defs: dict[str, dict] = {}
    for path in SQL_DIR.glob("*.sql"):
        text = path.read_text()
        for match in re.finditer(r"CREATE FUNCTION v24_cordis\.(\w+)\s*\(", text):
            start = match.start()
            open_at = text.find("$$", match.end())
            if open_at == -1:
                end = text.find("CREATE FUNCTION", match.end())
                end = len(text) if end == -1 else end
            else:
                close_at = text.find("$$;", open_at + 2)
                end = len(text) if close_at == -1 else close_at + 3
            # Slice to the function's own terminator so top-level statements that
            # follow it (CREATE TRIGGER, then CREATE FUNCTION) never leak in.
            defs[match.group(1)] = {"file": path.name, "body": text[start:end]}
    return defs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="comma separated function names")
    parser.add_argument("--out", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--emit-acl", action="store_true")
    args = parser.parse_args(argv)

    defs = load_functions()
    notes: list[str] = []
    names = args.only.split(",") if args.only else sorted(defs)
    # LANGUAGE sql bodies are validated at CREATE time, so dependencies must be
    # created before their callers: order the selection topologically.
    selected = set(names)
    calls = {n: set(re.findall(r"v24_cordis\.(\w+)\s*\(", defs[n]["body"])) & selected for n in selected if n in defs}
    ordered: list[str] = []
    done: set[str] = set()
    pending = sorted(n for n in names if n in defs)
    while pending:
        progressed = False
        for name in list(pending):
            if calls.get(name, set()) <= done:
                ordered.append(name); done.add(name); pending.remove(name); progressed = True
        if not progressed:
            ordered.extend(pending)
            notes.append(f"dependency cycle among {sorted(pending)[:5]}")
            break
    names = ordered
    chunks: list[str] = []
    for name in names:
        entry = defs.get(name)
        if entry is None:
            notes.append(f"missing definition: {name}")
            continue
        body = entry["body"]
        mapping = body_alias_map(body, notes, name)
        # The SQL body lives inside a dollar-quoted block; rewrite the statements
        # inside it one at a time so each gets its own alias map.
        start = body.find("$$")
        if start == -1:
            chunks.append(rewrite_statement(body, notes, {}))
            continue
        end = body.rfind("$$")
        header, inner, tail = body[: start + 2], body[start + 2 : end], body[end:]
        rewritten = "".join(rewrite_statement(stmt, notes, mapping, name) for stmt in split_statements(inner))
        chunks.append(rewrite_statement(header, notes, {}) + rewritten + rewrite_statement(tail, notes, {}))
    text = "".join(chunks)
    if args.emit_acl:
        names = re.findall(r"CREATE FUNCTION (v29_cordis\.\w+)\(([^)]*)\)", text)
        lines = ["\n-- generated ports: ownership and PUBLIC revocation\n"]
        for fname, argsrc in names:
            types = []
            for part in argsrc.split(","):
                part = part.strip()
                if part:
                    types.append(part.split()[1].lower())
            sig = f"{fname}({', '.join(types)})"
            lines.append(f"ALTER FUNCTION {sig} OWNER TO v29_cordis_executor;\n")
            lines.append(f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;\n")
        text += "".join(lines)
    Path(args.out).write_text(text)
    Path(args.report).write_text(json.dumps({
        "functions": len(names),
        "statements": len(chunks),
        "notes": notes[:200],
        "note_count": len(notes),
    }, indent=1))
    print(json.dumps({"functions": len(names), "statements": len(chunks), "notes": len(notes)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
