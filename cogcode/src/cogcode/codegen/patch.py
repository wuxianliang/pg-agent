"""Strict unified-diff parsing and deterministic patch application.

Blueprint §4.3 / §7.2: a code candidate is a unified diff plus a set of
``ExpectedFile`` preimage/postimage hashes and a write scope.  Application is
*never* done in place: the base snapshot is materialized byte-for-byte in a
fresh temporary directory outside the repository, every expected preimage is
verified, ``git apply`` runs with a fixed argv and a stripped environment, and
the resulting tree is scanned again before postimages are verified.

Design decisions frozen here:

* a patch file is rendered from the validated parse result with canonical
  ``a/``/``b/`` headers before ``git apply`` runs, so unprefixed unified diffs
  and prefixed Git diffs have identical, deterministic semantics;
* ``write_scope`` entries without glob characters are files *or* directory
  subtrees.  A glob containing ``/`` is matched per path segment with
  ``fnmatchcase``, where ``**`` matches zero or more whole directories; a glob
  without ``/`` is matched against the whole relative path with ``fnmatch``, so
  ``*.py`` and ``*`` authorize files at any directory depth;
* renames, copies, mode changes, binary diffs and submodules are rejected
  rather than translated; express a rename as delete + add;
* ``before``/``after`` in :class:`ApplyResult` contain lower-case SHA-256 for
  every managed file (an absent key means the file did not exist); ``content``
  contains the complete post-application byte tree.

Error mapping: malformed or unsupported diffs are ``PATCH_INVALID``; unsafe
paths are ``INVALID_PATH``; write-scope and sensitive-approval violations are
``UNAUTHORIZED``; a stale base is the stopped code
``SOURCE_PREIMAGE_MISMATCH``; a post-apply mismatch is ``PATCH_INVALID``.
"""
from __future__ import annotations

import fnmatch
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from ..domain.canonical import sha256_bytes
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import validate_relative_path
from ..executors.patch_exec import (
    materialize_tree,
    run_git_apply,
    scan_tree,
    stderr_tail,
)

__all__ = [
    "ApplyResult",
    "DiffFile",
    "ExpectedFile",
    "PatchLimits",
    "SENSITIVE_PATTERNS",
    "apply_patch",
    "is_sensitive_path",
    "parse_unified_diff",
    "sha256_hex",
]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_INDEX_LINE = re.compile(r"^index ([0-9a-f]+)\.\.([0-9a-f]+)(?: ([0-7]{6}))?$")
_HUNK_HEADER = re.compile(
    r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: (.*))?$"
)
_NO_NEWLINE = "\\ No newline at end of file"
_PATCH_FILE_NAME: Final[str] = "patch.diff"
_GLOB_CHARS: Final[frozenset[str]] = frozenset("*?[")

#: Conservative sensitive-path patterns (blueprint §7.2).  Matching is
#: case-insensitive and applies at any directory depth.
SENSITIVE_PATTERNS: Final[tuple[str, ...]] = (
    "conftest.py",
    "pytest.ini",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
    "requirements*.txt",
    "uv.lock",
    "poetry.lock",
    "Pipfile*",
    ".github/**",
    "Dockerfile*",
    "docker-compose*",
    "*.pem",
    "*.key",
    ".env*",
    "Makefile",
)

_SENSITIVE_NAMES = frozenset({
    "conftest.py",
    "pytest.ini",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
    "uv.lock",
    "poetry.lock",
})


def sha256_hex(data: bytes) -> str:
    """Lower-case SHA-256 helper shared with the canonical domain module."""
    return sha256_bytes(data)


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------


def _safe_repo_path(value: object, *, path: str = "$.path") -> str:
    """Validate a patch path and apply the executor's stricter text rules."""
    if not isinstance(value, str):
        raise CogcodeError(ErrorCode.INVALID_PATH, "path must be a string",
                           path=path)
    try:
        result = validate_relative_path(value, path=path)
        result.encode("utf-8")
    except UnicodeEncodeError:
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "path is not valid UTF-8", path=path) from None
    except ValueError as exc:
        raise CogcodeError(ErrorCode.INVALID_PATH, str(exc),
                           path=path) from None
    if any(part.lower() == ".git" for part in result.split("/")):
        # The domain validator only catches lowercase ``.git``; reject the
        # case variants too because the development host uses a
        # case-insensitive filesystem.
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "path traverses .git metadata", path=path)
    if result != result.strip():
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "path has surrounding whitespace", path=path)
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in result):
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "path contains control characters", path=path)
    if '"' in result:
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "quoted paths are not supported", path=path)
    return result


def _hash_or_none(value: object, *, path: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _HEX64.fullmatch(value):
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "expected lower-case sha256 hex", path=path)
    return value


@dataclass(frozen=True)
class ExpectedFile:
    """One path the candidate promises to touch.

    Added files carry ``old_blob_sha256=None``; deleted files carry
    ``new_blob_sha256=None``.  A file cannot be both.
    """

    path: str
    old_blob_sha256: str | None
    new_blob_sha256: str | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "path",
            _safe_repo_path(self.path, path="$.expected_files.path"),
        )
        if self.path == _PATCH_FILE_NAME:
            raise CogcodeError(ErrorCode.INVALID_PATH,
                               "path is reserved by the executor",
                               path="$.expected_files.path")
        object.__setattr__(
            self, "old_blob_sha256",
            _hash_or_none(self.old_blob_sha256,
                          path="$.expected_files.old_blob_sha256"),
        )
        object.__setattr__(
            self, "new_blob_sha256",
            _hash_or_none(self.new_blob_sha256,
                          path="$.expected_files.new_blob_sha256"),
        )
        if self.old_blob_sha256 is None and self.new_blob_sha256 is None:
            raise CogcodeError(
                ErrorCode.INVALID_CANDIDATE,
                "an expected file cannot be both added and deleted",
                path="$.expected_files",
            )


@dataclass(frozen=True)
class DiffFile:
    """Strictly parsed representation of one file section.

    ``is_binary``/``is_mode_change`` exist for the wire shape, but the strict
    parser rejects such patches, so parsed values are always ``False``.
    """

    path: str
    old_path: str | None
    is_new: bool
    is_delete: bool
    is_binary: bool
    is_mode_change: bool
    hunks: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "path",
                           _safe_repo_path(self.path, path="$.files.path"))
        if self.old_path is not None:
            object.__setattr__(
                self, "old_path",
                _safe_repo_path(self.old_path, path="$.files.old_path"),
            )
        for name in ("is_new", "is_delete", "is_binary", "is_mode_change"):
            if not isinstance(getattr(self, name), bool):
                raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                                   f"{name} must be a boolean",
                                   path=f"$.files.{name}")
        if self.is_new and self.is_delete:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "a file cannot be both added and deleted",
                               path="$.files")
        if self.is_new:
            if self.old_path is not None:
                raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                                   "added file must not carry an old path",
                                   path="$.files.old_path")
        elif self.old_path is None:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "non-added file must carry an old path",
                               path="$.files.old_path")
        elif self.old_path != self.path:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "renames must be expressed as delete + add",
                               path="$.files.old_path")
        if not isinstance(self.hunks, tuple) or not self.hunks:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "file section must contain at least one hunk",
                               path="$.files.hunks")
        for hunk in self.hunks:
            if not isinstance(hunk, str) or not hunk.endswith("\n"):
                raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                                   "hunk text must end with a newline",
                                   path="$.files.hunks")


@dataclass(frozen=True)
class PatchLimits:
    max_files: int = 64
    max_patch_bytes: int = 1_000_000
    max_path_bytes: int = 1024

    def __post_init__(self) -> None:
        for name in ("max_files", "max_patch_bytes", "max_path_bytes"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")


@dataclass(frozen=True)
class ApplyResult:
    """Verified result of applying a patch to an in-memory base tree."""

    touched: tuple[str, ...]
    before: dict[str, str]
    after: dict[str, str]
    content: dict[str, bytes]


# ---------------------------------------------------------------------------
# Sensitive scope
# ---------------------------------------------------------------------------


def is_sensitive_path(path: str) -> bool:
    """Return whether ``path`` is in the blueprint's sensitive scope.

    Invalid paths fail closed (return ``True``): a path the executor cannot
    validate must never be treated as ordinary code.
    """
    if not isinstance(path, str):
        return True
    try:
        value = validate_relative_path(path)
        value.encode("utf-8")
    except ValueError:
        return True
    parts = value.lower().split("/")
    base = parts[-1]
    if ".github" in parts:
        return True
    if base in _SENSITIVE_NAMES:
        return True
    if base == "makefile" or base == "gnumakefile" or base.startswith("makefile."):
        return True
    if fnmatch.fnmatchcase(base, "requirements*.txt"):
        return True
    if base.startswith("pipfile"):
        return True
    if base.startswith("dockerfile"):
        return True
    if base.startswith("docker-compose"):
        return True
    if base.endswith((".pem", ".key")):
        return True
    if base.startswith(".env"):
        return True
    return False


def _sensitive_approval(touched: Sequence[str],
                        approval: str | None) -> None:
    sensitive = sorted(path for path in touched if is_sensitive_path(path))
    if not sensitive:
        return
    if not isinstance(approval, str) or not approval.strip():
        raise CogcodeError(
            ErrorCode.UNAUTHORIZED,
            "sensitive path requires sensitive_change_approval_id",
            path="$.sensitive_change_approval_id",
            details={"paths": sensitive},
        )


# ---------------------------------------------------------------------------
# Diff parsing
# ---------------------------------------------------------------------------


def _patch_error(message: str, *, path: str = "$.patch_text") -> CogcodeError:
    return CogcodeError(ErrorCode.PATCH_INVALID, message, path=path)


def _validate_patch_text(text: object) -> str:
    if not isinstance(text, str):
        raise _patch_error("patch text must be a string")
    if not text:
        raise _patch_error("empty patch")
    if "\x00" in text:
        raise _patch_error("NUL byte in patch")
    if "\r" in text:
        raise _patch_error("CR/CRLF patch text is not supported")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise _patch_error("patch is not valid UTF-8") from None
    return text


def _patch_lines(text: str) -> list[str]:
    """Split on LF only, keeping line endings; normalize a final LF."""
    normalized = text if text.endswith("\n") else text + "\n"
    return [part + "\n" for part in normalized[:-1].split("\n")]


def _line_text(line: str) -> str:
    return line[:-1] if line.endswith("\n") else line


def _parse_git_header(line: str) -> str:
    """Parse ``diff --git a/P b/P`` and return the single target path."""
    rest = _line_text(line)[len("diff --git "):]
    if '"' in rest:
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "quoted paths are not supported",
                           path="$.patch_text")
    if not rest.startswith("a/"):
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "diff --git must use a/ and b/ prefixes",
                           path="$.patch_text")
    candidates: list[str] = []
    start = 0
    while True:
        split = rest.find(" b/", start)
        if split < 0:
            break
        old = rest[2:split]
        new = rest[split + 3:]
        if old == new and old:
            candidates.append(old)
        start = split + 1
    if len(candidates) != 1:
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "diff --git paths must be identical and unambiguous",
                           path="$.patch_text")
    return _safe_repo_path(candidates[0], path="$.patch_text.diff_git")


def _parse_file_header(line: str, marker: str, prefix: str) -> str | None:
    """Parse ``---``/``+++``; strip exactly one ``a/`` or ``b/`` prefix."""
    rest = _line_text(line)[len(marker):]
    if "\t" in rest:
        rest = rest.split("\t", 1)[0]
    if rest == "/dev/null":
        return None
    if rest.startswith('"') or rest.endswith('"') or '"' in rest:
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "quoted paths are not supported",
                           path="$.patch_text")
    if rest.startswith(prefix):
        rest = rest[len(prefix):]
    return _safe_repo_path(rest, path=f"$.patch_text.{marker.strip()}")


def _is_no_newline_marker(line: str) -> bool:
    return line == _NO_NEWLINE


def _parse_hunk(lines: list[str], index: int) -> tuple[str, int]:
    header = _line_text(lines[index])
    match = _HUNK_HEADER.fullmatch(header)
    if match is None:
        raise _patch_error("malformed hunk header", path="$.patch_text.hunks")
    old_start = int(match.group(1))
    old_count = 1 if match.group(2) is None else int(match.group(2))
    new_start = int(match.group(3))
    new_count = 1 if match.group(4) is None else int(match.group(4))
    if old_count and old_start < 1:
        raise _patch_error("hunk old start must be >= 1 unless empty",
                           path="$.patch_text.hunks")
    if new_count and new_start < 1:
        raise _patch_error("hunk new start must be >= 1 unless empty",
                           path="$.patch_text.hunks")
    if old_start == 0 and old_count != 0:
        raise _patch_error("hunk old start 0 requires count 0",
                           path="$.patch_text.hunks")
    if new_start == 0 and new_count != 0:
        raise _patch_error("hunk new start 0 requires count 0",
                           path="$.patch_text.hunks")

    hunk_lines = [lines[index]]
    index += 1
    seen_old = 0
    seen_new = 0
    while seen_old < old_count or seen_new < new_count:
        if index >= len(lines):
            raise _patch_error("hunk body is shorter than its header")
        line = _line_text(lines[index])
        if not line:
            raise _patch_error("empty hunk body line")
        prefix = line[0]
        if prefix not in " +-":
            raise _patch_error(f"unexpected hunk line prefix: {prefix!r}")
        if prefix == " ":
            seen_old += 1
            seen_new += 1
        elif prefix == "-":
            seen_old += 1
        else:
            seen_new += 1
        if seen_old > old_count or seen_new > new_count:
            raise _patch_error("hunk body exceeds header counts")
        payload = line[1:]
        if payload.startswith("Subproject commit"):
            raise _patch_error("submodule changes are not supported")
        hunk_lines.append(lines[index])
        index += 1
        if index < len(lines) and _is_no_newline_marker(_line_text(lines[index])):
            hunk_lines.append(lines[index])
            index += 1
            if (index < len(lines)
                    and _is_no_newline_marker(_line_text(lines[index]))):
                raise _patch_error("duplicate no-newline marker")
    return "".join(hunk_lines), index


_MODE_ONLY_HEADERS: Final[tuple[str, ...]] = (
    "old mode ",
    "new mode ",
    "similarity index ",
    "dissimilarity index ",
    "rename from ",
    "rename to ",
    "copy from ",
    "copy to ",
)


def _parse_section(lines: list[str], index: int,
                   git_header: str | None) -> tuple[DiffFile, int]:
    git_path: str | None = None
    if git_header is not None:
        git_path = _parse_git_header(git_header)

    new_file_mode = False
    deleted_file_mode = False
    while index < len(lines):
        line = _line_text(lines[index])
        if line.startswith("index "):
            match = _INDEX_LINE.fullmatch(line)
            if match is None:
                raise _patch_error("malformed index header")
            if match.group(3) is not None and match.group(3) != "100644":
                raise _patch_error("file mode changes are not supported")
            index += 1
            continue
        if line.startswith("new file mode "):
            mode = line[len("new file mode "):]
            if mode != "100644":
                raise _patch_error("only regular non-executable files are allowed")
            if new_file_mode:
                raise _patch_error("duplicate new file mode header")
            new_file_mode = True
            index += 1
            continue
        if line.startswith("deleted file mode "):
            mode = line[len("deleted file mode "):]
            if mode != "100644":
                raise _patch_error("only regular non-executable files are allowed")
            if deleted_file_mode:
                raise _patch_error("duplicate deleted file mode header")
            deleted_file_mode = True
            index += 1
            continue
        if line.startswith(_MODE_ONLY_HEADERS) or line in {"old mode", "new mode"}:
            raise _patch_error("mode changes and rename/copy headers are not "
                               "supported")
        if line.startswith("GIT binary patch") or line.startswith("Binary files "):
            raise _patch_error("binary patches are not supported")
        break

    if index + 1 >= len(lines):
        raise _patch_error("missing ---/+++ file headers")
    if not lines[index].startswith("--- "):
        raise _patch_error("missing --- file header")
    old_path = _parse_file_header(lines[index], "--- ", "a/")
    if not lines[index + 1].startswith("+++ "):
        raise _patch_error("missing +++ file header")
    new_path = _parse_file_header(lines[index + 1], "+++ ", "b/")
    index += 2

    if old_path is None and new_path is None:
        raise _patch_error("both --- and +++ cannot be /dev/null")
    if old_path is not None and new_path is not None and old_path != new_path:
        raise _patch_error("renames must be expressed as delete + add")
    path = new_path if new_path is not None else old_path
    assert path is not None
    if git_path is not None and git_path != path:
        raise CogcodeError(ErrorCode.INVALID_PATH,
                           "diff --git and ---/+++ paths disagree",
                           path="$.patch_text")

    is_new = old_path is None
    is_delete = new_path is None
    if new_file_mode and not is_new:
        raise _patch_error("new file mode without /dev/null old path")
    if deleted_file_mode and not is_delete:
        raise _patch_error("deleted file mode without /dev/null new path")

    hunks: list[str] = []
    while index < len(lines) and _line_text(lines[index]).startswith("@@"):
        hunk, index = _parse_hunk(lines, index)
        hunks.append(hunk)
    if not hunks:
        raise _patch_error("file section must contain at least one hunk")

    return DiffFile(
        path=path,
        old_path=old_path,
        is_new=is_new,
        is_delete=is_delete,
        is_binary=False,
        is_mode_change=False,
        hunks=tuple(hunks),
    ), index


def parse_unified_diff(text: str) -> list[DiffFile]:
    """Strictly parse a unified diff into :class:`DiffFile` sections.

    The parser rejects binary patches, mode changes, submodules, renames,
    duplicates, unsafe paths and hunk line-count mismatches.  ``diff --git``
    and ``index``/``new file mode``/``deleted file mode`` metadata are
    optional (regular-file modes only).  ``\\ No newline at end of file`` is
    accepted immediately after the line it annotates.
    """
    text = _validate_patch_text(text)
    lines = _patch_lines(text)
    files: list[DiffFile] = []
    seen: set[str] = set()
    index = 0
    while index < len(lines):
        line = _line_text(lines[index])
        if line.startswith("diff --git "):
            section, index = _parse_section(lines, index + 1, line)
        elif line.startswith("--- "):
            section, index = _parse_section(lines, index, None)
        else:
            raise _patch_error(
                f"unexpected line outside a file section: {line[:80]!r}"
            )
        if section.path in seen:
            raise _patch_error("duplicate target path",
                               path="$.patch_text.duplicate")
        seen.add(section.path)
        files.append(section)
    if not files:
        raise _patch_error("patch contains no file sections")
    return files


# ---------------------------------------------------------------------------
# Scope resolution
# ---------------------------------------------------------------------------


def _has_glob(value: str) -> bool:
    return any(char in value for char in _GLOB_CHARS)


def _glob_match(pattern: str, path: str) -> bool:
    """Segment-wise glob match; ``**`` matches zero or more directories."""
    pattern_parts = pattern.split("/")
    path_parts = path.split("/")
    memo: dict[tuple[int, int], bool] = {}

    def match(pi: int, si: int) -> bool:
        key = (pi, si)
        if key in memo:
            return memo[key]
        if pi == len(pattern_parts):
            result = si == len(path_parts)
        elif pattern_parts[pi] == "**":
            result = match(pi + 1, si) or (
                si < len(path_parts) and match(pi, si + 1)
            )
        elif si >= len(path_parts):
            result = False
        else:
            result = (
                fnmatch.fnmatchcase(path_parts[si], pattern_parts[pi])
                and match(pi + 1, si + 1)
            )
        memo[key] = result
        return result

    return match(0, 0)


def _path_in_scope(path: str, scopes: Sequence[str]) -> bool:
    for scope in scopes:
        if scope == ".":
            return True
        if _has_glob(scope):
            if "/" not in scope:
                # ``*``/``*.py`` apply to the whole relative path, matching
                # the familiar fnmatch behaviour ("any depth").
                try:
                    if fnmatch.fnmatchcase(path, scope):
                        return True
                except re.error:  # pragma: no cover - fnmatch is defensive
                    raise _patch_error(f"invalid write_scope glob: {scope!r}",
                                       path="$.write_scope") from None
                continue
            try:
                if _glob_match(scope, path):
                    return True
            except re.error:  # pragma: no cover - fnmatch is defensive
                raise _patch_error(f"invalid write_scope glob: {scope!r}",
                                   path="$.write_scope") from None
        elif path == scope or path.startswith(scope + "/"):
            return True
    return False


def _resolve_scopes(entries: object, limits: PatchLimits) -> tuple[str, ...]:
    if entries is None or isinstance(entries, (str, bytes)):
        raise _patch_error("write_scope must be a sequence of strings",
                           path="$.write_scope")
    try:
        raw_entries = list(entries)  # type: ignore[arg-type]
    except TypeError:
        raise _patch_error("write_scope must be a sequence of strings",
                           path="$.write_scope") from None
    resolved: list[str] = []
    seen: set[str] = set()
    for position, raw in enumerate(raw_entries):
        if not isinstance(raw, str):
            raise _patch_error("write_scope entries must be strings",
                               path="$.write_scope")
        entry = raw
        if entry.endswith("/") and entry != "/":
            entry = entry[:-1]
        if entry == ".":
            value = "."
        else:
            value = _safe_repo_path(entry,
                                    path=f"$.write_scope[{position}]")
            if len(value.encode("utf-8")) > limits.max_path_bytes:
                raise _patch_error("write_scope path exceeds max_path_bytes",
                                   path="$.write_scope")
        if value not in seen:
            seen.add(value)
            resolved.append(value)
    return tuple(resolved)


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------


def _check_path_bytes(path: str, limits: PatchLimits) -> None:
    if len(path.encode("utf-8")) > limits.max_path_bytes:
        raise _patch_error("path exceeds max_path_bytes",
                           path="$.patch_text.path")


def _render_patch(files: Sequence[DiffFile]) -> bytes:
    """Render the validated sections with canonical ``a/``/``b/`` headers."""
    parts: list[str] = []
    for item in files:
        parts.append(f"diff --git a/{item.path} b/{item.path}\n")
        if item.is_new:
            parts.append("new file mode 100644\n")
        elif item.is_delete:
            parts.append("deleted file mode 100644\n")
        old = "/dev/null" if item.is_new else f"a/{item.path}"
        new = "/dev/null" if item.is_delete else f"b/{item.path}"
        parts.append(f"--- {old}\n")
        parts.append(f"+++ {new}\n")
        parts.extend(item.hunks)
    return "".join(parts).encode("utf-8")


def _repository_roots() -> tuple[Path, ...]:
    """The current repository root (if any) plus the current directory."""
    cwd = Path.cwd().resolve()
    roots: list[Path] = []
    current = cwd
    while True:
        if (current / ".git").exists():
            roots.append(current)
            break
        if current.parent == current:
            break
        current = current.parent
    roots.append(cwd)
    return tuple(dict.fromkeys(roots))


def _assert_workspace_outside_repository(workspace: Path) -> None:
    resolved = workspace.resolve()
    for root in _repository_roots():
        if resolved == root or root in resolved.parents:
            raise CogcodeError(
                ErrorCode.SANDBOX_FAILURE,
                "temporary patch workspace must be outside the repository",
                path="$.workspace",
                details={"workspace": str(resolved), "repository": str(root)},
            )


def _preimage_mismatch(path: str, expected: str | None,
                       actual: str | None) -> CogcodeError:
    return CogcodeError(
        ErrorCode.SOURCE_PREIMAGE_MISMATCH,
        f"preimage mismatch for {path}",
        path="$.expected_files",
        details={"path": path, "expected": expected, "actual": actual},
    )


def _postimage_mismatch(path: str, expected: str | None,
                        actual: str | None) -> CogcodeError:
    return CogcodeError(
        ErrorCode.PATCH_INVALID,
        f"postimage mismatch for {path}",
        path="$.expected_files",
        details={"path": path, "expected": expected, "actual": actual},
    )


def _git_failure(stage: str,
                 result: object) -> CogcodeError:
    returncode = getattr(result, "returncode", None)
    tail = stderr_tail(getattr(result, "stderr", None))
    message = f"git apply{stage} failed"
    if returncode is not None:
        message += f" (exit {returncode})"
    if tail:
        message += f": {tail}"
    return CogcodeError(
        ErrorCode.PATCH_INVALID,
        message,
        path="$.patch_text",
        details={"stage": stage, "exit_code": returncode},
    )


def apply_patch(
    base_files: Mapping[str, bytes],
    patch_text: str,
    expected_files: Sequence[ExpectedFile],
    write_scope: Sequence[str],
    *,
    sensitive_change_approval_id: str | None = None,
    limits: PatchLimits = PatchLimits(),
    git_binary: str = "git",
) -> ApplyResult:
    """Apply ``patch_text`` to ``base_files`` and return verified postimages.

    The base mapping is never mutated.  On any validation or ``git apply``
    failure the temporary workspace is destroyed and no partial result is
    returned.  The caller owns ``patch_sha256`` verification; this function
    only consumes an already-fetched patch text.
    """
    if not isinstance(limits, PatchLimits):
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "limits must be a PatchLimits", path="$.limits")

    text = _validate_patch_text(patch_text)
    patch_bytes = text.encode("utf-8")
    if len(patch_bytes) > limits.max_patch_bytes:
        raise _patch_error("patch exceeds max_patch_bytes")

    diff_files = parse_unified_diff(text)
    if len(diff_files) > limits.max_files:
        raise _patch_error("patch exceeds max_files")
    touched = tuple(sorted(item.path for item in diff_files))

    try:
        expected = tuple(expected_files)
    except TypeError:
        raise _patch_error("expected_files must be a sequence",
                           path="$.expected_files") from None
    if len(expected) > limits.max_files:
        raise _patch_error("expected_files exceeds max_files",
                           path="$.expected_files")
    for item in expected:
        if not isinstance(item, ExpectedFile):
            raise _patch_error("expected_files entries must be ExpectedFile",
                               path="$.expected_files")
    expected_paths = {item.path for item in expected}
    if len(expected_paths) != len(expected):
        raise _patch_error("duplicate expected file path",
                           path="$.expected_files")
    if set(touched) != expected_paths:
        raise CogcodeError(
            ErrorCode.PATCH_INVALID,
            "patch target paths do not equal expected_files",
            path="$.expected_files",
            details={
                "touched": list(touched),
                "expected": sorted(expected_paths),
            },
        )

    by_path = {item.path: item for item in expected}
    for diff in diff_files:
        item = by_path[diff.path]
        if diff.is_new != (item.old_blob_sha256 is None):
            raise _patch_error(
                "patch creates a file whose expected preimage is not null",
                path="$.expected_files",
            )
        if diff.is_delete != (item.new_blob_sha256 is None):
            raise _patch_error(
                "patch deletes a file whose expected postimage is not null",
                path="$.expected_files",
            )

    scopes = _resolve_scopes(write_scope, limits)
    outside = [path for path in touched if not _path_in_scope(path, scopes)]
    if outside:
        raise CogcodeError(
            ErrorCode.UNAUTHORIZED,
            "touched path is outside write_scope",
            path="$.write_scope",
            details={"paths": outside},
        )
    for path in touched:
        _check_path_bytes(path, limits)
    _sensitive_approval(touched, sensitive_change_approval_id)

    base: dict[str, bytes] = {}
    for raw_path, data in base_files.items():
        if not isinstance(raw_path, str):
            raise CogcodeError(ErrorCode.INVALID_PATH,
                               "base file path must be a string",
                               path="$.base_files")
        path = _safe_repo_path(raw_path, path="$.base_files")
        if path == _PATCH_FILE_NAME:
            raise CogcodeError(ErrorCode.INVALID_PATH,
                               "path is reserved by the executor",
                               path="$.base_files")
        _check_path_bytes(path, limits)
        if not isinstance(data, (bytes, bytearray)):
            raise _patch_error("base file content must be bytes",
                               path="$.base_files")
        base[path] = bytes(data)

    with tempfile.TemporaryDirectory(
        prefix="cogcode-patch-", ignore_cleanup_errors=True,
    ) as workspace_name:
        workspace = Path(workspace_name)
        _assert_workspace_outside_repository(workspace)
        materialize_tree(workspace, base)
        before_disk = scan_tree(workspace)
        if before_disk != base:
            raise CogcodeError(
                ErrorCode.SANDBOX_FAILURE,
                "materialized base tree does not match the base snapshot",
                path="$.base_files",
            )
        before_hashes = {
            path: sha256_hex(data) for path, data in before_disk.items()
        }
        for item in expected:
            actual = before_hashes.get(item.path)
            if item.old_blob_sha256 is None:
                if actual is not None:
                    raise _preimage_mismatch(item.path, None, actual)
            elif actual != item.old_blob_sha256:
                raise _preimage_mismatch(
                    item.path, item.old_blob_sha256, actual
                )

        materialize_tree(workspace, {_PATCH_FILE_NAME: _render_patch(diff_files)})
        patch_path = workspace / _PATCH_FILE_NAME

        checked = run_git_apply(workspace, patch_path, check_only=True,
                                git_binary=git_binary)
        if checked.returncode != 0:
            raise _git_failure(" --check", checked)
        applied = run_git_apply(workspace, patch_path, check_only=False,
                                git_binary=git_binary)
        if applied.returncode != 0:
            raise _git_failure("", applied)

        after = scan_tree(workspace, ignore={_PATCH_FILE_NAME})
        deleted = {item.path for item in expected
                   if item.new_blob_sha256 is None}
        added = {item.path for item in expected
                 if item.old_blob_sha256 is None}
        expected_after = (set(base) - deleted) | added
        if set(after) != expected_after:
            raise _patch_error(
                "applied tree does not match the expected path set",
                path="$.patch_text",
            )
        after_hashes = {
            path: sha256_hex(data) for path, data in after.items()
        }
        changed = {
            path for path in set(before_hashes) | set(after_hashes)
            if before_hashes.get(path) != after_hashes.get(path)
        }
        if changed != set(touched):
            raise _patch_error(
                "applied tree changed a different path set",
                path="$.patch_text",
            )
        for path in changed:
            content = after.get(path)
            if content is not None and b"\x00" in content:
                raise _patch_error("binary content changes are not supported",
                                   path=f"$.patch_text[{path!r}]")
        for path in after:
            target = workspace.joinpath(*path.split("/"))
            if target.lstat().st_mode & 0o111:
                raise _patch_error("file mode changes are not supported",
                                   path=f"$.patch_text[{path!r}]")
        for item in expected:
            actual = after_hashes.get(item.path)
            if item.new_blob_sha256 is None:
                if actual is not None:
                    raise _postimage_mismatch(item.path, None, actual)
            elif actual != item.new_blob_sha256:
                raise _postimage_mismatch(
                    item.path, item.new_blob_sha256, actual
                )

        return ApplyResult(
            touched=touched,
            before=dict(sorted(before_hashes.items())),
            after=dict(sorted(after_hashes.items())),
            content=dict(sorted(after.items())),
        )
