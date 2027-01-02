#!/usr/bin/env python3
"""K1.1 independent two-round PG18.4 gate; no build, provider, or reusable cluster."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import ctypes as C
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import tomllib
from uuid import UUID

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'v30/tests/k0'), str(ROOT / 'v30/contracts/tools')]
# Already shipped K0 *test* utilities; no product or probe runtime imports.
import test_pg_boot as pg_boot
from test_native_boundary import Libpq
from rebuild import offline_profile, witness

MIGRATION = ROOT / 'v30/pg/migrations/0001_k1_schema.sql'
README = MIGRATION.with_name('README.md')
TMP = Path('/private/tmp')
SANDBOX = Path('/usr/bin/sandbox-exec')
PORT = '55484'
DEADLINE = "TIMESTAMPTZ '2099-01-01 00:00:00+00'"
PLPGSQL_SHA256 = 'ce9518ba9c3cb9c15cbdb125854ac821761ee84e97134982519a385199eaf48a'
SCHEMA = 'pgagent_v30'
OWNER = f'{SCHEMA}_owner'
GROUPS = {k: f'{SCHEMA}_{k}' for k in ('command', 'evaluation', 'execution', 'recovery', 'readonly')}
TABLES = ('sessions', 'session_binding', 'command_request', 'runs', 'run_pin',
          'input_snapshot', 'run_fact', 'decision', 'offer', 'evaluation', 'effect',
          'attempt', 'send_authorization', 'send_outcome', 'receipt', 'session_record',
          'stream_head', 'entry')
VIEW = 'public_stream_v1'
API = {
    'start_v1': ('uuid,text,bytea', 'command', 'K1.2'),
    'claim_decision_v1': ('uuid,bigint,text', 'evaluation', 'K1.3'),
    'accept_v1': ('uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text', 'evaluation', 'K1.4'),
    'claim_effect_v1': ('uuid,text', 'execution', 'K1.5'),
    'authorize_once_v1': ('uuid,integer,bigint,bigint,bytea,text', 'execution', 'K1.5'),
    'record_outcome_v1': ('uuid,integer,bigint,bigint,bytea,text', 'execution', 'K1.6'),
    'settle_v1': ('uuid,integer,bigint,bigint,text', 'execution', 'K1.6'),
}
PRIVILEGES = ('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER', 'MAINTAIN')
NOT_RUN = ['product_write_function_bodies', 'model_tool_cycle', 'cross_language',
           'real_owner', 'durable_wait', 'delegation', 'revocation', 'activation_replacement',
           'cleanup_debt', 'send_window_sigkill', 'blind_retry_control', 'pg_crash', 'backup_restore',
           'wrong_postgres_version_branch', 'extension_version_drift_branch', 'harness_shutdown_timeout_injection']


def require(ok, code):
    if not ok:
        raise ValueError(code)


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')) + '\n'


def ident(name):
    require(re.fullmatch(r'[a-z_][a-z0-9_]*', name), 'UNSAFE_IDENTIFIER')
    return '"' + name + '"'


def uuid(n):
    return f"'{UUID(int=n)}'::uuid"


def inputs(source, overlay):
    for path in (source, overlay):
        require(path.is_absolute() and path.resolve(strict=True) == path and path.is_dir()
                and not path.is_relative_to(ROOT) and not path.is_relative_to(TMP), 'UNSTABLE_INPUT_PATH')
    bundle = source / 'src/pgembed/pginstall'
    _, pg_hash, distribution = pg_boot.inputs(source, bundle)
    manifest = tomllib.loads(pg_boot.MANIFEST.read_text(encoding='utf-8'))
    ref = manifest['extensions']['k0_6_extension']
    require(ref['path'] == 'v30/contracts/pg/native-install.json', 'NATIVE_CONTRACT_PATH')
    pin_file = pg_boot.safe_file(ROOT, ref['path'])
    require(pg_boot.sha(pin_file) == ref['sha256'], 'NATIVE_CONTRACT_DIGEST')
    pin = json.loads(pin_file.read_bytes())
    require(pin['schema'] == 'v30-k0-6-native-install-v1' and pin['version'] == '0.1.0'
            and pin['schema_name'] == 'pgagent_native' and pin['inputs']['pg_distribution_sha256'] == pg_hash,
            'NATIVE_CONTRACT_IDENTITY')
    files = {f'extension/{n}': h for n, h in pin['artifacts']['control'].items()}
    files.update({f'lib/{n}': h for n, h in pin['artifacts']['modules'].items()})
    require(set(files) == {'extension/pgagent_blood.control', 'extension/pgagent_blood--0.1.0.sql',
                           'lib/pgagent_blood.dylib'}, 'NATIVE_OVERLAY_CONTRACT')
    require({p.relative_to(overlay).as_posix() for p in overlay.rglob('*')} == set(files) | {'extension', 'lib'},
            'NATIVE_OVERLAY_SET')
    for p in [overlay, *(overlay / name for name in ('extension', 'lib'))]:
        require(p.resolve() == p and p.is_dir() and not p.stat().st_mode & 0o222, 'OVERLAY_NOT_READ_ONLY')
    for name, expected in files.items():
        p = pg_boot.safe_file(overlay, name)
        require(not p.stat().st_mode & 0o222 and p.stat().st_nlink == 1 and pg_boot.sha(p) == expected,
                'OVERLAY_FILE_DRIFT')
    md = README.read_text(encoding='utf-8')
    for name, (types, group, owner_card) in API.items():
        matches = re.findall(r'^\| `' + name + r'\(([^\n]*)\)` \| `' + GROUPS[group] + r'` \| '
                             + re.escape(owner_card) + r': ', md, re.M)
        require(len(matches) == 1 and ','.join(a.strip().split()[-1] for a in matches[0].split(',')) == types,
                'ABI_REGISTRATION_DRIFT:' + name)
    # DO and the test-only fixture use the bundled PL/pgSQL, not a system fallback.
    bundled_modules = bundle / 'lib/postgresql'
    plpgsql = pg_boot.safe_file(bundle, 'lib/postgresql/plpgsql.dylib')
    require(pg_boot.sha(plpgsql) == PLPGSQL_SHA256, 'BUNDLED_PLPGSQL_DRIFT')
    require(not list(bundled_modules.glob('pgagent_blood*')), 'NATIVE_BUNDLE_SHADOW')
    return bundle, {'distribution': pg_hash, 'native_install': ref['sha256'], 'native_files': files,
                    'plpgsql': pg_boot.sha(plpgsql),
                    'libpq': distribution['artifacts']['lib/libpq.5.dylib'], 'manifest': pg_boot.sha(pg_boot.MANIFEST),
                    'migration': pg_boot.sha(MIGRATION), 'registry': pg_boot.sha(README),
                    'gate': pg_boot.sha(Path(__file__))}


class DB(Libpq):
    def __init__(self, bundle, sock):
        super().__init__(bundle / 'lib/libpq.5.dylib')
        self.sock = sock
        self.lib.PQexec.restype = C.c_void_p
        self.lib.PQexec.argtypes = [C.c_void_p, C.c_char_p]
        self.connections = []
        self.states = {}

    def connect(self, database, login, password, *, readiness=False):
        args = {'host': str(self.sock), 'port': PORT, 'user': login, 'dbname': database,
                'password': password, 'passfile': '/dev/null', 'connect_timeout': '2',
                'require_auth': 'scram-sha-256', 'sslmode': 'disable', 'gssencmode': 'disable',
                'options': '-c search_path=pg_catalog,pg_temp -c synchronous_commit=on -c statement_timeout=8000 -c lock_timeout=5000'}
        arr = C.c_char_p * (len(args) + 1)
        conn = self.connectdbParams(arr(*(k.encode() for k in args)), arr(*(v.encode() for v in args.values())), 0)
        if not conn or self.status(conn) != 0:
            if conn:
                self.finish(conn)
            require(readiness, 'SCRAM_CONNECT_FAILED:' + login)
            return None
        self.connections.append(conn)
        require(self.serverVersion(conn) == self.libVersion() == 180004, 'SERVER_LIBPQ_VERSION')
        require(self.scalar(conn, 'SELECT session_user') == login, 'LOGIN_IDENTITY')
        with socket.fromfd(self.socket(conn), socket.AF_UNIX, socket.SOCK_STREAM) as s:
            require(s.getpeername() == str(self.sock / ('.s.PGSQL.' + PORT)), 'UNIX_PEER')
        return conn

    def sql(self, conn, sql, *, label='', expected=None, field=None):
        res = self.lib.PQexec(conn, sql.encode())
        require(res, 'LIBPQ_NO_RESULT:' + label)
        try:
            status = self.resultStatus(res)
            if expected is not None:
                actual = (self.resultErrorField(res, ord('C')) or b'none').decode()
                require(label and label not in self.states and status == 7 and actual == expected,
                        f'SQLSTATE:{label}:expected={expected}:actual={actual}')
                if field:
                    key, value = field
                    require(self.resultErrorField(res, ord(key)) == value.encode(), 'DIAGNOSTIC_FIELD:' + label)
                self.states[label] = actual
                return []
            code = (self.resultErrorField(res, ord('C')) or b'none').decode()
            require(status in (1, 2), f'UNEXPECTED_SQLSTATE:{label}:{code}')
            return [[None if self.getisnull(res, row, col) else self.getvalue(res, row, col).decode()
                     for col in range(self.nfields(res))] for row in range(self.ntuples(res))]
        finally:
            self.clear(res)

    def yes(self, conn, sql, code):
        require(self.scalar(conn, sql) == 't', code)

    def create_login(self, admin, name, group=None):
        secret = secrets.token_hex(32)
        verifier = self.verifier(admin, secret, name)
        self.sql(admin, f'CREATE ROLE {ident(name)} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE '
                        f"NOREPLICATION NOBYPASSRLS PASSWORD '{verifier}'", label='create-test-login')
        if group:
            self.sql(admin, f'GRANT {ident(group)} TO {ident(name)}')
        return secret

    def close_all(self):
        for conn in reversed(self.connections):
            self.finish(conn)


@contextmanager
def cluster(root, bundle, overlay):
    sock, data = root / 'sock', root / 'data'
    sock.mkdir(mode=0o700)
    secret = secrets.token_hex(32)
    env = pg_boot.dev_env(root) | {'TMPDIR': str(root), 'TZ': 'UTC'}
    init = subprocess.run([bundle / 'bin/initdb', '-D', data, '--no-instructions',
                           '--auth-local=scram-sha-256', '--auth-host=reject', '--locale=C', '--encoding=UTF8',
                           '--username=k11_install', '--pwfile=/dev/fd/0'], env=env, cwd=root,
                          input=(secret + '\n').encode(), capture_output=True, timeout=40)
    with (root / 'initdb.log').open('xb') as log:
        log.write(init.stdout + init.stderr)
    require(init.returncode == 0, 'INITDB_FAILED')
    libpath = f"{overlay / 'lib'}:{bundle / 'lib/postgresql'}"
    opts = {'listen_addresses': '', 'unix_socket_permissions': '0700', 'shared_preload_libraries': '',
            'session_preload_libraries': '', 'local_preload_libraries': '',
            'extension_control_path': str(overlay), 'dynamic_library_path': libpath,
            'password_encryption': 'scram-sha-256', 'log_statement': 'none',
            'log_min_error_statement': 'panic', 'log_min_duration_statement': '-1', 'log_line_prefix': '%e '}
    argv = [bundle / 'bin/postgres', '-D', data, '-k', sock, '-p', PORT]
    for k, v in opts.items():
        argv.extend(('-c', f'{k}={v}'))
    sock_file = sock / ('.s.PGSQL.' + PORT)
    db = DB(bundle, sock)
    with (root / 'postgres.log').open('xb') as log:
        server = subprocess.Popen(argv, env=env, cwd=root, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        try:
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline and server.poll() is None:
                if sock_file.exists():
                    st = sock_file.lstat()
                    require(stat.S_ISSOCK(st.st_mode) and st.st_uid == os.getuid() and stat.S_IMODE(st.st_mode) == 0o700,
                            'SOCKET_PERMISSIONS')
                    admin = db.connect('postgres', 'k11_install', secret, readiness=True)
                    if admin:
                        break
                time.sleep(0.05)
            else:
                raise ValueError('OWNED_POSTMASTER_NOT_READY')
            for option, expected in (('data_directory', str(data)), ('listen_addresses', ''),
                                     ('extension_control_path', str(overlay)), ('dynamic_library_path', libpath)):
                require(db.scalar(admin, 'SHOW ' + option) == expected, 'STARTUP_IDENTITY:' + option)
            db.yes(admin, "SELECT inet_server_addr() IS NULL AND inet_client_addr() IS NULL", 'TCP_NOT_ALLOWED')
            db.yes(admin, "SELECT current_setting('fsync')='on' AND current_setting('synchronous_commit')='on'",
                   'PG_DURABILITY_SETTINGS')
            yield db, admin, secret
        finally:
            db.close_all()
            if server.poll() is None:
                pidfile = data / 'postmaster.pid'
                if pidfile.exists():
                    owner, actual, *_ = pidfile.read_text().splitlines()
                    require(owner == str(server.pid) and actual == str(data), 'POSTMASTER_NOT_OWNED')
                server.send_signal(signal.SIGINT)
            require(server.wait(timeout=20) == 0 and not (data / 'postmaster.pid').exists()
                    and not sock_file.exists(), 'OWNED_POSTMASTER_NOT_CLEAN')


def initialize(db, admin, secret, overlay):
    migration = MIGRATION.read_text(encoding='utf-8')

    def failure(label, code, before='', field=None):
        db.sql(admin, 'BEGIN')
        if before:
            db.sql(admin, before)
        db.sql(admin, migration, label=label, expected=code, field=field)
        require(db.transactionStatus(admin) == 3, 'MIGRATION_FAILURE_NOT_ABORTED')
        db.sql(admin, 'ROLLBACK')
        db.yes(admin, "SELECT to_regnamespace('pgagent_v30') IS NULL AND NOT EXISTS "
               "(SELECT FROM pg_roles WHERE rolname ~ '^pgagent_v30_')", 'MIGRATION_RESIDUE:' + label)

    failure('extension.not_installed', '42704', field=('M', 'K1_EXTENSION_NOT_INSTALLED'))
    db.sql(admin, 'CREATE EXTENSION pgagent_blood')
    db.yes(admin, "SELECT extversion = '0.1.0' FROM pg_extension WHERE extname = 'pgagent_blood'", 'EXTENSION_VERSION')
    matches = subprocess.run(['/usr/sbin/lsof', '-nP', '-a', '-p', str(db.backendPID(admin)), '-d', 'txt', '-Fn'],
                             capture_output=True, text=True, timeout=10, env=pg_boot.dev_env(db.sock.parent))
    expected_module = overlay / 'lib/pgagent_blood.dylib'
    require(matches.returncode == 0 and [s[1:] for s in matches.stdout.splitlines()
                                         if s.startswith('n') and Path(s[1:]).name == expected_module.name]
            == [str(expected_module)], 'NATIVE_MODULE_PATH')
    failure('extension.detached_function', '55000',
            'ALTER EXTENSION pgagent_blood DROP FUNCTION pgagent_native.check_offer(bytea,bytea,bigint,integer)',
            ('M', 'K1_EXTENSION_CONTRACT_MISMATCH'))
    failure('role.partial_set', '55000', 'CREATE ROLE pgagent_v30_command NOLOGIN', ('M', 'K1_ROLE_SET_PARTIAL'))
    all_roles = '; '.join(f'CREATE ROLE {ident(r)} NOLOGIN NOINHERIT' for r in (OWNER, *GROUPS.values()))
    for case, grant in (
        ('database_temp', 'GRANT TEMPORARY ON DATABASE postgres TO pgagent_v30_readonly'),
        ('public_usage', 'GRANT USAGE ON SCHEMA public TO pgagent_v30_command'),
        ('table_default', 'ALTER DEFAULT PRIVILEGES FOR ROLE pgagent_v30_owner GRANT SELECT ON TABLES TO pgagent_v30_readonly'),
        ('function_default', 'ALTER DEFAULT PRIVILEGES FOR ROLE pgagent_v30_owner GRANT EXECUTE ON FUNCTIONS TO pgagent_v30_command'),
    ):
        failure('role.reused_' + case, '55000', all_roles + '; ' + grant, ('M', 'K1_ROLE_GRANT_DRIFT'))
    db.sql(admin, 'BEGIN;\n' + migration + '\nCOMMIT', label='product-migration')
    db.sql(admin, 'BEGIN;\n' + migration, label='migration.repeated', expected='42P06', field=('M', 'K1_PRODUCT_SCHEMA_EXISTS'))
    db.sql(admin, 'ROLLBACK')
    db.sql(admin, 'CREATE DATABASE k11_fixture')
    fa = db.connect('k11_fixture', 'k11_install', secret)
    db.sql(fa, 'CREATE EXTENSION pgagent_blood')
    db.sql(fa, 'BEGIN;\n' + migration + '\nCOMMIT', label='fixture-migration')
    return fa


def acl_catalog(db, a):
    roles = [OWNER, *GROUPS.values()]
    roles_sql = ','.join("'" + r + "'" for r in roles)
    result = db.sql(a, 'SELECT rolname::text, rolcanlogin, rolinherit, rolsuper, rolcreatedb, rolcreaterole, '
                    'rolreplication, rolbypassrls FROM pg_roles WHERE rolname IN (' + roles_sql + ') ORDER BY rolname')
    require(result == [[r] + ['f'] * 7 for r in sorted(roles)], 'ROLE_FLAGS')
    db.yes(a, 'SELECT NOT EXISTS (SELECT FROM pg_auth_members m JOIN pg_roles r '
           'ON r.oid IN (m.member,m.roleid) WHERE r.rolname IN (' + roles_sql + '))', 'PRODUCT_ROLE_MEMBERSHIPS')
    db.yes(a, "SELECT nspowner = 'pgagent_v30_owner'::regrole FROM pg_namespace WHERE nspname='pgagent_v30'", 'SCHEMA_OWNER')
    db.yes(a, "SELECT count(*)=1 FROM pg_namespace WHERE nspname ~ '^pgagent_v30'", 'SINGLE_PRODUCT_SCHEMA')
    relations = db.sql(a, "SELECT relname::text,relkind::text,pg_get_userbyid(relowner) FROM pg_class "
                       "WHERE relnamespace='pgagent_v30'::regnamespace AND relkind <> 'i' ORDER BY relname")
    require(relations == sorted([[n, 'r', OWNER] for n in TABLES] + [[VIEW, 'v', OWNER]]), 'RELATION_MATRIX')
    db.yes(a, "SELECT NOT EXISTS (SELECT FROM pg_proc WHERE pronamespace='pgagent_v30'::regnamespace)", 'PRODUCT_ROUTINES')
    db.yes(a, "SELECT NOT EXISTS (SELECT FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
           "WHERE c.relnamespace='pgagent_v30'::regnamespace AND NOT t.tgisinternal)", 'PRODUCT_USER_TRIGGER')
    db.yes(a, "SELECT count(*)=1 AND bool_and(r.rulename='_RETURN') FROM pg_rewrite r "
           "JOIN pg_class c ON c.oid=r.ev_class WHERE c.relnamespace='pgagent_v30'::regnamespace", 'PRODUCT_WRITE_RULE')
    db.yes(a, "SELECT NOT EXISTS (SELECT FROM pg_namespace n CROSS JOIN LATERAL "
           "aclexplode(coalesce(n.nspacl,acldefault('n',n.nspowner))) x WHERE n.nspname='pgagent_v30' AND x.grantee=0)",
           'PUBLIC_SCHEMA_ACL')
    db.yes(a, "SELECT NOT EXISTS (SELECT FROM pg_class c CROSS JOIN LATERAL "
           "aclexplode(coalesce(c.relacl,acldefault('r',c.relowner))) x WHERE c.relnamespace='pgagent_v30'::regnamespace "
           "AND c.relkind IN ('r','v') AND x.grantee=0)", 'PUBLIC_RELATION_ACL')
    db.yes(a, "SELECT NOT EXISTS (SELECT FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid "
           "WHERE c.relnamespace='pgagent_v30'::regnamespace AND a.attnum>0 AND NOT a.attisdropped AND a.attacl IS NOT NULL)",
           'UNEXPECTED_COLUMN_ACL')
    db.yes(a, "SELECT count(*)=1 AND bool_and(NOT EXISTS (SELECT FROM aclexplode(defaclacl) a WHERE a.grantee=0)) "
           "FROM pg_default_acl WHERE defaclrole='pgagent_v30_owner'::regrole AND defaclnamespace=0 AND defaclobjtype='f'",
           'PUBLIC_FUNCTION_DEFAULT_ACL')
    db.yes(a, "SELECT reloptions @> ARRAY['security_barrier=true'] FROM pg_class WHERE oid='pgagent_v30.public_stream_v1'::regclass", 'PROJECTION_BARRIER')
    return relations


def seed(db, a, *, product):
    # Trusted fixture installation only. The migration and all runtime roles have no such path.
    db.sql(a, 'BEGIN')
    for n in (1, 2, 3, 4):
        db.sql(a, f'INSERT INTO {SCHEMA}.sessions (session_id, principal_id, workspace_id) VALUES ({uuid(n)}, {uuid(20+n)}, {uuid(30+n)})')
    for n in (1, 2):
        run, session = uuid(100+n), uuid(n)
        db.sql(a, f"INSERT INTO {SCHEMA}.runs (run_id,session_id,stage,required_consumer,required_requirement,deadline) "
                  f"VALUES ({run},{session},'deciding','agent','policy',{DEADLINE})")
        db.sql(a, f"INSERT INTO {SCHEMA}.run_pin VALUES ({run},'agent','policy',sha256('policy'::bytea),'pin')")
        db.sql(a, f"INSERT INTO {SCHEMA}.input_snapshot VALUES ({run},'agent','policy','input',sha256('input'::bytea))")
        # Product positive projection uses run facts; fixture run starts its tested prefix at 1.
        producer = uuid(200+n)
        db.sql(a, f"INSERT INTO {SCHEMA}.run_fact VALUES ({run},1,{producer},'started','private')")
        db.sql(a, f"INSERT INTO {SCHEMA}.decision (run_id,point_no,trigger_fact_seq,revision,status) "
                  f"VALUES ({run},1,1,0,'open')")
        db.sql(a, f'UPDATE {SCHEMA}.runs SET fact_hi=1 WHERE run_id={run}')
        db.sql(a, f'INSERT INTO {SCHEMA}.stream_head (run_id,stream_epoch,hi) VALUES ({run},1,{1 if product else 0})')
        if product:
            db.sql(a, f"INSERT INTO {SCHEMA}.entry VALUES ({run},1,1,{producer},1,'public-{n}')")
    db.sql(a, 'COMMIT')


def roles_and_projection(db, a):
    clients = {}
    for k, group in GROUPS.items():
        login = 'k11_' + k
        clients[k] = db.connect('postgres', login, db.create_login(a, login, group))
    for label in ('b', 'unbound', 'inactive'):
        login = 'k11_' + label
        clients[label] = db.connect('postgres', login, db.create_login(a, login, GROUPS['readonly']))
    for n, label in ((1, 'readonly'), (2, 'b'), (4, 'inactive')):
        login = 'k11_' + label
        db.sql(a, f'INSERT INTO {SCHEMA}.session_binding SELECT {uuid(n)},{uuid(20+n)},oid,rolname, '
                  f"{'false' if n == 4 else 'true'} FROM pg_roles WHERE rolname='{login}'")
    matrix = {}
    for k, group in GROUPS.items():
        client = clients[k]
        login = 'k11_' + k
        effective = {}
        for role in (group, login):
            db.yes(a, f"SELECT has_schema_privilege('{role}','pgagent_v30','USAGE') AND NOT "
                   f"has_schema_privilege('{role}','pgagent_v30','CREATE') AND NOT "
                   f"has_schema_privilege('{role}','pgagent_native','USAGE') AND NOT "
                   f"has_database_privilege('{role}',current_database(),'TEMP,CREATE')", 'EFFECTIVE_SCHEMA:' + role)
            flags = db.sql(a, 'SELECT n, v, has_table_privilege(' + f"'{role}', 'pgagent_v30.'||n, v) "
                           f"FROM unnest(ARRAY{list(TABLES + (VIEW,))}) n CROSS JOIN unnest(ARRAY{list(PRIVILEGES)}) v ORDER BY n,v")
            observed = [[n,v] for n,v,allow in flags if allow == 't']
            require(observed == ([[VIEW, 'SELECT']] if k == 'readonly' else []), 'EFFECTIVE_ACL:' + role)
            effective['group' if role == group else 'login'] = observed
        matrix[k] = effective
        for table in TABLES:
            path = SCHEMA + '.' + table
            col = db.scalar(a, f"SELECT attname FROM pg_attribute WHERE attrelid='{path}'::regclass AND attnum=1")
            for verb, sql in {
                'SELECT': f'SELECT * FROM {path} LIMIT 0', 'INSERT': f'INSERT INTO {path} DEFAULT VALUES',
                'UPDATE': f'UPDATE {path} SET {ident(col)}={ident(col)} WHERE false',
                'DELETE': f'DELETE FROM {path} WHERE false', 'TRUNCATE': f'TRUNCATE {path}',
            }.items():
                db.sql(client, sql, label=f'acl.{k}.{table}.{verb}', expected='42501')
        for suffix, sql in {
            'forge_fact': f"INSERT INTO {SCHEMA}.run_fact VALUES ({uuid(101)},2,{uuid(602)},'forged','not-a-fact')",
            'forge_authorization': f"INSERT INTO {SCHEMA}.send_authorization VALUES ({uuid(401)},1,1,1,sha256('request'::bytea))",
            'forge_receipt': f"INSERT INTO {SCHEMA}.receipt VALUES ({uuid(401)},1,'known','not-a-receipt')",
            'owner': f'SET ROLE {OWNER}', 'session_owner': f'SET SESSION AUTHORIZATION {OWNER}',
            'create': f'CREATE TABLE {SCHEMA}.bad (n integer)', 'temp': 'CREATE TEMP TABLE k11_bad (n integer)',
            'alter': f'ALTER TABLE {SCHEMA}.run_fact ADD COLUMN bad integer',
            'native': "SELECT pgagent_native.check_offer(NULL::bytea,NULL::bytea,0::bigint,0::integer)",
        }.items():
            db.sql(client, sql, label=f'acl.{k}.{suffix}', expected='42501')
        if k != 'readonly':
            db.sql(client, f'SELECT * FROM {SCHEMA}.{VIEW}', label=f'projection.{k}.denied', expected='42501')
    api_matrix = {}
    for name, (signature, group, card) in API.items():
        db.yes(a, f"SELECT to_regprocedure('{SCHEMA}.{name}({signature})') IS NULL", 'UNEXPECTED_ROUTINE:' + name)
        call = ','.join('NULL::' + t for t in signature.split(','))
        db.sql(clients[group], f'SELECT {SCHEMA}.{name}({call})', label=f'api.{name}.absent', expected='42883')
        api_matrix[name] = {'signature': signature, 'declared_group': group, 'card': card, 'installed': False}
    view = f'SELECT run_id::text,stream_epoch::text,seq::text,convert_from(public_frame,\'UTF8\') FROM {SCHEMA}.{VIEW}'
    for label, n in (('readonly', 1), ('b', 2)):
        c = clients[label]
        expected = [[str(UUID(int=100+n)), '1', '1', f'public-{n}']]
        require(db.sql(c, view) == expected, 'CROSS_PRINCIPAL_PROJECTION:' + label)
        db.sql(c, f'SET ROLE {GROUPS["readonly"]}; SET k11.claimed_principal TO \'other\'')
        require(db.sql(c, view) == expected, 'SPOOFED_PROJECTION:' + label)
        db.sql(c, 'RESET ROLE')
    for label in ('unbound', 'inactive'):
        require(db.sql(clients[label], view) == [], 'UNAUTHORIZED_PROJECTION:' + label)
    db.sql(a, f'UPDATE {SCHEMA}.session_binding SET active=false WHERE session_id={uuid(1)}')
    require(db.sql(clients['readonly'], view) == [], 'STALE_ACTIVE_PROJECTION')
    db.sql(a, f'UPDATE {SCHEMA}.session_binding SET active=true WHERE session_id={uuid(1)}')
    require(len(db.sql(clients['readonly'], view)) == 1, 'REACTIVATED_PROJECTION')
    db.sql(a, f'UPDATE {SCHEMA}.sessions SET active=false WHERE session_id={uuid(2)}')
    require(db.sql(clients['b'], view) == [], 'INACTIVE_SESSION_PROJECTION')
    db.sql(a, f'UPDATE {SCHEMA}.sessions SET active=true WHERE session_id={uuid(2)}')
    require(len(db.sql(clients['b'], view)) == 1, 'REACTIVATED_SESSION_PROJECTION')
    cols = db.sql(a, f"SELECT attname FROM pg_attribute WHERE attrelid='{SCHEMA}.{VIEW}'::regclass "
                  'AND attnum>0 AND NOT attisdropped ORDER BY attnum')
    require(cols == [[c] for c in ('run_id', 'stream_epoch', 'seq', 'public_frame')], 'PROJECTION_COLUMNS')
    return matrix, api_matrix


def constraint_cases(db, a):
    def reject(label, statement, code, *, field=None):
        db.sql(a, 'BEGIN')
        db.sql(a, statement, label=label, expected=code, field=field)
        require(db.transactionStatus(a) == 3, 'CONSTRAINT_NOT_ABORTED:' + label)
        db.sql(a, 'ROLLBACK')
    for ending in ('COMMIT', 'SET CONSTRAINTS ALL IMMEDIATE'):
        db.sql(a, 'BEGIN')
        db.sql(a, f"INSERT INTO {SCHEMA}.runs VALUES ({uuid(103)},{uuid(3)},'deciding',0,0,'','agent','policy',{DEADLINE})")
        db.sql(a, ending, label='pin.missing.' + ending.split()[0].lower(), expected='23503', field=('n', 'runs_required_pin_fk'))
        if ending != 'COMMIT':
            db.sql(a, 'ROLLBACK')
        db.yes(a, f'SELECT NOT EXISTS (SELECT FROM {SCHEMA}.runs WHERE run_id={uuid(103)})', 'ORPHAN_RUN')
    reject('pin.snapshot_without_pin', f"INSERT INTO {SCHEMA}.input_snapshot VALUES ({uuid(103)},'agent','policy','x',sha256('x'::bytea))", '23503')
    reject('pin.run_cross_run_slot',
           f"INSERT INTO {SCHEMA}.run_pin VALUES ({uuid(102)},'agent','different',sha256('x'::bytea),'x'); "
           f"UPDATE {SCHEMA}.runs SET required_requirement='different' WHERE run_id={uuid(101)}; "
           'SET CONSTRAINTS ALL IMMEDIATE', '23503', field=('n', 'runs_required_pin_fk'))
    reject('pin.active_run_duplicate', f"INSERT INTO {SCHEMA}.runs VALUES ({uuid(103)},{uuid(1)},'deciding',0,0,'','agent','policy',{DEADLINE})", '23505', field=('n', 'runs_one_active_session'))
    reject('run.infinite_deadline', f"UPDATE {SCHEMA}.runs SET deadline='infinity' WHERE run_id={uuid(101)}", '23514')
    reject('fact.null_frame', f"INSERT INTO {SCHEMA}.run_fact VALUES ({uuid(101)},2,{uuid(205)},'seed',NULL)", '23502', field=('c', 'private_frame'))
    reject('decision.duplicate', f'INSERT INTO {SCHEMA}.decision SELECT * FROM {SCHEMA}.decision WHERE run_id={uuid(101)}', '23505')
    reject('entry.position_duplicate', f'INSERT INTO {SCHEMA}.entry SELECT * FROM {SCHEMA}.entry WHERE run_id={uuid(101)}', '23505')
    reject('entry.producer_part_duplicate', f"INSERT INTO {SCHEMA}.entry VALUES ({uuid(101)},1,2,{uuid(201)},1,'copy')", '23505')
    reject('entry.producer_cross_run', f"INSERT INTO {SCHEMA}.entry VALUES ({uuid(101)},1,2,{uuid(202)},2,'other')", '23503')
    run = uuid(101)
    reject('entry.zero_position', f"INSERT INTO {SCHEMA}.entry VALUES ({run},1,0,{uuid(201)},2,'bad')", '23514')
    request = f"INSERT INTO {SCHEMA}.command_request VALUES ({uuid(21)},{uuid(1)},'dup','fixture','req',sha256('req'::bytea),'res')"
    reject('command.duplicate', request + ';' + request, '23505', field=('n', 'command_request_pkey'))
    reject('command.digest_mismatch', request.replace("sha256('req'::bytea)", "sha256('other'::bytea)"), '23514')
    evaluation = f"INSERT INTO {SCHEMA}.evaluation VALUES ({run},1,1,'charge')"
    reject('decision.try_duplicate', evaluation + ';' + evaluation, '23505', field=('n', 'evaluation_pkey'))
    reject('decision.try_limit', f"INSERT INTO {SCHEMA}.evaluation VALUES ({run},1,3,'charge')", '23514')
    offer = f"INSERT INTO {SCHEMA}.offer VALUES ({run},1,0,'offer')"
    reject('decision.offer_duplicate', offer + ';' + offer, '23505', field=('n', 'offer_pkey'))
    reject('decision.one_successor', f'INSERT INTO {SCHEMA}.decision (run_id,point_no,predecessor_point_no,'
           f"trigger_fact_seq,revision,status) VALUES ({run},2,1,1,0,'expired'),({run},3,1,1,0,'expired')", '23505')
    reject('stream.negative_head', f'UPDATE {SCHEMA}.stream_head SET hi=-1 WHERE run_id={run}', '23514')


def fixture_constraints(db, a):
    run, effect = uuid(101), uuid(402)
    add_effect = f"INSERT INTO {SCHEMA}.effect VALUES ({effect},{run},1,2,'authorized','request','r',clock_timestamp())"
    add_attempt = f"INSERT INTO {SCHEMA}.attempt VALUES ({effect},1,{uuid(501)},1,1,clock_timestamp())"
    add_auth = f"INSERT INTO {SCHEMA}.send_authorization VALUES ({effect},1,1,1,sha256('request'::bytea))"
    add_outcome = f"INSERT INTO {SCHEMA}.send_outcome VALUES ({effect},1,'unknown',NULL)"
    cases = (
        ('effect.duplicate_ordinal', [add_effect], add_effect.replace(str(UUID(int=402)), str(UUID(int=403))), '23505'),
        ('attempt.duplicate', [add_effect, add_attempt], add_attempt, '23505'),
        ('authorization.wrong_fence', [add_effect, add_attempt], add_auth.replace(',1,1,1,', ',1,1,2,'), '23503'),
        ('authorization.duplicate', [add_effect, add_attempt, add_auth], add_auth, '23505'),
        ('outcome.no_authorization', [add_effect, add_attempt], add_outcome, '23503'),
        ('outcome.invalid_kind', [add_effect, add_attempt, add_auth], add_outcome.replace("'unknown'", "'invalid'"), '23514'),
        ('receipt.unknown_is_not_known', [add_effect, add_attempt, add_auth, add_outcome],
         f"INSERT INTO {SCHEMA}.receipt VALUES ({effect},1,'known','forged-success')", '23503'),
    )
    for label, setup, statement, code in cases:
        db.sql(a, 'BEGIN')
        for s in setup:
            db.sql(a, s)
        db.sql(a, statement, label=label, expected=code)
        db.sql(a, 'ROLLBACK')
        db.yes(a, f'SELECT NOT EXISTS (SELECT FROM {SCHEMA}.effect WHERE effect_id={effect})', 'FIXTURE_PROBE_RESIDUE')
    db.sql(a, 'BEGIN')
    for statement in (add_effect, add_attempt, add_auth, add_outcome):
        db.sql(a, statement)
    db.sql(a, f"INSERT INTO {SCHEMA}.send_outcome VALUES ({effect},1,'known',sha256('late-evidence'::bytea)); "
              f"INSERT INTO {SCHEMA}.receipt VALUES ({effect},1,'known','settled')")
    db.yes(a, f'SELECT count(*)=2 FROM {SCHEMA}.send_outcome WHERE effect_id={effect}', 'UNKNOWN_EVIDENCE_NOT_RETAINED')
    db.sql(a, 'ROLLBACK')


def fixture(db, a):
    run, session, effect = uuid(101), uuid(1), uuid(401)
    # Seed already commits the trigger at fact_seq 1, with no public entry.
    producer_sql = "pg_catalog.lpad(pg_catalog.to_hex(pos),32,'0')::uuid"
    db.sql(a, f"""
        INSERT INTO {SCHEMA}.effect VALUES ({effect},{run},1,1,'known_outcome','request','reservation',clock_timestamp());
        INSERT INTO {SCHEMA}.attempt VALUES ({effect},1,{uuid(501)},1,1,clock_timestamp());
        INSERT INTO {SCHEMA}.send_authorization VALUES ({effect},1,1,1,sha256('request'::bytea));
        INSERT INTO {SCHEMA}.send_outcome VALUES ({effect},1,'known',sha256('evidence'::bytea));
        CREATE ROLE k11_fixture_writer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
        CREATE ROLE k11_fixture_observer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
        GRANT CONNECT ON DATABASE k11_fixture TO k11_fixture_writer, k11_fixture_observer;
        CREATE SCHEMA k1_fixture AUTHORIZATION k11_fixture_writer;
        REVOKE ALL ON SCHEMA k1_fixture FROM PUBLIC;
        GRANT USAGE ON SCHEMA {SCHEMA} TO k11_fixture_writer, k11_fixture_observer;
        GRANT SELECT ON ALL TABLES IN SCHEMA {SCHEMA} TO k11_fixture_observer;
        GRANT SELECT(session_id, record_hi), UPDATE(record_hi) ON {SCHEMA}.sessions TO k11_fixture_writer;
        GRANT SELECT(run_id, fact_hi, revision), UPDATE(fact_hi, revision) ON {SCHEMA}.runs TO k11_fixture_writer;
        GRANT SELECT(run_id, stream_epoch, hi), UPDATE(hi) ON {SCHEMA}.stream_head TO k11_fixture_writer;
        GRANT INSERT ON {SCHEMA}.run_fact, {SCHEMA}.session_record, {SCHEMA}.command_request,
                        {SCHEMA}.entry, {SCHEMA}.receipt TO k11_fixture_writer;
        SET ROLE k11_fixture_writer;
        CREATE FUNCTION k1_fixture.step_v1(mode text) RETURNS bigint
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $fn$
        DECLARE pos bigint; pub bigint; sess_pos bigint; producer uuid;
        BEGIN
          IF mode IS NULL OR mode NOT IN ('complete','private','public','bad_fact','bad_entry','bad_receipt','try_lock','try_session_lock') THEN
            RAISE EXCEPTION USING ERRCODE='22023', MESSAGE='FIXTURE_MODE';
          END IF;
          IF mode = 'try_lock' THEN
            PERFORM run_id FROM {SCHEMA}.runs WHERE run_id={run} FOR UPDATE NOWAIT;
            RETURN 0;
          ELSIF mode = 'try_session_lock' THEN
            PERFORM session_id FROM {SCHEMA}.sessions WHERE session_id={session} FOR UPDATE NOWAIT;
            RETURN 0;
          END IF;
          PERFORM session_id FROM {SCHEMA}.sessions WHERE session_id={session} FOR UPDATE;
          UPDATE {SCHEMA}.runs SET fact_hi=fact_hi+1, revision=revision+1 WHERE run_id={run}
            RETURNING fact_hi INTO STRICT pos;
          producer := {producer_sql};
          INSERT INTO {SCHEMA}.run_fact VALUES ({run},pos,producer,'test-fact',
            CASE WHEN mode='bad_fact' THEN NULL ELSE 'fixture-private'::bytea END);
          UPDATE {SCHEMA}.sessions SET record_hi=record_hi+1 WHERE session_id={session}
            RETURNING record_hi INTO STRICT sess_pos;
          INSERT INTO {SCHEMA}.session_record VALUES ({session},sess_pos,{run},producer);
          INSERT INTO {SCHEMA}.command_request VALUES ({uuid(21)},{session},'fixture-'||pos,'fixture',
            'request',sha256('request'::bytea),'result');
          IF mode IN ('complete','bad_entry','bad_receipt') THEN
            INSERT INTO {SCHEMA}.receipt VALUES ({effect},1,'known','settled');
          END IF;
          IF mode <> 'private' THEN
            UPDATE {SCHEMA}.stream_head SET hi=hi+1 WHERE run_id={run} AND stream_epoch=1
              RETURNING hi INTO STRICT pub;
            INSERT INTO {SCHEMA}.entry VALUES ({run},1,pub,producer,1,'fixture-public');
            IF mode='bad_entry' THEN
              INSERT INTO {SCHEMA}.entry VALUES ({run},1,pub+1,producer,1,'duplicate');
            END IF;
          END IF;
          RETURN pos;
        END
        $fn$;
        REVOKE ALL ON FUNCTION k1_fixture.step_v1(text) FROM PUBLIC;
        RESET ROLE;
        GRANT USAGE ON SCHEMA k1_fixture TO k11_fixture_observer;
        CREATE SCHEMA k1_default_probe AUTHORIZATION pgagent_v30_owner;
        SET ROLE pgagent_v30_owner;
        CREATE FUNCTION k1_default_probe.default_v1() RETURNS integer LANGUAGE sql AS 'SELECT 1';
        RESET ROLE;
    """, label='fixture-ddl')
    secret_actor = db.create_login(a, 'k11_actor')
    observer = db.connect('k11_fixture', 'k11_observer', db.create_login(a, 'k11_observer', 'k11_fixture_observer'))
    db.sql(a, "GRANT CONNECT ON DATABASE k11_fixture TO k11_actor; GRANT USAGE ON SCHEMA k1_fixture TO k11_actor; "
              'GRANT EXECUTE ON FUNCTION k1_fixture.step_v1(text) TO k11_actor; '
              'GRANT USAGE ON SCHEMA k1_default_probe TO k11_actor')
    writer = db.connect('k11_fixture', 'k11_actor', secret_actor)
    contender = db.connect('k11_fixture', 'k11_actor', secret_actor)
    db.yes(a, "SELECT NOT has_function_privilege('k11_actor','k1_default_probe.default_v1()','EXECUTE')", 'DEFAULT_FUNCTION_ACL')
    db.sql(writer, 'SELECT k1_default_probe.default_v1()', label='acl.fixture.default_function', expected='42501')
    db.sql(writer, f'INSERT INTO {SCHEMA}.run_fact DEFAULT VALUES', label='acl.fixture.direct_write', expected='42501')
    # The same admin is allowed to observe; the fixture writer cannot connect to product DB.
    db.yes(a, "SELECT NOT has_database_privilege('k11_actor','postgres','CONNECT') "
           "AND NOT has_database_privilege('k11_observer','postgres','CONNECT')", 'FIXTURE_PRODUCT_CONNECT')
    require(len({db.backendPID(writer), db.backendPID(contender), db.backendPID(observer)}) == 3, 'OBSERVER_CONNECTIONS')

    touched = ('sessions', 'runs', 'stream_head', 'run_fact', 'session_record', 'command_request', 'receipt', 'entry')
    def snapshot():
        return {t: db.sql(observer, f'SELECT to_jsonb(t)::text FROM {SCHEMA}.{t} t ORDER BY 1') for t in touched}

    counts_sql = (f'SELECT revision,fact_hi,(SELECT hi FROM {SCHEMA}.stream_head WHERE run_id={run}),'
                  f'(SELECT count(*) FROM {SCHEMA}.run_fact WHERE run_id={run}),'
                  f'(SELECT count(*) FROM {SCHEMA}.receipt),(SELECT count(*) FROM {SCHEMA}.entry),'
                  f'(SELECT count(*) FROM {SCHEMA}.session_record),(SELECT count(*) FROM {SCHEMA}.command_request),'
                  f'(SELECT record_hi FROM {SCHEMA}.sessions WHERE session_id={session}) '
                  f'FROM {SCHEMA}.runs WHERE run_id={run}')
    def counts():
        return [int(v) for v in db.sql(observer, counts_sql)[0]]
    def step(c, mode):
        return int(db.scalar(c, f"SELECT k1_fixture.step_v1('{mode}')"))

    before = snapshot()
    pre = counts()
    pid = db.backendPID(writer)
    db.sql(writer, 'BEGIN')
    require(step(writer, 'complete') == 2 and snapshot() == before, 'UNCOMMITTED_ROWS_VISIBLE')
    db.sql(contender, 'BEGIN')
    db.sql(contender, "SELECT k1_fixture.step_v1('try_lock')", label='atomicity.held_head', expected='55P03')
    db.sql(contender, 'ROLLBACK')
    db.sql(contender, "SELECT k1_fixture.step_v1('try_session_lock')", label='atomicity.held_session_head', expected='55P03')
    db.sql(writer, 'ROLLBACK')
    require(snapshot() == before, 'EXPLICIT_ROLLBACK_PARTIAL')

    def failure(mode, label, code, field=None):
        initial = snapshot()
        db.sql(writer, 'BEGIN')
        db.sql(writer, f"SELECT k1_fixture.step_v1('{mode}')", label=label, expected=code, field=field)
        require(db.transactionStatus(writer) == 3, 'FIXTURE_NOT_ABORTED:' + label)
        db.sql(writer, 'SELECT 1', label=label+'.aborted', expected='25P02')
        db.sql(writer, 'ROLLBACK')
        require(db.transactionStatus(writer) == 0 and db.backendPID(writer) == pid and snapshot() == initial,
                'FIXTURE_PARTIAL_ROLLBACK:' + label)
    failure('bad_fact', 'atomicity.fact_append', '23502', ('c', 'private_frame'))
    failure('bad_entry', 'atomicity.late_entry', '23505', ('n', 'entry_producer_id_part_no_key'))
    require(step(writer, 'complete') == 2, 'REUSED_FACT_POSITION')
    positive = counts()
    require(positive == [v + 1 for v in pre] and db.scalar(observer, f'SELECT min(seq)::text FROM {SCHEMA}.entry') == '1',
            'COMPLETE_COMMIT_INCOMPLETE')
    failure('bad_receipt', 'atomicity.receipt_duplicate', '23505', ('n', 'receipt_pkey'))
    db.sql(writer, 'BEGIN; SAVEPOINT checkpoint')
    db.sql(writer, "SELECT k1_fixture.step_v1('bad_fact')", label='atomicity.savepoint', expected='23502')
    db.sql(writer, 'ROLLBACK TO SAVEPOINT checkpoint; COMMIT')
    require(counts() == positive and db.backendPID(writer) == pid, 'SAVEPOINT_PARTIAL')
    require(step(writer, 'private') == 3, 'PRIVATE_POSITION')
    private = counts()
    require(private == [positive[i] + (0 if i in (2,4,5) else 1) for i in range(len(pre))], 'PRIVATE_CONSUMED_PUBLIC_POSITION')
    require(step(contender, 'public') == 4, 'COMMITTED_HEAD_DID_NOT_ADVANCE')
    final = counts()
    require(final == [private[i] + (0 if i == 4 else 1) for i in range(len(pre))] and
            db.sql(observer, f'SELECT session_seq::text FROM {SCHEMA}.session_record ORDER BY session_seq') == [['1'], ['2'], ['3']] and
            db.sql(observer, f'SELECT seq::text FROM {SCHEMA}.entry ORDER BY seq') == [['1'], ['2']],
            'NONCONTIGUOUS_COMMITTED_PREFIX')
    return {'before': pre, 'complete': positive, 'private': private, 'after': final,
            'same_backend': True, 'independent_observer': True}


def one_round(root, source, overlay):
    bundle, pins = inputs(source, overlay)
    denied = root.with_name(root.name + '-denied')
    offline = witness(root, denied)
    require(offline == {'inet_denials': 8, 'private_unix': True, 'outside_unix_denied': True}, 'OFFLINE_GUARD')
    with cluster(root, bundle, overlay) as (db, admin, secret):
        fa = initialize(db, admin, secret, overlay)
        relations = acl_catalog(db, admin)
        seed(db, admin, product=True)
        seed(db, fa, product=False)
        matrix, api = roles_and_projection(db, admin)
        constraint_cases(db, admin)
        observed = fixture(db, fa)
        fixture_constraints(db, fa)
        db.yes(admin, "SELECT to_regnamespace('k1_fixture') IS NULL AND to_regnamespace('k1_default_probe') IS NULL", 'FIXTURE_LEAK')
        db.yes(admin, f'SELECT count(*)=2 FROM {SCHEMA}.runs', 'PRODUCT_RUN_DELTA')
        db.yes(admin, f'SELECT count(*)=2 FROM {SCHEMA}.entry', 'PRODUCT_ENTRY_DELTA')
        db.yes(admin, f'SELECT NOT EXISTS (SELECT FROM {SCHEMA}.receipt) AND NOT EXISTS (SELECT FROM {SCHEMA}.send_authorization) '
               f'AND (SELECT count(*) FROM {SCHEMA}.run_fact)=2', 'PRODUCT_PROTECTED_DELTA')
        states = db.states
    require(inputs(source, overlay)[1] == pins, 'ROUND_INPUT_DRIFT')
    return {'pins': pins, 'postgres_version_num': 180004, 'libpq_version_num': 180004, 'extension_version': '0.1.0',
            'relations': relations, 'functions': api, 'grants': matrix, 'sqlstates': states, 'atomicity': observed,
            'offline': offline, 'fsync': True, 'synchronous_commit': True, 'owned_postmaster_stopped': True}


def close_on_timeout(signum, _frame):
    raise OSError(f'K11_ROUND_SIGNAL:{signum}')


def run_child(argv, root):
    # TERM the owned Python child before giving up so it can unwind cluster()
    # and stop its own PG. subprocess.run(timeout=...) would instead SIGKILL it.
    child = subprocess.Popen(argv, env=pg_boot.dev_env(root), cwd=root,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    timed_out = False
    try:
        stdout, stderr = child.communicate(timeout=190)
    except subprocess.TimeoutExpired:
        timed_out = True
        child.terminate()
        try:
            stdout, stderr = child.communicate(timeout=30)
        except subprocess.TimeoutExpired as exc:
            for name, raw in (('stdout.partial', exc.stdout), ('stderr.partial', exc.stderr)):
                with (root / name).open('xb') as f:
                    f.write(raw or b'')
            raise ValueError('OWNED_ROUND_SHUTDOWN_UNCONFIRMED') from None
    for name, raw in (('stdout.json', stdout), ('stderr.log', stderr)):
        with (root / name).open('xb') as f:
            f.write(raw)
    require(not timed_out, 'ROUND_VALIDATION_TIMEOUT')
    return child.returncode, stdout


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pgembed-source', required=True, type=Path)
    parser.add_argument('--native-install', required=True, type=Path)
    parser.add_argument('--child', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.child:
            signal.signal(signal.SIGTERM, close_on_timeout)
            print(encoded(one_round(args.child, args.pgembed_source, args.native_install)), end='')
            return 0
        _, pins = inputs(args.pgembed_source, args.native_install)
        require(SANDBOX.is_file(), 'OFFLINE_GUARD_MISSING')
        require(os.statvfs(TMP).f_bavail * os.statvfs(TMP).f_frsize >= 12 * 1024**3, 'DISK_RESERVE_LOW')
        root = Path(tempfile.mkdtemp(prefix='pg30-k11-', dir=TMP))
        print(f'Private retained evidence: {root}', file=sys.stderr, flush=True)
        results = []
        for n in (1, 2):
            round_root = root / f'r{n}'
            round_root.mkdir(mode=0o700)
            round_root.with_name(round_root.name + '-denied').mkdir(mode=0o700)
            profile = round_root / 'offline.sb'
            profile.write_text(offline_profile(round_root), encoding='utf-8')
            argv = [SANDBOX, '-f', profile, Path(sys.executable).resolve(), '-B', Path(__file__).resolve(),
                    '--pgembed-source', args.pgembed_source, '--native-install', args.native_install, '--child', round_root]
            rc, stdout = run_child(argv, round_root)
            require(rc == 0, 'ROUND_FAILED:' + str(n))
            results.append(json.loads(stdout))
            require(results[-1]['pins'] == pins, 'ROUND_PINS_CHANGED')
        require(results[0] == results[1], 'SEMANTIC_ROUND_DRIFT')
        print(encoded({'schema': 'v30-k1-1-schema-writer-v1', 'status': 'pass', 'rounds': 2,
                       'observations': results[0], 'not_run': NOT_RUN}), end='')
        return 0
    except (pg_boot.GateError, ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, (ValueError, pg_boot.GateError)) else type(exc).__name__
        print(encoded({'schema': 'v30-k1-1-schema-writer-v1', 'status': 'fail', 'reason': reason, 'not_run': NOT_RUN}), end='')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
