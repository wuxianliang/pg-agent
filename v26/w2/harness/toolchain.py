"""Read and enforce the v26 toolchain facts needed by W2.

This module does not install or upgrade anything.  In particular, scratch
PostgreSQL never falls back to PATH: the lockfile bin_dir must resolve to the
exact local PostgreSQL 18.4 installation recorded for W2.
"""
from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import tomllib
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = REPO_ROOT / "v26/toolchain-lock.toml"
EXPECTED_PG_BIN_DIR = Path("/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin")
PG_EXECUTABLES = ("postgres", "initdb", "pg_ctl", "psql", "pg_config")


class ToolchainError(RuntimeError):
    pass


@dataclass(frozen=True)
class Toolchain:
    repo_root: Path
    lock_path: Path
    lock_data: dict[str, Any]
    pg_bin_dir: Path
    pg_version: str
    wasm_tools_executable: str
    wasm_tools_expected_version_output: str
    rust_toolchain: str
    pgrx_version: str
    wasmtime_crate_version: str
    wasmtime_c_api_version: str
    wasmtime_c_api_prefix: Path
    wasmtime_cli_expected_version_output: str

    def pg_executable(self, name: str) -> Path:
        if name not in PG_EXECUTABLES:
            raise ValueError(f"not a locked PostgreSQL executable name: {name}")
        return self.pg_bin_dir / name


def load_lock_data(lock_path: Path = LOCK_PATH) -> dict[str, Any]:
    try:
        with lock_path.open("rb") as handle:
            return tomllib.load(handle)
    except Exception as exc:  # noqa: BLE001 - surface exact lockfile reading failure in spike evidence
        raise ToolchainError(f"cannot read toolchain lockfile {lock_path}: {exc}") from exc


def load_toolchain(repo_root: Path = REPO_ROOT) -> Toolchain:
    lock_path = repo_root / "v26/toolchain-lock.toml"
    data = load_lock_data(lock_path)
    try:
        pg = data["postgresql"]
        wasm_tools = data["wasm_tools"]
        rust = data["rust"]
        pgrx = data["pgrx"]
        wasmtime = data["wasmtime"]
    except KeyError as exc:
        raise ToolchainError(f"toolchain lockfile missing required W2 key: {exc}") from exc

    if pg.get("status") != "available" or str(pg.get("version")) != "18.4":
        raise ToolchainError("lockfile postgresql entry is not an available PostgreSQL 18.4")
    raw_bin_dir = str(pg.get("bin_dir", ""))
    if not raw_bin_dir:
        raise ToolchainError("lockfile postgresql.bin_dir is empty")
    raw_path = Path(raw_bin_dir)
    pg_bin_dir = raw_path.resolve() if raw_path.is_absolute() else (repo_root / raw_path).resolve()
    if pg_bin_dir != EXPECTED_PG_BIN_DIR:
        raise ToolchainError(
            "PostgreSQL bin_dir mismatch: "
            f"lockfile resolves to {pg_bin_dir}, W2 requires exactly {EXPECTED_PG_BIN_DIR}"
        )
    missing = [
        name
        for name in PG_EXECUTABLES
        if not (pg_bin_dir / name).is_file() or not os.access(pg_bin_dir / name, os.X_OK)
    ]
    if missing:
        raise ToolchainError(f"locked PostgreSQL bin_dir is missing executables: {', '.join(missing)}")

    if wasm_tools.get("status") != "available":
        raise ToolchainError("lockfile wasm_tools entry is not available")

    return Toolchain(
        repo_root=repo_root,
        lock_path=lock_path,
        lock_data=data,
        pg_bin_dir=pg_bin_dir,
        pg_version=str(pg.get("version")),
        wasm_tools_executable=str(wasm_tools.get("executable", "wasm-tools")),
        wasm_tools_expected_version_output=str(wasm_tools.get("version_output", "")),
        rust_toolchain=str(rust.get("toolchain", "")),
        pgrx_version=str(pgrx.get("version", "")),
        wasmtime_crate_version=str(wasmtime.get("crate", {}).get("version", "")),
        wasmtime_c_api_version=str(wasmtime.get("c_api", {}).get("version", "")),
        wasmtime_c_api_prefix=Path(str(wasmtime.get("c_api", {}).get("prefix", ""))),
        wasmtime_cli_expected_version_output=str(wasmtime.get("c_api", {}).get("cli_version_output", "")),
    )


def pg_clean_env() -> dict[str, str]:
    """Environment for locked PostgreSQL binaries, with all PG* variables removed."""
    env = {key: value for key, value in os.environ.items() if not key.startswith("PG")}
    env.update(
        UV_OFFLINE="1",
        UV_PYTHON_DOWNLOADS="never",
        CARGO_NET_OFFLINE="true",
        RUSTUP_AUTO_INSTALL="0",
    )
    return env


def offline_env() -> dict[str, str]:
    env = os.environ.copy()
    env.update(
        UV_OFFLINE="1",
        UV_PYTHON_DOWNLOADS="never",
        CARGO_NET_OFFLINE="true",
        RUSTUP_AUTO_INSTALL="0",
    )
    return env
