"""Disposable PostgreSQL 18.4 scratch-cluster harness for W5 probes.

Every scratch run copies the locked PostgreSQL installation into private
temporary storage and uses only the copied binaries.  The copied cluster listens
only on a private Unix socket.  W5 does not install extensions, but copying the
full installation preserves the W3 provenance/layout discipline and gives the
harness a copied libpq whose path is independent of the read-only source tree.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import secrets
import tempfile
import tomllib
from typing import Any, Mapping

from .harness_log import CommandResult, EvidenceLog, compact_bytes

REPO_ROOT = Path(__file__).resolve().parents[3]
LOCK_PATH = REPO_ROOT / "v26/toolchain-lock.toml"
EXPECTED_PG_BIN_DIR = Path("/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin")
PG_EXECUTABLES = ("postgres", "initdb", "pg_ctl", "psql", "pg_config")


class ToolchainError(RuntimeError):
    pass


class ScratchPostgresError(RuntimeError):
    pass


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


class PgToolchain:
    def __init__(self, *, repo_root: Path, lock_path: Path, lock_data: dict[str, Any], pg_bin_dir: Path, pg_version: str) -> None:
        self.repo_root = repo_root
        self.lock_path = lock_path
        self.lock_data = lock_data
        self.pg_bin_dir = pg_bin_dir
        self.pg_version = pg_version

    def pg_executable(self, name: str) -> Path:
        if name not in PG_EXECUTABLES:
            raise ValueError(f"not a locked PostgreSQL executable name: {name}")
        return self.pg_bin_dir / name


def load_toolchain(repo_root: Path = REPO_ROOT) -> PgToolchain:
    lock_path = repo_root / "v26/toolchain-lock.toml"
    try:
        with lock_path.open("rb") as handle:
            data = tomllib.load(handle)
    except Exception as exc:  # noqa: BLE001 - surface exact lockfile reading failure in spike evidence
        raise ToolchainError(f"cannot read toolchain lockfile {lock_path}: {exc}") from exc
    try:
        pg = data["postgresql"]
    except KeyError as exc:
        raise ToolchainError("toolchain lockfile missing required postgresql key") from exc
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
            f"lockfile resolves to {pg_bin_dir}, W5 requires exactly {EXPECTED_PG_BIN_DIR}"
        )
    missing = [
        name
        for name in PG_EXECUTABLES
        if not (pg_bin_dir / name).is_file() or not os.access(pg_bin_dir / name, os.X_OK)
    ]
    if missing:
        raise ToolchainError(f"locked PostgreSQL bin_dir is missing executables: {', '.join(missing)}")
    return PgToolchain(repo_root=repo_root, lock_path=lock_path, lock_data=data, pg_bin_dir=pg_bin_dir, pg_version=str(pg.get("version")))


class ScratchPostgres:
    """Lifecycle wrapper for one throwaway PostgreSQL cluster.

    The cluster listens only on its private Unix socket (listen_addresses is
    empty).  `port` is still assigned because PostgreSQL requires one and uses
    it in the socket filename and shared-memory identity; it is not a TCP listener.
    """

    def __init__(
        self,
        *,
        toolchain: PgToolchain | None = None,
        evidence: EvidenceLog | None = None,
        prefix: str = "v26-w5-pg-",
        extra_conf: Mapping[str, str] | None = None,
        auto_start_postmaster: bool = True,
    ) -> None:
        self.toolchain = toolchain or load_toolchain()
        self.evidence = evidence or EvidenceLog("w5-scratch-postgres", repo_root=self.toolchain.repo_root)
        self.prefix = prefix
        self.extra_conf = dict(extra_conf or {})
        self.auto_start_postmaster = auto_start_postmaster
        self._tmp: tempfile.TemporaryDirectory[str] | None = None
        self.root: Path | None = None
        self.install_dir: Path | None = None
        self.install_bin_dir: Path | None = None
        self.extension_dir: Path | None = None
        self.pkglib_dir: Path | None = None
        self.data_dir: Path | None = None
        self.socket_dir: Path | None = None
        self.log_path: Path | None = None
        self.port: int | None = None
        self.copy_mode: str | None = None
        self.layout_facts: dict[str, Any] = {}
        self.started = False

    def __enter__(self) -> "ScratchPostgres":
        self.start()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    @staticmethod
    def _unused_port() -> int:
        # The postmaster listens only on a private Unix socket in a unique
        # directory, so no TCP probe is needed.  A random high port reduces
        # shared-memory key collisions between concurrent scratch clusters.
        return 20_000 + secrets.randbelow(40_000)

    def _run(self, argv: list[str], *, timeout: float = 30) -> CommandResult:
        return self.evidence.run(argv, cwd=self.toolchain.repo_root, env=pg_clean_env(), timeout=timeout)

    @staticmethod
    def _expect(result: CommandResult, label: str) -> None:
        if result.exit_code != 0:
            raise ScratchPostgresError(
                f"{label} failed with exit {result.exit_code}: {compact_bytes(result.stderr or result.stdout)!r}"
            )

    def _copied_pg_executable(self, name: str) -> Path:
        if self.install_bin_dir is None:
            raise ScratchPostgresError("isolated PostgreSQL installation has not been copied yet")
        path = self.install_bin_dir / name
        if not path.is_file() or not os.access(path, os.X_OK):
            raise ScratchPostgresError(f"copied PostgreSQL executable is missing or not executable: {path}")
        return path

    def copied_libpq_path(self) -> Path:
        if self.install_dir is None:
            raise ScratchPostgresError("isolated PostgreSQL installation has not been copied yet")
        for relative in ("lib/libpq.5.dylib", "lib/libpq.so.5", "lib/libpq.so"):
            path = self.install_dir / relative
            if path.is_file():
                return path
        raise ScratchPostgresError(f"copied libpq library is missing under {self.install_dir / 'lib'}")

    def _copy_installation(self) -> None:
        assert self.root is not None
        source = self.toolchain.pg_bin_dir.parent
        if (source / "bin").resolve() != self.toolchain.pg_bin_dir.resolve():
            raise ScratchPostgresError(f"locked PostgreSQL bin_dir has unexpected parent layout: {self.toolchain.pg_bin_dir}")
        for child in ("bin", "lib", "share", "include"):
            if not (source / child).is_dir():
                raise ScratchPostgresError(f"locked PostgreSQL installation is missing {child}/: {source}")

        destination = self.root / "pginstall"
        cp = "/bin/cp" if Path("/bin/cp").is_file() else shutil.which("cp")
        if cp is None:
            raise ScratchPostgresError("cp executable is unavailable; cannot create isolated PostgreSQL installation")

        clone = self._run([cp, "-cR", str(source), str(destination)], timeout=180)
        if clone.exit_code == 0:
            self.copy_mode = "apfs-clonefile-or-copy-c"
        else:
            if destination.exists():
                shutil.rmtree(destination)
            full = self._run([cp, "-R", str(source), str(destination)], timeout=420)
            self._expect(full, "full-copy PostgreSQL installation")
            self.copy_mode = "full-copy-fallback"
            self.evidence.event(
                "postgresql-install-clone-fallback",
                clone_exit=clone.exit_code,
                clone_stderr_preview=compact_bytes(clone.stderr, 240),
            )

        self.install_dir = destination
        self.install_bin_dir = destination / "bin"
        self.extension_dir = destination / "share" / "postgresql" / "extension"
        self.pkglib_dir = destination / "lib" / "postgresql"
        for name in ("postgres", "initdb", "pg_ctl", "psql", "pg_config"):
            self._copied_pg_executable(name)
        self.copied_libpq_path()
        if not self.extension_dir.is_dir():
            raise ScratchPostgresError(f"copied installation has no extension directory: {self.extension_dir}")
        if not self.pkglib_dir.is_dir():
            raise ScratchPostgresError(f"copied installation has no pkglib directory: {self.pkglib_dir}")
        self.evidence.event(
            "postgresql-install-copied",
            source=str(source),
            destination=str(destination),
            copy_mode=self.copy_mode,
        )

    @staticmethod
    def _same_filesystem_path(actual_text: str, expected: Path) -> bool:
        try:
            return Path(actual_text).resolve() == expected.resolve()
        except OSError:
            return False

    def _verify_installation_layout(self) -> None:
        assert self.install_dir is not None
        assert self.extension_dir is not None and self.pkglib_dir is not None
        pg_config = self._copied_pg_executable("pg_config")

        expected_paths = {
            "--bindir": self.install_dir / "bin",
            "--libdir": self.install_dir / "lib",
            "--pkglibdir": self.pkglib_dir,
            "--sharedir": self.install_dir / "share" / "postgresql",
            "--includedir-server": self.install_dir / "include" / "postgresql" / "server",
            "--pgxs": self.install_dir / "lib" / "postgresql" / "pgxs" / "src" / "makefiles" / "pgxs.mk",
        }
        resolved: dict[str, str] = {}
        problems: list[str] = []
        for option, expected in expected_paths.items():
            result = self._run([str(pg_config), option], timeout=15)
            self._expect(result, f"copied pg_config {option}")
            actual = result.stdout_text.strip()
            resolved[option] = actual
            if not self._same_filesystem_path(actual, expected):
                problems.append(f"{option}: expected under copied tree {expected}, got {actual!r}")
        if not Path(resolved["--pgxs"]).is_file():
            problems.append(f"--pgxs does not exist in copied tree: {resolved['--pgxs']}")

        version_expectations = {
            "postgres": "postgres (PostgreSQL) 18.4",
            "initdb": "initdb (PostgreSQL) 18.4",
            "psql": "psql (PostgreSQL) 18.4",
        }
        versions: dict[str, str] = {}
        for name, expected in version_expectations.items():
            result = self._run([str(self._copied_pg_executable(name)), "--version"], timeout=15)
            self._expect(result, f"copied {name} --version")
            actual = result.stdout_text.strip()
            versions[name] = actual
            if actual != expected:
                problems.append(f"{name} --version: expected {expected!r}, got {actual!r}")
        pg_config_version = self._run([str(pg_config), "--version"], timeout=15)
        self._expect(pg_config_version, "copied pg_config --version")
        versions["pg_config"] = pg_config_version.stdout_text.strip()
        if versions["pg_config"] != "PostgreSQL 18.4":
            problems.append(f"pg_config --version: expected 'PostgreSQL 18.4', got {versions['pg_config']!r}")

        libpq_path = self.copied_libpq_path()
        layout_exists = {
            "copied_libpq": libpq_path.is_file(),
            "extension_dir": self.extension_dir.is_dir(),
            "pkglib_dir": self.pkglib_dir.is_dir(),
        }
        for label, exists in layout_exists.items():
            if not exists:
                problems.append(f"copied {label} is missing")

        self.layout_facts = {
            "copy_mode": self.copy_mode,
            "source_install_dir": str(self.toolchain.pg_bin_dir.parent),
            "copied_install_dir": str(self.install_dir),
            "pg_config_paths": resolved,
            "versions": versions,
            "layout_exists": layout_exists,
            "copied_libpq_path": str(libpq_path),
        }
        self.evidence.event("postgresql-install-layout-verified", **self.layout_facts, problems=problems)
        if problems:
            raise ScratchPostgresError("copied PostgreSQL installation layout verification failed: " + "; ".join(problems))

    def start(self) -> None:
        if self.started:
            raise ScratchPostgresError("scratch cluster is already started")
        self._tmp = tempfile.TemporaryDirectory(prefix=self.prefix)
        self.root = Path(self._tmp.name)
        self.data_dir = self.root / "data"
        self.socket_dir = self.root / "sock"
        self.log_path = self.root / "postgres.log"
        self.socket_dir.mkdir(mode=0o700)
        self.port = self._unused_port()

        self._copy_installation()
        self._verify_installation_layout()

        initdb = self._run(
            [
                str(self._copied_pg_executable("initdb")),
                "-D",
                str(self.data_dir),
                "--no-locale",
                "-E",
                "UTF8",
                "-U",
                "postgres",
                "--auth-local=trust",
            ],
            timeout=40,
        )
        self._expect(initdb, "initdb")

        assert self.data_dir is not None and self.socket_dir is not None and self.port is not None
        socket_sql = str(self.socket_dir).replace("'", "''")
        with (self.data_dir / "postgresql.conf").open("a", encoding="utf-8") as conf:
            conf.write("\n# W5 scratch harness: private Unix socket only.\n")
            conf.write("listen_addresses = ''\n")
            conf.write(f"unix_socket_directories = '{socket_sql}'\n")
            conf.write(f"port = {self.port}\n")
            for key, value in self.extra_conf.items():
                if not re.fullmatch(r"[A-Za-z0-9_.]+", key):
                    raise ScratchPostgresError(f"unsafe scratch PostgreSQL config key: {key!r}")
                escaped = str(value).replace("'", "''")
                conf.write(f"{key} = '{escaped}'\n")

        if self.auto_start_postmaster:
            self.start_postmaster()

    def start_postmaster(self) -> None:
        if self.started:
            raise ScratchPostgresError("scratch postmaster is already started")
        if self.data_dir is None or self.log_path is None:
            raise ScratchPostgresError("scratch cluster storage is not initialized")
        start = self._run(
            [
                str(self._copied_pg_executable("pg_ctl")),
                "-w",
                "-t",
                "25",
                "-D",
                str(self.data_dir),
                "-l",
                str(self.log_path),
                "start",
            ],
            timeout=35,
        )
        self._expect(start, "pg_ctl start")
        self.started = True
        self.evidence.event(
            "scratch-postgres-started",
            data_dir=str(self.data_dir),
            socket_dir=str(self.socket_dir),
            port=self.port,
            locked_source_bin_dir=str(self.toolchain.pg_bin_dir),
            copied_bin_dir=str(self.install_bin_dir),
            copy_mode=self.copy_mode,
        )

    def psql(self, sql: str, *, dbname: str = "postgres", user: str = "postgres", timeout: float = 20, label: str = "psql") -> CommandResult:
        self._require_started()
        assert self.socket_dir is not None and self.port is not None
        result = self._run(
            [
                str(self._copied_pg_executable("psql")),
                "-h",
                str(self.socket_dir),
                "-p",
                str(self.port),
                "-U",
                user,
                "-d",
                dbname,
                "-XAtq",
                "-v",
                "ON_ERROR_STOP=1",
                "-c",
                sql,
            ],
            timeout=timeout,
        )
        self.evidence.sql(
            label,
            sql,
            "ok" if result.exit_code == 0 else "error",
            exit_code=result.exit_code,
            stdout_preview=compact_bytes(result.stdout, 240),
            stderr_preview=compact_bytes(result.stderr, 240),
        )
        return result

    def postmaster_pid(self) -> int | None:
        if self.data_dir is None:
            return None
        try:
            first = (self.data_dir / "postmaster.pid").read_text(encoding="utf-8").splitlines()[0].strip()
            return int(first)
        except (OSError, ValueError, IndexError):
            return None

    def stop(self) -> None:
        if not self.started or self.data_dir is None:
            return
        pid_file = self.data_dir / "postmaster.pid"
        if pid_file.exists():
            fast = self._run(
                [
                    str(self._copied_pg_executable("pg_ctl")),
                    "-w",
                    "-t",
                    "15",
                    "-D",
                    str(self.data_dir),
                    "-m",
                    "fast",
                    "stop",
                ],
                timeout=25,
            )
            if fast.exit_code != 0 or pid_file.exists():
                immediate = self._run(
                    [
                        str(self._copied_pg_executable("pg_ctl")),
                        "-w",
                        "-t",
                        "10",
                        "-D",
                        str(self.data_dir),
                        "-m",
                        "immediate",
                        "stop",
                    ],
                    timeout=20,
                )
                self.evidence.event(
                    "scratch-postgres-fast-stop-incomplete",
                    fast_exit=fast.exit_code,
                    immediate_exit=immediate.exit_code,
                    pid_file_exists=pid_file.exists(),
                )
        self.started = False
        self.evidence.event("scratch-postgres-stopped", data_dir=str(self.data_dir))

    def close(self) -> None:
        try:
            self.stop()
        finally:
            if self._tmp is not None:
                self._tmp.cleanup()
                self._tmp = None

    def _require_started(self) -> None:
        if not self.started or self.socket_dir is None or self.port is None:
            raise ScratchPostgresError("scratch cluster is not started")
