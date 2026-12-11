#!/usr/bin/env python3
"""Static machine validation for the V29 G0 freeze-candidate artifacts.

This script does not execute SQL, open a database, run migrations, run vectors,
or perform network IO. It validates only files and static artifact claims.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
G0 = ROOT / "docs/designs/v29-g0"
VECTORS = G0 / "vectors"
SQL = G0 / "sql"
FREEZE = ROOT / "docs/reviews/v29-g0-reference-freeze.md"
DEFAULT_SUMMARY = G0 / "validation-summary.json"

CONTRACT_DOCS = [
    "docs/designs/v29-exec-seam-v1.md",
    "docs/designs/v29-obligation-api-v1.md",
    "docs/designs/v29-authority-matrix.md",
    "docs/designs/v29-threat-model.md",
    "docs/designs/v29-retention-restore.md",
]
REVIEW_DOCS = [
    "docs/reviews/v29-reference-asset-map.md",
    "docs/reviews/v29-g0-conformance.md",
    "docs/reviews/v29-g0-deviation-ledger.md",
]
VECTOR_FAMILY_FILES = ["am.json", "es.json", "oa.json", "rr.json", "tm.json"]
VECTOR_JSON_FILES = ["manifest.json"] + VECTOR_FAMILY_FILES + [
    "schema/v29-g0-vector-file-v1.schema.json",
    "schema/v29-g0-vector-manifest-v1.schema.json",
]
SQL_FILES = [
    "README.md",
    "0001_cordis_base.sql",
    "0002_cordis_lifecycle.sql",
    "0003_exec_base.sql",
    "0004_exec_runtime.sql",
    "0005_runtime_projection.sql",
    "0006_wasm.sql",
    "security_definer_api.sql",
]
MIGRATION_SQL_FILES = SQL_FILES[1:-1]
INTERNAL_HELPERS = {
    "v29_cordis.allocate_event_global_seq",
    "v29_exec.restore_epoch_record_check",
}
ID_RE = re.compile(r"\b(?:ES|OA|AM|TM|RR)-[A-Z0-9]+(?:-[A-Z0-9]+)*\b")
SAFE_INT_LIMIT = 2**53 - 1


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return sha256_bytes(path.read_bytes())


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def validate_json_value(value, path="$"):
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, int):
        if abs(value) > SAFE_INT_LIMIT:
            raise ValueError(f"{path}: integer outside safe JSON range")
        return
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError(f"{path}: non-finite number")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            validate_json_value(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path}: non-string object key")
            validate_json_value(item, f"{path}.{key}")
        return
    raise ValueError(f"{path}: unsupported JSON value type {type(value).__name__}")


def canonical_json_bytes(value):
    validate_json_value(value)
    text = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return text.encode("utf-8")


def vector_digest(vector):
    material = dict(vector)
    material.pop("vector_digest", None)
    return sha256_bytes(b"v29.g0.vector.v1\0" + canonical_json_bytes(material))


def rel(path):
    return path.relative_to(ROOT).as_posix()


def check_json_artifacts():
    parsed = {}
    details = []
    ok = True
    for name in VECTOR_JSON_FILES:
        path = VECTORS / name
        try:
            value = load_json(path)
            canonical = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
            deterministic = path.read_text(encoding="utf-8") == canonical
            parsed[name] = value
            details.append({"path": rel(path), "valid_json": True, "deterministic_encoding": deterministic})
            ok = ok and deterministic
        except Exception as exc:
            details.append({"path": rel(path), "valid_json": False, "error": str(exc)})
            ok = False
    return {
        "status": "pass" if ok else "fail",
        "summary": f"{len(parsed)}/{len(VECTOR_JSON_FILES)} JSON artifacts parse; deterministic encoding required",
        "details": details,
    }, parsed


def check_manifest_file_digests(manifest):
    entries = manifest.get("files", [])
    details = []
    ok = len(entries) == 8
    for entry in entries:
        path = ROOT / entry.get("path", "")
        exists = path.is_file()
        actual = sha256_file(path) if exists else None
        match = exists and actual == entry.get("sha256")
        details.append({"path": entry.get("path"), "exists": exists, "sha256": actual, "matches_manifest": match})
        ok = ok and match
    return {
        "status": "pass" if ok else "fail",
        "summary": f"{sum(1 for d in details if d['matches_manifest'])}/8 manifest-listed file digests match",
        "details": details,
    }


def check_vector_coverage(manifest, families):
    source_ids = set()
    source_counts = {}
    for doc in CONTRACT_DOCS:
        text = (ROOT / doc).read_text(encoding="utf-8")
        ids = set(ID_RE.findall(text))
        source_counts[doc] = len(ids)
        source_ids.update(ids)

    declared = manifest.get("declared_ids", [])
    declared_set = set(declared)
    vector_ids = []
    family_details = {}
    for name, family in families.items():
        ids = [vector.get("vector_id") for vector in family.get("vectors", [])]
        vector_ids.extend(ids)
        family_details[name] = {"count": len(ids), "vector_ids": ids}
    vector_set = set(vector_ids)
    exclusions = manifest.get("exclusions", [])
    duplicate_ids = sorted({item for item in vector_ids if vector_ids.count(item) > 1})
    ok = (
        len(source_ids) == 48
        and len(declared) == len(declared_set) == 48
        and len(vector_ids) == len(vector_set) == 48
        and source_ids == declared_set == vector_set
        and exclusions == []
        and not duplicate_ids
    )
    return {
        "status": "pass" if ok else "fail",
        "summary": (
            f"source contracts {len(source_ids)}/48, manifest declared {len(declared_set)}/48, "
            f"family entries {len(vector_set)}/48; exclusions {len(exclusions)}"
        ),
        "source_counts": source_counts,
        "duplicate_family_ids": duplicate_ids,
        "missing_from_family": sorted(declared_set - vector_set),
        "unexpected_in_family": sorted(vector_set - declared_set),
        "missing_from_manifest": sorted(source_ids - declared_set),
        "unexpected_in_manifest": sorted(declared_set - source_ids),
        "family_details": family_details,
    }


def check_vector_digests_and_invariants(manifest, families):
    total = 0
    digest_matches = 0
    invariant_failures = []
    encoding_failures = []
    for name, family in families.items():
        if family.get("artifact_class") != "contract_candidate" or family.get("runner") is not None:
            invariant_failures.append({"file": name, "problem": "family wrapper is not candidate/runner-null"})
        for vector in family.get("vectors", []):
            total += 1
            vid = vector.get("vector_id")
            try:
                actual = vector_digest(vector)
                if actual == vector.get("vector_digest"):
                    digest_matches += 1
                else:
                    encoding_failures.append({"vector_id": vid, "expected": vector.get("vector_digest"), "actual": actual})
            except Exception as exc:
                encoding_failures.append({"vector_id": vid, "error": str(exc)})
            if vector.get("artifact_class") != "contract_candidate":
                invariant_failures.append({"vector_id": vid, "problem": "artifact_class is not contract_candidate"})
            if vector.get("executable") is not False:
                invariant_failures.append({"vector_id": vid, "problem": "executable is not false"})
            if vector.get("runner") is not None:
                invariant_failures.append({"vector_id": vid, "problem": "runner is not null"})
            harness = vector.get("harness_input", {})
            if harness.get("status") != "not_executable" or harness.get("runner") is not None or harness.get("bytes_pinned") is not False:
                invariant_failures.append({"vector_id": vid, "problem": "harness_input does not fail closed as not_executable"})
    manifest_ok = manifest.get("owner_signed") is False and manifest.get("runner") is None
    if not manifest_ok:
        invariant_failures.append({"file": "manifest.json", "problem": "owner_signed is not false or runner is not null"})
    ok = total == 48 and digest_matches == 48 and not invariant_failures
    return {
        "status": "pass" if ok else "fail",
        "summary": f"{digest_matches}/48 vector digests match; {len(invariant_failures)} candidate-invariant failures",
        "digest_failures": encoding_failures,
        "invariant_failures": invariant_failures,
    }


def indexed_artifacts():
    artifacts = []
    for path in CONTRACT_DOCS + REVIEW_DOCS:
        artifacts.append(path)
    artifacts.append("docs/designs/v29-g0/vectors/manifest.json")
    for entry in [
        "docs/designs/v29-g0/vectors/README.md",
        "docs/designs/v29-g0/vectors/am.json",
        "docs/designs/v29-g0/vectors/es.json",
        "docs/designs/v29-g0/vectors/oa.json",
        "docs/designs/v29-g0/vectors/rr.json",
        "docs/designs/v29-g0/vectors/schema/v29-g0-vector-file-v1.schema.json",
        "docs/designs/v29-g0/vectors/schema/v29-g0-vector-manifest-v1.schema.json",
        "docs/designs/v29-g0/vectors/tm.json",
    ]:
        artifacts.append(entry)
    for name in SQL_FILES:
        artifacts.append(f"docs/designs/v29-g0/sql/{name}")
    return artifacts


def check_freeze_index():
    ok = FREEZE.is_file()
    rows = []
    if ok:
        text = FREEZE.read_text(encoding="utf-8")
        for path, digest in re.findall(r"\| `(docs/[^`]+)` \| `([0-9a-f]{64})` \|", text):
            rows.append((path, digest))
    required = indexed_artifacts()
    required_set = set(required)
    indexed_set = {path for path, _ in rows}
    details = []
    all_match = True
    for path, expected in rows:
        file_path = ROOT / path
        exists = file_path.is_file()
        actual = sha256_file(file_path) if exists else None
        match = exists and actual == expected
        all_match = all_match and match
        details.append({"path": path, "exists": exists, "indexed_sha256": expected, "actual_sha256": actual, "matches": match})
    freeze_self_indexed = rel(FREEZE) in indexed_set
    ok = (
        ok
        and indexed_set == required_set
        and len(rows) == len(required)
        and all_match
        and not freeze_self_indexed
    )
    return {
        "status": "pass" if ok else "fail",
        "summary": f"{sum(1 for d in details if d['matches'])}/{len(required)} required indexed artifact digests match; freeze index self-indexed={freeze_self_indexed}",
        "missing_from_index": sorted(required_set - indexed_set),
        "unexpected_in_index": sorted(indexed_set - required_set),
        "details": details,
    }


def function_blocks(text):
    pattern = re.compile(
        r"^CREATE FUNCTION\s+([A-Za-z0-9_.]+)\s*\(\s*request_canonical\s+bytea\s*\)\s*"
        r"RETURNS\s+bytea\s*(.*?)(?=^CREATE FUNCTION\s+|^COMMIT;\s*$)",
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    return [(match.group(1), match.group(2)) for match in pattern.finditer(text)]


def check_sql_artifacts():
    details = {}
    ok = True
    for name in SQL_FILES:
        path = SQL / name
        exists = path.is_file()
        details[name] = {"exists": exists}
        ok = ok and exists
    if not ok:
        return {"status": "fail", "summary": "required SQL artifact files are missing", "details": details}

    migration_facts = {}
    for name in MIGRATION_SQL_FILES:
        text = (SQL / name).read_text(encoding="utf-8")
        create_tables = len(re.findall(r"(?im)^CREATE TABLE\s+", text))
        owner_tables = len(re.findall(r"(?im)^ALTER TABLE\s+.+?\s+OWNER TO\s+", text))
        facts = {
            "warning_header": "candidate / not owner-approved" in text[:500] and "NOT an executable G1 migration" in text[:500],
            "begin_count": len(re.findall(r"(?im)^BEGIN;\s*$", text)),
            "commit_count": len(re.findall(r"(?im)^COMMIT;\s*$", text)),
            "create_table_count": create_tables,
            "alter_table_owner_count": owner_tables,
            "create_function_count": len(re.findall(r"(?im)^\s*CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+", text)),
            "create_or_replace_count": len(re.findall(r"(?i)CREATE\s+OR\s+REPLACE", text)),
            "table_owner_counts_match": create_tables == owner_tables,
        }
        facts["static_shape_ok"] = (
            facts["warning_header"]
            and facts["begin_count"] == 1
            and facts["commit_count"] == 1
            and facts["create_function_count"] == 0
            and facts["create_or_replace_count"] == 0
            and facts["table_owner_counts_match"]
        )
        migration_facts[name] = facts
        ok = ok and facts["static_shape_ok"]

    security_text = (SQL / "security_definer_api.sql").read_text(encoding="utf-8")
    blocks = function_blocks(security_text)
    names = [name for name, _ in blocks]
    public = sorted(set(names) - INTERNAL_HELPERS)
    helpers = sorted(set(names) & INTERNAL_HELPERS)
    function_failures = []
    for name, block in blocks:
        required_fragments = [
            "SECURITY DEFINER",
            "SET search_path",
            f"ALTER FUNCTION {name}(bytea) OWNER TO",
            f"REVOKE ALL ON FUNCTION {name}(bytea) FROM PUBLIC",
            "v29 G0 contract reference only",
        ]
        for fragment in required_fragments:
            if fragment not in block:
                function_failures.append({"function": name, "missing": fragment})
        search_match = re.search(r"SET\s+search_path\s*=\s*([^\n]+)", block, re.IGNORECASE)
        search_value = search_match.group(1).strip() if search_match else ""
        if not search_value or re.search(r"\bpublic\b", search_value, re.IGNORECASE):
            function_failures.append({"function": name, "bad_search_path": search_value})
        grant_count = len(re.findall(rf"GRANT\s+EXECUTE\s+ON\s+FUNCTION\s+{re.escape(name)}\(bytea\)\s+TO\s+", block, re.IGNORECASE))
        if name in INTERNAL_HELPERS and grant_count != 0:
            function_failures.append({"function": name, "problem": "internal helper has public GRANT EXECUTE"})
        if name not in INTERNAL_HELPERS and grant_count == 0:
            function_failures.append({"function": name, "problem": "public API entrypoint has no GRANT EXECUTE"})

    all_sql = "\n".join((SQL / name).read_text(encoding="utf-8") for name in SQL_FILES if name.endswith(".sql"))
    exec_lifecycle_fk_problems = []
    for migration_name in MIGRATION_SQL_FILES:
        migration_text = (SQL / migration_name).read_text(encoding="utf-8")
        for table_match in re.finditer(r"(?ims)^CREATE TABLE\s+(v29_exec\.[^\s(]+)\s*\(.*?^\);", migration_text):
            table_name, table_body = table_match.group(1), table_match.group(0)
            for referenced in re.findall(r"REFERENCES\s+(v29_cordis\.(?:effects|runs|episodes|fibers))\b", table_body, re.IGNORECASE):
                exec_lifecycle_fk_problems.append({"table": table_name, "references": referenced, "file": migration_name})
    forbidden_facts = {
        "create_schema_v29_session": bool(re.search(r"(?i)CREATE\s+SCHEMA\s+v29_session\b", all_sql)),
        "fakeledger_object_definition": bool(re.search(r"(?im)^CREATE\s+(?:TABLE|TYPE|FUNCTION)\s+[^\s;]*fakeledger", all_sql)),
        "exec_to_cordis_lifecycle_foreign_keys": exec_lifecycle_fk_problems,
        "permit_object_definition": bool(re.search(r"(?im)^CREATE\s+(?:TABLE|TYPE|FUNCTION)\s+[^\s;]*permit", all_sql)),
    }
    security_facts = {
        "create_function_total": len(blocks),
        "public_api_entrypoints": len(public),
        "internal_helpers": helpers,
        "helper_names_exact": helpers == sorted(INTERNAL_HELPERS),
        "all_functions_bytea_envelope_shape": len(blocks) == len(re.findall(r"(?im)^CREATE FUNCTION\s+", security_text)),
        "function_failures": function_failures,
    }
    security_ok = (
        len(blocks) == 34
        and len(public) == 32
        and helpers == sorted(INTERNAL_HELPERS)
        and not function_failures
        and security_facts["all_functions_bytea_envelope_shape"]
    )
    forbidden_ok = not any(forbidden_facts.values())
    ok = ok and security_ok and forbidden_ok
    details.update({
        "migrations": migration_facts,
        "security_definer_api": security_facts,
        "forbidden_shape_facts": forbidden_facts,
    })
    return {
        "status": "pass" if ok else "fail",
        "summary": (
            f"security_definer_api.sql has {len(blocks)} CREATE FUNCTION statements: "
            f"{len(public)} public API entrypoints plus {len(helpers)} internal helpers; static migration checks "
            + ("pass" if ok else "fail")
        ),
        "details": details,
    }


def collect_digests():
    result = {"contracts": {}, "reviews": {}, "vectors": {}, "sql": {}}
    for path in CONTRACT_DOCS:
        result["contracts"][path] = sha256_file(ROOT / path)
    for path in REVIEW_DOCS:
        result["reviews"][path] = sha256_file(ROOT / path)
    for path in [VECTORS / "manifest.json"] + [VECTORS / name for name in ["README.md"] + VECTOR_FAMILY_FILES] + [VECTORS / "schema/v29-g0-vector-file-v1.schema.json", VECTORS / "schema/v29-g0-vector-manifest-v1.schema.json"]:
        result["vectors"][rel(path)] = sha256_file(path)
    for name in SQL_FILES:
        path = SQL / name
        result["sql"][rel(path)] = sha256_file(path)
    result["freeze_index_excluded_from_freeze_inventory"] = {
        "path": rel(FREEZE),
        "sha256": sha256_file(FREEZE) if FREEZE.is_file() else None,
    }
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--write-summary", action="store_true", help=f"write {DEFAULT_SUMMARY}")
    parser.add_argument("--summary-path", default=str(DEFAULT_SUMMARY))
    args = parser.parse_args()

    json_check, parsed_json = check_json_artifacts()
    manifest = parsed_json.get("manifest.json", {})
    families = {name: parsed_json.get(name, {}) for name in VECTOR_FAMILY_FILES}
    checks = {
        "json_validity_and_encoding": json_check,
        "manifest_file_digests": check_manifest_file_digests(manifest),
        "vector_coverage": check_vector_coverage(manifest, families),
        "vector_digests_and_invariants": check_vector_digests_and_invariants(manifest, families),
        "freeze_index_digests": check_freeze_index(),
        "sql_static_artifacts": check_sql_artifacts(),
    }
    overall = all(check["status"] == "pass" for check in checks.values())
    summary = {
        "schema_version": "v29-g0-validation-v1",
        "artifact_class": "validation_support_not_freeze_contract",
        "owner_signed": False,
        "overall_status": "pass" if overall else "fail",
        "command": "python3 docs/designs/v29-g0/validate_g0_artifacts.py --write-summary",
        "scope": [
            "JSON syntax and deterministic encoding",
            "manifest-listed file existence and SHA-256 digests",
            "vector-ID coverage against the five contract documents",
            "per-vector SHA-256 digests and candidate/non-executable invariants",
            "freeze-index artifact coverage and SHA-256 digests, with the freeze index excluded from itself",
            "static SQL file existence, migration-shape, SECURITY DEFINER, privilege, and forbidden-shape checks",
        ],
        "not_validated": [
            "PostgreSQL parsing or execution of SQL",
            "migration execution",
            "runtime vector execution or gate pass",
            "owner approval",
            "vendored V25 per-file digest closure",
        ],
        "checks": checks,
        "digests": collect_digests(),
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.write_summary:
        path = Path(args.summary_path)
        path.write_text(text, encoding="utf-8")
    print(f"overall_status={summary['overall_status']}")
    for name, check in checks.items():
        print(f"{name}: {check['status']}: {check['summary']}")
    if args.write_summary:
        print(f"summary_path={Path(args.summary_path).relative_to(ROOT).as_posix()}")
    return 0 if overall else 1


if __name__ == "__main__":
    sys.exit(main())
