"""Process-level patch primitives: isolated trees and ``git apply``.

The codegen layer decides *whether* a patch may be applied; this module only
performs the two host operations that are easy to get wrong:

* laying out an exact byte tree below a caller-provided root, with every path
  component checked by ``lstat`` so a pre-existing symlink can never redirect a
  write or a read outside the root;
* invoking ``git apply`` with a fixed argv and a deliberately tiny environment
  (no provider keys, no ``PG*`` variables, no ``GIT_*`` overrides).

Nothing here reads the repository or a database.  The temporary root is chosen
by the caller; :mod:`cogcode.codegen.patch` additionally refuses a root inside
the repository.
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
from collections.abc import Collection, Mapping
from pathlib import Path
from typing import Final

from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import validate_relative_path

__all__ = [
    "GIT_ENV_ALLOWLIST",
    "MAX_STDERR_TAIL",
    "git_env",
    "stderr_tail",
    "run_git_apply",
    "materialize_tree",
    "scan_tree",
]

#: The only variables forwarded to ``git apply``.
GIT_ENV_ALLOWLIST: Final[tuple[str, ...]] = ("PATH", "HOME", "LANG", "LC_ALL")

#: Bound for git stderr copied into an error message / diagnostic.
MAX_STDERR_TAIL: Final[int] = 2000

_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def _fail(message: str, *, path: str = "$") -> CogcodeError:
    return CogcodeError(ErrorCode.PATCH_INVALID, message, path=path)


def git_env(source: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return the allowlisted environment for a ``git`` subprocess.

    ``source`` defaults to :data:`os.environ`; tests pass a polluted mapping to
    prove that provider and PostgreSQL variables never survive.  Missing
    allowlisted variables are omitted rather than replaced by empty strings.
    """
    values = os.environ if source is None else source
    return {name: values[name] for name in GIT_ENV_ALLOWLIST if name in values}


def stderr_tail(stderr: str | bytes | None,
                limit: int = MAX_STDERR_TAIL) -> str:
    """Return a bounded, NUL-free tail of a subprocess stderr stream."""
    if stderr is None:
        return ""
    text = stderr.decode("utf-8", "replace") if isinstance(stderr, bytes) else stderr
    text = text.replace("\x00", "").strip()
    if limit <= 0:
        return ""
    return text[-limit:]


def _resolve_git(git_binary: str) -> str:
    if not isinstance(git_binary, str) or not git_binary:
        raise _fail("git_binary must be a non-empty string", path="$.git_binary")
    found = shutil.which(git_binary)
    if found is None:
        raise CogcodeError(
            ErrorCode.SANDBOX_FAILURE,
            "git executable not found",
            path="$.git_binary",
            details={"git_binary": git_binary},
        )
    return os.path.abspath(found)


def _require_directory(path: Path, label: str) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        raise _fail(f"{label} does not exist", path=f"$.{label}") from None
    if stat.S_ISLNK(info.st_mode):
        raise _fail(f"{label} must not be a symlink", path=f"$.{label}")
    if not stat.S_ISDIR(info.st_mode):
        raise _fail(f"{label} must be a directory", path=f"$.{label}")


def _lstat_component(path: Path, rel: str) -> os.stat_result | None:
    """``lstat`` one path component, refusing symlinks and non-directories.

    ``None`` means the component does not exist yet.
    """
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(info.st_mode):
        raise _fail(f"symlink in workspace path: {rel}")
    return info


def _ensure_parent_dirs(root: Path, rel: str) -> None:
    current = root
    parts = rel.split("/")
    for part in parts[:-1]:
        current = current / part
        try:
            current.mkdir(mode=0o755)
        except FileExistsError:
            pass
        info = _lstat_component(current, rel)
        if info is None or not stat.S_ISDIR(info.st_mode):
            raise _fail(f"workspace parent is not a directory: {rel}")


def _preflight_target(root: Path, rel: str) -> None:
    """Check every existing component before the first byte is written."""
    current = root
    parts = rel.split("/")
    for part in parts[:-1]:
        current = current / part
        info = _lstat_component(current, rel)
        if info is None:
            return
        if not stat.S_ISDIR(info.st_mode):
            raise _fail(f"workspace parent is not a directory: {rel}")
    info = _lstat_component(root.joinpath(*parts), rel)
    if info is not None and not stat.S_ISREG(info.st_mode):
        raise _fail(f"workspace target is not a regular file: {rel}")


def _write_file(root: Path, rel: str, data: bytes) -> None:
    target = root.joinpath(*rel.split("/"))
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | _O_NOFOLLOW
    try:
        fd = os.open(target, flags, 0o644)
    except OSError as exc:
        raise _fail(f"cannot write workspace file: {rel} ({exc.strerror})") from None
    try:
        os.fchmod(fd, 0o644)
        view = memoryview(data)
        while view:
            written = os.write(fd, view)
            if written <= 0:  # pragma: no cover - regular files make progress
                raise _fail(f"short write: {rel}")
            view = view[written:]
    finally:
        os.close(fd)


def materialize_tree(root: Path, files: Mapping[str, bytes]) -> None:
    """Write ``files`` below ``root`` with exact bytes and regular modes.

    Every destination path is validated as a repository-relative POSIX path.
    Existing symlinks (including symlinked parent directories) are rejected by
    ``lstat`` before any file is created; existing regular files are replaced.
    """
    root = Path(root)
    _require_directory(root, "workspace")
    prepared: list[tuple[str, bytes]] = []
    for raw_path, data in files.items():
        if not isinstance(raw_path, str):
            raise _fail("base file path must be a string", path="$.base_files")
        try:
            rel = validate_relative_path(raw_path, path="$.base_files")
            rel.encode("utf-8")
        except UnicodeEncodeError:
            raise CogcodeError(ErrorCode.INVALID_PATH,
                               "path is not valid UTF-8",
                               path="$.base_files") from None
        except ValueError as exc:
            raise CogcodeError(ErrorCode.INVALID_PATH, str(exc),
                               path="$.base_files") from None
        if any(part.lower() == ".git" for part in rel.split("/")):
            raise CogcodeError(ErrorCode.INVALID_PATH,
                               "path traverses .git metadata",
                               path="$.base_files")
        if not isinstance(data, (bytes, bytearray)):
            raise _fail("base file content must be bytes",
                        path=f"$.base_files[{raw_path!r}]")
        prepared.append((rel, bytes(data)))

    # Reject conflicting file/directory paths and every unsafe destination
    # before creating/mutating anything.
    ordered = sorted({rel for rel, _ in prepared})
    for previous, current in zip(ordered, ordered[1:]):
        if current.startswith(previous + "/"):
            raise _fail(
                f"file path conflicts with a parent file: {current}",
                path="$.base_files",
            )
    for rel, _ in prepared:
        _preflight_target(root, rel)

    for rel, data in sorted(prepared, key=lambda item: item[0]):
        _ensure_parent_dirs(root, rel)
        _write_file(root, rel, data)


def _read_regular(path: Path, rel: str) -> bytes:
    try:
        fd = os.open(path, os.O_RDONLY | _O_NOFOLLOW)
    except OSError as exc:
        raise _fail(f"cannot read workspace file: {rel} ({exc.strerror})") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise _fail(f"workspace entry is not a regular file: {rel}")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def scan_tree(root: Path, *, ignore: Collection[str] = ()) -> dict[str, bytes]:
    """Read the whole tree, refusing symlinks and non-regular entries.

    ``ignore`` contains POSIX relative file names (for example the executor's
    own ``patch.diff``).  Ignored entries are still ``lstat``-checked, so they
    cannot hide a symlink.  Empty directories carry no snapshot content and are
    not returned.
    """
    root = Path(root)
    _require_directory(root, "workspace")
    ignored = frozenset(ignore)
    result: dict[str, bytes] = {}
    for dirpath, dirnames, filenames in os.walk(root, topdown=True,
                                               followlinks=False):
        base = Path(dirpath)
        dirnames.sort()
        filenames.sort()
        kept: list[str] = []
        for name in dirnames:
            full = base / name
            info = _lstat_component(full, name)
            if info is None:  # pragma: no cover - os.walk just listed it
                continue
            if not stat.S_ISDIR(info.st_mode):
                raise _fail(f"workspace entry is not a directory: {name}")
            if name.lower() == ".git":
                raise _fail(f"git metadata/submodule is not allowed: {name}")
            kept.append(name)
        dirnames[:] = kept
        for name in filenames:
            full = base / name
            rel = full.relative_to(root).as_posix()
            info = _lstat_component(full, rel)
            if info is None:  # pragma: no cover - os.walk just listed it
                continue
            if not stat.S_ISREG(info.st_mode):
                raise _fail(f"workspace entry is not a regular file: {rel}")
            if any(part.lower() == ".git" for part in rel.split("/")):
                raise _fail(f"git metadata is not allowed: {rel}")
            if rel in ignored:
                continue
            result[rel] = _read_regular(full, rel)
    return dict(sorted(result.items()))


def run_git_apply(workspace: Path, patch_path: Path, *, check_only: bool,
                  timeout_s: float = 10.0,
                  git_binary: str = "git") -> subprocess.CompletedProcess[str]:
    """Run the fixed ``git apply`` command inside ``workspace``.

    The patch argument is passed as a workspace-relative path, the process is
    started without a shell, ``--unsafe-paths``/``--reject`` are never used,
    and the environment contains only :data:`GIT_ENV_ALLOWLIST`.  A non-zero
    exit code is returned to the caller; a timeout or start failure raises
    :class:`CogcodeError`.
    """
    workspace = Path(workspace)
    patch_path = Path(patch_path)
    if not isinstance(timeout_s, (int, float)) or timeout_s <= 0:
        raise _fail("timeout_s must be positive", path="$.timeout_s")
    _require_directory(workspace, "workspace")
    try:
        patch_info = patch_path.lstat()
    except FileNotFoundError:
        raise _fail("patch file does not exist", path="$.patch.diff") from None
    if stat.S_ISLNK(patch_info.st_mode):
        raise _fail("patch file must not be a symlink", path="$.patch.diff")
    if not stat.S_ISREG(patch_info.st_mode):
        raise _fail("patch file must be a regular file", path="$.patch.diff")
    try:
        relative = patch_path.resolve().relative_to(workspace.resolve())
    except ValueError:
        raise _fail("patch file must be inside the workspace",
                    path="$.patch.diff") from None

    argv = [_resolve_git(git_binary), "apply"]
    if check_only:
        argv.append("--check")
    argv.extend(("--whitespace=error", relative.as_posix()))

    try:
        return subprocess.run(
            argv,
            cwd=str(workspace),
            env=git_env(),
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_s,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise CogcodeError(
            ErrorCode.PATCH_INVALID,
            f"git apply timed out after {timeout_s:g}s",
            path="$.patch.diff",
        ) from None
    except OSError as exc:
        raise CogcodeError(
            ErrorCode.SANDBOX_FAILURE,
            f"git apply could not start: {exc.strerror or type(exc).__name__}",
            path="$.git_binary",
        ) from None
