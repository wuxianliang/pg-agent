"""Shared deterministic JSON, digest, scrubbing, and secret-scan helpers for W6 Lane D.

Spike-only harness code.  No database or network use is permitted here.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
W6 = ROOT / "v26" / "w6"
HARNESS = W6 / "harness"
AUTHORIZATION_BOUNDARY = "spike_only_not_production"


class HarnessError(RuntimeError):
    """Lane D harness error with a stable, non-secret message."""


class SecretDetected(HarnessError):
    """Raised when evidence-shaped data appears to contain secret material."""


def canonical_json_text(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ) + "\n"


def canonical_json_bytes(value: Any) -> bytes:
    return canonical_json_text(value).encode("utf-8")


def pretty_json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def canonical_sha256(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_text_if_changed(path: Path, text: str) -> bool:
    """Write deterministic lane-owned JSON/text, returning whether bytes changed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    if path.exists() and path.read_bytes() == data:
        return False
    path.write_bytes(data)
    return True


def write_json_if_changed(path: Path, value: Any, *, pretty: bool = True) -> bool:
    return write_text_if_changed(path, pretty_json_text(value) if pretty else canonical_json_text(value))


def repo_relative(path: Path) -> str:
    resolved = path if not path.is_absolute() else path
    try:
        return resolved.resolve().relative_to(ROOT).as_posix()
    except ValueError as exc:
        raise HarnessError(f"path outside repository is not a valid W6 coordinate: {path}") from exc


_ABS_POSIX_RE = re.compile(r"(?<![A-Za-z0-9_@+.,:-])(?:/[A-Za-z0-9._@%+=,:-]+)+")
_REPO_ABS = str(ROOT)


def scrub_string(text: str) -> str:
    # First preserve the repository as a stable logical coordinate, then remove
    # remaining local absolute paths (toolchain paths, temp paths, HOME paths).
    text = text.replace(_REPO_ABS, "<repo>")
    return _ABS_POSIX_RE.sub("<abs-path>", text)


def scrub_absolute_paths(value: Any) -> Any:
    if isinstance(value, str):
        return scrub_string(value)
    if isinstance(value, list):
        return [scrub_absolute_paths(item) for item in value]
    if isinstance(value, tuple):
        return [scrub_absolute_paths(item) for item in value]
    if isinstance(value, dict):
        return {scrub_absolute_paths(str(k)): scrub_absolute_paths(v) for k, v in value.items()}
    return value


_SECRET_PATTERNS = tuple(re.compile(pattern, re.IGNORECASE) for pattern in (
    rb"postgres(?:ql)?://",
    rb"\bbearer\s+\S+",
    rb"\bauthorization\s*[:=]",
    rb"\b(?:api[_-]?key|password|passphrase|secret|access[_-]?token|refresh[_-]?token|resume[_-]?token)\s*[:=]\s*\S+",
    rb"\bsk-[A-Za-z0-9_-]{8,}",
    rb"\bxox[baprs]-[A-Za-z0-9-]{8,}",
))
_SECRET_KEYS = frozenset({
    "authorization", "api_key", "apikey", "password", "passphrase", "secret",
    "access_token", "refresh_token", "resume_token", "deepseek_api_key", "openai_api_key",
    "stepfun_api_key", "stepfun_coding_plan_api", "bearer_token",
})
_RAW_SECRET_KEY_PATTERNS = tuple(
    re.compile(
        rb"(?<![a-z0-9_])" + re.escape(key.encode()).replace(b"_", b"[_-]") + rb"\s*[:=]",
        re.IGNORECASE,
    )
    for key in sorted(_SECRET_KEYS)
)


def scan_secrets(value: Any) -> None:
    """Fail closed on common secret key/value shapes without reporting matched bytes."""

    def visit(item: Any) -> None:
        if isinstance(item, dict):
            for key, nested in item.items():
                key_text = str(key).lower().replace("-", "_")
                if key_text in _SECRET_KEYS:
                    raise SecretDetected("secret_key_present")
                visit(key)
                visit(nested)
        elif isinstance(item, (list, tuple, set, frozenset)):
            for nested in item:
                visit(nested)
        elif isinstance(item, (str, bytes, bytearray)):
            raw = item.encode("utf-8", errors="surrogatepass") if isinstance(item, str) else bytes(item)
            if any(pattern.search(raw) for pattern in _SECRET_PATTERNS):
                raise SecretDetected("secret_byte_pattern_present")
            if any(pattern.search(raw) for pattern in _RAW_SECRET_KEY_PATTERNS):
                raise SecretDetected("secret_raw_key_present")
            stripped = raw.lstrip()
            if stripped.startswith((b"{", b"[")):
                try:
                    decoded = json.loads(raw)
                except (ValueError, UnicodeError):
                    return
                visit(decoded)

    visit(value)


def bounded_text(text: str, max_chars: int = 160) -> str:
    return text if len(text) <= max_chars else text[:max_chars] + "..."


def bounded_bytes_preview(data: bytes, max_bytes: int = 256) -> str:
    text = data.decode("utf-8", errors="replace")
    return bounded_text(" ".join(text.strip().split()), max_bytes)


def clean_env() -> dict[str, str]:
    """Minimal child-process environment with provider/database credentials stripped."""
    env = dict(os.environ)
    for key in list(env):
        upper = key.upper()
        if upper.startswith(("PG", "DEEPSEEK_", "OPENAI_", "STEPFUN_", "V24_", "V25_")) or "KEY" in upper or "TOKEN" in upper:
            env.pop(key, None)
    env.setdefault("PATH", os.environ.get("PATH", "/usr/bin:/bin"))
    env.setdefault("HOME", os.environ.get("HOME", ""))
    env.setdefault("TMPDIR", os.environ.get("TMPDIR", "/tmp"))
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def assert_no_absolute_paths(value: Any) -> None:
    def visit(item: Any, path: str = "$"):
        if isinstance(item, str):
            if item.startswith("/") or _REPO_ABS in item or _ABS_POSIX_RE.search(item):
                raise HarnessError(f"absolute path remained at {path}")
        elif isinstance(item, list):
            for index, nested in enumerate(item):
                visit(nested, f"{path}[{index}]")
        elif isinstance(item, dict):
            for key, nested in item.items():
                visit(str(key), f"{path}.keys")
                visit(nested, f"{path}.{key}")
    visit(value)
