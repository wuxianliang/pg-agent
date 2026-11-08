"""Single owner of M0's disposable PostgreSQL helper and fixture.

Uses the frozen s1 setup/identity-checked cleanup. Never uses PATH pg_ctl/psql,
shared .pgdata, provider credentials, or a TCP connection. Subcommands inherit
only this instance's sitecustomize bootstrap; runtime files are not evidence.
"""
from __future__ import annotations

from contextlib import ExitStack, closing
import os
from pathlib import Path
import shutil
import tempfile
import threading

from v25.harness.common import ContractError, ROOT, clean_env, private_file_excl


def _server_version(dsn):
    import psycopg2
    with closing(psycopg2.connect(dsn)) as connection:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute('SHOW server_version_num')
                return int(cursor.fetchone()[0])


class PrivateFixture:
    _lock = threading.Lock()

    def __init__(self, *, root: Path = ROOT):
        self.root = root.resolve()
        self.owner = threading.get_ident()
        self.state = 'NEW'
        self.stack = ExitStack()
        self.db = None
        self.directory = None
        self.environment = None
        self.cleanup_failed = False

    def _assert_owner(self):
        if threading.get_ident() != self.owner:
            raise ContractError('fixture_wrong_owner')

    def __enter__(self):
        self._assert_owner()
        if self.state != 'NEW' or not self._lock.acquire(blocking=False):
            raise ContractError('fixture_already_owned')
        self.state = 'STARTING'
        try:
            if shutil.disk_usage(tempfile.gettempdir()).free < 2 * 1024**3:
                raise ContractError('fixture_disk_floor')
            self.directory = Path(tempfile.mkdtemp(prefix='v25-m0-pg-')).resolve()
            self.directory.chmod(0o700)
            bootstrap = self.directory / 'bootstrap'
            bootstrap.mkdir(mode=0o700)
            private_file_excl(bootstrap / 'sitecustomize.py', (
                'import os\nfrom pathlib import Path\n'
                'try:\n'
                ' import server\n'
                ' server.PGDATA = Path(os.environ["V25_FIXTURE_PGDATA"]).resolve()\n'
                'except BaseException:\n'
                ' os.write(2, b"v25_private_pgdata_bootstrap_failed\\n")\n'
                ' os._exit(97)\n'
            ).encode())
            self.environment = clean_env()
            self.environment.update(
                V25_FIXTURE_PGDATA=str(self.directory / 'pgdata'),
                PYTHONPATH=os.pathsep.join((str(bootstrap), str(self.root))),
            )
            # s1 invokes its own helper with inherited os.environ. This scope
            # is serial and owns the complete mutation and restoration.
            original = dict(os.environ)
            os.environ.clear()
            os.environ.update(self.environment)
            self.stack.callback(self._restore_environment, original)
            from v24.s1 import setup_db as setup
            self.stack.enter_context(setup.server_helper_scope())
            self.db = setup.setup_db()
            self.stack.callback(self.db.cleanup)
            from psycopg2.extensions import parse_dsn
            params = parse_dsn(self.db.admin_dsn)
            if not params['host'].startswith('/'):
                raise ContractError('fixture_tcp_forbidden')
            self.server_version_num = _server_version(self.db.admin_dsn)
            if not 180000 <= self.server_version_num < 190000:
                raise ContractError('fixture_requires_pg18')
            self.state = 'ACTIVE'
            return self
        except BaseException as primary:
            self.state = 'FAILED'
            try:
                self.stack.close()
            except BaseException as cleanup:
                self.cleanup_failed = True
                primary.add_note('fixture_cleanup_failed: ' + type(cleanup).__name__)
            finally:
                try:
                    self._remove_runtime()
                finally:
                    self._lock.release()
            raise

    @staticmethod
    def _restore_environment(original):
        os.environ.clear()
        os.environ.update(original)

    def require_db(self):
        self._assert_owner()
        if self.state != 'ACTIVE':
            raise ContractError('fixture_not_active')
        return self.db

    def _remove_runtime(self):
        # PG artifacts are disposable runtime, not retained evidence. A failed
        # cleanup preserves them for inspection, never deletes by guessed PID.
        if self.directory is not None and not self.cleanup_failed:
            shutil.rmtree(self.directory)

    def __exit__(self, exc_type, exc, traceback):
        self._assert_owner()
        failure = None
        try:
            self.stack.close()
            self.state = 'CLOSED'
        except BaseException as cleanup:
            self.state = 'FAILED'
            self.cleanup_failed = True
            failure = cleanup
        finally:
            try:
                self._remove_runtime()
            except BaseException as removal:
                self.state = 'FAILED'
                if failure is None:
                    failure = removal
                else:
                    failure.add_note('runtime_removal_failed: ' + type(removal).__name__)
            finally:
                self._lock.release()
        if failure is not None:
            if exc is None:
                raise failure
            exc.add_note('fixture_cleanup_failed: ' + type(failure).__name__)
        return False
