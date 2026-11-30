#!/usr/bin/env python3
"""v24 ABI v2 context family: selection, codemap, rendered context.

The plugin is deliberately file-backed.  The v24 host creates
``V24_CONTEXT_ROOT`` and exports cognition cards there; this process never
opens PostgreSQL and never writes the workspace.  Three tools:

* ``manage_selection`` — get/add/remove/set/clear/preview/promote/demote;
* ``get_code_structure`` — CPython + Sitting Duck codemap for the selection;
* ``workspace_context`` — render selection/code/tokens/cognition for a model.
"""
from __future__ import annotations

import hashlib
import json
import os
import signal
import stat
import sys
import tempfile
from pathlib import Path

FAMILY_IDENTITY = "v24.ui.context_tools"
FAMILY_VERSION = "1"

_PARAMS_SELECTION = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "op": {"type": "string", "enum": ["get", "add", "remove", "set",
                                          "clear", "preview", "promote",
                                          "demote"]},
        "paths": {"type": "array", "maxItems": 128,
                  "items": {"type": "string", "maxLength": 1024}},
        "slices": {"type": "array", "maxItems": 128, "items": {
            "type": "object", "additionalProperties": False,
            "required": ["path"],
            "properties": {
                "path": {"type": "string", "maxLength": 1024},
                "ranges": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["start_line", "end_line"],
                    "properties": {"start_line": {"type": "integer", "minimum": 1},
                                   "end_line": {"type": "integer", "minimum": 1}}}},
                "lines": {"type": "string", "maxLength": 512},
            }}},
        "mode": {"type": "string", "enum": ["full", "slices", "codemap_only"]},
        "view": {"type": "string", "enum": ["summary", "files", "content",
                                           "codemaps"]},
        "expected_revision": {"type": "integer", "minimum": 0},
        "strict": {"type": "boolean"},
    },
}
_PARAMS_CODEMAP = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "paths": {"type": "array", "maxItems": 128,
                  "items": {"type": "string", "maxLength": 1024}},
        "use_selection": {"type": "boolean"},
        "include_edges": {"type": "boolean"},
        "max_symbols": {"type": "integer", "minimum": 1, "maximum": 5000},
    },
}
_PARAMS_CONTEXT = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "include": {"type": "array", "maxItems": 8, "items": {
            "type": "string",
            "enum": ["prompt", "selection", "code", "tree", "files",
                     "tokens", "cognition", "data"]}},
        "max_tokens": {"type": "integer", "minimum": 1, "maximum": 60000},
        "context_id": {"type": "string", "maxLength": 80},
    },
}
_OUTPUT = {
    "type": "object",
    "additionalProperties": False,
    "required": ["text", "truncated", "spill_path"],
    "properties": {"text": {"type": "string"},
                   "truncated": {"type": "boolean"},
                   "spill_path": {"type": "string", "maxLength": 128}},
}
_LIMITS = {"timeout_ms": 20000, "max_args_bytes": 65536,
           "max_value_bytes": 40960, "max_content_bytes": 41984,
           "max_meta_bytes": 4096}
_ANNOTATIONS = {"read_only": False, "destructive": False,
                "idempotent": True, "open_world": False}
_READ = {"read_only": True, "destructive": False,
         "idempotent": True, "open_world": False}

TOOL_SPECS = ({'key': 'manage_selection',
  'description': 'Get/add/remove/set/clear/preview the scope file selection. Exclusive state '
                 'mutation.',
  'parameters': {'type': 'object',
                 'additionalProperties': False,
                 'properties': {'op': {'type': 'string',
                                       'enum': ['get',
                                                'add',
                                                'remove',
                                                'set',
                                                'clear',
                                                'preview',
                                                'promote',
                                                'demote']},
                                'paths': {'type': 'array',
                                          'maxItems': 128,
                                          'items': {'type': 'string', 'maxLength': 1024}},
                                'slices': {'type': 'array',
                                           'maxItems': 128,
                                           'items': {'type': 'object',
                                                     'additionalProperties': False,
                                                     'required': ['path'],
                                                     'properties': {'path': {'type': 'string',
                                                                             'maxLength': 1024},
                                                                    'ranges': {'type': 'array',
                                                                               'items': {'type': 'object',
                                                                                         'additionalProperties': False,
                                                                                         'required': ['start_line',
                                                                                                      'end_line'],
                                                                                         'properties': {'start_line': {'type': 'integer',
                                                                                                                       'minimum': 1},
                                                                                                        'end_line': {'type': 'integer',
                                                                                                                     'minimum': 1}}}},
                                                                    'lines': {'type': 'string',
                                                                              'maxLength': 512}}}},
                                'mode': {'type': 'string',
                                         'enum': ['full', 'slices', 'codemap_only']},
                                'view': {'type': 'string',
                                         'enum': ['summary', 'files', 'content', 'codemaps']},
                                'expected_revision': {'type': 'integer', 'minimum': 0},
                                'strict': {'type': 'boolean'}}},
  'output_schema': {'type': 'object',
                    'additionalProperties': False,
                    'required': ['text', 'truncated', 'spill_path'],
                    'properties': {'text': {'type': 'string'},
                                   'truncated': {'type': 'boolean'},
                                   'spill_path': {'type': 'string', 'maxLength': 128}}},
  'timeout_ms': 15000,
  'limits': {'timeout_ms': 20000,
             'max_args_bytes': 65536,
             'max_value_bytes': 40960,
             'max_content_bytes': 41984,
             'max_meta_bytes': 4096},
  'concurrency': 'exclusive',
  'replay_class': 'mutating',
  'annotations': {'read_only': False,
                  'destructive': False,
                  'idempotent': True,
                  'open_world': False}},
 {'key': 'get_code_structure',
  'description': 'Codemap (symbols/signatures/edges) for the selection or explicit paths. '
                 'Read-only.',
  'parameters': {'type': 'object',
                 'additionalProperties': False,
                 'properties': {'paths': {'type': 'array',
                                          'maxItems': 128,
                                          'items': {'type': 'string', 'maxLength': 1024}},
                                'use_selection': {'type': 'boolean'},
                                'include_edges': {'type': 'boolean'},
                                'max_symbols': {'type': 'integer', 'minimum': 1, 'maximum': 5000}}},
  'output_schema': {'type': 'object',
                    'additionalProperties': False,
                    'required': ['text', 'truncated', 'spill_path'],
                    'properties': {'text': {'type': 'string'},
                                   'truncated': {'type': 'boolean'},
                                   'spill_path': {'type': 'string', 'maxLength': 128}}},
  'timeout_ms': 20000,
  'limits': {'timeout_ms': 20000,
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
 {'key': 'workspace_context',
  'description': 'Render selection/codemap/tokens/cognition for the model. Read-only.',
  'parameters': {'type': 'object',
                 'additionalProperties': False,
                 'properties': {'include': {'type': 'array',
                                            'maxItems': 7,
                                            'items': {'type': 'string',
                                                      'enum': ['prompt',
                                                               'selection',
                                                               'code',
                                                               'tree',
                                                               'files',
                                                               'tokens',
                                                               'cognition',
                                                               'data']}},
                                'max_tokens': {'type': 'integer', 'minimum': 1, 'maximum': 60000},
                                'context_id': {'type': 'string', 'maxLength': 80}}},
  'output_schema': {'type': 'object',
                    'additionalProperties': False,
                    'required': ['text', 'truncated', 'spill_path'],
                    'properties': {'text': {'type': 'string'},
                                   'truncated': {'type': 'boolean'},
                                   'spill_path': {'type': 'string', 'maxLength': 128}}},
  'timeout_ms': 20000,
  'limits': {'timeout_ms': 20000,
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
_MAX_TEXT_BYTES = 40000
_MAX_FILE_BYTES = 1048576
_MAX_TOTAL_BYTES = 4194304
_MAX_ENTRIES = 128


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(code)


def _install_import_path() -> None:
    root = Path(__file__).resolve().parents[3]
    source = root / "cogcode" / "src"
    for item in (str(root / "cogcode"), str(source)):
        if item not in sys.path:
            sys.path.insert(0, item)


def _workspace() -> Path:
    value = os.environ.get("V24_WORKSPACE_ROOT")
    if not isinstance(value, str) or not value:
        raise ToolError("workspace_unavailable", "workspace root is unavailable")
    path = Path(value)
    if not path.is_absolute() or not path.is_dir() or path.is_symlink():
        raise ToolError("workspace_unavailable", "workspace root is unavailable")
    return path


def _context_root() -> Path:
    value = os.environ.get("V24_CONTEXT_ROOT")
    if not isinstance(value, str) or not value:
        raise ToolError("context_unavailable", "context root is unavailable")
    path = Path(value)
    if not path.is_absolute() or path.is_symlink():
        raise ToolError("context_unavailable", "context root is unavailable")
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError as exc:
        raise ToolError("context_unavailable", "context root could not be created") from exc
    if not path.is_dir() or path.lstat().st_mode & 0o077:
        raise ToolError("context_unavailable", "context root is not private")
    return path


def _atomic_json(path: Path, value) -> None:
    fd, temporary = tempfile.mkstemp(prefix=".ctx-", dir=str(path.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        raise ToolError("context_corrupt", "context file is invalid") from None


def _safe_file(root: Path, relative: object) -> Path:
    if not isinstance(relative, str) or not relative or "\x00" in relative:
        raise ToolError("invalid_arguments", "path is invalid")
    if relative.startswith("/") or "\\" in relative:
        raise ToolError("invalid_arguments", "path must be relative POSIX")
    parts = relative.split("/")
    if any(part in ("", ".", "..") or ".git" in part for part in parts):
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
    if current.stat().st_size > _MAX_FILE_BYTES:
        raise ToolError("invalid_arguments", "file is larger than 1 MiB")
    return current


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _entry(root: Path, path: str, mode: str, ranges) -> dict:
    _install_import_path()
    from cogcode.context.model import LineRange, SelectionEntry
    target = _safe_file(root, path)
    raw = target.read_bytes()
    parsed = []
    for item in ranges or []:
        if isinstance(item, dict):
            parsed.append(LineRange(int(item["start_line"]), int(item["end_line"])))
        else:
            parsed.append(item)
    try:
        entry = SelectionEntry(path=path, mode=mode, ranges=tuple(parsed),
                               reason="tool selection", blob_sha256=_sha(raw))
    except Exception as exc:  # noqa: BLE001
        raise ToolError("invalid_arguments", str(exc)) from None
    return entry.to_dict()


def _ranges_from(spec: dict):
    if spec.get("ranges"):
        return [dict(item) for item in spec["ranges"]]
    if spec.get("lines"):
        result = []
        for piece in str(spec["lines"]).split(","):
            piece = piece.strip()
            if not piece:
                continue
            if "-" in piece:
                start, end = piece.split("-", 1)
            else:
                start = end = piece
            result.append({"start_line": int(start), "end_line": int(end)})
        return result
    return []


def _load_selection(root: Path):
    _install_import_path()
    from cogcode.context.model import Selection
    raw = _read_json(root / "selection.json")
    if raw is None:
        return Selection(revision=1, entries=())
    try:
        return Selection.from_dict(raw)
    except Exception as exc:  # noqa: BLE001
        raise ToolError("context_corrupt", str(exc)) from None


def _workspace_digest(root: Path, selection) -> str:
    import hashlib as _h
    entries = []
    for entry in selection.entries:
        target = _safe_file(root, entry.path)
        raw = target.read_bytes()
        entries.append({"path": entry.path, "blob_sha256": _sha(raw)})
    return _h.sha256(json.dumps(entries, sort_keys=True,
                                separators=(",", ":")).encode()).hexdigest()


def _empty_digest() -> str:
    return hashlib.sha256(b"{}").hexdigest()


def _summary(root: Path, selection, view: str) -> dict:
    files = []
    tokens = 0
    for entry in selection.entries:
        try:
            target = _safe_file(root, entry.path)
            raw = target.read_bytes()
            size = len(raw)
            tokens += max(1, size // 4)
            files.append({**entry.to_dict(), "bytes": size,
                          "blob_sha256": _sha(raw)})
        except ToolError as exc:
            files.append({**entry.to_dict(), "error": exc.code})
    payload = {
        "revision": selection.revision,
        "digest": selection.digest,
        "entries": files,
        "entry_count": len(files),
        "token_estimate": tokens,
    }
    if view == "files":
        payload["files"] = [entry["path"] for entry in files]
    if view == "content":
        content = {}
        for entry in selection.entries:
            try:
                target = _safe_file(root, entry.path)
                raw = target.read_bytes().decode("utf-8")
                if entry.mode == "slices":
                    lines = raw.splitlines()
                    chunks = []
                    for item in entry.ranges:
                        chunks.extend(lines[item.start_line - 1:item.end_line])
                    raw = "\n".join(chunks)
                content[entry.path] = raw[:8000]
            except (ToolError, UnicodeDecodeError):
                content[entry.path] = ""
        payload["content"] = content
    if view == "codemaps":
        payload["codemaps"] = {entry.path: entry.mode
                               for entry in selection.entries}
    return payload


def _commit_selection(root: Path, selection, expected_revision) -> None:
    _atomic_json(root / "selection.json", selection.to_dict())


def _next_selection(current, entries):
    _install_import_path()
    from cogcode.context.model import Selection, SelectionEntry
    parsed = [SelectionEntry.from_dict(item) if isinstance(item, dict) else item
              for item in entries]
    return Selection(revision=current.revision + 1, entries=tuple(parsed))


def manage_selection(args) -> dict:
    _args(args, ("op", "paths", "slices", "mode", "view",
                 "expected_revision", "strict"))
    op = args.get("op", "get")
    if op not in ("get", "add", "remove", "set", "clear", "preview",
                  "promote", "demote"):
        raise ToolError("invalid_arguments", "unsupported op")
    root = _workspace()
    ctx = _context_root()
    selection = _load_selection(ctx)
    expected = args.get("expected_revision")
    had_selection = (ctx / "selection.json").exists()
    if op == "get":
        return _value(_summary(root, selection, args.get("view", "summary")))
    if expected is not None and expected != selection.revision:
        if not had_selection and expected == 0:
            pass  # an empty scope's first mutation may cite revision 0
        else:
            raise ToolError("context_conflict", "selection revision moved")
    mode = args.get("mode", "full")
    if mode not in ("full", "slices", "codemap_only"):
        raise ToolError("invalid_arguments", "invalid mode")
    paths = args.get("paths") or []
    slices = args.get("slices") or []
    if not isinstance(paths, list) or not isinstance(slices, list):
        raise ToolError("invalid_arguments", "paths/slices must be arrays")
    by_path = {entry.path: entry.to_dict() for entry in selection.entries}
    if op in ("add", "preview"):
        for path in paths:
            by_path[path] = _entry(root, path, mode, [])
        for spec in slices:
            if not isinstance(spec, dict) or "path" not in spec:
                raise ToolError("invalid_arguments", "slice entry is invalid")
            by_path[spec["path"]] = _entry(
                root, spec["path"], "slices", _ranges_from(spec))
    elif op == "remove":
        for path in paths:
            by_path.pop(path, None)
    elif op == "set":
        by_path = {}
        for path in paths:
            by_path[path] = _entry(root, path, mode, [])
        for spec in slices:
            if not isinstance(spec, dict) or "path" not in spec:
                raise ToolError("invalid_arguments", "slice entry is invalid")
            by_path[spec["path"]] = _entry(
                root, spec["path"], "slices", _ranges_from(spec))
    elif op == "clear":
        by_path = {}
    elif op in ("promote", "demote"):
        target = "full" if op == "promote" else "codemap_only"
        for path in paths:
            existing = by_path.get(path)
            if existing is None:
                continue
            existing = dict(existing)
            existing["mode"] = target
            existing["ranges"] = []
            by_path[path] = _entry(root, path, target, [])
    try:
        new_selection = _next_selection(selection, list(by_path.values()))
    except Exception as exc:  # noqa: BLE001
        raise ToolError("invalid_arguments", str(exc)) from None
    if op == "preview":
        return _value(_summary(root, new_selection, args.get("view", "summary")))
    _commit_selection(ctx, new_selection, expected)
    return _value(_summary(root, new_selection, args.get("view", "summary")))


def _selection_for_paths(root: Path, selection, paths):
    _install_import_path()
    from cogcode.context.model import Selection, SelectionEntry
    if not paths:
        return selection
    entries = []
    for path in paths:
        entries.append(SelectionEntry.from_dict(_entry(root, path, "full", [])))
    return Selection(revision=selection.revision, entries=tuple(entries))


def get_code_structure(args) -> dict:
    _args(args, ("paths", "use_selection", "include_edges", "max_symbols"))
    _install_import_path()
    from cogcode.context.codemap import build_codemap
    root = _workspace()
    ctx = _context_root()
    selection = _load_selection(ctx)
    paths = args.get("paths") or []
    if paths:
        if not isinstance(paths, list):
            raise ToolError("invalid_arguments", "paths must be an array")
        selection = _selection_for_paths(root, selection, paths)
    elif not selection.entries:
        raise ToolError("selection_empty", "selection is empty")
    try:
        codemap = build_codemap(root, selection)
    except Exception as exc:  # noqa: BLE001
        raise ToolError("codemap_failed", str(exc)) from None
    max_symbols = args.get("max_symbols", 500)
    symbols = codemap.symbols[:max_symbols]
    edges = codemap.edges if args.get("include_edges", True) else ()
    payload = {
        "selection_digest": selection.digest,
        "codemap_digest": codemap.digest,
        "files": list(codemap.files),
        "symbols": [item.to_dict() for item in symbols],
        "edges": [item.to_dict() for item in edges],
        "diagnostics": list(codemap.diagnostics),
        "unresolved": list(codemap.unresolved),
        "truncated": len(codemap.symbols) > max_symbols,
    }
    # The rendered context can reuse this projection without rebuilding.
    _atomic_json(ctx / "codemap.json",
                 {"selection_digest": selection.digest,
                  "codemap": payload})
    return _value(payload)


def _load_codemap(ctx: Path, selection) -> dict | None:
    raw = _read_json(ctx / "codemap.json")
    if not isinstance(raw, dict):
        return None
    if raw.get("selection_digest") != selection.digest:
        return None
    codemap = raw.get("codemap")
    return codemap if isinstance(codemap, dict) else None


def _load_cards(ctx: Path):
    _install_import_path()
    from cogcode.context.model import CognitionCard
    raw = _read_json(ctx / "cognition.json")
    if isinstance(raw, dict):
        raw = raw.get("cards", [])
    if not isinstance(raw, list):
        return []
    cards = []
    for item in raw:
        if isinstance(item, dict):
            try:
                cards.append(CognitionCard(**item))
            except Exception:
                continue
    return cards


def _load_datasets(ctx: Path):
    raw = _read_json(ctx / "datasets.json")
    if isinstance(raw, dict):
        raw = raw.get("datasets", [])
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict)]


def workspace_context(args) -> dict:
    _args(args, ("include", "max_tokens", "context_id"))
    root = _workspace()
    ctx = _context_root()
    selection = _load_selection(ctx)
    include = args.get("include") or ["prompt", "selection", "tokens"]
    if not isinstance(include, list):
        raise ToolError("invalid_arguments", "include must be an array")
    include = [item for item in include if item in
               ("prompt", "selection", "code", "tree", "files", "tokens",
                "cognition", "data")]
    codemap = _load_codemap(ctx, selection)
    if codemap is None and ("code" in include or "prompt" in include):
        try:
            codemap = json.loads(get_code_structure({"include_edges": True})["value"]["text"])
        except ToolError:
            codemap = None
    summary = _summary(root, selection, "summary")
    parts = []
    cards = _load_cards(ctx)
    omitted = []
    datasets = _load_datasets(ctx)
    if "data" in include and datasets:
        parts.append("## Datasets\n" + json.dumps(datasets, ensure_ascii=False,
                                                  sort_keys=True))
    if "cognition" in include and cards:
        from cogcode.context.cognition import rank_cards, render_cards
        selected, omitted = rank_cards(
            cards, paths=[entry.path for entry in selection.entries],
            token_budget=max(1, int(args.get("max_tokens", 6000)) // 2))
        parts.append(render_cards(selected))
    if "selection" in include:
        parts.append("## Selection\n" + json.dumps(summary["entries"], ensure_ascii=False))
    if "code" in include and isinstance(codemap, dict):
        parts.append("## Codemap\n" + json.dumps(
            {"symbols": codemap.get("symbols", [])[:200],
             "edges": codemap.get("edges", [])[:200],
             "diagnostics": codemap.get("diagnostics", [])},
            ensure_ascii=False))
    if "tree" in include:
        parts.append("## Files\n" + "\n".join(
            entry["path"] for entry in summary["entries"]))
    if "files" in include:
        content = _summary(root, selection, "content").get("content", {})
        parts.append("## Content\n" + json.dumps(content, ensure_ascii=False))
    prompt = "\n\n".join(parts) if parts else ""
    if "prompt" in include:
        prompt = "## Workspace context\n" + prompt
    tokens = max(1, len(prompt.encode("utf-8")) // 4)
    context_id = hashlib.sha256(json.dumps(
        {"selection": selection.digest,
         "codemap": (codemap or {}).get("codemap_digest"),
         "cognition": [card.to_dict() for card in cards],
         "data": datasets},
        sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    payload = {
        "context_id": context_id,
        "revision": selection.revision,
        "selection_digest": selection.digest,
        "codemap_digest": (codemap or {}).get("codemap_digest"),
        "stale": any("error" in entry for entry in summary["entries"]),
        "included": include,
        "omitted": omitted,
        "cognition": [card.to_dict() for card in cards],
        "data": datasets,
        "data_digest": hashlib.sha256(json.dumps(
            datasets, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        if datasets else None,
        "token_estimate": tokens,
        "prompt": prompt,
        "selection": summary,
        "code": codemap,
        "tokens": {"estimate": tokens, "budget": args.get("max_tokens", 6000)},
    }
    return _value(payload)


_HANDLERS = {"manage_selection": manage_selection,
             "get_code_structure": get_code_structure,
             "workspace_context": workspace_context}


def _canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _value(payload: dict) -> dict:
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
    if len(text.encode("utf-8")) > _MAX_TEXT_BYTES:
        raise ToolError("output_too_large", "context output exceeds the budget")
    return {"value": {"text": text, "truncated": False, "spill_path": ""}}


def _args(args, allowed, required=()):
    if type(args) is not dict:
        raise ToolError("invalid_arguments", "arguments must be an object")
    if set(args) - set(allowed):
        raise ToolError("invalid_arguments", "unknown arguments")
    if any(key not in args for key in required):
        raise ToolError("invalid_arguments", "missing required arguments")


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
        if len(_canonical(frame["args"])) > spec["limits"]["max_args_bytes"]:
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
