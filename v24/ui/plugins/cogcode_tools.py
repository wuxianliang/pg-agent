#!/usr/bin/env python3
"""v24 ABI v2 tool family for the cogcode deterministic core.

Three read-only tools:

* ``cogcode_skeleton`` validates a SkeletonIR JSON, renders the public ``.pyi``
  projection and reports the four-state round-trip.
* ``cogcode_analyze`` extracts CPython facts for workspace ``.py`` files.  It
  is explicitly CPython-only (no Sitting Duck), so entity extractor status is
  ``cpython_only``; the full dual-extractor pipeline lives in the library.
* ``cogcode_patch_check`` strictly parses a unified diff, verifies preimages
  and write scope, applies it in an isolated temporary tree and returns the
  resulting hashes.  It never writes the workspace.

The plugin is a single standard-library file for artifact-digest purposes.
It imports the repository's ``cogcode`` package for the pure projections; it
never imports DuckDB, opens PostgreSQL or calls a provider.
"""
from __future__ import annotations

import json
import os
import signal
import stat
import sys
from pathlib import Path

FAMILY_IDENTITY = "v24.ui.cogcode_tools"
FAMILY_VERSION = "1"

_PARAMS_SKELETON = {
    "type": "object",
    "additionalProperties": False,
    "required": ["ir"],
    "properties": {
        "ir": {"type": "object", "additionalProperties": True},
        "module": {"type": "string", "maxLength": 256},
    },
}
_PARAMS_ANALYZE = {
    "type": "object",
    "additionalProperties": False,
    "required": ["paths"],
    "properties": {
        "paths": {"type": "array", "minItems": 1, "maxItems": 16,
                  "items": {"type": "string", "maxLength": 1024}},
        "include_edges": {"type": "boolean"},
    },
}
_PARAMS_PATCH = {
    "type": "object",
    "additionalProperties": False,
    "required": ["patch", "expected_files", "write_scope"],
    "properties": {
        "patch": {"type": "string", "maxLength": 65536},
        "expected_files": {
            "type": "array", "minItems": 1, "maxItems": 64,
            "items": {
                "type": "object", "additionalProperties": False,
                "required": ["path"],
                "properties": {
                    "path": {"type": "string"},
                    "old_blob_sha256": {"type": "string"},
                    "new_blob_sha256": {"type": "string"},
                },
            },
        },
        "write_scope": {"type": "array", "minItems": 1, "maxItems": 64,
                        "items": {"type": "string"}},
        "sensitive_change_approval_id": {"type": "string"},
    },
}
_OUTPUT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text", "truncated", "spill_path"],
    "properties": {
        "text": {"type": "string"},
        "truncated": {"type": "boolean"},
        "spill_path": {"type": "string", "maxLength": 128},
    },
}
_LIMITS = {
    "timeout_ms": 10000,
    "max_args_bytes": 65536,
    "max_value_bytes": 40960,
    "max_content_bytes": 41984,
    "max_meta_bytes": 4096,
}
_ANNOTATIONS = {"read_only": True, "destructive": False,
                "idempotent": True, "open_world": False}

TOOL_SPECS = ({'key': 'cogcode_skeleton',
  'description': 'Validate SkeletonIR; render .pyi; four-state round-trip. Read-only.',
  'parameters': {'type': 'object',
                 'additionalProperties': False,
                 'required': ['ir'],
                 'properties': {'ir': {'type': 'object', 'additionalProperties': True},
                                'module': {'type': 'string', 'maxLength': 256}}},
  'output_schema': {'type': 'object',
                    'additionalProperties': False,
                    'required': ['text', 'truncated', 'spill_path'],
                    'properties': {'text': {'type': 'string'},
                                   'truncated': {'type': 'boolean'},
                                   'spill_path': {'type': 'string', 'maxLength': 128}}},
  'timeout_ms': 10000,
  'limits': {'timeout_ms': 10000,
             'max_args_bytes': 65536,
             'max_value_bytes': 40960,
             'max_content_bytes': 41984,
             'max_meta_bytes': 4096},
  'concurrency': 'parallel',
  'replay_class': 'read_only',
  'annotations': {'read_only': True,
                  'destructive': False,
                  'idempotent': True,
                  'open_world': False}},
 {'key': 'cogcode_analyze',
  'description': 'CPython AST facts for workspace .py files. No DuckDB or PG. '
                 'Read-only.',
  'parameters': {'type': 'object',
                 'additionalProperties': False,
                 'required': ['paths'],
                 'properties': {'paths': {'type': 'array',
                                          'minItems': 1,
                                          'maxItems': 16,
                                          'items': {'type': 'string',
                                                    'maxLength': 1024}},
                                'include_edges': {'type': 'boolean'}}},
  'output_schema': {'type': 'object',
                    'additionalProperties': False,
                    'required': ['text', 'truncated', 'spill_path'],
                    'properties': {'text': {'type': 'string'},
                                   'truncated': {'type': 'boolean'},
                                   'spill_path': {'type': 'string', 'maxLength': 128}}},
  'timeout_ms': 15000,
  'limits': {'timeout_ms': 10000,
             'max_args_bytes': 65536,
             'max_value_bytes': 40960,
             'max_content_bytes': 41984,
             'max_meta_bytes': 4096},
  'concurrency': 'parallel',
  'replay_class': 'read_only',
  'annotations': {'read_only': True,
                  'destructive': False,
                  'idempotent': True,
                  'open_world': False}},
 {'key': 'cogcode_patch_check',
  'description': 'Strict unified-diff preimage/scope check in a temp tree; never '
                 'writes. Read-only.',
  'parameters': {'type': 'object',
                 'additionalProperties': False,
                 'required': ['patch', 'expected_files', 'write_scope'],
                 'properties': {'patch': {'type': 'string', 'maxLength': 65536},
                                'expected_files': {'type': 'array',
                                                   'minItems': 1,
                                                   'maxItems': 64,
                                                   'items': {'type': 'object',
                                                             'additionalProperties': False,
                                                             'required': ['path'],
                                                             'properties': {'path': {'type': 'string'},
                                                                            'old_blob_sha256': {'type': 'string'},
                                                                            'new_blob_sha256': {'type': 'string'}}}},
                                'write_scope': {'type': 'array',
                                                'minItems': 1,
                                                'maxItems': 64,
                                                'items': {'type': 'string'}},
                                'sensitive_change_approval_id': {'type': 'string'}}},
  'output_schema': {'type': 'object',
                    'additionalProperties': False,
                    'required': ['text', 'truncated', 'spill_path'],
                    'properties': {'text': {'type': 'string'},
                                   'truncated': {'type': 'boolean'},
                                   'spill_path': {'type': 'string', 'maxLength': 128}}},
  'timeout_ms': 15000,
  'limits': {'timeout_ms': 10000,
             'max_args_bytes': 65536,
             'max_value_bytes': 40960,
             'max_content_bytes': 41984,
             'max_meta_bytes': 4096},
  'concurrency': 'parallel',
  'replay_class': 'read_only',
  'annotations': {'read_only': True,
                  'destructive': False,
                  'idempotent': True,
                  'open_world': False}})

_SAFE_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "V24_WORKSPACE_ROOT")
_MAX_TEXT_BYTES = 40000
_MAX_FILE_BYTES = 262144
_MAX_TOTAL_BYTES = 1048576


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(code)


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _install_import_path() -> None:
    source = _repo_root() / "cogcode" / "src"
    for item in (str(_repo_root()), str(source)):
        if item not in sys.path:
            sys.path.insert(0, item)


def _context_root() -> Path | None:
    value = os.environ.get("V24_CONTEXT_ROOT")
    if not isinstance(value, str) or not value:
        return None
    path = Path(value)
    if not path.is_absolute() or path.is_symlink() or not path.is_dir():
        return None
    return path


def _selection() -> tuple[list[str], str | None]:
    root = _context_root()
    if root is None:
        return [], None
    try:
        raw = json.loads((root / "selection.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return [], None
    entries = raw.get("entries") if isinstance(raw, dict) else None
    if not isinstance(entries, list):
        return [], None
    paths = [item.get("path") for item in entries
             if isinstance(item, dict) and isinstance(item.get("path"), str)]
    digest = raw.get("digest") if isinstance(raw.get("digest"), str) else None
    return paths, digest


def _workspace() -> Path:
    root = os.environ.get("V24_WORKSPACE_ROOT")
    if not isinstance(root, str) or not root:
        raise ToolError("workspace_unavailable", "workspace root is unavailable")
    path = Path(root)
    if not path.is_absolute() or not path.is_dir() or path.is_symlink():
        raise ToolError("workspace_unavailable", "workspace root is unavailable")
    return path


def _safe_path(root: Path, value: object) -> Path:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise ToolError("invalid_arguments", "path is invalid")
    if value.startswith("/") or "\\" in value:
        raise ToolError("invalid_arguments", "path must be relative POSIX")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts) or ".git" in parts:
        raise ToolError("invalid_arguments", "path is not canonical")
    current = root
    for part in parts:
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            raise ToolError("not_found", "path does not exist") from None
        except OSError:
            raise ToolError("io_error", "path could not be inspected") from None
        if stat.S_ISLNK(info.st_mode):
            raise ToolError("invalid_arguments", "symlink paths are refused")
    if not stat.S_ISREG(current.lstat().st_mode):
        raise ToolError("invalid_arguments", "path is not a regular file")
    return current


def _read_file(root: Path, relative: str) -> bytes:
    path = _safe_path(root, relative)
    size = path.stat().st_size
    if size > _MAX_FILE_BYTES:
        raise ToolError("invalid_arguments", "file is larger than 256 KiB")
    return path.read_bytes()


def _canonical(value) -> str:
    _install_import_path()
    from cogcode.domain.canonical import canonical_json
    return canonical_json(value)


def _emit(payload, code=0):
    sys.stdout.buffer.write(
        json.dumps(payload, ensure_ascii=False, sort_keys=True,
                   separators=(",", ":")).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()
    return code


def _ok(result):
    return _emit({"ok": True, "v": 2, "result": result})


def _error(code, message):
    return _emit({"ok": False, "v": 2, "error": {"code": code,
                                                 "message": message}}, 3)


def _value(text: str):
    if len(text.encode("utf-8")) > _MAX_TEXT_BYTES:
        raise ToolError("output_too_large", "tool output exceeds the budget")
    return {"value": {"text": text, "truncated": False, "spill_path": ""}}


def _args(args, allowed, required):
    if type(args) is not dict:
        raise ToolError("invalid_arguments", "arguments must be an object")
    unknown = set(args) - set(allowed)
    if unknown:
        raise ToolError("invalid_arguments", "unknown arguments")
    missing = [key for key in required if key not in args]
    if missing:
        raise ToolError("invalid_arguments", "missing required arguments")


def skeleton_tool(args) -> dict:
    _args(args, ("ir", "module"), ("ir",))
    _install_import_path()
    from cogcode.skeleton.compare import roundtrip
    from cogcode.skeleton.ir import SkeletonIR
    try:
        ir = SkeletonIR.from_dict(args["ir"])
    except Exception as exc:  # noqa: BLE001 - domain errors are stable text
        raise ToolError("invalid_arguments", str(exc)) from None
    result = roundtrip(ir)
    payload = {
        "status": result.status.value,
        "skeleton_hash": ir.content_hash,
        "checks": [item.to_dict() for item in result.checks],
        "diagnostics": list(result.diagnostics),
        "modules": [module.module for module in ir.modules],
    }
    selected = args.get("module")
    if selected is not None:
        if selected not in result.rendered:
            raise ToolError("not_found", "module is not in the skeleton")
        payload["stub"] = result.rendered[selected]
    else:
        stubs = result.rendered
        if sum(len(text.encode("utf-8")) for text in stubs.values()) <= 12000:
            payload["stubs"] = stubs
        else:
            payload["stubs_omitted"] = True
    return _value(_canonical(payload))


def analyze_tool(args) -> dict:
    _args(args, ("paths", "include_edges"), ())
    paths = args.get("paths")
    selection_paths, selection_digest = _selection()
    if paths is None:
        paths = selection_paths
        if not paths:
            raise ToolError("selection_empty", "selection is empty")
    if type(paths) is not list or not 1 <= len(paths) <= 16:
        raise ToolError("invalid_arguments", "paths must contain 1..16 files")
    root = _workspace()
    _install_import_path()
    import hashlib
    from cogcode.analysis.cpython_extract import CPythonExtractor, module_key_for_path
    from cogcode.analysis.resolver import module_path_index, resolve_file
    sources = {}
    blobs = {}
    files = []
    diagnostics = []
    for relative in paths:
        if not isinstance(relative, str):
            raise ToolError("invalid_arguments", "paths must be strings")
        if not relative.endswith(".py"):
            raise ToolError("invalid_arguments", "only .py files are supported")
        raw = _read_file(root, relative)
        if sum(len(item) for item in blobs.values()) + len(raw) > _MAX_TOTAL_BYTES:
            raise ToolError("invalid_arguments", "total input exceeds 1 MiB")
        try:
            sources[relative] = raw.decode("utf-8")
        except UnicodeDecodeError:
            files.append({"path": relative, "status": "analyzer_error",
                          "raw_nodes": 0, "entities": 0})
            diagnostics.append({"code": "invalid_utf8", "path": relative})
            continue
        blobs[relative] = raw
    extractor = CPythonExtractor()
    extractions = []
    entities = []
    for relative, source in sorted(sources.items()):
        digest = hashlib.sha256(blobs[relative]).hexdigest()
        extraction = extractor.extract(module_key_for_path(relative), relative,
                                       digest, source)
        extractions.append(extraction)
        files.append({"path": relative,
                      "status": extraction.file.status.value,
                      "raw_nodes": extraction.file.raw_nodes,
                      "entities": len(extraction.definitions)})
        for definition in extraction.definitions:
            entities.append({
                "semantic_key": definition.semantic_key,
                "kind": definition.kind,
                "path": definition.path,
                "signature_hash": definition.signature_hash,
                "body_hash": extraction.body_hash_for(definition),
                "start_byte": definition.start_byte,
                "end_byte": definition.end_byte,
                "extractor_status": "cpython_only",
            })
    edges = []
    if args.get("include_edges", True):
        index = module_path_index(sources)
        for extraction in extractions:
            if extraction.file.status.value != "parsed":
                continue
            source = sources.get(extraction.file.path)
            if source is None:
                continue
            try:
                resolved = resolve_file(extraction.module_key, source, index,
                                        "00000000-0000-4000-8000-000000000000",
                                        "00000000-0000-4000-8000-000000000001",
                                        path=extraction.file.path,
                                        blob_sha256=extraction.file.blob_sha256)
            except Exception as exc:  # noqa: BLE001
                diagnostics.append({"code": "resolver_error",
                                    "path": extraction.file.path,
                                    "message": type(exc).__name__})
                continue
            for edge in resolved:
                edges.append({"source": edge.source_semantic_key,
                              "target": edge.target_semantic_key,
                              "confidence": edge.confidence.value,
                              "reason": edge.reason})
    partial = len(entities) > 200 or len(edges) > 200
    payload = {
        "mode": "cpython_only",
        "files": files,
        "entities": entities[:200],
        "edges": edges[:200],
        "diagnostics": diagnostics,
        "partial": partial,
        "context_digest": selection_digest,
    }
    return _value(_canonical(payload))


def patch_tool(args) -> dict:
    _args(args, ("patch", "expected_files", "write_scope",
                 "sensitive_change_approval_id",
                 "expected_selection_digest"),
          ("patch", "expected_files", "write_scope"))
    expected_selection = args.get("expected_selection_digest")
    if expected_selection is not None:
        _, current_selection = _selection()
        if current_selection != expected_selection:
            raise ToolError("context_conflict", "selection digest moved")
    _install_import_path()
    from cogcode.codegen.patch import ExpectedFile, apply_patch
    expected = []
    for item in args["expected_files"]:
        if type(item) is not dict or "path" not in item:
            raise ToolError("invalid_arguments", "expected_files entry is invalid")
        expected.append(ExpectedFile(
            path=item["path"],
            old_blob_sha256=item.get("old_blob_sha256"),
            new_blob_sha256=item.get("new_blob_sha256"),
        ))
    root = _workspace()
    base = {}
    for item in expected:
        target = root / item.path
        try:
            if stat.S_ISREG(target.lstat().st_mode):
                base[item.path] = _read_file(root, item.path)
        except FileNotFoundError:
            continue
        except OSError:
            raise ToolError("io_error", "base file could not be read") from None
    try:
        result = apply_patch(
            base, args["patch"], expected, args["write_scope"],
            sensitive_change_approval_id=args.get(
                "sensitive_change_approval_id"))
    except Exception as exc:  # noqa: BLE001
        raise ToolError("invalid_tool_output", str(exc)) from None
    payload = {
        "touched": list(result.touched),
        "before": dict(result.before),
        "after": dict(result.after),
        "sensitive": [path for path in result.touched
                      if path.endswith("conftest.py")],
    }
    return _value(_canonical(payload))


_HANDLERS = {"cogcode_skeleton": skeleton_tool,
             "cogcode_analyze": analyze_tool,
             "cogcode_patch_check": patch_tool}


def _alarm(signum, frame):
    raise ToolError("timeout", "tool execution timed out")


def _spawn_log(path, operation):
    if path is None:
        return
    if not os.path.isabs(path) or "\x00" in path:
        raise ToolError("invalid_arguments", "spawn log path is invalid")
    with open(path, "a", encoding="utf-8") as stream:
        stream.write(f"{os.getpid()} {operation}\n")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    spawn_log = None
    if argv == ["serve"]:
        pass
    elif len(argv) == 3 and argv[:2] == ["serve", "--spawn-log"]:
        spawn_log = argv[2]
    else:
        return 2
    line = sys.stdin.buffer.readline(131073)
    frame = None
    try:
        if len(line) > 131072 or not line.endswith(b"\n"):
            raise ToolError("invalid_arguments", "request frame is too large")
        try:
            frame = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ToolError("invalid_arguments", "request is not JSON") from None
        if (type(frame) is not dict or frame.get("v") != 2
                or frame.get("operation") not in
                ("prepare", "invoke", "release", "inspect")
                or not isinstance(frame.get("reservation"), str)
                or not frame["reservation"]
                or type(frame.get("args")) is not dict):
            raise ToolError("invalid_arguments", "request frame is invalid")
        operation = frame["operation"]
        _spawn_log(spawn_log, operation)
        reservation = frame["reservation"]
        if operation == "prepare":
            if not reservation.startswith("v24:host_prepare:"):
                raise ToolError("invalid_arguments", "prepare reservation invalid")
            return _ok({"prepared": True})
        if operation == "release":
            if not reservation.startswith("v24:host_release:"):
                raise ToolError("invalid_arguments", "release reservation invalid")
            return _ok({"released": True})
        if operation == "inspect":
            target = frame["args"].get("target")
            if target not in ("host_prepare", "host_release"):
                raise ToolError("invalid_arguments", "inspect target invalid")
            observed = "known" if reservation.startswith(
                "v24:" + target + ":") else "absent"
            return _ok({"observed": observed})
        key = frame.get("tool")
        handler = _HANDLERS.get(key)
        if handler is None:
            raise ToolError("invalid_arguments", "tool is not approved")
        spec = next(item for item in TOOL_SPECS if item["key"] == key)
        if len(_canonical(frame["args"]).encode("utf-8")) > spec["limits"]["max_args_bytes"]:
            raise ToolError("invalid_arguments", "arguments exceed the budget")
        signal.signal(signal.SIGALRM, _alarm)
        signal.setitimer(signal.ITIMER_REAL,
                         max(0.1, spec["timeout_ms"] / 1000 - 0.5))
        try:
            result = handler(frame["args"])
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
        return _ok(result)
    except ToolError as exc:
        return _error(exc.code, exc.message)
    except Exception:
        return _error("io_error", "tool execution failed")


if __name__ == "__main__":
    raise SystemExit(main())
