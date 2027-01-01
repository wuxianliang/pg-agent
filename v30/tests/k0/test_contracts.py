#!/usr/bin/env python3
"""K0.1 contract and golden-vector gate.

This is a static contract test: it does not import probes, V29 code, Blood,
Wasmtime, PostgreSQL, or any external service.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import re
import shutil
import sys
import tempfile
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
EXPECTED_VECTOR_IDS = [f"decision-{i:02d}" for i in range(1, 17)]
HEX_RE = re.compile(r"^[0-9a-f]*$")
U64_RE = re.compile(r"^(0|[1-9][0-9]*)$")
PACKAGE_RE = re.compile(r"package\s+([A-Za-z0-9_-]+):([A-Za-z0-9_-]+)@([0-9]+\.[0-9]+\.[0-9]+)\s*;")
KNOWN_MANIFEST = {"contract", "wit", "build", "semantics", "expected", "vectors", "extensions"}
KNOWN_CONTRACT = {"schema"}
KNOWN_WIT = {"path", "package", "version", "sha256"}
KNOWN_BUILD = {"lock_path"}
KNOWN_SEMANTICS = {"policy_modes", "fact_kinds", "model_modes", "actions", "faults"}
KNOWN_EXPECTED = {"path", "sha256"}
KNOWN_VECTOR = {"id", "path", "sha256"}


class ContractError(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        super().__init__(f"{code}{(': ' + detail) if detail else ''}")


def fail(code: str, detail: str = "") -> None:
    raise ContractError(code, detail)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    try:
        return sha256_bytes(path.read_bytes())
    except OSError as exc:
        fail("FILE_READ_ERROR", str(exc))


def parse_json(path: Path) -> Any:
    try:
        raw = path.read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        fail("JSON_PARSE_ERROR", str(exc))

    def duplicate_key(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                fail("JSON_DUPLICATE_KEY", key)
            result[key] = value
        return result

    try:
        return json.loads(
            text,
            object_pairs_hook=duplicate_key,
            parse_constant=lambda value: (_ for _ in ()).throw(
                ContractError("JSON_TYPE_ERROR", value)
            ),
        )
    except ContractError:
        raise
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        fail("JSON_PARSE_ERROR", str(exc))


def ensure_keys(value: Any, allowed: set[str], code: str, where: str) -> None:
    if not isinstance(value, dict):
        fail("JSON_TYPE_ERROR", where)
    unknown = sorted(set(value) - allowed)
    if unknown:
        fail(code, f"{where}.{unknown[0]}")


def u64(value: Any, where: str) -> int:
    if not isinstance(value, str):
        fail("JSON_TYPE_ERROR", where)
    if not U64_RE.fullmatch(value):
        fail("JSON_CANONICAL_ERROR", where)
    number = int(value)
    if number > 2**64 - 1:
        fail("JSON_RANGE_ERROR", where)
    return number


def u32(value: Any, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        fail("JSON_TYPE_ERROR", where)
    if value < 0 or value > 2**32 - 1:
        fail("JSON_RANGE_ERROR", where)
    return value


def byte_list(value: Any, where: str) -> list[int]:
    if not isinstance(value, list):
        fail("JSON_TYPE_ERROR", where)
    result = []
    for index, item in enumerate(value):
        result.append(u32(item, f"{where}[{index}]") if 0 <= u32(item, f"{where}[{index}]") <= 255 else fail("JSON_RANGE_ERROR", f"{where}[{index}]"))
    return result


def operation_semantic(operation: dict[str, Any]) -> tuple[Any, ...]:
    ensure_keys(operation, {"op", "arg"} if operation.get("op") != "stop" else {"op"}, "JSON_UNKNOWN_FIELD", "operation")
    name = operation.get("op")
    if name == "stop":
        return ("stop",)
    if name == "ask":
        arg = operation.get("arg")
        if arg not in {"normal", "answer-only", "review-only"}:
            fail("JSON_CANONICAL_ERROR", "operation.arg")
        return ("ask", arg)
    if name in {"run-batch", "publish", "request-input", "delegate"}:
        return (name, u32(operation.get("arg"), "operation.arg"))
    fail("JSON_CANONICAL_ERROR", "operation.op")


def normalize_input(value: Any, where: str = "input") -> dict[str, Any]:
    ensure_keys(value, {"decision", "steps_left", "tokens_left", "time_left_ms", "facts", "offers", "state"}, "JSON_UNKNOWN_FIELD", where)
    decision = value.get("decision")
    ensure_keys(decision, {"point_no", "revision", "binding"}, "JSON_UNKNOWN_FIELD", f"{where}.decision")
    point_no = u64(decision.get("point_no"), f"{where}.decision.point_no")
    revision = u64(decision.get("revision"), f"{where}.decision.revision")
    binding = decision.get("binding")
    if not isinstance(binding, str) or len(binding) % 2 or not HEX_RE.fullmatch(binding):
        fail("JSON_CANONICAL_ERROR", f"{where}.decision.binding")
    facts = value.get("facts")
    if not isinstance(facts, list):
        fail("JSON_TYPE_ERROR", f"{where}.facts")
    normalized_facts = []
    for index, fact in enumerate(facts):
        ensure_keys(fact, {"kind", "reference", "summary", "truncated"}, "JSON_UNKNOWN_FIELD", f"{where}.facts[{index}]")
        if not isinstance(fact.get("kind"), str) or not isinstance(fact.get("summary"), str) or not isinstance(fact.get("truncated"), bool):
            fail("JSON_TYPE_ERROR", f"{where}.facts[{index}]")
        normalized_facts.append({"kind": fact["kind"], "reference": u32(fact.get("reference"), f"{where}.facts[{index}].reference"), "summary": fact["summary"], "truncated": fact["truncated"]})
    offers = value.get("offers")
    if not isinstance(offers, list):
        fail("JSON_TYPE_ERROR", f"{where}.offers")
    normalized_offers = []
    seen_ids: set[int] = set()
    for index, offer in enumerate(offers):
        ensure_keys(offer, {"id", "operation", "min_steps"}, "JSON_UNKNOWN_FIELD", f"{where}.offers[{index}]")
        offer_id = u32(offer.get("id"), f"{where}.offers[{index}].id")
        if offer_id in seen_ids:
            fail("DUPLICATE_OFFER_ID", str(offer_id))
        seen_ids.add(offer_id)
        normalized_offers.append({"id": offer_id, "operation": operation_semantic(offer.get("operation")), "min_steps": u32(offer.get("min_steps"), f"{where}.offers[{index}].min_steps")})
    return {
        "decision": {"point_no": point_no, "revision": revision, "binding": binding},
        "steps_left": u32(value.get("steps_left"), f"{where}.steps_left"),
        "tokens_left": u64(value.get("tokens_left"), f"{where}.tokens_left"),
        "time_left_ms": u64(value.get("time_left_ms"), f"{where}.time_left_ms"),
        "facts": normalized_facts,
        "offers": normalized_offers,
        "state": byte_list(value.get("state"), f"{where}.state"),
    }


def semantic_decide(inp: dict[str, Any], mode: str) -> tuple[Any, ...]:
    if len(inp["decision"]["binding"]) != 64 or len(inp["facts"]) != 1:
        return ("fault", "invalid-input")
    state = inp["state"]
    if state not in ([], [0], [1]):
        return ("fault", "unsupported-state")
    fact = inp["facts"][0]
    candidates: list[tuple[Any, ...]] = []
    for offer in inp["offers"]:
        if offer["min_steps"] > inp["steps_left"] or inp["time_left_ms"] == 0:
            continue
        operation = offer["operation"]
        if operation[0] == "ask":
            if inp["steps_left"] == 0 or inp["tokens_left"] == 0:
                continue
            if fact["kind"] in {"started", "tools-done"} and operation == ("ask", "normal"):
                candidates.append(("selection", operation, []))
            elif fact["kind"] == "answer-candidate" and operation == ("ask", "review-only") and mode == "review" and state in ([], [0]):
                candidates.append(("selection", operation, [1]))
        elif operation[0] == "run-batch" and fact["kind"] == "model-batch" and operation[1] == fact["reference"]:
            candidates.append(("selection", operation, []))
        elif operation[0] == "publish" and fact["kind"] == "answer-candidate" and operation[1] == fact["reference"] and (mode == "direct" or state == [1]):
            candidates.append(("selection", operation, []))
    if not candidates:
        return ("fault", "no-choice")
    if len(candidates) > 1:
        fail("AMBIGUOUS_GOLDEN", str(inp["decision"]["point_no"]))
    return candidates[0]


def expected_result(value: Any, where: str) -> tuple[Any, ...]:
    ensure_keys(value, {"fault", "selection"}, "EXPECTED_SCHEMA_ERROR", where)
    if ("fault" in value) == ("selection" in value):
        fail("EXPECTED_SCHEMA_ERROR", where)
    if "fault" in value:
        if value["fault"] not in {"invalid-input", "unsupported-state", "no-choice"}:
            fail("EXPECTED_SCHEMA_ERROR", where)
        return ("fault", value["fault"])
    selection = value["selection"]
    ensure_keys(selection, {"operation", "next_state"}, "EXPECTED_SCHEMA_ERROR", f"{where}.selection")
    operation = operation_semantic(selection["operation"])
    return ("selection", operation, byte_list(selection["next_state"], f"{where}.selection.next_state"))


def load_manifest(root: Path) -> tuple[dict[str, Any], bytes]:
    manifest_path = root / "v30/contracts/manifest.toml"
    try:
        raw = manifest_path.read_bytes()
        manifest = tomllib.loads(raw.decode("utf-8"))
    except Exception as exc:
        fail("MANIFEST_PARSE_ERROR", str(exc))
    unknown = sorted(set(manifest) - KNOWN_MANIFEST)
    if unknown:
        fail("MANIFEST_UNKNOWN_FIELD", unknown[0])
    for name, keys in (("contract", KNOWN_CONTRACT), ("wit", KNOWN_WIT), ("build", KNOWN_BUILD), ("semantics", KNOWN_SEMANTICS), ("expected", KNOWN_EXPECTED)):
        table = manifest.get(name)
        if not isinstance(table, dict):
            fail("MANIFEST_SCHEMA_ERROR", name)
        unknown_table = sorted(set(table) - keys)
        if unknown_table:
            fail("MANIFEST_UNKNOWN_FIELD", f"{name}.{unknown_table[0]}")
    vectors = manifest.get("vectors")
    if not isinstance(vectors, list) or len(vectors) != 16:
        fail("VECTOR_SET_MISMATCH", "manifest vectors")
    for index, vector in enumerate(vectors):
        if not isinstance(vector, dict):
            fail("MANIFEST_SCHEMA_ERROR", f"vectors[{index}]")
        unknown_vector = sorted(set(vector) - KNOWN_VECTOR)
        if unknown_vector:
            fail("MANIFEST_UNKNOWN_FIELD", f"vectors[{index}].{unknown_vector[0]}")
    return manifest, raw


def wit_declared_lists(text: str) -> dict[str, list[str]]:
    def enum_values(name: str) -> list[str]:
        match = re.search(rf"enum {re.escape(name)}\s*\{{([^}}]+)\}}", text, re.S)
        if not match:
            fail("WIT_PACKAGE_MISMATCH", f"enum {name}")
        return [item.strip() for item in match.group(1).split(",") if item.strip()]

    action_match = re.search(r"variant action\s*\{(.*?)\n\s*\}", text, re.S)
    if not action_match:
        fail("WIT_PACKAGE_MISMATCH", "variant action")
    actions = re.findall(r"(?m)^\s*([a-z-]+)(?:\([^)]*\))?,", action_match.group(1))
    return {
        "fact_kinds": enum_values("fact-kind"),
        "model_modes": enum_values("model-mode"),
        "actions": actions,
        "faults": enum_values("fault"),
    }


def validate_manifest_semantics(manifest: dict[str, Any], wit_text: str) -> None:
    declared = wit_declared_lists(wit_text)
    expected = {
        "policy_modes": ["direct", "review"],
        **declared,
    }
    for key, values in expected.items():
        if manifest["semantics"].get(key) != values:
            fail("MANIFEST_SEMANTICS_MISMATCH", key)


def load_contract(root: Path) -> dict[str, Any]:
    manifest, _ = load_manifest(root)
    if manifest["contract"].get("schema") != "v30-k0-decision-contract-v1":
        fail("MANIFEST_SCHEMA_ERROR", "contract.schema")
    if manifest["build"].get("lock_path") != "v30/contracts/build/vigoo.lock":
        fail("BUILD_LOCK_PATH_MISSING", "build.lock_path")
    wit_path = root / manifest["wit"]["path"]
    design_path = root / "docs/designs/v30/harness.wit"
    wit_bytes = wit_path.read_bytes()
    if sha256_bytes(wit_bytes) != manifest["wit"]["sha256"]:
        fail("WIT_DIGEST_MISMATCH")
    if wit_bytes != design_path.read_bytes():
        fail("WIT_DESIGN_MISMATCH")
    text = wit_bytes.decode("utf-8")
    match = PACKAGE_RE.search(text)
    if not match or f"{match.group(1)}:{match.group(2)}" != manifest["wit"]["package"] or match.group(3) != manifest["wit"]["version"]:
        fail("WIT_PACKAGE_MISMATCH")
    validate_manifest_semantics(manifest, text)
    expected_path = root / manifest["expected"]["path"]
    if sha256_file(expected_path) != manifest["expected"]["sha256"]:
        fail("EXPECTED_DIGEST_MISMATCH")
    expected = parse_json(expected_path)
    if not isinstance(expected, dict) or set(expected) != {"vectors"} or not isinstance(expected["vectors"], list) or len(expected["vectors"]) != 16:
        fail("EXPECTED_SCHEMA_ERROR", "vectors")
    if [item.get("vector_id") for item in expected["vectors"]] != EXPECTED_VECTOR_IDS:
        fail("VECTOR_SET_MISMATCH", "expected ids")
    for index, item in enumerate(expected["vectors"]):
        ensure_keys(item, {"vector_id", "direct", "review"}, "EXPECTED_SCHEMA_ERROR", f"expected[{index}]")
    inputs: list[dict[str, Any]] = []
    for index, vector in enumerate(manifest["vectors"]):
        if vector.get("id") != EXPECTED_VECTOR_IDS[index] or vector.get("path") != f"v30/contracts/golden/decision/decision-{index+1:02d}.json":
            fail("VECTOR_SET_MISMATCH", f"manifest[{index}]")
        path = root / vector["path"]
        if sha256_file(path) != vector["sha256"]:
            fail("VECTOR_DIGEST_MISMATCH", vector["id"])
        document = parse_json(path)
        if not isinstance(document, dict) or set(document) != {"input"}:
            fail("JSON_UNKNOWN_FIELD", vector["id"])
        inputs.append(normalize_input(document["input"], vector["id"]))
    for index, inp in enumerate(inputs):
        derived_direct = semantic_decide(inp, "direct")
        derived_review = semantic_decide(inp, "review")
        expected_direct = expected_result(expected["vectors"][index]["direct"], f"expected[{index}].direct")
        expected_review = expected_result(expected["vectors"][index]["review"], f"expected[{index}].review")
        if derived_direct != expected_direct or derived_review != expected_review:
            fail("SEMANTIC_EXPECTATION_MISMATCH", EXPECTED_VECTOR_IDS[index])
    return {"manifest": manifest, "inputs": inputs, "expected": expected, "wit_sha256": sha256_bytes(wit_bytes), "expected_sha256": manifest["expected"]["sha256"]}


def op_matches(actual: tuple[Any, ...], expected: tuple[Any, ...]) -> bool:
    return actual == expected


def verify_selection(inp: dict[str, Any], result: tuple[Any, ...], selected_id: int | None = None) -> bool:
    if result[0] == "fault":
        return True
    operation = result[1]
    candidates = [o for o in inp["offers"] if o["operation"] == operation]
    if selected_id is None:
        selected_id = candidates[0]["id"] if candidates else None
    if selected_id is None or not any(o["id"] == selected_id and op_matches(o["operation"], operation) for o in inp["offers"]):
        return False
    expected_state = [1] if operation == ("ask", "review-only") else []
    return result[2] == expected_state


def transformed(inp: dict[str, Any], mode: str) -> dict[str, Any]:
    out = copy.deepcopy(inp)
    ids = sorted(o["id"] for o in out["offers"])
    if mode == "swap":
        replacement = list(reversed(ids))
    else:
        base = 100000 + out["decision"]["point_no"] * 100
        replacement = [base + index for index in range(len(ids))]
    mapping = dict(zip(ids, replacement))
    for offer in out["offers"]:
        offer["id"] = mapping[offer["id"]]
    return out


def validate_semantics(contract: dict[str, Any]) -> tuple[int, int, int, int, int, int]:
    counts = [0, 0, 0, 0, 0, 0]
    for inp in contract["inputs"]:
        for mode_index, mode in enumerate(("direct", "review")):
            result = semantic_decide(inp, mode)
            if not verify_selection(inp, result):
                fail("SELECTION_VERIFIER_ERROR", f"{mode}:{inp['decision']['point_no']}")
            counts[mode_index] += 1
            swapped = transformed(inp, "swap")
            remapped = transformed(inp, "remap")
            if not verify_selection(swapped, result):
                fail("ID_SWAP_FAILURE", f"{mode}:{inp['decision']['point_no']}")
            if not verify_selection(remapped, result):
                fail("ID_REMAP_FAILURE", f"{mode}:{inp['decision']['point_no']}")
            counts[2 + mode_index] += 1
            counts[4 + mode_index] += 1
    # A fixed-ID control must pass the canonical seventh vector and fail after ID remapping.
    base = contract["inputs"][6]
    fixed_direct = 41
    fixed_review = 73
    if not verify_selection(base, semantic_decide(base, "direct"), fixed_direct):
        fail("HARDCODE_CONTROL_BASELINE")
    if verify_selection(transformed(base, "swap"), semantic_decide(base, "direct"), fixed_direct):
        fail("HARDCODE_CONTROL_SWAP")
    if verify_selection(transformed(base, "remap"), semantic_decide(base, "direct"), fixed_direct):
        fail("HARDCODE_CONTROL_REMAP")
    if not verify_selection(base, semantic_decide(base, "review"), fixed_review):
        fail("HARDCODE_CONTROL_BASELINE")
    return tuple(counts)  # type: ignore[return-value]


def copy_fixture(root: Path) -> Path:
    temp = Path(tempfile.mkdtemp(prefix="v30-k01-fixture-"))
    shutil.copytree(root / "v30/contracts", temp / "v30/contracts")
    target = temp / "docs/designs/v30"
    target.mkdir(parents=True, exist_ok=True)
    shutil.copy2(root / "docs/designs/v30/harness.wit", target / "harness.wit")
    return temp


def matrix(root: Path) -> list[tuple[str, str]]:
    cases: list[tuple[str, Any]] = []
    def mutate_wit(path: Path) -> None:
        data = bytearray(path.read_bytes()); data[0] ^= 1; path.write_bytes(data)
    cases.append(("WIT_DIGEST_MISMATCH", lambda r: mutate_wit(r/"v30/contracts/wit/harness.wit")))
    def wit_design(r: Path) -> None:
        path = r/"v30/contracts/wit/harness.wit"; data=bytearray(path.read_bytes()); data[0]^=1; path.write_bytes(data)
        manifest=r/"v30/contracts/manifest.toml"; text=manifest.read_text(); old=re.search(r'sha256 = "[0-9a-f]+"',text).group(0); new=f'sha256 = "{sha256_file(path)}"'; manifest.write_text(text.replace(old,new,1))
    cases.append(("WIT_DESIGN_MISMATCH", wit_design))
    cases.append(("VECTOR_DIGEST_MISMATCH", lambda r: (r/"v30/contracts/golden/decision/decision-01.json").write_text('{"input": {}}\n')))
    cases.append(("EXPECTED_DIGEST_MISMATCH", lambda r: (r/"v30/contracts/golden/decision/expected.json").write_text('{"vectors": []}\n')))
    def vector_set(r: Path) -> None:
        m=r/"v30/contracts/manifest.toml"; text=m.read_text(); text=text.replace('[[vectors]]\nid = "decision-16"','[[vectors]]\nid = "removed"',1); m.write_text(text)
    cases.append(("VECTOR_SET_MISMATCH", vector_set))
    cases.append(("BUILD_LOCK_PATH_MISSING", lambda r: (r/"v30/contracts/manifest.toml").write_text((r/"v30/contracts/manifest.toml").read_text().replace('lock_path = "v30/contracts/build/vigoo.lock"\n',''))))
    def semantics_empty(r: Path) -> None:
        p=r/"v30/contracts/manifest.toml"; text=p.read_text().replace('policy_modes = ["direct", "review"]','policy_modes = []'); p.write_text(text)
    cases.append(("MANIFEST_SEMANTICS_MISMATCH", semantics_empty))
    def duplicate_offer(r: Path) -> None:
        p=r/"v30/contracts/golden/decision/decision-07.json"; data=parse_json(p); data["input"]["offers"][1]["id"]=data["input"]["offers"][0]["id"]; p.write_text(json.dumps(data,sort_keys=True)+'\n'); update_vector_hash(r,7,p)
    cases.append(("DUPLICATE_OFFER_ID", duplicate_offer))
    def short_binding(r: Path) -> None:
        p=r/"v30/contracts/golden/decision/decision-07.json"; data=parse_json(p); data["input"]["decision"]["binding"]="78"; p.write_text(json.dumps(data,sort_keys=True)+'\n'); update_vector_hash(r,7,p)
    cases.append(("SEMANTIC_EXPECTATION_MISMATCH", short_binding))
    def expected_schema(r: Path) -> None:
        p=r/"v30/contracts/golden/decision/expected.json"; data=parse_json(p); data["vectors"][6]["offer_ids"]=[41]; p.write_text(json.dumps(data,sort_keys=True)+'\n'); update_expected_hash(r,p)
    cases.append(("EXPECTED_SCHEMA_ERROR", expected_schema))
    def duplicate_json(r: Path) -> None:
        p=r/"v30/contracts/golden/decision/decision-01.json"; p.write_text('{"input": {}, "input": {}}\n'); update_vector_hash(r,1,p)
    cases.append(("JSON_DUPLICATE_KEY", duplicate_json))
    def unknown_json(r: Path) -> None:
        p=r/"v30/contracts/golden/decision/decision-01.json"; data=parse_json(p); data["unexpected"]=1; p.write_text(json.dumps(data,sort_keys=True)+'\n'); update_vector_hash(r,1,p)
    cases.append(("JSON_UNKNOWN_FIELD", unknown_json))
    def range_json(r: Path) -> None:
        p=r/"v30/contracts/golden/decision/decision-01.json"; data=parse_json(p); data["input"]["decision"]["point_no"]="18446744073709551616"; p.write_text(json.dumps(data,sort_keys=True)+'\n'); update_vector_hash(r,1,p)
    cases.append(("JSON_RANGE_ERROR", range_json))
    def type_json(r: Path) -> None:
        p=r/"v30/contracts/golden/decision/decision-01.json"; data=parse_json(p); data["input"]["steps_left"]=1.5; p.write_text(json.dumps(data,sort_keys=True)+'\n'); update_vector_hash(r,1,p)
    cases.append(("JSON_TYPE_ERROR", type_json))
    def canonical_json(r: Path) -> None:
        p=r/"v30/contracts/golden/decision/decision-01.json"; data=parse_json(p); data["input"]["tokens_left"]="01"; p.write_text(json.dumps(data,sort_keys=True)+'\n'); update_vector_hash(r,1,p)
    cases.append(("JSON_CANONICAL_ERROR", canonical_json))
    cases.append(("MANIFEST_UNKNOWN_FIELD", lambda r: (r/"v30/contracts/manifest.toml").write_text((r/"v30/contracts/manifest.toml").read_text()+'\n[oops]\nx=1\n')))
    results=[]
    for expected_code, mutation in cases:
        fixture=copy_fixture(root)
        try:
            mutation(fixture)
            try:
                load_contract(fixture)
            except ContractError as exc:
                actual=exc.code
            else:
                actual='ACCEPTED'
        finally:
            shutil.rmtree(fixture,ignore_errors=True)
        if actual != expected_code:
            fail("NEGATIVE_MATRIX_MISMATCH", f"{expected_code}!={actual}")
        results.append((expected_code, actual))
    return results


def update_vector_hash(root: Path, index: int, path: Path) -> None:
    manifest = root/"v30/contracts/manifest.toml"
    lines=manifest.read_text().splitlines()
    target=f'id = "decision-{index:02d}"'
    for i,line in enumerate(lines):
        if line == target:
            for j in range(i+1,min(i+4,len(lines))):
                if lines[j].startswith('sha256 = '): lines[j]=f'sha256 = "{sha256_file(path)}"'; break
            break
    manifest.write_text('\n'.join(lines)+'\n')


def update_expected_hash(root: Path, path: Path) -> None:
    manifest=root/"v30/contracts/manifest.toml"; lines=manifest.read_text().splitlines()
    for i,line in enumerate(lines):
        if line.startswith('path = "v30/contracts/golden/decision/expected.json"'):
            for j in range(i+1,min(i+3,len(lines))):
                if lines[j].startswith('sha256 = '): lines[j]=f'sha256 = "{sha256_file(path)}"'; break
            break
    manifest.write_text('\n'.join(lines)+'\n')


def main() -> int:
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=ROOT)
    args=parser.parse_args()
    try:
        contract=load_contract(args.root.resolve())
        counts=validate_semantics(contract)
        negatives=matrix(args.root.resolve()) if args.root.resolve() == ROOT.resolve() else []
        print(f"wit_sha256 {contract['wit_sha256']}")
        print(f"expected_sha256 {contract['expected_sha256']}")
        for index,inp in enumerate(contract['inputs'],1):
            print(f"decision-{index:02d} binding_sha256 {sha256_bytes(bytes.fromhex(inp['decision']['binding']))}")
        print(f"baseline direct {counts[0]}")
        print(f"baseline review {counts[1]}")
        print(f"id-swap direct {counts[2]}")
        print(f"id-swap review {counts[3]}")
        print(f"id-remap direct {counts[4]}")
        print(f"id-remap review {counts[5]}")
        for code,_ in negatives: print(f"negative {code}")
        for item in ("lock_implementation","component_execution","cross_language_execution","engine","database","production_binding","real_provider","k0_merge_gate"):
            print(f"not_run {item}")
        return 0
    except ContractError as exc:
        print(exc.code)
        return 2
    except Exception as exc:
        print(f"TEST_HARNESS_ERROR: {exc}")
        return 3


if __name__ == '__main__':
    raise SystemExit(main())
