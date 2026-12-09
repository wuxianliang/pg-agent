"""M3 `_eos/` deterministic rendering and atomic file publication."""
from __future__ import annotations

import contextlib
import fcntl
import hashlib
import os
import tempfile
import threading
import uuid
from pathlib import Path

from v28.contracts import canonical_json_bytes, sha256_bytes
from v28.control.ownership import DomainViolation

_LOCKS = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(target: Path):
    key = str(target)
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(key, threading.Lock())


@contextlib.contextmanager
def _os_lock(destination: Path):
    """Serialize revision check and replacement across trusted-host processes."""
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(destination) + ".lock", flags, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def _escape(text) -> str:
    return (str(text).replace("\\", "\\\\").replace("`", "\\`")
            .replace("\r\n", "\n").replace("\r", "\n")
            .replace("\n", "\\n").replace("<", "\\<").replace(">", "\\>"))


def render_markdown(epic_row, watermark: int, export_revision: int, epic_id: str) -> tuple[bytes, str]:
    cards = sorted(epic_row.get("cards", []), key=lambda row: str(row["card_id"]))
    events = sorted(epic_row.get("events", []), key=lambda row: int(row["event_id"]))
    lines = [
        "---",
        f"epic_id: {epic_id}",
        f"epic_revision: {int(epic_row['revision'])}",
        f"export_revision: {export_revision}",
        f"event_watermark: {watermark}",
        "---",
        "",
        f"# {_escape(epic_row['title'])}",
        "",
        f"Status: `{_escape(epic_row['status'])}`",
        "",
        "## Cards",
        "",
    ]
    for card in cards:
        lines.append(f"- `{card['card_id']}` `{_escape(card['status'])}` r{int(card['revision'])}: {_escape(card['title'])}")
    lines.extend(["", "## Events", ""])
    for event in events:
        lines.append(f"- `{int(event['event_id'])}` `{_escape(event['event_kind'])}` `{event['aggregate_id']}`")
    lines.append("")
    body = "\n".join(lines).encode("utf-8").replace(b"\r\n", b"\n")
    digest = hashlib.sha256(body).hexdigest()
    rendered = body + f"<!-- content_hash: {digest} -->\n".encode("ascii")
    return rendered, digest


class EosExporter:
    """Explicitly registered target publisher; performs no SQL."""
    def __init__(self, targets: dict[str, str | Path]):
        self.targets = {}
        for repo, root in targets.items():
            path = Path(root).resolve()
            if not path.is_dir():
                raise ValueError("export target root missing")
            self.targets[str(repo)] = path

    def target(self, target_repo: str, target_worktree: str) -> Path:
        root = self.targets.get(target_repo)
        if root is None:
            raise DomainViolation("config_unknown", "rejected", True)
        candidate = Path(target_worktree)
        if not candidate.is_absolute():
            candidate = root / candidate
        try:
            resolved = candidate.resolve(strict=False)
        except (OSError, RuntimeError) as exc:
            raise DomainViolation("invalid_args", "invalid") from exc
        if resolved != root and root not in resolved.parents:
            raise DomainViolation("permission_denied")
        return resolved

    def publish(self, *, export_id: str, epic_id: str, epic_revision: int,
                export_revision: int, event_watermark: int, content_hash: str,
                target_repo: str, target_worktree: str, epic_row) -> Path:
        worktree = self.target(target_repo, target_worktree)
        directory = worktree / "_eos"
        if directory.is_symlink():
            raise DomainViolation("permission_denied")
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        destination = directory / f"epic-{epic_id}.md"
        if destination.is_symlink():
            raise DomainViolation("permission_denied")
        with _os_lock(destination), _lock_for(destination):
            if destination.exists():
                existing = destination.read_bytes()
                if hashlib.sha256(existing.rsplit(b"<!-- content_hash:", 1)[0]).hexdigest() == content_hash:
                    return destination
                marker = f"export_revision: {export_revision}".encode()
                if marker not in existing:
                    # Never regress a newer publication in-place.
                    head = existing.split(b"---", 2)[1] if existing.startswith(b"---") else existing[:500]
                    import re
                    match = re.search(rb"export_revision: ([0-9]+)", head)
                    if match and int(match.group(1)) > export_revision:
                        raise DomainViolation("stale_revision", "stale", True)
            body, digest = render_markdown(epic_row, event_watermark, export_revision, epic_id)
            if digest != content_hash:
                raise DomainViolation("evidence_stale", "stale", True)
            fd, temporary = tempfile.mkstemp(prefix=destination.name + ".", suffix=".tmp", dir=directory)
            try:
                with os.fdopen(fd, "wb") as handle:
                    handle.write(body)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary, destination)
            except BaseException:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
                raise
            if destination.read_bytes() != body:
                raise DomainViolation("unknown", "unknown", True)
        return destination

    def verify(self, *, target_repo: str, target_worktree: str, epic_id: str,
               content_hash: str) -> bool:
        destination = self.target(target_repo, target_worktree) / "_eos" / f"epic-{epic_id}.md"
        try:
            if destination.is_symlink():
                return False
            raw = destination.read_bytes()
        except OSError:
            return False
        marker = f"<!-- content_hash: {content_hash} -->\n".encode("ascii")
        if not raw.endswith(marker):
            return False
        return hashlib.sha256(raw[:-len(marker)]).hexdigest() == content_hash


def deterministic_export_id(principal: str, request_key: str, epic_id: str, request_digest: str) -> str:
    body = canonical_json_bytes([principal, request_key, epic_id, request_digest])
    name = "v28/export/" + hashlib.sha256(body).hexdigest()
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))
