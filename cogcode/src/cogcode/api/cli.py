"""Command line interface for the deterministic core.

The CLI is a developer/agent entry point; it never opens a provider socket and
never mutates the repository in place.  Every command uses the same domain
objects as the library.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from ..domain.errors import CogcodeError, ErrorCode
from ..domain.fourstate import FourState
from ..skeleton.compare import roundtrip
from ..skeleton.ir import SkeletonIR
from ..skeleton.stub import render_stub

_EXIT = {
    "repair_required": 3,
    "repair": 3,
    "stopped": 2,
    "environment": 4,
}


def _error(code: ErrorCode, message: str, path: str = "$") -> int:
    payload = {"ok": False, "error": {"code": code.value, "message": message,
                                      "path": path}}
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    disposition = CogcodeError(code, message).disposition
    return _EXIT.get(disposition, 3)


def _load_json(path: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except OSError as exc:
        raise CogcodeError(ErrorCode.NOT_FOUND, f"cannot read {path}",
                           path=path) from None
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           f"invalid JSON in {path}", path=path) from None


def _write_json(value: Any, path: str | None) -> None:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)
    if path:
        Path(path).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


def cmd_skeleton_render(args) -> int:
    raw = _load_json(args.ir)
    ir = SkeletonIR.from_dict(raw)
    result = roundtrip(ir)
    output: dict[str, Any] = {
        "ok": result.status is not FourState.FAIL,
        "status": result.status.value,
        "skeleton_hash": ir.content_hash,
        "rendered": result.rendered,
        "checks": [check.to_dict() for check in result.checks],
        "diagnostics": list(result.diagnostics),
    }
    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        for module in ir.modules:
            target = out / module.stub_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(result.rendered[module.module], encoding="utf-8")
        output["written"] = [module.stub_path for module in ir.modules]
    _write_json(output, args.json_out)
    return 0 if result.status is not FourState.FAIL else 3


def cmd_skeleton_compile(args) -> int:
    from ..compiler.design import compile_design
    from ..compiler.skeleton import compile_skeleton
    cognition = _load_json(args.cognition)
    design = _load_json(args.design)
    ir_raw = _load_json(args.ir)
    design_candidate = compile_design(cognition, design)
    ir = compile_skeleton(
        {"status": design.get("status", "approved"),
         "content": design_candidate.to_dict()},
        cognition, ir_raw)
    _write_json({"ok": True, "design_hash": design_candidate.content_hash,
                 "skeleton_hash": ir.content_hash, "ir": ir.to_dict()},
                args.json_out)
    return 0


def cmd_analyze(args) -> int:
    import hashlib
    from ..analysis.cpython_extract import (
        CPythonExtractor, module_key_for_path,
    )
    from ..analysis.resolver import module_path_index, resolve_file
    root = Path(args.workspace)
    extractor = CPythonExtractor()
    sources: dict[str, str] = {}
    blobs: dict[str, bytes] = {}
    diagnostics = []
    for path in args.paths:
        target = root / path
        try:
            blob = target.read_bytes()
            sources[path] = blob.decode("utf-8")
            blobs[path] = blob
        except (OSError, UnicodeDecodeError):
            diagnostics.append({"code": "file_unreadable", "path": path})
    index = module_path_index(sources)
    entities = []
    edges = []
    for path, source in sorted(sources.items()):
        blob = blobs[path]
        digest = hashlib.sha256(blob).hexdigest()
        try:
            extraction = extractor.extract(module_key_for_path(path), path,
                                           digest, source)
        except CogcodeError as exc:
            diagnostics.append({"code": exc.code.value, "path": path,
                                "message": exc.message})
            continue
        for definition in extraction.definitions:
            entities.append({
                "semantic_key": definition.semantic_key,
                "kind": definition.kind,
                "path": definition.path,
                "signature_hash": definition.signature_hash,
                "start_byte": definition.start_byte,
                "end_byte": definition.end_byte,
                "extractor_status": definition.extractor_status.value,
            })
        try:
            resolved = resolve_file(
                module_key_for_path(path), source, index,
                "00000000-0000-4000-8000-000000000000",
                "00000000-0000-4000-8000-000000000001",
                path=path, blob_sha256=digest)
        except CogcodeError as exc:
            diagnostics.append({"code": exc.code.value, "path": path,
                                "message": exc.message})
            continue
        edges.extend(edge.to_dict() for edge in resolved)
    _write_json({"ok": True, "files": len(sources), "entities": entities,
                 "edges": edges, "diagnostics": diagnostics},
                args.json_out)
    return 0


def cmd_patch_check(args) -> int:
    from ..codegen.patch import (
        ExpectedFile, apply_patch,
    )
    patch_text = Path(args.patch).read_text(encoding="utf-8")
    expected_raw = _load_json(args.expected)
    expected = [ExpectedFile(**item) for item in expected_raw]
    base = {}
    root = Path(args.base)
    for item in expected:
        target = root / item.path
        if target.is_file():
            base[item.path] = target.read_bytes()
    result = apply_patch(base, patch_text, expected, args.scope or [])
    _write_json({"ok": True, "touched": list(result.touched)}, args.json_out)
    return 0


def cmd_verify(args) -> int:
    from ..verification.manifest import TestManifest
    from ..verification.runner import PytestRunner
    manifest = TestManifest.from_dict(_load_json(args.manifest))
    bundle = PytestRunner().run(args.workspace, manifest,
                                snapshot_id=args.snapshot_id)
    _write_json(bundle.to_dict(), args.json_out)
    return 0 if bundle.status.value == "passed" else 3


def cmd_query(args) -> int:
    from ..gateway.session import WorkspaceGateway
    from ..gateway.sqlguard import QueryLimits
    gateway = WorkspaceGateway()
    limits = QueryLimits(max_rows=args.max_rows)
    with gateway.open(args.workspace, workspace_key=args.workspace_key,
                      expected_artifact_sha256=args.artifact_sha256,
                      limits=limits) as session:
        result = session.query(args.sql)
    _write_json(result.to_dict(), args.json_out)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cogcode")
    sub = parser.add_subparsers(dest="command", required=True)

    render = sub.add_parser("skeleton-render")
    render.add_argument("ir")
    render.add_argument("--out")
    render.add_argument("--json-out")
    render.set_defaults(func=cmd_skeleton_render)

    compile_ = sub.add_parser("skeleton-compile")
    compile_.add_argument("--cognition", required=True)
    compile_.add_argument("--design", required=True)
    compile_.add_argument("--ir", required=True)
    compile_.add_argument("--json-out")
    compile_.set_defaults(func=cmd_skeleton_compile)

    analyze = sub.add_parser("analyze")
    analyze.add_argument("--workspace", required=True)
    analyze.add_argument("paths", nargs="+")
    analyze.add_argument("--json-out")
    analyze.set_defaults(func=cmd_analyze)

    patch = sub.add_parser("patch-check")
    patch.add_argument("--base", required=True)
    patch.add_argument("--patch", required=True)
    patch.add_argument("--expected", required=True)
    patch.add_argument("--scope", action="append")
    patch.add_argument("--json-out")
    patch.set_defaults(func=cmd_patch_check)

    verify = sub.add_parser("verify")
    verify.add_argument("--workspace", required=True)
    verify.add_argument("--manifest", required=True)
    verify.add_argument("--snapshot-id", required=True)
    verify.add_argument("--json-out")
    verify.set_defaults(func=cmd_verify)

    query = sub.add_parser("query")
    query.add_argument("--workspace", required=True)
    query.add_argument("--workspace-key", required=True)
    query.add_argument("--artifact-sha256", required=True)
    query.add_argument("--max-rows", type=int, default=1000)
    query.add_argument("--sql", required=True)
    query.add_argument("--json-out")
    query.set_defaults(func=cmd_query)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except CogcodeError as exc:
        return _error(exc.code, exc.message, exc.path)
    except (ValueError, TypeError, OSError) as exc:
        return _error(ErrorCode.INVALID_REQUEST, str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
