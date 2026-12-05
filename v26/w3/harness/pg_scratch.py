"""Disposable PostgreSQL 18.4 scratch-cluster harness for W3 probes.

Every scratch run first copies the locked PostgreSQL installation into the
scratch area and then uses only the copied binaries.  This preserves the
locked sibling pgembed installation as read-only provenance while giving
candidate agents writable `share/postgresql/extension` and `lib/postgresql`
directories for CREATE EXTENSION probes.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import secrets
import tempfile
from typing import Any, Mapping

from .evidence import CommandResult, EvidenceLog, compact_bytes
from .toolchain import Toolchain, load_toolchain, pg_clean_env


class ScratchPostgresError(RuntimeError):
    pass


_EXTENSION_NAME = re.compile(r"\A[A-Za-z0-9_][A-Za-z0-9_-]*\Z")


class ScratchPostgres:
    """Lifecycle wrapper for one throwaway PostgreSQL cluster.

    The cluster listens only on its private Unix socket (listen_addresses is
    empty).  `port` is still assigned because PostgreSQL requires one and uses
    it in the socket filename.
    """

    def __init__(
        self,
        *,
        toolchain: Toolchain | None = None,
        evidence: EvidenceLog | None = None,
        prefix: str = "v26-w3-pg-",
        extra_conf: Mapping[str, str] | None = None,
        auto_start_postmaster: bool = True,
    ) -> None:
        self.toolchain = toolchain or load_toolchain()
        self.evidence = evidence or EvidenceLog("scratch-postgres", repo_root=self.toolchain.repo_root)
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
        # directory, so no TCP probe is needed.  A random high port still
        # reduces shared-memory key collisions between concurrent scratch
        # clusters; it is not a network listener.
        return 20_000 + secrets.randbelow(40_000)

    def _run(self, argv: list[str], *, timeout: float = 30) -> CommandResult:
        assert self.toolchain is not None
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

        writability = {
            "extension_dir": os.access(self.extension_dir, os.W_OK),
            "pkglib_dir": os.access(self.pkglib_dir, os.W_OK),
        }
        for label, writable in writability.items():
            if not writable:
                problems.append(f"copied {label} is not writable: {getattr(self, label)}")

        self.layout_facts = {
            "copy_mode": self.copy_mode,
            "source_install_dir": str(self.toolchain.pg_bin_dir.parent),
            "copied_install_dir": str(self.install_dir),
            "pg_config_paths": resolved,
            "versions": versions,
            "writability": writability,
        }
        self.evidence.event("postgresql-install-layout-verified", **self.layout_facts, problems=problems)
        if problems:
            raise ScratchPostgresError("copied PostgreSQL installation layout verification failed: " + "; ".join(problems))

    def install_extension_files(
        self,
        name: str,
        *,
        control: str,
        sql_files: Mapping[str, str],
    ) -> dict[str, str]:
        """Install control/sql files into the copied tree's extension directory.

        This writes only inside the scratch copy.  Candidate agents remain
        responsible for compiling and copying their shared library into
        `pkglibdir` themselves (usually via the copied PGXS installation).
        """
        self._require_installation()
        if not _EXTENSION_NAME.match(name):
            raise ScratchPostgresError(f"unsafe extension name for scratch installer: {name!r}")
        assert self.extension_dir is not None
        written: dict[str, str] = {}
        control_path = self.extension_dir / f"{name}.control"
        control_path.write_text(control, encoding="utf-8")
        written["control"] = str(control_path)
        for filename, content in sql_files.items():
            if Path(filename).name != filename or not filename.endswith(".sql"):
                raise ScratchPostgresError(f"unsafe extension SQL filename: {filename!r}")
            sql_path = self.extension_dir / filename
            sql_path.write_text(content, encoding="utf-8")
            written[filename] = str(sql_path)
        self.evidence.event("scratch-extension-files-installed", extension=name, files=written)
        return written

    def install_shared_library(self, source: Path, *, dest_name: str | None = None) -> Path:
        """Copy a candidate-built shared library into the scratch pkglibdir."""
        self._require_installation()
        assert self.pkglib_dir is not None
        if not source.is_file():
            raise ScratchPostgresError(f"shared library source does not exist: {source}")
        filename = dest_name or source.name
        if Path(filename).name != filename or not filename:
            raise ScratchPostgresError(f"unsafe shared-library destination name: {filename!r}")
        destination = self.pkglib_dir / filename
        shutil.copy2(source, destination)
        self.evidence.event(
            "scratch-shared-library-installed",
            source=str(source),
            destination=str(destination),
            bytes=destination.stat().st_size,
        )
        return destination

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
            conf.write("\n# W3 scratch harness: private Unix socket only.\n")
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

    def psql(self, sql: str, *, dbname: str = "postgres", timeout: float = 20, label: str = "psql") -> CommandResult:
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
                "postgres",
                "-d",
                dbname,
                "-XAt",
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

    def restart_fast(self, *, timeout: float = 35) -> CommandResult:
        self._require_started()
        assert self.data_dir is not None
        result = self._run(
            [
                str(self._copied_pg_executable("pg_ctl")),
                "-w",
                "-t",
                str(max(1, int(timeout - 5))),
                "-D",
                str(self.data_dir),
                "-m",
                "fast",
                "restart",
                "-l",
                str(self.log_path),
            ],
            timeout=timeout,
        )
        self.evidence.event("scratch-postgres-restart-attempted", exit_code=result.exit_code, duration_ms=result.record["duration_ms"], pid_file_exists=(self.data_dir / "postmaster.pid").exists())
        return result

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

    def _require_installation(self) -> None:
        if self.install_dir is None or self.extension_dir is None or self.pkglib_dir is None:
            raise ScratchPostgresError("isolated PostgreSQL installation is not initialized")

    def _require_started(self) -> None:
        if not self.started or self.socket_dir is None or self.port is None:
            raise ScratchPostgresError("scratch cluster is not started")
