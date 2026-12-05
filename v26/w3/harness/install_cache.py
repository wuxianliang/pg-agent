"""Offline install-cache support for the W3 spike pgrx executor.

The cache is keyed by a digest of Lane-B source files.  Builds run with cwd in
`v26/w3/pgrx` but install only into a separate disposable scratch PostgreSQL
copy; cache artifacts are then copied into each gate scratch cluster.  Cargo
target output remains under Lane-B's ignored target directory, while the cache
and bootstrap evidence live under the current gate evidence tree.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any

from .evidence import EvidenceLog, sha256_bytes, sha256_file, utc_now, write_json
from .pg_scratch import ScratchPostgres
from .toolchain import load_toolchain, offline_env

DEFAULT_EXTENSION = "w3_pgrx"


class InstallCacheError(RuntimeError):
    pass


def source_digest(pgrx_dir: Path) -> dict[str, Any]:
    rows: list[str] = []
    count = 0
    total = 0
    if not pgrx_dir.is_dir():
        return {"sha256": None, "file_count": 0, "bytes": 0, "missing": True}
    for path in sorted(pgrx_dir.rglob("*")):
        if not path.is_file() or "target" in path.parts or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(pgrx_dir).as_posix()
        digest = sha256_file(path)
        size = path.stat().st_size
        rows.append(f"{rel}:{digest}")
        count += 1
        total += size
    return {"sha256": sha256_bytes("\n".join(rows).encode()), "file_count": count, "bytes": total, "missing": False}


def expected_prebuilt_names(extension: str = DEFAULT_EXTENSION) -> tuple[str, str, str]:
    return (f"{extension}.control", f"{extension}--0.1.0.sql", f"{extension}.dylib")


class InstallCache:
    """Read/consume a pre-materialized cache without building in Lane B paths."""

    def __init__(self, repo_root: Path, cache_root: Path, pgrx_dir: Path, *, extension: str = DEFAULT_EXTENSION) -> None:
        self.repo_root = repo_root
        self.cache_root = cache_root
        self.pgrx_dir = pgrx_dir
        self.extension = extension

    @property
    def cache_dir(self) -> Path:
        return self.cache_root / "default"

    @property
    def wanted(self) -> tuple[str, str, str]:
        return expected_prebuilt_names(self.extension)

    def ensure(self, evidence: EvidenceLog) -> Path:
        """Build or reuse an offline install cache without writing Lane-B source paths.

        The build uses a separate non-started scratch PostgreSQL copy exactly as
        W2 did.  `cargo pgrx install` writes only into that scratch copy; the
        cache then stores control/SQL/dylib plus bootstrap evidence.  Cargo is
        invoked with cwd inside `v26/w3/pgrx` so its macOS dynamic-lookup cargo
        config is actually honored.
        """
        digest = source_digest(self.pgrx_dir)
        cache = self.cache_dir
        meta_path = cache / "install-cache-meta.json"
        if meta_path.is_file() and all((cache / name).is_file() for name in self.wanted):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                meta = {}
            if meta.get("source_digest") == digest:
                evidence.event("w3-install-cache-hit", cache=str(cache), source_digest=digest)
                return cache
        cache.mkdir(parents=True, exist_ok=True)
        evidence.event("w3-install-cache-build-start", cache=str(cache), source_digest=digest)
        bootstrap = EvidenceLog("w3-install-bootstrap", repo_root=self.repo_root)
        with ScratchPostgres(toolchain=load_toolchain(self.repo_root), evidence=bootstrap, prefix="v26-w3-install-cache-", auto_start_postmaster=False) as pg:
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
            evidence.data["commands"].append({**result.record, "argv": argv, "note": "w3 install-cache bootstrap command"})
            if result.exit_code != 0:
                write_json(cache / "install-bootstrap-failure.json", bootstrap.data)
                raise InstallCacheError(f"cargo pgrx install bootstrap failed with exit {result.exit_code}")
            for name in self.wanted[:2]:
                shutil.copy2(pg.extension_dir / name, cache / name)
            shutil.copy2(pg.pkglib_dir / self.wanted[2], cache / self.wanted[2])
        meta = {
            "schema": "v26-w3-install-cache-v1",
            "created_at": utc_now(),
            "source_digest": digest,
            "files": {name: {"sha256": sha256_file(cache / name), "bytes": (cache / name).stat().st_size} for name in self.wanted},
        }
        write_json(meta_path, meta)
        write_json(cache / "install-bootstrap-evidence.json", bootstrap.data)
        evidence.event("w3-install-cache-build-complete", cache=str(cache), files=meta["files"])
        return cache

    def inspect(self) -> dict[str, Any]:
        files = {}
        for name in self.wanted:
            path = self.cache_dir / name
            files[name] = {
                "present": path.is_file(),
                "sha256": sha256_file(path) if path.is_file() else None,
                "bytes": path.stat().st_size if path.is_file() else None,
            }
        meta_path = self.cache_dir / "install-cache-meta.json"
        meta: dict[str, Any] | None = None
        if meta_path.is_file():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                meta = loaded if isinstance(loaded, dict) else {"error": "metadata JSON is not an object"}
            except Exception as exc:  # noqa: BLE001
                meta = {"error": f"metadata unreadable: {type(exc).__name__}: {exc}"}
        return {
            "cache_dir": str(self.cache_dir),
            "pgrx_dir": str(self.pgrx_dir),
            "extension": self.extension,
            "source_digest": source_digest(self.pgrx_dir),
            "files": files,
            "metadata": meta,
            "usable": all(row["present"] for row in files.values()),
        }

    def require_usable(self) -> None:
        facts = self.inspect()
        if not facts["usable"]:
            missing = [name for name, row in facts["files"].items() if not row["present"]]
            raise InstallCacheError(
                "prebuilt W3 pgrx install cache is absent/incomplete; WI1 does not build inside Lane-B-owned paths: "
                + ", ".join(missing)
            )

    def install_into(self, evidence: EvidenceLog, pg: ScratchPostgres) -> dict[str, Any]:
        """Build/reuse the cache, then copy it into the scratch PostgreSQL tree."""
        self.ensure(evidence)
        if pg.extension_dir is None or pg.pkglib_dir is None:
            raise InstallCacheError("scratch PostgreSQL copied installation is not initialized")
        control_name, sql_name, dylib_name = self.wanted
        shutil.copy2(self.cache_dir / control_name, pg.extension_dir / control_name)
        shutil.copy2(self.cache_dir / sql_name, pg.extension_dir / sql_name)
        shutil.copy2(self.cache_dir / dylib_name, pg.pkglib_dir / dylib_name)
        facts = {
            "cache": str(self.cache_dir),
            "control_sha256": sha256_file(pg.extension_dir / control_name),
            "sql_sha256": sha256_file(pg.extension_dir / sql_name),
            "dylib_sha256": sha256_file(pg.pkglib_dir / dylib_name),
        }
        evidence.event("w3-scratch-extension-installed-from-prebuilt-cache", **facts)
        return facts
