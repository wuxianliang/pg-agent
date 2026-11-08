"""M0 evidence, result, environment and execution-source contracts.

No import-time IO. Raw evidence may only be written through EvidenceStore.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from contextlib import contextmanager
from enum import IntEnum
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import signal
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BASELINE = 'c1456908e3617a2e5382fbcb1bd681800269a9c3'
HISTORICAL = '994860d'


class ContractError(RuntimeError):
    pass


class SecretDetected(ContractError):
    """Intentionally carries no matched value or source bytes."""


class Unverified(ContractError):
    pass


class Cancelled(ContractError):
    pass


@contextmanager
def cancellation_scope():
    """Let owned contexts unwind before a parent's bounded SIGKILL fallback."""
    def cancel(signum, frame):
        raise Cancelled('execution_cancelled')
    previous = {signum: signal.signal(signum, cancel)
                for signum in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


class Status(IntEnum):
    PASS = 0
    FAIL = 1
    UNVERIFIED = 2


@dataclass
class Result:
    status: Status = Status.PASS
    errors: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)

    def fail(self, reason: str) -> None:
        self.errors.append(reason)
        self.status = Status.FAIL

    def missing(self, reason: str) -> None:
        self.unverified.append(reason)
        if self.status != Status.FAIL:
            self.status = Status.UNVERIFIED

    def merge(self, other: 'Result') -> None:
        for reason in other.unverified:
            self.missing(reason)
        for reason in other.errors:
            self.fail(reason)

    def as_dict(self) -> dict:
        return dict(status=self.status.name, exit=int(self.status),
                    errors=self.errors, unverified=self.unverified)


def canonical(value: Any) -> bytes:
    """Encoding for harness metadata only; never replaces a v24 codec."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


_SECRET_PATTERNS = tuple(re.compile(pattern, re.I) for pattern in (
    rb'postgres(?:ql)?://', rb'\bbearer\s+\S+',
    rb'\bauthorization\s*[:=]', rb'\b(?:api[_-]?key|password)\s*[:=]\s*\S+',
    rb'\bsk-[A-Za-z0-9_-]{8,}',
    rb'\b(?:host|dbname|user)\s*=\s*\S+.*\b(?:password|host|dbname)\s*=',
))
_SECRET_KEYS = frozenset(('authorization', 'api_key', 'apikey', 'password',
                           'access_token', 'refresh_token', 'resume_token',
                           'deepseek_api_key', 'openai_api_key'))
_RAW_SECRET_NAMES = b'|'.join(re.escape(key.encode()).replace(b'_', b'[_-]')
                             for key in sorted(_SECRET_KEYS))
_RAW_SECRET_KEY = re.compile(
    rb'(?<![a-z0-9_])(?:"(?:' + _RAW_SECRET_NAMES + rb')"|\'(?:'
    + _RAW_SECRET_NAMES + rb')\'|(?:' + _RAW_SECRET_NAMES + rb'))\s*[:=]', re.I)


def scan_secrets(value: Any, *, sentinels: tuple[bytes, ...] = ()) -> None:
    """Scan raw bytes BEFORE base64, nested values, env values and log text.

    Exception messages are stable and never contain the matched material.
    The v24 scanner is additionally applied where that module is available.
    """
    def visit(item: Any) -> None:
        if hasattr(item, '__dataclass_fields__'):
            from dataclasses import asdict
            visit(asdict(item))
        elif hasattr(item, 'adapted') and type(item).__module__ == 'psycopg2._json':
            visit(item.adapted)
        elif isinstance(item, dict):
            for key, nested in item.items():
                if str(key).lower().replace('-', '_') in _SECRET_KEYS:
                    raise SecretDetected('secret_key')
                visit(key)
                visit(nested)
        elif isinstance(item, (list, tuple, set, frozenset)):
            for nested in item:
                visit(nested)
        elif isinstance(item, (str, bytes, bytearray)):
            raw = item.encode('utf-8', errors='surrogatepass') if isinstance(item, str) else bytes(item)
            if any(pattern.search(raw) for pattern in _SECRET_PATTERNS):
                raise SecretDetected('secret_bytes')
            if _RAW_SECRET_KEY.search(raw):
                raise SecretDetected('secret_raw_key')
            if any(sentinel and sentinel in raw for sentinel in sentinels):
                raise SecretDetected('secret_sentinel')
            if raw.lstrip().startswith((b'{', b'[')):
                try:
                    decoded = json.loads(raw)
                except (ValueError, UnicodeError):
                    pass
                else:
                    visit(decoded)
    visit(value)
    from v24.host.journal import _scan_secrets
    try:
        _scan_secrets(value)
    except Exception:
        raise SecretDetected('journal_secret') from None


def clean_env(base: dict[str, str] | None = None, *, seed: int = 0) -> dict[str, str]:
    environment = dict(os.environ if base is None else base)
    environment = {key: value for key, value in environment.items()
                   if not key.upper().startswith(('PG', 'DEEPSEEK_', 'OPENAI_', 'V24_', 'V25_'))}
    environment.update(UV_NO_ENV_FILE='1', UV_OFFLINE='1', UV_NO_SYNC='1',
                       PYTHONDONTWRITEBYTECODE='1', V24_UI_MODE='fake',
                       PYTHONHASHSEED=str(seed))
    return environment


def _no_symlink_components(path: Path) -> None:
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ContractError('symlink_path')


def private_dir(path: Path, *, root: Path = ROOT) -> Path:
    """Create a fresh evidence directory; in-tree evidence must be gitignored."""
    path = Path(os.path.abspath(path))
    root = root.resolve()
    _no_symlink_components(path)
    if path.is_relative_to(root) and not path.is_relative_to(root / 'prompt-exports'):
        raise ContractError('evidence_inside_source')
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    _no_symlink_components(path.parent)
    path.mkdir(mode=0o700, exist_ok=False)
    path.chmod(0o700)
    return path


def private_file_excl(path: Path, raw: bytes) -> None:
    _no_symlink_components(path)
    scan_secrets(raw)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


class EvidenceStore:
    """A failed scan/write permanently poisons this store, including receipts."""
    def __init__(self, directory: Path, *, root: Path = ROOT):
        self.path = private_dir(directory, root=root)
        self.poisoned = False

    def write(self, name: str, value: Any, *, raw: bool = False) -> dict:
        if self.poisoned:
            raise ContractError('evidence_poisoned')
        try:
            relative = PurePosixPath(name)
            if relative.is_absolute() or not relative.parts or any(p in ('..', '.') for p in relative.parts):
                raise ContractError('evidence_name')
            target = self.path / relative
            _no_symlink_components(target)
            target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            for parent in (target.parent, *target.parent.parents):
                if not parent.is_relative_to(self.path):
                    break
                parent.chmod(0o700)
            scan_secrets(value)
            encoded = value if raw else canonical(value) + b'\n'
            if not isinstance(encoded, bytes):
                raise ContractError('evidence_raw_type')
            private_file_excl(target, encoded)
            return dict(path=name, size=len(encoded), sha256=sha256(encoded))
        except BaseException:
            self.poisoned = True
            raise


def source_identity(manifest: dict, *, root: Path = ROOT,
                    manifest_path: str = 'v25/gate/source_manifest.json') -> dict:
    """Strict recursive manifest expansion, including additions and deletions."""
    expected = {'format', 'v', 'baseline_commit', 'include', 'exclude_parts',
                'exclude_names', 'normative_documents'}
    if set(manifest) != expected or manifest['format'] != 'v25-m0-source' or manifest['v'] != 1:
        raise ContractError('source_manifest_format')
    root = root.resolve()
    excluded_parts = set(manifest['exclude_parts'])
    excluded_names = set(manifest['exclude_names'])
    selected: dict[str, Path] = {}
    folded: dict[str, str] = {}
    for pattern in manifest['include']:
        relative = PurePosixPath(pattern)
        if relative.is_absolute() or '..' in relative.parts or not relative.parts:
            raise ContractError('source_pattern_escape')
        if '**' in relative.parts:
            prefix = []
            for part in relative.parts:
                if any(char in part for char in '*?['):
                    break
                prefix.append(part)
            base = root.joinpath(*prefix)
            _no_symlink_components(base)
            # Path.glob intentionally does not recurse into symlink dirs.
            # Reject them explicitly instead of silently losing source.
            for directory, subdirs, _ in os.walk(base, followlinks=False):
                subdirs[:] = [name for name in subdirs if name not in excluded_parts]
                if any((Path(directory) / name).is_symlink() for name in subdirs):
                    raise ContractError('source_symlink_directory')
        found = 0
        for candidate in root.glob(pattern):
            rel = candidate.relative_to(root)
            if set(rel.parts) & excluded_parts or candidate.name in excluded_names:
                continue
            _no_symlink_components(candidate)
            if candidate.is_dir():
                continue
            if not candidate.is_file() or not candidate.resolve().is_relative_to(root):
                raise ContractError('source_not_regular')
            path = rel.as_posix()
            if path in selected:
                raise ContractError('source_duplicate')
            if path.casefold() in folded:
                raise ContractError('source_case_collision')
            folded[path.casefold()] = path
            selected[path] = candidate
            found += 1
        if not found:
            raise ContractError('source_missing')
    for document in manifest['normative_documents']:
        if document not in selected:
            raise ContractError('normative_document_not_in_source')
    if manifest_path not in selected:
        candidate = root / manifest_path
        _no_symlink_components(candidate)
        if not candidate.is_file():
            raise ContractError('source_manifest_missing')
        if manifest_path.casefold() in folded:
            raise ContractError('source_case_collision')
        selected[manifest_path] = candidate
    records = []
    for path in sorted(selected, key=lambda item: item.encode('utf-8')):
        raw = selected[path].read_bytes()
        records.append(dict(path=path, size=len(raw), sha256=sha256(raw)))
    return dict(format='v25-source-identity', v=1, files=records,
                aggregate=sha256(canonical(records)))


def assert_import_closure(identity: dict, *, root: Path = ROOT) -> None:
    import sys
    root = root.resolve()
    allowed = {row['path'] for row in identity['files']}
    for module in tuple(sys.modules.values()):
        filename = getattr(module, '__file__', None)
        if not filename:
            continue
        path = Path(filename).resolve()
        if path.is_relative_to(root):
            relative = path.relative_to(root).as_posix()
            if relative not in allowed:
                raise ContractError('import_outside_source_closure')


def require_private_tree(directory: Path) -> None:
    if stat.S_IMODE(directory.stat().st_mode) != 0o700:
        raise ContractError('evidence_directory_mode')
    for path in directory.rglob('*'):
        if path.is_symlink():
            raise ContractError('evidence_symlink')
        expected = 0o700 if path.is_dir() else 0o600
        if stat.S_IMODE(path.stat().st_mode) != expected:
            raise ContractError('evidence_mode')
