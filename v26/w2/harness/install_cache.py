"""Offline Lane B pgrx install-cache adapted from the Z4 pattern."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any

from .evidence import EvidenceLog, sha256_bytes, sha256_file, utc_now, write_json
from .pg_scratch import ScratchPostgres
from .toolchain import offline_env

EXTENSION = "w2_pgrx"
WANTED = (f"{EXTENSION}.control", f"{EXTENSION}--0.1.0.sql", f"{EXTENSION}.dylib")


class InstallCacheError(RuntimeError):
    pass


def source_digest(pgrx_dir: Path) -> dict[str, Any]:
    rows: list[str] = []
    count = 0
    total = 0
    for path in sorted(pgrx_dir.rglob("*")):
        if not path.is_file() or "target" in path.parts:
            continue
        rel = path.relative_to(pgrx_dir).as_posix()
        digest = sha256_file(path)
        size = path.stat().st_size
        rows.append(f"{rel}:{digest}")
        count += 1
        total += size
    return {"sha256": sha256_bytes("\n".join(rows).encode()), "file_count": count, "bytes": total}


class InstallCache:
    def __init__(self, repo_root: Path, cache_root: Path, pgrx_dir: Path) -> None:
        self.repo_root = repo_root
        self.cache_root = cache_root
        self.pgrx_dir = pgrx_dir

    @property
    def cache_dir(self) -> Path:
        return self.cache_root / "default"

    def ensure(self, evidence: EvidenceLog) -> Path:
        digest = source_digest(self.pgrx_dir)
        cache = self.cache_dir
        meta_path = cache / "install-cache-meta.json"
        if meta_path.is_file() and all((cache / name).is_file() for name in WANTED):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                meta = {}
            if meta.get("source_digest") == digest:
                evidence.event("w2-install-cache-hit", cache=str(cache), source_digest=digest)
                return cache
        cache.mkdir(parents=True, exist_ok=True)
        evidence.event("w2-install-cache-build-start", cache=str(cache), source_digest=digest)
        bootstrap = EvidenceLog("w2-install-bootstrap", repo_root=self.repo_root)
        with ScratchPostgres(evidence=bootstrap, prefix="v26-w2-install-cache-", auto_start_postmaster=False) as pg:
            argv = [
                "rustup",
                "run",
                "1.96.0",
                "cargo",
                "pgrx",
                "install",
                "--manifest-path",
                str(self.pgrx_dir / "Cargo.toml"),
                "--pg-config",
                str(pg.install_bin_dir / "pg_config"),
            ]
            result = bootstrap.run(argv, cwd=self.pgrx_dir, env=offline_env(), timeout=600)
            evidence.data["commands"].append({**result.record, "argv": argv, "note": "w2 install-cache bootstrap command"})
            if result.exit_code != 0:
                write_json(cache / "install-bootstrap-failure.json", bootstrap.data)
                raise InstallCacheError(f"cargo pgrx install bootstrap failed with exit {result.exit_code}")
            for name in WANTED[:2]:
                shutil.copy2(pg.extension_dir / name, cache / name)
            shutil.copy2(pg.pkglib_dir / WANTED[2], cache / WANTED[2])
        meta = {
            "schema": "v26-w2-install-cache-v1",
            "created_at": utc_now(),
            "source_digest": digest,
            "files": {name: {"sha256": sha256_file(cache / name), "bytes": (cache / name).stat().st_size} for name in WANTED},
        }
        write_json(meta_path, meta)
        write_json(cache / "install-bootstrap-evidence.json", bootstrap.data)
        evidence.event("w2-install-cache-build-complete", cache=str(cache), files=meta["files"])
        return cache

    def install_into(self, evidence: EvidenceLog, pg: ScratchPostgres) -> dict[str, Any]:
        cache = self.ensure(evidence)
        for name in WANTED[:2]:
            shutil.copy2(cache / name, pg.extension_dir / name)
        shutil.copy2(cache / WANTED[2], pg.pkglib_dir / WANTED[2])
        facts = {
            "cache": str(cache),
            "control_sha256": sha256_file(pg.extension_dir / WANTED[0]),
            "sql_sha256": sha256_file(pg.extension_dir / WANTED[1]),
            "dylib_sha256": sha256_file(pg.pkglib_dir / WANTED[2]),
        }
        evidence.event("w2-scratch-extension-installed-from-cache", **facts)
        return facts
