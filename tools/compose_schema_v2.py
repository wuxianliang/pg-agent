#!/usr/bin/env python3
"""Compose v29/cordis/schema_v2.sql deterministically from checked-in inputs.

Inputs are repository-contained and immutable for a given slice:

* v29/cordis/schema_v2_base.sql — reviewed hand-ported step prefix;
* tools/cordis_v2_ports.txt — ordered fixed selection of v24 functions to port;
* v24/cordis/sql/*.sql — frozen upstream sources read by tools/port_v24_cordis.py;
* optional v29/cordis/schema_v2_adaptations.sql — reviewed exact replacements
  (absent for B4.1, where no semantic adaptation is permitted).

`--write` refreshes schema_v2.sql and guarded_ddl_manifest.json.  `--check`
performs the same render in memory, verifies the mechanical residuals, and
byte-compares both outputs without modifying the worktree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from port_v24_cordis import (  # noqa: E402
    BARE_RE,
    PK_COLUMNS,
    QUALIFIED_RE,
    load_functions,
    mask_noncode,
    rewrite_selection,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "v29/cordis/schema_v2_base.sql"
SELECTION = ROOT / "tools/cordis_v2_ports.txt"
ADAPTATIONS = ROOT / "v29/cordis/schema_v2_adaptations.sql"
OUT = ROOT / "v29/cordis/schema_v2.sql"
MANIFEST = ROOT / "v29/cordis/guarded_ddl_manifest.json"

STEP_BEGIN = "-- v29-migration-step: 0007_cordis_kernel\n"
STEP_END = "-- v29-migration-step-end: 0007_cordis_kernel\n"
GENERATED_MARKER = "-- ==== generated ports from v24/cordis (tools/port_v24_cordis.py) ====\n"
ACL_MARKER = "-- generated ports: ownership and PUBLIC revocation\n"
# 174 step functions plus the one declared G1 stub replacement (debt_resolve).
EXPECTED_FUNCTION_COUNT = 175
EXPECTED_INSERT_COUNT = 18

ROOT_PATH_FUNCTIONS = (
    "install_admission",
    "install_delta",
    "interpret_install",
    "validate_install_domain",
    "install_command_seed",
    "install_preflight",
    "install_references",
    "delta_write_closure_ok",
    "assert_delta_applied",
    "target_refs",
    "discover_closure",
    "lock_closure",
    "command_seed",
    "command_closure",
    "continuation_state",
    "interpret_command",
    "validate_delta",
    "validate_domain",
    "validate_and_apply_delta",
    "event_apply_postconditions",
)

# The only v24 schema text permitted after a mechanical port is inside these
# exact dynamic-SQL string literals.  Pair B owns adapting them semantically.
DYNAMIC_SQL_DEFERRALS = {
    "delta_write_closure_ok": 1,
    "lock_closure": 1,
    "target_refs": 1,
}

CREATE_RE = re.compile(r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(v29_cordis\.\w+)\s*\(", re.I)
ACL_LINE_RE = re.compile(
    r"(?m)^(?:ALTER FUNCTION v29_cordis\.\w+\([^\n]*\) OWNER TO v29_cordis_executor;|"
    r"REVOKE ALL ON FUNCTION v29_cordis\.\w+\([^\n]*\) FROM PUBLIC;)\n?"
)


class ComposeError(RuntimeError):
    pass


@dataclass(frozen=True)
class FunctionBlock:
    name: str
    args: str
    return_type: str
    start: int
    end: int
    text: str

    @property
    def unqualified(self) -> str:
        return self.name.split(".", 1)[1]


def fail(message: str) -> None:
    raise ComposeError(message)


def normalize_type_list(args: str) -> tuple[str, ...]:
    types: list[str] = []
    for part in args.split(","):
        part = part.strip()
        if not part:
            continue
        pieces = part.split()
        if len(pieces) < 2:
            fail(f"function argument lacks explicit type: {part!r}")
        types.append(pieces[1].lower())
    return tuple(types)


def compact_signature(name: str, args: str) -> str:
    return f"{name}({','.join(normalize_type_list(args))})"


def manifest_signature(block: FunctionBlock) -> str:
    return f"{block.unqualified}({', '.join(normalize_type_list(block.args))})"


def _dollar_open(text: str, start: int) -> re.Match[str] | None:
    # The opening dollar quote is in the small function header, before any body
    # string literal could occur.
    return re.search(r"\$[A-Za-z_][A-Za-z0-9_]*\$|\$\$", text[start : start + 2500])


def scan_functions(text: str, source: str) -> list[FunctionBlock]:
    blocks: list[FunctionBlock] = []
    matches = list(CREATE_RE.finditer(text))
    for index, match in enumerate(matches):
        header_end_limit = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        dollar = _dollar_open(text, match.start())
        end: int | None = None
        if dollar is not None and dollar.start() + match.start() < header_end_limit:
            open_start = match.start() + dollar.start()
            open_end = match.start() + dollar.end()
            tag = dollar.group(0)
            close = text.find(tag + ";", open_end)
            if close != -1:
                end = close + len(tag) + 1
        else:
            atomic = re.search(r"\bBEGIN\s+ATOMIC\b", text[match.start() : header_end_limit], re.I)
            if atomic is None:
                fail(f"{source}: {match.group(1)} has no dollar or BEGIN ATOMIC body boundary")
            atomic_start = match.start() + atomic.end()
            end_matches = list(re.finditer(r"\bEND\s*;", text[atomic_start:header_end_limit]))
            if not end_matches:
                fail(f"{source}: {match.group(1)} has no atomic END terminator")
            end = atomic_start + end_matches[-1].end()
        if end is None:
            fail(f"{source}: {match.group(1)} has no dollar terminator")
        header = text[match.start() : end]
        args_match = re.search(r"\(([^)]*)\)", header, re.S)
        if args_match is None:
            fail(f"{source}: {match.group(1)} arguments are malformed")
        returns_match = re.search(r"\bRETURNS\s+(.+?)\s+LANGUAGE\b", header, re.I | re.S)
        if returns_match is None:
            fail(f"{source}: {match.group(1)} return type is malformed")
        return_type = re.sub(r"\s+", " ", returns_match.group(1)).strip().lower()
        blocks.append(
            FunctionBlock(
                name=match.group(1).lower(),
                args=args_match.group(1),
                return_type=return_type,
                start=match.start(),
                end=end,
                text=text[match.start() : end],
            )
        )
    names = [block.name for block in blocks]
    duplicates = sorted(name for name, count in Counter(names).items() if count > 1)
    if duplicates:
        fail(f"{source}: duplicate function definitions {duplicates}")
    return blocks


def split_step_file(text: str, source: str) -> tuple[str, str, str]:
    if text.count(STEP_BEGIN) != 1 or text.count(STEP_END) != 1:
        fail(f"{source}: migration delimiters are not unique")
    begin = text.index(STEP_BEGIN)
    end = text.index(STEP_END, begin + len(STEP_BEGIN))
    if end < begin:
        fail(f"{source}: migration end precedes begin")
    prefix = text[:begin]
    interior = text[begin + len(STEP_BEGIN) : end]
    suffix = text[end + len(STEP_END) :]
    return prefix, interior, suffix


def validate_step_shape(composed: str) -> str:
    _prefix, interior, _suffix = split_step_file(composed, "composed schema")
    if not interior.endswith("\n") or interior.endswith("\n\n"):
        fail("composed step interior lacks exactly one trailing newline")
    if "BEGIN;" in interior or "COMMIT;" in interior:
        fail("composed step interior owns BEGIN/COMMIT")
    return interior


def strip_reviewed_acls(interior: str) -> str:
    return ACL_LINE_RE.sub("", interior)


def remove_function_blocks(text: str, blocks: list[FunctionBlock]) -> str:
    pieces: list[str] = []
    cursor = 0
    for block in blocks:
        pieces.append(text[cursor : block.start])
        cursor = block.end
    pieces.append(text[cursor:])
    return "".join(pieces)


# G1 shipped these two SECURITY DEFINER entrypoints as fail-closed stubs. They are
# not part of step 7's function inventory, so replacing them is an explicit
# allowlist rather than a general escape hatch.  Each allowlisted name has a
# frozen callable contract; substitution never gets to invent a surface.
@dataclass(frozen=True)
class FrozenStubContract:
    arguments: str
    argument_types: tuple[str, ...]
    return_type: str
    security_definer: bool
    search_path: str


FROZEN_STUB_CONTRACTS = {
    "debt_resolve": FrozenStubContract(
        arguments="request_canonical bytea",
        argument_types=("bytea",),
        return_type="bytea",
        security_definer=True,
        search_path="v29_cordis, v29_exec, pg_catalog",
    ),
    "allocate_event_global_seq": FrozenStubContract(
        arguments="request_canonical bytea",
        argument_types=("bytea",),
        return_type="bytea",
        security_definer=True,
        search_path="v29_cordis, pg_catalog",
    ),
}
FROZEN_STUB_REPLACEMENTS = frozenset(FROZEN_STUB_CONTRACTS)

DDL_DELTA_MARKER = "-- ==== declared DDL delta (v29 additive columns/constraints) ====\n"
STUB_REPLACEMENT_MARKER = "-- ==== declared G1 stub replacements ====\n"
TRIGGER_ATTACHMENT_MARKER = "-- ==== declared trigger attachments ====\n"
TRIGGER_ATTACHMENT_RE = re.compile(
    r"^CREATE\s+(?:CONSTRAINT\s+)?TRIGGER\s+\w+\s+.*?ON\s+v29_cordis\.\w+\s+.*?"
    r"EXECUTE\s+FUNCTION\s+v29_cordis\.\w+\(\)$",
    re.IGNORECASE | re.DOTALL,
)
STUB_ACL_LINE_RE = re.compile(
    r"(?m)^(?:ALTER FUNCTION v29_cordis\.debt_resolve\(bytea\) OWNER TO v29_cordis_executor;|"
    r"REVOKE ALL ON FUNCTION v29_cordis\.debt_resolve\(bytea\) FROM PUBLIC;)\n?"
)
DDL_DELTA_RE = re.compile(
    r"^(?:ALTER\s+TABLE\s+v29_cordis\.\w+\s+(?:ADD\s+COLUMN\b|ADD\s+CONSTRAINT\b|OWNER\s+TO\b)"
    r"|REVOKE\s+ALL\s+ON\s+TABLE\b"
    r"|REVOKE\s+(?:INSERT|UPDATE|DELETE|TRUNCATE|SELECT)\s+ON\s+TABLE\s+v29_cordis\.\w+\s+FROM\s+\w+"
    r"|GRANT\s+.+\s+ON\s+TABLE\b)",
    re.IGNORECASE,
)
STUB_ACL_STATEMENT_RE = re.compile(
    r"(?:ALTER\s+FUNCTION\s+v29_cordis\.debt_resolve\(bytea\)\s+OWNER\s+TO\s+v29_cordis_executor"
    r"|REVOKE\s+ALL\s+ON\s+FUNCTION\s+v29_cordis\.debt_resolve\(bytea\)\s+FROM\s+PUBLIC"
    r"|GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+v29_cordis\.debt_resolve\(bytea\)\s+TO\s+v29_operator)",
    re.IGNORECASE,
)


def split_statements(text: str) -> list[str]:
    """Split on top-level semicolons; dollar-quoted bodies are not present here."""
    return [part for part in re.split(r";\s*", text) if part.strip()]


def load_adaptations(existing_names: set[str]) -> tuple[dict[str, str], list[str]]:
    """Load exact reviewed replacement blocks; absent file means no adaptations."""
    if not ADAPTATIONS.exists():
        return {}, [], []
    text = ADAPTATIONS.read_text()
    blocks = scan_functions(text, str(ADAPTATIONS.relative_to(ROOT)))
    replacements: dict[str, str] = {}
    for block in blocks:
        key = block.unqualified
        if key not in existing_names and key not in FROZEN_STUB_REPLACEMENTS:
            fail(f"adaptation {key} does not replace an existing step function")
        if key in replacements:
            fail(f"adaptation {key} is duplicated")
        replacements[key] = block.text
    residue = remove_function_blocks(text, blocks)
    residue = STUB_ACL_LINE_RE.sub("", residue)
    residue = re.sub(r"(?m)^\s*--[^\n]*(?:\n|$)", "", residue)
    # A declared DDL delta section may append additive column/constraint changes.
    # Only the exact shapes v29 needs are admitted; anything else still fails.
    ddl: list[str] = []
    triggers: list[str] = []
    if residue.strip():
        for statement in split_statements(residue):
            normalized = " ".join(statement.split())
            if not normalized:
                continue
            if TRIGGER_ATTACHMENT_RE.match(normalized):
                triggers.append(normalized)
            elif DDL_DELTA_RE.match(normalized) or STUB_ACL_STATEMENT_RE.fullmatch(normalized):
                ddl.append(statement.strip())
            else:
                fail(f"adaptations contain unsupported executable SQL: {normalized[:80]}")
    return replacements, ddl, triggers


def replace_definitions(section: str, replacements: dict[str, str], source: str) -> str:
    if not replacements:
        return section
    blocks = scan_functions(section, source)
    pieces: list[str] = []
    cursor = 0
    for block in blocks:
        pieces.append(section[cursor : block.start])
        replacement = replacements.get(block.unqualified)
        pieces.append(replacement.rstrip("\n") if replacement is not None else block.text)
        cursor = block.end
    pieces.append(section[cursor:])
    return "".join(pieces)


def compatibility_key(block: FunctionBlock) -> tuple[str, tuple[str, ...], str]:
    return (block.unqualified, normalize_type_list(block.args), block.return_type)


def normalized_sql_phrase(text: str) -> str:
    return " ".join(text.split()).lower()


def validate_frozen_stub_replacement(name: str, block: FunctionBlock) -> None:
    contract = FROZEN_STUB_CONTRACTS.get(name)
    if contract is None:
        fail(f"adaptation {name} is not a declared frozen stub replacement")
    dollar = _dollar_open(block.text, 0)
    if dollar is None:
        fail(f"frozen stub replacement {name} lacks a dollar-quoted header boundary")
    header = mask_noncode(block.text[: dollar.start()])
    problems: list[str] = []
    if normalized_sql_phrase(block.args) != contract.arguments:
        problems.append("arguments")
    if normalize_type_list(block.args) != contract.argument_types:
        problems.append("argument types")
    if block.return_type != contract.return_type:
        problems.append("return type")
    security_definer = re.search(r"\bSECURITY\s+DEFINER\b", header, re.IGNORECASE) is not None
    if security_definer is not contract.security_definer:
        problems.append("SECURITY DEFINER")
    search = re.search(r"\bSET\s+search_path\s*=\s*(.*?)\s*AS\s*$", header, re.IGNORECASE | re.DOTALL)
    search_path = normalized_sql_phrase(search.group(1)) if search is not None else ""
    if search_path != contract.search_path:
        problems.append("search_path")
    if problems:
        fail(f"frozen stub replacement {name} violates its contract: {', '.join(problems)}")


def frozen_stub_contract_manifest(contract: FrozenStubContract) -> dict[str, object]:
    return {
        "arguments": contract.arguments,
        "argument_types": list(contract.argument_types),
        "return_type": contract.return_type,
        "security_definer": contract.security_definer,
        "search_path": contract.search_path,
    }


def string_literals(text: str) -> list[str]:
    """Return exact single-quoted literal bytes in order, skipping comments."""
    literals: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text.startswith("--", i):
            newline = text.find("\n", i)
            i = n if newline == -1 else newline + 1
            continue
        if text.startswith("/*", i):
            close = text.find("*/", i + 2)
            i = n if close == -1 else close + 2
            continue
        if text[i] != "'":
            i += 1
            continue
        start = i
        i += 1
        while i < n:
            if text[i] == "'":
                if i + 1 < n and text[i + 1] == "'":
                    i += 2
                    continue
                i += 1
                break
            i += 1
        literals.append(text[start:i])
    return literals


def acl_lines(blocks: list[FunctionBlock]) -> str:
    lines = [ACL_MARKER]
    for block in sorted(blocks, key=lambda item: item.name):
        signature = compact_signature(block.name, block.args)
        lines.append(f"ALTER FUNCTION {signature} OWNER TO v29_cordis_executor;\n")
        lines.append(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC;\n")
    return "".join(lines)


def validate_acl_coverage(interior: str, blocks: list[FunctionBlock]) -> None:
    expected = acl_lines(blocks).splitlines(keepends=True)[1:]
    masked = mask_noncode(interior)
    actual = re.findall(
        r"(?m)^(?:ALTER FUNCTION v29_cordis\.\w+\([^\n]*\) OWNER TO v29_cordis_executor;|"
        r"REVOKE ALL ON FUNCTION v29_cordis\.\w+\([^\n]*\) FROM PUBLIC;)\n?",
        interior,
    )
    if actual != expected:
        fail(f"ACL trailer mismatch: {len(actual)} observed lines vs {len(expected)} expected")


def validate_writer_inserts(writer: str) -> None:
    inserts = list(re.finditer(r"\bINSERT\s+INTO\s+v29_cordis\.(\w+)\s*\(([^)]*)\)", writer, re.I))
    if len(inserts) != EXPECTED_INSERT_COUNT:
        fail(f"validate_and_apply_delta has {len(inserts)} INSERT sites, expected {EXPECTED_INSERT_COUNT}")
    for insert in inserts:
        table = insert.group(1).lower()
        first_column = insert.group(2).strip().split(",", 1)[0].strip().lower()
        expected = "principal" if table == "requests" else PK_COLUMNS.get(table)
        if expected is None or first_column != expected:
            fail(f"INSERT into {table} begins with {first_column}, expected {expected}")


def validate_root_path(blocks: dict[str, str]) -> None:
    missing = [name for name in ROOT_PATH_FUNCTIONS if name not in blocks]
    if missing:
        fail(f"root-install functions missing from generated port: {missing}")
    for name in ROOT_PATH_FUNCTIONS:
        text = blocks[name]
        masked = mask_noncode(text)
        if "parent_contribution_id" in masked:
            fail(f"{name}: invalid parent_contribution_id invention remains")
        for column in ("parent_id", "owner_id", "artifact_digest", "principal_id", "request_bytes"):
            if re.search(rf"(?<![A-Za-z0-9_$.]){column}(?![A-Za-z0-9_])", masked):
                fail(f"{name}: unresolved bare mechanical identifier {column}")
        for match in QUALIFIED_RE.finditer(masked):
            qualifier = match.group(1).lower()
            column = match.group(2).lower()
            if qualifier == "v29_cordis" and column == "principal_id":
                continue
            if name == "lock_closure" and qualifier == "target" and column == "id":
                continue
            if column in {"id", "parent_id", "owner_id", "artifact_digest", "principal_id", "request_bytes", "response", "seq"}:
                fail(f"{name}: unresolved qualified identifier {qualifier}.{column}")
            if column == "kind" and qualifier in {"req", "request"}:
                fail(f"{name}: unresolved requests kind reference {qualifier}.kind")
        bad_install_qualifiers = {
            "s", "scope", "scopes", "v_scope",
            "e", "ep", "episode", "episodes", "v_ep", "v_episode",
            "c", "cont", "contribution", "contributions", "v_cont", "v_contribution",
        }
        for match in re.finditer(r"\b([a-z_][a-z0-9_]*)\.install_id\b", masked, re.I):
            if match.group(1).lower() in bad_install_qualifiers:
                fail(f"{name}: incorrect install_id substitution on {match.group(1)}")
        bare_ids = list(re.finditer(r"(?<![A-Za-z0-9_$.])id(?![A-Za-z0-9_])", masked))
        if name == "lock_closure":
            if len(bare_ids) != 1 or " AS id " not in text:
                fail("lock_closure: logical target id alias changed unexpectedly")
        elif bare_ids:
            fail(f"{name}: unresolved bare id remains")
        if re.search(r"(?i)\bwhere\s+id\s*=", masked):
            fail(f"{name}: unowned WHERE id predicate remains")


# Guards whose v29 adaptation legitimately changes the single-quoted literal
# sequence.  The original literals must still all survive, in order.
LITERAL_SEQUENCE_ADAPTATIONS = frozenset({"guard_immutable"})


def validate_literal_preservation(
    original_defs: dict[str, dict], ordered: list[str], generated: dict[str, str]
) -> dict[str, object]:
    deferral_counts: dict[str, int] = {}
    for name in ordered:
        before = string_literals(original_defs[name]["body"])
        after = string_literals(generated[name])
        if before != after:
            if name not in LITERAL_SEQUENCE_ADAPTATIONS:
                fail(f"{name}: single-quoted literal bytes changed during mechanical rewrite")
            # Documented adaptation: the rewritten predicate deliberately adds the
            # v29 close-state literal.  Every other literal must still survive, so
            # the original sequence must be a subsequence of the new one.
            cursor = 0
            for literal in before:
                try:
                    cursor = after.index(literal, cursor) + 1
                except ValueError:
                    fail(f"{name}: adaptation dropped the literal {literal!r}")
                    break
        count = sum(literal.count("v24_cordis") for literal in after)
        if count:
            deferral_counts[name] = count
    if deferral_counts != DYNAMIC_SQL_DEFERRALS:
        fail(f"dynamic-SQL schema deferral set {deferral_counts} differs from {DYNAMIC_SQL_DEFERRALS}")
    return {
        "dynamic_sql_schema_literals": deferral_counts,
        "literal_preservation": "exact ordered single-quoted literal equality",
    }


def semantic_deferrals(blocks: dict[str, str]) -> dict[str, object]:
    writer = blocks["validate_and_apply_delta"]
    contributions_insert = re.search(
        r"INSERT\s+INTO\s+v29_cordis\.contributions\s*\(([^)]*)\)", writer, re.I
    )
    installs_insert = re.search(r"INSERT\s+INTO\s+v29_cordis\.installs\s*\(([^)]*)\)", writer, re.I)
    return {
        "dynamic_sql_schema_literals": dict(DYNAMIC_SQL_DEFERRALS),
        "validate_and_apply_delta": {
            "contributions.prev_contribution_id": bool(
                contributions_insert and "prev_contribution_id" in contributions_insert.group(1)
            ),
            "installs.policy_ref": bool(installs_insert and "policy_ref" in installs_insert.group(1)),
            "installs.overlay": bool(installs_insert and "overlay" in installs_insert.group(1)),
        },
    }


def render() -> tuple[str, dict, dict[str, object]]:
    base_text = BASE.read_text()
    prefix, base_interior, suffix = split_step_file(base_text, str(BASE.relative_to(ROOT)))
    if "check_function_bodies" in mask_noncode(base_interior):
        fail("base must not override PostgreSQL function body checking")
    base_interior = strip_reviewed_acls(base_interior)

    names = SELECTION.read_text().splitlines()
    if not names or any(not re.fullmatch(r"[a-z_][a-z0-9_]*", name) for name in names):
        fail("port selection is empty or malformed")
    if len(names) != len(set(names)):
        fail("port selection repeats a function")
    original_defs = load_functions()
    missing = sorted(set(names) - set(original_defs))
    if missing:
        fail(f"port selection names absent from v24 sources: {missing}")

    base_blocks = scan_functions(base_interior, str(BASE.relative_to(ROOT)))
    base_names = {block.unqualified for block in base_blocks}
    overlap = sorted(base_names & set(names))
    if overlap:
        fail(f"generated selection overlaps hand-ported base: {overlap}")

    adaptations, ddl_delta, trigger_attachments = load_adaptations(base_names | set(names))
    base_adaptations = {name: text for name, text in adaptations.items() if name in base_names}
    base_section = replace_definitions(base_interior, base_adaptations, str(BASE.relative_to(ROOT)))

    ordered, generated_blocks, diagnostics, ordering_notes = rewrite_selection(original_defs, names)
    if len(ordered) != len(names) or len(generated_blocks) != len(names):
        fail(f"generated inventory mismatch: {len(generated_blocks)} of {len(names)} selected")
    if diagnostics:
        fail("rewriter diagnostics: " + "; ".join(item.render() for item in diagnostics[:10]))
    unresolved_ordering = [note for note in ordering_notes if note.startswith("unresolved")]
    if unresolved_ordering:
        fail("unresolved function dependency ordering: " + "; ".join(unresolved_ordering))
    mechanical_generated_text = "".join(generated_blocks[name].rstrip("\n") + "\n" for name in ordered)
    generated_text = "".join(
        adaptations.get(name, generated_blocks[name]).rstrip("\n") + "\n" for name in ordered
    )

    # Stub replacements must not be emitted twice: drop them from the generated
    # block, then append them once in their own declared section below.
    step7_stub_text = {name: adaptations[name] for name in adaptations if name in FROZEN_STUB_REPLACEMENTS}
    generated_text = "".join(
        step7_stub_text.get(name, adaptations.get(name, generated_blocks[name])).rstrip("\n") + "\n"
        for name in ordered
        if name not in FROZEN_STUB_REPLACEMENTS
    )
    pre_acl = base_section.rstrip("\n") + "\n\n" + GENERATED_MARKER + generated_text
    if ddl_delta:
        pre_acl += "\n" + DDL_DELTA_MARKER + "\n".join(statement + ";" for statement in ddl_delta) + "\n"
    if trigger_attachments:
        # split_statements drops the terminator, so re-add exactly one per statement.
        pre_acl += "\n" + TRIGGER_ATTACHMENT_MARKER + "".join(
            st.rstrip(";") + ";\n" for st in trigger_attachments
        )
    replaced_stubs = sorted(set(adaptations) & FROZEN_STUB_REPLACEMENTS)
    if replaced_stubs:
        pre_acl += "\n" + STUB_REPLACEMENT_MARKER + "".join(
            adaptations[name].rstrip("\n") + "\n" for name in replaced_stubs
        )
    all_blocks = scan_functions(pre_acl, "composed function inventory")
    if len(all_blocks) != EXPECTED_FUNCTION_COUNT:
        fail(f"composed inventory has {len(all_blocks)} functions, expected {EXPECTED_FUNCTION_COUNT}")
    expected_names = base_names | set(names) | FROZEN_STUB_REPLACEMENTS & set(adaptations)
    observed_names = {block.unqualified for block in all_blocks}
    if observed_names != expected_names:
        fail(
            "composed inventory names differ: "
            f"missing={sorted(expected_names-observed_names)} extra={sorted(observed_names-expected_names)}"
        )

    # Compatibility is checked before substitution so an adaptation cannot
    # silently become a different callable contract.
    final_by_name = {block.unqualified: block for block in scan_functions(pre_acl, "pre-ACL inventory")}
    original_by_name = {block.unqualified: block for block in base_blocks}
    original_by_name.update(
        {
            # v24/v29 mechanical ports keep the same argument/return contract;
            # scan the rewritten pre-ACL text as the authoritative final shape.
            block.unqualified: block
            for block in scan_functions(mechanical_generated_text, "generated inventory")
        }
    )
    if adaptations:
        for name, replacement in adaptations.items():
            replacement_block = scan_functions(replacement, f"adaptation {name}")[0]
            original = original_by_name.get(name)
            if original is None:
                # A declared G1 stub replacement has no step-7 original; its
                # compatibility contract is the frozen G0 signature instead.
                if name not in FROZEN_STUB_REPLACEMENTS:
                    fail(f"adaptation {name} has no original to compare against")
                validate_frozen_stub_replacement(name, replacement_block)
                continue
            if compatibility_key(replacement_block) != compatibility_key(original):
                fail(f"adaptation {name} changes argument or return compatibility")
    acl = acl_lines(all_blocks)
    if adaptations:
        acl += "GRANT EXECUTE ON FUNCTION v29_cordis.advance(uuid,bytea) TO v29_loader_admin;\n"
        # B5.3 ACL adaptation: role_allowed already maps v29_runtime members onto the
        # claim/success/failure/unknown settlement classes, so the service login needs
        # the same single advance entry point.  No helper EXECUTE, no table DML.
        acl += "GRANT EXECUTE ON FUNCTION v29_cordis.advance(uuid,bytea) TO v29_runtime;\n"
    interior = pre_acl.rstrip("\n") + "\n\n" + acl
    interior = interior.rstrip("\n") + "\n"
    composed = prefix + STEP_BEGIN + interior + STEP_END + suffix

    step_interior = validate_step_shape(composed)
    final_blocks = scan_functions(step_interior, "final step interior")
    if len(final_blocks) != EXPECTED_FUNCTION_COUNT:
        fail(f"final scan has {len(final_blocks)} functions, expected {EXPECTED_FUNCTION_COUNT}")
    validate_acl_coverage(step_interior, final_blocks)

    masked_interior = mask_noncode(step_interior)
    if "v24_cordis" in masked_interior:
        fail("executable v24_cordis reference remains outside string literals/comments")
    literal_report = validate_literal_preservation(original_defs, ordered, generated_blocks)
    # The writer projection contract applies to the effective (post-adaptation)
    # writer: B5.3 adds the two deterministic debt INSERT sites on top of the
    # mechanical 16.
    validate_writer_inserts(
        adaptations.get("validate_and_apply_delta", generated_blocks["validate_and_apply_delta"])
    )
    validate_root_path(generated_blocks)

    functions = [
        {"name": block.name, "signature": manifest_signature(block)}
        for block in sorted(final_blocks, key=lambda item: item.name)
        # Declared G1 stub replacements have their own manifest key; keeping them
        # here would make the G2 validator ignore a function the baseline expects.
        if block.unqualified not in FROZEN_STUB_REPLACEMENTS
    ]
    manifest = {
        "schema": "v29-g2-guarded-ddl-manifest-v1",
        "version": 7,
        "step_name": "0007_cordis_kernel",
        "step_sha256": hashlib.sha256(step_interior.encode()).hexdigest(),
        "buffer_lines": step_interior.count("\n"),
        "owner": "v29_cordis_executor",
        "search_path": "pg_catalog, v29_cordis, pg_temp",
        "function_count": len(final_blocks),
        "functions": functions,
        "stub_replacements": replaced_stubs,
        "trigger_attachments": [
            {
                "name": re.match(r"CREATE\s+(?:CONSTRAINT\s+)?TRIGGER\s+(\w+)", st, re.IGNORECASE).group(1),
                "table": re.search(r"ON\s+v29_cordis\.(\w+)", st, re.IGNORECASE).group(1),
            }
            for st in trigger_attachments
        ],
        "stub_replacement_contracts": {
            name: frozen_stub_contract_manifest(FROZEN_STUB_CONTRACTS[name])
            for name in replaced_stubs
        },
        "ddl_delta_columns": [
            {"table": table, "column": column}
            for (table, column) in _delta_columns(ddl_delta)
        ],
        "ddl_delta_constraints": _delta_constraints(ddl_delta),
        "acl_revocations": _delta_revocations(ddl_delta),
    }
    report = {
        "functions": len(final_blocks),
        "base_functions": len(base_blocks),
        "generated_functions": len(generated_blocks),
        "buffer_lines": manifest["buffer_lines"],
        "step_sha256": manifest["step_sha256"],
        "schema_v2_sha256": hashlib.sha256(composed.encode()).hexdigest(),
        "ordering_notes": ordering_notes,
        "semantic_deferrals": semantic_deferrals(generated_blocks),
        "literal_report": literal_report,
    }
    return composed, manifest, report


def _delta_columns(ddl_delta: list[str]) -> list[tuple[str, str]]:
    """Every ADD COLUMN in the declared delta, including multi-column ALTERs."""
    found: list[tuple[str, str]] = []
    for statement in ddl_delta:
        table_match = re.match(r"ALTER\s+TABLE\s+v29_cordis\.(\w+)", statement, re.IGNORECASE)
        if table_match is None:
            continue
        for match in re.finditer(r"ADD\s+COLUMN\s+(\w+)", statement, re.IGNORECASE):
            found.append((table_match.group(1), match.group(1)))
    return found


def _delta_revocations(ddl_delta: list[str]) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for statement in ddl_delta:
        match = re.match(
            r"REVOKE\s+(\w+)\s+ON\s+TABLE\s+v29_cordis\.(\w+)\s+FROM\s+(\w+)",
            statement, re.IGNORECASE,
        )
        if match:
            found.append({"privilege": match.group(1).upper(), "table": match.group(2), "grantee": match.group(3)})
    return found


def _delta_constraints(ddl_delta: list[str]) -> list[str]:
    return [
        match.group(1)
        for statement in ddl_delta
        for match in re.finditer(r"ADD\s+CONSTRAINT\s+(\w+)", statement, re.IGNORECASE)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    try:
        composed, manifest, report = render()
    except ComposeError as exc:
        print(f"compose_schema_v2: error: {exc}", file=sys.stderr)
        return 2

    manifest_text = json.dumps(manifest, indent=1) + "\n"
    if args.write:
        OUT.write_text(composed)
        MANIFEST.write_text(manifest_text)
        report["mode"] = "write"
    else:
        mismatches = []
        if not OUT.exists() or OUT.read_text() != composed:
            mismatches.append(str(OUT.relative_to(ROOT)))
        if not MANIFEST.exists() or MANIFEST.read_text() != manifest_text:
            mismatches.append(str(MANIFEST.relative_to(ROOT)))
        if mismatches:
            print("compose_schema_v2: error: generated artifacts differ: " + ", ".join(mismatches), file=sys.stderr)
            return 3
        report["mode"] = "check"
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
