#!/usr/bin/env python3
"""G9-2 formal A01-A10/B06 gate and legacy precheck entry.

No-argument invocation runs the formal gate against one disposable PostgreSQL
18.4 qualification cluster (plus isolated revocation clusters for B06), with
fresh sealed-AOT Store/Instance frames, real nested child calls, real
future/stream/backpressure/early-close/self-wake probes, barrier-synchronized
cancellations and revocations, and append-only private evidence. Exit code 0 is
only emitted after every A01-A10 and B06 positive/negative observation passes,
the Rust protocol oracle rebuilds deterministically, and every cluster cleanup
proof verifies. It does not grant G9-S1, L1+L2, or production PASS.

``--preflight`` keeps the narrower historical PRECHECK_ONLY lane and its exit
code 2 blocked behavior for non-preflight rounds. Precheck evidence is never
counted as formal PASS.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29 import migrations as db  # noqa: E402
from v29.wasm.pgagent_wasm import admission as old  # noqa: E402
from v29.tests.test_g9_async_static import declare  # noqa: E402

W = ROOT / 'v29/wasm/pgagent_wasm'
G9_ASYNC_VECTOR_JSON_SHA256 = 'fcea28bb2051d5bac9d374eb5a02b17b36876433e7d98987806037da0c1cf4e3'
PROFILE = 'v29-wasm-async-admission-profile-v1'
ASYNC = 'pgagent:fiber-async@1.0.0#fiber'
WIT_PIN = '2d19b45e9cd2b5c573d8d0875fafec8605b5a0bf6bff1562de2d321493884246'
DECLARED = {
    'a': '3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973',
    'b': '715efa46c51e469d321332d3a4bfb2d71498faa2e37663e91871b8fc8ac3e9bd',
    'c17': 'bf893856554e3de46e81f2dab41c2ba7f3b5ff91e2dec3057a1a3596a299d9ad',
    'moonbit': '581e9de061d79bdf49349b553754ba3593a9caf9bfb922f82c340f7086598d4d',
}
CONTRACT = W / 'async_native/contracts/pgagent-fiber-async-1.0.0-fiber'
SCRATCH = ROOT / 'v29/.scratch'


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def pinned(path: Path, pin: str) -> bytes:
    require(path.is_file() and not path.is_symlink(), 'fixture_absent')
    raw = path.read_bytes()
    require(sha(raw) == pin and not path.stat().st_mode & 0o022, 'fixture_drift')
    return raw


def require(ok: bool, code: str) -> None:
    if not ok:
        raise AssertionError(code)


class Evidence:
    def __init__(self) -> None:
        self.run = 'async-live-' + uuid.uuid4().hex
        self.phase = os.environ.get('G9_ROUND', 'preflight')
        require(self.phase in ('preflight', 'r1', 'r2'), 'round')
        self.head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip()
        self.dirty = sha(subprocess.check_output(['git', 'diff', '--binary', 'HEAD'], cwd=ROOT))
        self.out = ROOT / 'prompt-exports/g9' / self.head / self.phase / self.run
        require(self.out.resolve() == self.out, 'evidence_path')
        self.out.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.cases: dict[str, str] = {}
        self.database = None
        self.cleanup = None

    def write(self, name: str, obj: dict) -> str:
        raw = canonical(obj) + b'\n'
        path = self.out / name
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
        with os.fdopen(os.open(path, flags, 0o600), 'wb') as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        require(path.stat().st_mode & 0o777 == 0o600, 'evidence_permissions')
        return sha(raw)

    def observe(self, vector: str, name: str, positive: bool, ok: bool, **metrics) -> None:
        key = f'{vector}:{name}'
        require(key not in self.cases, 'duplicate_case')
        n = len(self.cases) + 1
        self.cases[key] = self.write(f'{n:03d}.json', {
            'case_id': key, 'vector_id': vector, 'positive': positive, 'stage': getattr(self, 'stage', 'live'),
            'candidate_sha': self.head, 'batch_index': n, 'db_run_id': self.database,
            'time': datetime.now(timezone.utc).isoformat(), 'metrics': metrics,
            'verdict': 'PASS' if ok else 'FAIL',
        })
        require(ok, key)


def sql_one(conn, statement: str, params=()):
    with conn.cursor() as cur:
        cur.execute(statement, params)
        row = cur.fetchone()
        require(row is not None and len(row) == 1 and cur.fetchone() is None, 'sql_cardinality')
        return row[0]


def sql_bytes(conn, statement: str, arg: bytes) -> dict:
    raw = bytes(sql_one(conn, statement, (arg,)))
    doc = json.loads(raw)
    require(isinstance(doc, dict), 'sql_response_type')
    return doc


def frame(component: bytes, input_bytes: bytes) -> bytes:
    return struct.pack('>II', len(component), len(input_bytes)) + component + input_bytes


def decode_response(raw: bytes) -> tuple[int, bytes]:
    require(len(raw) >= 5, 'response_header')
    status = raw[0]
    length = int.from_bytes(raw[1:5], 'big')
    require(len(raw) == 5 + length, 'response_length')
    return status, raw[5:]


def connect_roles(stack: ExitStack, cluster) -> dict:
    roles = {'loader': 'v29_loader_admin', 'migration': 'v29_migration_admin',
             'reader': 'v29_readonly', 'executor': 'v29_wasm_executor', 'plain': None}
    result = {}
    admin = stack.enter_context(closing(cluster.connect()))
    admin.autocommit = True
    for label, role in roles.items():
        login = 'g9l_' + uuid.uuid4().hex
        with admin.cursor() as cur:
            cur.execute(f'CREATE ROLE {login} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION')
            if role:
                cur.execute(f'GRANT {role} TO {login}')
        conn = stack.enter_context(closing(cluster.connect(login=login)))
        conn.autocommit = True
        result[label] = conn
    return result


def prepare_registration(conn) -> dict:
    from v29.wasm.pgagent_wasm import async_admission as aa
    registration = aa.registration_bytes()
    reply = sql_bytes(conn, 'SELECT pgagent_wasm.async_expected_contract_register(%s)', registration)
    require(reply['disposition'] in ('committed', 'replay'), 'registration')
    return json.loads(registration)


def policy_doc(artifact: str, build_id: str) -> dict:
    now = datetime.now(timezone.utc)
    return {
        'artifact_digest': artifact, 'build_id': build_id, 'environment': 'qualification',
        'not_before': (now - __import__('datetime').timedelta(minutes=5)).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'not_after': (now + __import__('datetime').timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'profile_id': PROFILE, 'target': 'pg18-aarch64-apple-darwin', 'v': 1,
        'work_order_id': str(uuid.uuid4()),
    }


def admit_binding(conns: dict, component: bytes) -> tuple[str, dict, dict, str]:
    """Create a real admission/approval/attestation binding for one component."""
    from v29.wasm.pgagent_wasm import async_admission as aa
    body = json.loads(aa.build_async_envelope(component))
    policy = policy_doc(body['artifact_digest'], str(uuid.uuid4()))
    published = sql_bytes(conns['loader'], 'SELECT pgagent_wasm.async_admission_policy_publish(%s)',
                          canonical(policy))
    require(published['disposition'] == 'committed', 'policy_commit')
    admitted = sql_bytes(conns['loader'], 'SELECT pgagent_wasm.artifact_admit(%s)', canonical(body))
    require(admitted['disposition'] == 'committed', 'admission_commit')
    approval = {'v': 1, 'admission_id': admitted['admission_id'],
                'artifact_b64': body['artifact_b64'],
                **{key: policy[key] for key in ('build_id', 'environment', 'target')}}
    approved = sql_bytes(conns['loader'], 'SELECT pgagent_wasm.async_admission_approve(%s)', canonical(approval))
    require(approved['disposition'] == 'committed', 'approval_commit')
    attestation = {'approval_id': approved['approval_id'], 'build_id': policy['build_id'],
                   'evidence_digest': sha(component), 'v': 1}
    attested = sql_bytes(conns['migration'], 'SELECT pgagent_wasm.async_admission_attest(%s)',
                         canonical(attestation))
    require(attested['disposition'] == 'committed', 'attestation_commit')
    gate = sql_one(conns['reader'], 'SELECT pgagent_wasm.async_admission_gate(%s::uuid)',
                   (admitted['admission_id'],))
    require(gate.get('status') == 'admitted', 'gate_not_admitted')
    return admitted['admission_id'], policy, approved, published['policy_id']



class FormalEvidence(Evidence):
    """Formal A01-A10/B06 evidence. Distinct from the precheck Evidence lane."""

    def __init__(self) -> None:
        super().__init__()
        self.stage = 'formal'
        self.vector_cases: dict[str, str] = {}
        self.observed: list[tuple[str, bool]] = []
        self.extra_cleanup: list[dict] = []

    def observe(self, vector: str, name: str, positive: bool, ok: bool, layer: str = 'PG',
                input_sha256: str | None = None, output_sha256: str | None = None,
                **metrics) -> None:
        key = f'{vector}:{name}'
        require(key not in self.vector_cases, 'duplicate_case')
        n = len(self.vector_cases) + 1
        checks = {'ok': bool(ok), **metrics}
        record = {
            'case_id': key, 'vector_id': vector, 'subcase': name,
            'positive': bool(positive), 'layer': layer, 'stage': 'formal',
            'candidate_sha': self.head, 'dirty_tree_digest': self.dirty,
            'batch_index': n, 'db_run_id': self.database,
            'time': datetime.now(timezone.utc).isoformat(),
            'profile': 'g9', 'lane': 'g9-2-formal-A01-A10-B06',
            'argv': list(sys.argv), 'env_whitelist': sorted(
                k for k in ('HOME', 'PATH', 'TMPDIR', 'G9_ROUND', 'VIRTUAL_ENV',
                            'PGRX_PG_CONFIG_PATH', 'G9_ASYNC_EXECUTOR_LIBRARY')
                if k in os.environ),
            'input_sha256': input_sha256 or sha(canonical({'vector': vector, 'subcase': name})),
            'output_sha256': output_sha256 or sha(canonical(checks)),
            'checks': checks, 'exit_code': 0 if ok else 1,
            'verdict': 'PASS' if ok else 'FAIL',
        }
        checksum = self.write(f'{n:03d}.json', record)
        self.vector_cases[key] = checksum
        self.cases[key] = checksum
        self.observed.append((vector, bool(positive)))
        require(ok, key)


class FormalContext:
    pass


_FG_V1_SQL = 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)'
_FG_CHILD_SQL = 'SELECT pgagent_wasm.execute_async_child_step(%s::uuid,%s)'
_FG_VEC_SQL = 'SELECT pgagent_wasm.run_async_vector_probe(%s::uuid,%s,%s,%s)'
_FG_DIAG_SQL = 'SELECT pgagent_wasm.read_async_exec_diag(%s)'


def _fg_cmd(conn, statement: str, args=None) -> None:
    with conn.cursor() as cur:
        cur.execute(statement, args)


def _fg_rollback(conn) -> None:
    if conn is None or getattr(conn, 'closed', 1):
        return
    try:
        _fg_cmd(conn, 'ROLLBACK')
    except Exception:
        pass


def _fg_refuse(conn, statement: str, args=None) -> tuple[str | None, str]:
    try:
        _fg_cmd(conn, statement, args)
    except Exception as exc:
        state = getattr(exc, 'pgcode', None)
        raw = str(getattr(exc, 'pgerror', '') or str(exc))
        first = raw.strip().splitlines()[0][:160] if raw.strip() else ''
        _fg_rollback(conn)
        return state, first
    _fg_rollback(conn)
    return 'returned', ''


def _fg_next_case(ctx) -> int:
    ctx.case_seq += 1
    return ctx.case_seq


def _fg_begin_case(conn, case: int, mode: str | None = None, timeout_ms: int | None = None) -> None:
    _fg_cmd(conn, 'BEGIN')
    sql_one(conn, "SELECT set_config('pgagent_wasm.g9_probe_case',%s,true)", (str(case),))
    if mode is not None:
        sql_one(conn, "SELECT set_config('pgagent_wasm.g9_probe_mode',%s,true)", (mode,))
    if timeout_ms is not None:
        sql_one(conn, "SELECT set_config('statement_timeout',%s,true)", (str(timeout_ms),))


def _fg_diag(conn, case: int):
    return sql_one(conn, _FG_DIAG_SQL, (case,))


def _fg_v1(conn, admission: str, component: bytes, payload: bytes) -> tuple[int, bytes]:
    raw = sql_one(conn, _FG_V1_SQL, (admission, frame(component, payload)))
    return decode_response(bytes(raw))


def _fg_child(conn, admission: str, component: bytes, payload: bytes) -> tuple[int, bytes]:
    raw = sql_one(conn, _FG_CHILD_SQL, (admission, frame(component, payload)))
    return decode_response(bytes(raw))


def _fg_vec(conn, admission: str, kind: int, grain: int, component: bytes, payload: bytes) -> tuple[int, bytes]:
    raw = sql_one(conn, _FG_VEC_SQL, (admission, kind, grain, frame(component, payload)))
    return decode_response(bytes(raw))


def _fg_wait_advisory_lock(obs, case: int, ctrl_pid: int, timeout_s: float = 6.0) -> int:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        with obs.cursor() as cur:
            cur.execute("SELECT pid FROM pg_locks WHERE locktype='advisory' AND classid=%s "
                        "AND objid=91 AND NOT granted", (case,))
            pids = [int(row[0]) for row in cur.fetchall()]
        for pid in pids:
            blockers = sql_one(obs, 'SELECT pg_blocking_pids(%s)', (pid,))
            if ctrl_pid in blockers:
                return pid
        time.sleep(0.01)
    raise AssertionError('advisory_lock_barrier_timeout')


def _fg_wait_relation_lock(obs, ctrl_pid: int, timeout_s: float = 6.0) -> int:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        with obs.cursor() as cur:
            cur.execute("SELECT pid FROM pg_locks WHERE locktype='relation' "
                        "AND relation='g7_query_fixture.scoped_rows'::regclass AND NOT granted")
            pids = [int(row[0]) for row in cur.fetchall()]
        for pid in pids:
            if pid == ctrl_pid:
                continue
            blockers = sql_one(obs, 'SELECT pg_blocking_pids(%s)', (pid,))
            if ctrl_pid in blockers:
                return pid
        time.sleep(0.01)
    raise AssertionError('relation_lock_barrier_timeout')


def _fg_audit_count(obs) -> int:
    return int(sql_one(obs, 'SELECT count(*) FROM pgagent_wasm.step_query_logs'))


def _fg_residual_locks(obs, pid: int) -> dict:
    return {
        'advisory': int(sql_one(obs, "SELECT count(*) FROM pg_locks WHERE pid=%s AND locktype='advisory'", (pid,))),
        'relation': int(sql_one(obs, "SELECT count(*) FROM pg_locks WHERE pid=%s AND locktype='relation'", (pid,))),
    }


def _fg_wait_pid_gone(obs, pid: int, timeout_s: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if sql_one(obs, 'SELECT count(*) FROM pg_stat_activity WHERE pid=%s', (pid,)) == 0:
            return True
        time.sleep(0.02)
    return False

def _fg_setup_environment(ev, library: Path, stack: ExitStack, work: Path, ctx,
                          label: str = 'formal', update_database: bool = True) -> FormalContext:
    from v29.tests.test_g9_async_static import fixtures

    ctx.case_seq = 1950000000
    ctx.library = library
    ctx.evidence = ev
    ctx.declared = dict(DECLARED)
    raw = fixtures()
    ctx.comp_a = declare(raw['a'])
    ctx.comp_b = declare(raw['b'])
    ctx.comp_c17 = declare(raw['c17'])
    require(sha(ctx.comp_a) == DECLARED['a'] and sha(ctx.comp_b) == DECLARED['b']
            and sha(ctx.comp_c17) == DECLARED['c17'], 'declared_component_drift')
    ctx.catalog = json.loads(pinned(ROOT / 'v29/wasm/vectors/g9-async.json', G9_ASYNC_VECTOR_JSON_SHA256))
    ctx.exp = {row['id']: row['expect'] for row in ctx.catalog['vectors']}
    ctx.work = work
    db.SCRATCH_ROOT = work
    cluster = db.ScratchCluster.create(ev.run + '-' + label, 'g9-' + label, g9_qualification=True)
    ctx.cluster = cluster
    if update_database:
        ev.database = cluster.database
    db._stage_g5_executor_extension(cluster.install_dir)
    db._stage_async_executor(cluster.install_dir, library, W / 'sql')
    admin = stack.enter_context(closing(cluster.connect()))
    ctx.admin = admin
    require(db._check_server_version(admin)[1] == 180004, 'pg_version')
    _fg_rollback(admin)
    registry = db._load_step_registry(profile='g9')
    applied = db._apply_registered_steps(admin, registry)
    require(applied == [1, 2, 3, 4, 5, *range(7, 29), 34, 35, 36], 'applied_versions')
    require(db._apply_registered_steps(admin, registry) == [], 'empty_replay')
    admin.autocommit = True

    _fg_cmd(admin, 'CREATE ROLE v29_g9_qual_diag LOGIN INHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS')
    _fg_cmd(admin, 'GRANT v29_wasm_executor TO v29_g9_qual_diag')
    _fg_cmd(admin, 'CREATE ROLE v29_g9_query_qual_executor LOGIN INHERIT NOSUPERUSER NOCREATEROLE NOCREATEDB NOREPLICATION NOBYPASSRLS')
    _fg_cmd(admin, 'GRANT v29_wasm_executor TO v29_g9_query_qual_executor')
    _fg_cmd(admin, 'CREATE SCHEMA g7_query_fixture')
    _fg_cmd(admin, 'CREATE TABLE g7_query_fixture.scoped_rows (owner_key integer NOT NULL, row_id integer PRIMARY KEY, value integer NOT NULL, visible boolean NOT NULL)')
    _fg_cmd(admin, 'INSERT INTO g7_query_fixture.scoped_rows VALUES (7,1,11,true),(7,2,22,true),(7,3,33,true),(7,4,44,false),(9,5,55,false)')
    _fg_cmd(admin, 'ALTER TABLE g7_query_fixture.scoped_rows ENABLE ROW LEVEL SECURITY')
    _fg_cmd(admin, 'ALTER TABLE g7_query_fixture.scoped_rows FORCE ROW LEVEL SECURITY')
    _fg_cmd(admin, 'CREATE POLICY qualifier_scope ON g7_query_fixture.scoped_rows FOR SELECT TO v29_readonly USING (visible)')
    _fg_cmd(admin, 'GRANT USAGE ON SCHEMA g7_query_fixture TO v29_readonly')
    _fg_cmd(admin, 'GRANT SELECT ON g7_query_fixture.scoped_rows TO v29_readonly')

    roles = connect_roles(stack, cluster)
    ctx.roles = roles
    ctx.loader = roles['loader']
    ctx.migration = roles['migration']
    ctx.reader = roles['reader']
    ctx.exec_conn = roles['executor']
    ctx.plain = roles['plain']
    for conn in (ctx.loader, ctx.migration):
        sql_one(conn, "SELECT set_config('statement_timeout','105s',false)")
    prepare_registration(ctx.migration)

    ctx.diag = stack.enter_context(closing(cluster.connect(login='v29_g9_qual_diag')))
    ctx.diag.autocommit = True
    ctx.qual = stack.enter_context(closing(cluster.connect(login='v29_g9_query_qual_executor')))
    ctx.qual.autocommit = True
    sql_one(ctx.qual, "SELECT set_config('statement_timeout','105s',false)")
    ctx.ctrl = stack.enter_context(closing(cluster.connect()))
    ctx.ctrl.autocommit = True
    ctx.obs = stack.enter_context(closing(cluster.connect()))
    ctx.obs.autocommit = True

    ctx.adm_a, _, _, _ = admit_binding(roles, ctx.comp_a)
    ctx.adm_b, _, _, _ = admit_binding(roles, ctx.comp_b)
    ctx.gate_a = sql_one(admin, 'SELECT pgagent_wasm.async_admission_gate(%s::uuid)', (ctx.adm_a,))
    ctx.gate_b = sql_one(admin, 'SELECT pgagent_wasm.async_admission_gate(%s::uuid)', (ctx.adm_b,))
    require(all(g['status'] == 'admitted' for g in (ctx.gate_a, ctx.gate_b)),
            'admission_gate_not_admitted')
    ctx.appr_a = ctx.gate_a['approval_id']
    ctx.appr_b = ctx.gate_b['approval_id']

    ctx.pin_a = sql_one(ctx.loader, 'SELECT pgagent_wasm.async_child_profile_pin_bind(%s::uuid,%s::uuid,1)',
                        (ctx.adm_a, ctx.appr_a))
    ctx.pin_b = sql_one(ctx.loader, 'SELECT pgagent_wasm.async_child_profile_pin_bind(%s::uuid,%s::uuid,1)',
                        (ctx.adm_b, ctx.appr_b))
    for pin in (ctx.pin_a, ctx.pin_b):
        _fg_cmd(ctx.loader, 'SELECT pgagent_wasm.async_child_profile_pin_open(%s::uuid)', (pin,))
    ctx.edge_ab = sql_one(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_bind(%s::uuid,%s::uuid,1,1)',
                          (ctx.pin_a, ctx.pin_b))
    _fg_cmd(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_open(%s::uuid)', (ctx.edge_ab,))

    qmanifest = json.loads((W / 'async_executor_ddl_manifest.json').read_bytes())['query_binding']
    req_q = dict(query_id=qmanifest['query_id'], query_version=1,
                 sql_text='SELECT r.row_id, r.value FROM g7_query_fixture.scoped_rows AS r WHERE r.owner_key = $1 AND r.row_id > $2 ORDER BY r.row_id',
                 sql_digest=qmanifest['sql_sha256'], role_name=qmanifest['role'],
                 param_schema_digest=qmanifest['param_schema_sha256'],
                 result_schema_digest=qmanifest['result_schema_sha256'],
                 max_rows=qmanifest['max_rows'], max_bytes=qmanifest['max_bytes'],
                 timeout_ms=qmanifest['timeout_ms'], supersedes_query_version=None, v=1)
    reply = sql_bytes(ctx.loader, 'SELECT pgagent_wasm.host_query_register(%s)', canonical(req_q))
    require(reply['disposition'] in ('committed', 'replay'), 'query_registration')

    ctx.query_input = bytes.fromhex(ctx.exp['A02']['query_input_hex'])
    ctx.expected_query = bytes.fromhex(ctx.exp['A02']['query_expected_payload_hex'])
    ctx.expected_stream = bytes.fromhex(ctx.exp['A04']['expected_stream_hex'])
    ctx.expected_child_typed = bytes.fromhex(ctx.exp['A07']['child_typed_error_hex'])
    return ctx

def _fg_formal_a01(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A01']
    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    ry = _fg_v1(ctx.diag, ctx.adm_a, ctx.comp_a, bytes.fromhex(exp['yield_input_hex']))
    _fg_cmd(ctx.diag, 'COMMIT')
    dy = _fg_diag(ctx.diag, case)
    ok_y = (ry == (exp['yield_expected_status'], bytes.fromhex(exp['yield_expected_payload_hex']))
            and dy is not None and dy['succeeded'] is True
            and dy['polls'] >= exp['yield_min_polls'] and 0 < dy['max_poll_us'] < 50000)
    ev.observe('A01', 'root-cooperative-yield-outer-poll', True, ok_y,
               status=ry[0], payload_sha256=sha(ry[1]),
               polls=dy['polls'] if dy else None,
               root_retries=dy['root_retries'] if dy else None,
               max_poll_us=dy['max_poll_us'] if dy else None)

    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    rc = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, bytes.fromhex(exp['child_input_hex']))
    _fg_cmd(ctx.diag, 'COMMIT')
    dc = _fg_diag(ctx.diag, case)
    ok_c = (rc == (exp['child_expected_status'], bytes.fromhex(exp['child_expected_payload_hex']))
            and dc is not None and dc['succeeded'] is True
            and dc['child_pushed'] == 1 and dc['child_completed'] == 1
            and dc['max_depth'] == exp['child_max_depth'])
    ev.observe('A01', 'real-child-entry-depth-two', True, ok_c,
               status=rc[0], payload_sha256=sha(rc[1]),
               child_pushed=dc['child_pushed'] if dc else None,
               child_completed=dc['child_completed'] if dc else None,
               max_depth=dc['max_depth'] if dc else None)

    st_unad, msg_unad = _fg_refuse(ctx.exec_conn, _FG_V1_SQL,
                                   (str(uuid.uuid4()), frame(ctx.comp_a, b'\x00abc')))
    ev.observe('A01', 'unadmitted-entry-refused-before-guest', False,
               st_unad == ctx.exp['A02']['unadmitted_sqlstate'],
               sqlstate=st_unad)

    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    rv1 = _fg_v1(ctx.diag, ctx.adm_a, ctx.comp_a, bytes.fromhex(exp['child_input_hex']))
    _fg_cmd(ctx.diag, 'COMMIT')
    dv1 = _fg_diag(ctx.diag, case)
    ev.observe('A01', 'v1-profile-does-not-enter-child', False,
               rv1 == (0, b'\xa0\x00AB') and dv1 is not None
               and dv1['child_pushed'] == 0 and dv1['max_depth'] == 1 and dv1['succeeded'] is True,
               status=rv1[0], payload_sha256=sha(rv1[1]),
               child_pushed=dv1['child_pushed'] if dv1 else None,
               max_depth=dv1['max_depth'] if dv1 else None)


def _fg_formal_a02(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A02']
    r_ab = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
    r_v1 = _fg_v1(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
    ok = (r_ab == (0, bytes.fromhex(exp['invoke_expected_payload_hex']))
          and r_v1 == (0, b'\xa0\x00AB'))
    ev.observe('A02', 'real-invoke-result-from-child-changes-parent', True, ok,
               status=r_ab[0], payload_sha256=sha(r_ab[1]),
               v1_payload_sha256=sha(r_v1[1]))

    qpid = int(sql_one(ctx.qual, 'SELECT pg_backend_pid()'))
    before = _fg_audit_count(ctx.obs)
    _fg_cmd(ctx.qual, 'BEGIN')
    rq = _fg_child(ctx.qual, ctx.adm_a, ctx.comp_a, bytes.fromhex(exp['query_input_hex']))
    during = _fg_audit_count(ctx.obs)
    _fg_cmd(ctx.qual, 'COMMIT')
    after = _fg_audit_count(ctx.obs)
    last_pid = int(sql_one(ctx.obs, 'SELECT backend_pid FROM pgagent_wasm.step_execution_links ORDER BY ctid DESC LIMIT 1'))
    ok_q = (rq == (0, bytes.fromhex(exp['query_expected_payload_hex']))
            and during == before and after == before + 1 and last_pid == qpid)
    ev.observe('A02', 'real-query-rls-audit-same-backend', True, ok_q,
               status=rq[0], payload_sha256=sha(rq[1]),
               audit_delta_before_commit=during - before,
               audit_delta_after_commit=after - before,
               backend_pid_matches=qpid == last_pid)

    hidden_input = b'\x0f\x01' + struct.pack('>ii', 9, 0)
    before2 = _fg_audit_count(ctx.obs)
    rh = _fg_child(ctx.qual, ctx.adm_a, ctx.comp_a, hidden_input)
    after2 = _fg_audit_count(ctx.obs)
    expected_empty = b'\x99\x88\x01\x00\x00\x00\x00'
    ev.observe('A02', 'rls-hidden-rows-excluded', True,
               rh == (0, expected_empty) and after2 == before2 + 1,
               status=rh[0], payload_sha256=sha(rh[1]),
               audit_delta=after2 - before2)

    outs = []
    for args in ((str(ctx.pin_a), 999, 1), (str(ctx.pin_a), 1, 2)):
        _fg_cmd(ctx.admin, 'BEGIN')
        _fg_cmd(ctx.admin, 'SET LOCAL ROLE v29_cordis_executor')
        try:
            with ctx.admin.cursor() as cur:
                cur.execute('SELECT * FROM pgagent_wasm._async_child_edge_check(%s::uuid,%s,%s)', args)
            outs.append('returned')
        except Exception as exc:
            outs.append(getattr(exc, 'pgcode', None))
        finally:
            _fg_rollback(ctx.admin)
    ev.observe('A02', 'wrong-target-handle-op-refused', False,
               outs == [exp['wrong_handle_sqlstate'], exp['wrong_handle_sqlstate']],
               sqlstates=outs)

    st_plain, _ = _fg_refuse(ctx.plain, _FG_CHILD_SQL, (ctx.adm_a, frame(ctx.comp_a, b'\x01AB')))
    ev.observe('A02', 'plain-role-refused-by-gate', False,
               st_plain == exp['plain_role_sqlstate'], sqlstate=st_plain)

    before = _fg_audit_count(ctx.obs)
    r_unqual = _fg_child(ctx.exec_conn, ctx.adm_a, ctx.comp_a, bytes.fromhex(exp['query_input_hex']))
    after = _fg_audit_count(ctx.obs)
    ev.observe('A02', 'query-without-qualification-refused', False,
               r_unqual[0] != 0 and after == before,
               status=r_unqual[0], payload_sha256=sha(r_unqual[1]),
               audit_delta=after - before)

    st_art, _ = _fg_refuse(ctx.exec_conn, _FG_V1_SQL, (ctx.adm_a, frame(ctx.comp_b, b'\x00abc')))
    ev.observe('A02', 'artifact-digest-mismatch-refused', False,
               st_art == '55000', sqlstate=st_art)

    r4096 = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x00' + b'a' * 4095)
    boundary_rows = []
    boundary_ok = r4096 == (0, b'\xb0' + b'a' * 4095)
    for size in (4097, 65529, 65530, 65536):
        rr = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x00' + b'a' * (size - 1))
        good = rr == (1, bytes.fromhex('01000800000000'))
        boundary_ok = boundary_ok and good
        boundary_rows.append({'size': size, 'ok': good, 'status': rr[0]})
    st_over, _ = _fg_refuse(ctx.exec_conn, _FG_CHILD_SQL,
                            (ctx.adm_a, struct.pack('>II', len(ctx.comp_a), 65537) + ctx.comp_a + b'a' * 65537))
    boundary_ok = boundary_ok and st_over == '22023'
    ev.observe('A02', 'transport-frame-64k-boundaries', False, boundary_ok,
               sizes=boundary_rows, input_4096_ok=r4096 == (0, b'\xb0' + b'a' * 4095),
               input_65537_sqlstate=st_over)


def _fg_formal_a03(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A03']
    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    rf = _fg_vec(ctx.diag, ctx.adm_a, 1, 0, ctx.comp_a, b'')
    _fg_cmd(ctx.diag, 'COMMIT')
    df = _fg_diag(ctx.diag, case)
    ok_f = (rf == (0, bytes.fromhex(exp['future_expected_wire_hex']))
            and bytes.fromhex(exp['future_expected_wire_hex']) == struct.pack('<I', exp['future_expected_u32'])
            and df is not None and df['succeeded'] is True
            and df['polls'] >= 2 and df['max_depth'] == 1)
    ev.observe('A03', 'future-yield-pending-then-single-consume', True, ok_f,
               status=rf[0], payload_sha256=sha(rf[1]),
               polls=df['polls'] if df else None,
               root_retries=df['root_retries'] if df else None,
               max_depth=df['max_depth'] if df else None)

    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    rq = _fg_vec(ctx.diag, ctx.adm_a, 2, 0, ctx.comp_a, b'')
    _fg_cmd(ctx.diag, 'COMMIT')
    dq = _fg_diag(ctx.diag, case)
    ok_q = (rq[0] != 0 and rq[1] == bytes.fromhex(exp['quiescent_reason_hex'])
            and dq is not None and dq['succeeded'] is False
            and 1 <= dq['polls'] <= exp['quiescent_max_polls'])
    ev.observe('A03', 'quiescent-future-no-wake-bounded-refusal', False, ok_q,
               status=rq[0], payload_sha256=sha(rq[1]),
               polls=dq['polls'] if dq else None)

    case = _fg_next_case(ctx)
    _fg_cmd(ctx.ctrl, 'SELECT pg_advisory_lock(%s, 91)', (case,))
    ctrl_pid = int(sql_one(ctx.ctrl, 'SELECT pg_backend_pid()'))
    box = {}
    def worker_future():
        conn = ctx.cluster.connect(login='v29_g9_qual_diag')
        conn.autocommit = True
        try:
            box['pid'] = int(sql_one(conn, 'SELECT pg_backend_pid()'))
            _fg_begin_case(conn, case, 'pause', 8000)
            try:
                rr = _fg_vec(conn, ctx.adm_a, 1, 0, ctx.comp_a, b'')
                box['result'] = ('returned', rr[0])
            except Exception as exc:
                box['sqlstate'] = getattr(exc, 'pgcode', None)
                box['msg'] = str(getattr(exc, 'pgerror', '') or str(exc)).splitlines()[0][:160]
                _fg_cmd(conn, 'ROLLBACK')
            box['diag'] = _fg_diag(conn, case)
            case_after = _fg_next_case(ctx)
            _fg_begin_case(conn, case_after, 'observe_root')
            box['healthy'] = _fg_vec(conn, ctx.adm_a, 1, 0, ctx.comp_a, b'')
            _fg_cmd(conn, 'COMMIT')
            box['healthy_pid'] = int(sql_one(conn, 'SELECT pg_backend_pid()'))
        finally:
            conn.close()
    with ThreadPoolExecutor(1) as pool:
        fut = pool.submit(worker_future)
        try:
            qpid = _fg_wait_advisory_lock(ctx.obs, case, ctrl_pid)
            box['barrier_pid'] = qpid
            box['blocked_by_ctrl'] = ctrl_pid in sql_one(ctx.obs, 'SELECT pg_blocking_pids(%s)', (qpid,))
            t0 = time.monotonic()
            box['cancel_ack'] = sql_one(ctx.obs, 'SELECT pg_cancel_backend(%s)', (qpid,))
            fut.result(timeout=12)
            box['cancel_ms'] = round((time.monotonic() - t0) * 1000, 2)
        finally:
            sql_one(ctx.ctrl, 'SELECT pg_advisory_unlock(%s, 91)', (case,))
    d_cancel = box.get('diag')
    ok_cancel = (box.get('sqlstate') == exp['cancel_sqlstate']
                 and d_cancel is not None and d_cancel['succeeded'] is False
                 and d_cancel['peer_cancel'] is True and d_cancel['pause_at_poll'] > 0
                 and box.get('healthy') == (0, bytes.fromhex(exp['future_expected_wire_hex']))
                 and box.get('pid') == box.get('healthy_pid'))
    ev.observe('A03', 'pending-future-peer-cancel-and-same-pid-recovery', False, ok_cancel,
               sqlstate=box.get('sqlstate'), pause_at_poll=d_cancel['pause_at_poll'] if d_cancel else None,
               peer_cancel=d_cancel['peer_cancel'] if d_cancel else None,
               cancel_ms=box.get('cancel_ms'), same_pid=box.get('pid') == box.get('healthy_pid'))

    _fg_cmd(ctx.diag, 'BEGIN')
    st_kind, _ = (None, '')
    try:
        _fg_vec(ctx.diag, ctx.adm_a, 99, 0, ctx.comp_a, b'')
        st_kind = 'returned'
    except Exception as exc:
        st_kind = getattr(exc, 'pgcode', None)
    finally:
        _fg_rollback(ctx.diag)
    ev.observe('A03', 'invalid-future-probe-kind-refused', False,
               st_kind == '22023', sqlstate=st_kind)

    for name, kind, min_retries_key, max_polls_key, reason_key in (
            ('empty-wake-no-business-progress-bounded', 5, None, 'empty_wake_max_polls', 'empty_wake_reason_hex'),
            ('repeated-self-wake-no-progress-bounded', 6, 'self_wake_min_retries', 'self_wake_max_polls', 'self_wake_reason_hex')):
        case = _fg_next_case(ctx)
        _fg_begin_case(ctx.diag, case, 'observe_root')
        rw = _fg_vec(ctx.diag, ctx.adm_a, kind, 0, ctx.comp_a, b'')
        _fg_cmd(ctx.diag, 'COMMIT')
        dw = _fg_diag(ctx.diag, case)
        ok_w = (rw[0] != 0 and rw[1] == bytes.fromhex(exp[reason_key])
                and dw is not None and dw['succeeded'] is False
                and 1 <= dw['polls'] <= exp[max_polls_key]
                and (min_retries_key is None or dw['root_retries'] >= exp[min_retries_key]))
        ev.observe('A03', name, False, ok_w,
                   status=rw[0], payload_sha256=sha(rw[1]),
                   polls=dw['polls'] if dw else None,
                   root_retries=dw['root_retries'] if dw else None)


def _fg_formal_a04(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A04']
    observed = []
    all_ok = True
    for grain in exp['grains']:
        case = _fg_next_case(ctx)
        _fg_begin_case(ctx.diag, case, 'observe_root')
        r = _fg_vec(ctx.diag, ctx.adm_a, 3, grain, ctx.comp_a, b'')
        _fg_cmd(ctx.diag, 'COMMIT')
        d = _fg_diag(ctx.diag, case)
        good = (r == (0, ctx.expected_stream)
                and d is not None and d['succeeded'] is True
                and d['polls'] >= exp['min_outer_polls']
                and d['root_retries'] >= exp['min_outer_polls'])
        all_ok = all_ok and good
        observed.append({'grain': grain, 'polls': d['polls'] if d else None,
                         'outer_retries': d['root_retries'] if d else None,
                         'ok': good})
    ev.observe('A04', 'stream-multichunk-varying-grain-eof', True,
               all_ok and sha(ctx.expected_stream) == exp['expected_stream_sha256'],
               grains=observed, stream_sha256=sha(ctx.expected_stream),
               chunk_count=exp['chunk_count'])

    early_expected = bytes.fromhex(exp['early_close_expected_payload_hex'])
    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    re = _fg_vec(ctx.diag, ctx.adm_a, 4, 0, ctx.comp_a, b'')
    _fg_cmd(ctx.diag, 'COMMIT')
    de = _fg_diag(ctx.diag, case)
    ok_early = (re == (0, early_expected) and de is not None and de['succeeded'] is True
                and len(early_expected) < len(ctx.expected_stream)
                and sha(early_expected) == exp['early_close_expected_sha256'])
    ev.observe('A04', 'producer-early-close-prefix-eof-clean', True, ok_early,
               status=re[0], payload_sha256=sha(re[1]),
               polls=de['polls'] if de else None,
               chunk_count=exp['early_close_chunk_count'])

    st_g0, _ = _fg_refuse(ctx.diag, _FG_VEC_SQL, (ctx.adm_a, 3, 0, frame(ctx.comp_a, b'')))
    st_gbig, _ = _fg_refuse(ctx.diag, _FG_VEC_SQL, (ctx.adm_a, 3, 4097, frame(ctx.comp_a, b'')))
    st_exec, _ = _fg_refuse(ctx.exec_conn, _FG_VEC_SQL, (ctx.adm_a, 3, 1, frame(ctx.comp_a, b'')))
    ev.observe('A04', 'invalid-grain-and-non-probe-principal-refused', False,
               st_g0 == exp['invalid_grain_sqlstate']
               and st_gbig == exp['invalid_grain_sqlstate']
               and st_exec == '42501',
               grain_zero=st_g0, grain_over=st_gbig, non_probe=st_exec)

    _fg_cmd(ctx.diag, 'BEGIN')
    st_wrong = None
    try:
        _fg_vec(ctx.diag, ctx.adm_a, 3, 1, ctx.comp_b, b'')
        st_wrong = 'returned'
    except Exception as exc:
        st_wrong = getattr(exc, 'pgcode', None)
    finally:
        _fg_rollback(ctx.diag)
    ev.observe('A04', 'wrong-artifact-vector-refused-before-stream', False,
               st_wrong == '55000', sqlstate=st_wrong)

def _fg_local_timeout(ctx) -> dict:
    exp = ctx.exp['A05']
    audit_before = _fg_audit_count(ctx.obs)
    _fg_cmd(ctx.ctrl, 'BEGIN')
    _fg_cmd(ctx.ctrl, 'LOCK TABLE g7_query_fixture.scoped_rows IN ACCESS EXCLUSIVE MODE')
    ctrl_pid = int(sql_one(ctx.ctrl, 'SELECT pg_backend_pid()'))
    qpid_holder = {}
    def worker_timeout():
        conn = ctx.cluster.connect(login='v29_g9_query_qual_executor')
        conn.autocommit = True
        try:
            qpid_holder['pid'] = int(sql_one(conn, 'SELECT pg_backend_pid()'))
            _fg_cmd(conn, 'BEGIN')
            sql_one(conn, "SELECT set_config('statement_timeout','1500ms',true)")
            try:
                rr = _fg_child(conn, ctx.adm_a, ctx.comp_a, bytes.fromhex(ctx.exp['A02']['query_input_hex']))
                qpid_holder['result'] = ('returned', rr[0])
            except Exception as exc:
                qpid_holder['sqlstate'] = getattr(exc, 'pgcode', None)
                qpid_holder['msg'] = str(getattr(exc, 'pgerror', '') or str(exc)).splitlines()[0][:160]
                _fg_cmd(conn, 'ROLLBACK')
            sql_one(conn, "SELECT set_config('statement_timeout','105s',false)")
            qpid_holder['healthy'] = _fg_child(conn, ctx.adm_a, ctx.comp_a, b'\x00ok')
            qpid_holder['same_pid'] = int(sql_one(conn, 'SELECT pg_backend_pid()')) == qpid_holder['pid']
        finally:
            conn.close()
    try:
        with ThreadPoolExecutor(1) as pool:
            fut = pool.submit(worker_timeout)
            try:
                qpid = _fg_wait_relation_lock(ctx.obs, ctrl_pid, timeout_s=1.2)
                qpid_holder['barrier_pid'] = qpid
                qpid_holder['blocked_by_ctrl'] = ctrl_pid in sql_one(ctx.obs, 'SELECT pg_blocking_pids(%s)', (qpid,))
                fut.result(timeout=12)
            finally:
                _fg_rollback(ctx.ctrl)
    finally:
        if not ctx.ctrl.closed:
            _fg_rollback(ctx.ctrl)
    audit_after = _fg_audit_count(ctx.obs)
    return {
        'sqlstate': qpid_holder.get('sqlstate'),
        'message': qpid_holder.get('msg', ''),
        'barrier_pid': qpid_holder.get('barrier_pid'),
        'blocked_by_ctrl': qpid_holder.get('blocked_by_ctrl', False),
        'healthy': qpid_holder.get('healthy'),
        'same_pid': qpid_holder.get('same_pid', False),
        'audit_delta': audit_after - audit_before,
    }


def _fg_formal_a05(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A05']
    case1 = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case1, 'observe_root')
    outcome = None
    try:
        rr = _fg_v1(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x02')
        outcome = ('ok', rr[0])
    except Exception as exc:
        outcome = ('error', getattr(exc, 'pgcode', None))
    finally:
        _fg_rollback(ctx.diag)
    d1 = _fg_diag(ctx.diag, case1)
    ok_obs = (d1 is not None and d1['mark_at_poll'] > 0
              and d1['root_retries'] > 0 and d1['pause_at_poll'] == 0)
    ev.observe('A05', 'root-observe-marker-reachable', True, ok_obs,
               mark_at_poll=d1['mark_at_poll'] if d1 else None,
               root_retries=d1['root_retries'] if d1 else None,
               outcome=str(outcome[0]))

    case2 = _fg_next_case(ctx)
    _fg_cmd(ctx.ctrl, 'SELECT pg_advisory_lock(%s, 93)', (case2,))
    col_state = None
    try:
        _fg_begin_case(ctx.diag, case2, 'observe_root')
        try:
            _fg_v1(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x02')
            col_state = 'returned'
        except Exception as exc:
            col_state = getattr(exc, 'pgcode', None)
        finally:
            _fg_rollback(ctx.diag)
    finally:
        sql_one(ctx.ctrl, 'SELECT pg_advisory_unlock(%s, 93)', (case2,))
    d2 = _fg_diag(ctx.diag, case2)
    ev.observe('A05', 'marker-collision-refused', False,
               col_state == exp['collision_sqlstate'] and d2 is not None and d2['succeeded'] is False,
               sqlstate=col_state, succeeded=d2['succeeded'] if d2 else None)

    def cancel_worker(mode: str, is_child: bool, payload: bytes):
        case = _fg_next_case(ctx)
        _fg_cmd(ctx.ctrl, 'SELECT pg_advisory_lock(%s, 91)', (case,))
        ctrl_pid = int(sql_one(ctx.ctrl, 'SELECT pg_backend_pid()'))
        box = {}
        def worker():
            conn = ctx.cluster.connect(login='v29_g9_qual_diag')
            conn.autocommit = True
            try:
                box['pid'] = int(sql_one(conn, 'SELECT pg_backend_pid()'))
                _fg_begin_case(conn, case, mode, 8000)
                try:
                    rr = (_fg_child(conn, ctx.adm_a, ctx.comp_a, payload) if is_child
                          else _fg_v1(conn, ctx.adm_a, ctx.comp_a, payload))
                    box['result'] = ('returned', rr[0])
                except Exception as exc:
                    box['sqlstate'] = getattr(exc, 'pgcode', None)
                    box['msg'] = str(getattr(exc, 'pgerror', '') or str(exc)).splitlines()[0][:160]
                    _fg_cmd(conn, 'ROLLBACK')
                box['diag'] = _fg_diag(conn, case)
                box['healthy'] = (_fg_child(conn, ctx.adm_a, ctx.comp_a, b'\x00ok')
                                  if is_child else _fg_v1(conn, ctx.adm_a, ctx.comp_a, b'\x00ok'))
                box['same_pid'] = int(sql_one(conn, 'SELECT pg_backend_pid()')) == box['pid']
            finally:
                conn.close()
        with ThreadPoolExecutor(1) as pool:
            fut = pool.submit(worker)
            try:
                qpid = _fg_wait_advisory_lock(ctx.obs, case, ctrl_pid)
                box['barrier_pid'] = qpid
                box['blocked_by_ctrl'] = ctrl_pid in sql_one(ctx.obs, 'SELECT pg_blocking_pids(%s)', (qpid,))
                t0 = time.monotonic()
                box['cancel_ack'] = sql_one(ctx.obs, 'SELECT pg_cancel_backend(%s)', (qpid,))
                fut.result(timeout=12)
                box['cancel_ms'] = round((time.monotonic() - t0) * 1000, 2)
            finally:
                sql_one(ctx.ctrl, 'SELECT pg_advisory_unlock(%s, 91)', (case,))
        d = box.get('diag')
        ok = (box.get('sqlstate') == exp['peer_cancel_sqlstate']
              and d is not None and d['succeeded'] is False and d['terminal'] is True
              and d['peer_cancel'] is exp['peer_cancel_flag'] and d['pause_at_poll'] > 0
              and box.get('healthy') == (0, b'\xb0ok') and box.get('same_pid') is True
              and box.get('blocked_by_ctrl') is True)
        if is_child:
            ok = ok and d['child_pushed'] == 1 and d['max_depth'] == 2
        return box, d, ok

    box, d, ok = cancel_worker('pause', False, b'\x02')
    ev.observe('A05', 'root-pause-peer-cancel-single-backend-recovery', False, ok,
               sqlstate=box.get('sqlstate'), pause_at_poll=d['pause_at_poll'] if d else None,
               cancel_ms=box.get('cancel_ms'), same_pid=box.get('same_pid', False),
               single_backend=box.get('pid') == box.get('barrier_pid'),
               blocker_verified=box.get('blocked_by_ctrl', False))
    box, d, ok = cancel_worker('pause_child', True, b'\x05')
    ev.observe('A05', 'child-pause-peer-cancel-single-backend-recovery', False, ok,
               sqlstate=box.get('sqlstate'), pause_at_poll=d['pause_at_poll'] if d else None,
               child_pushed=d['child_pushed'] if d else None,
               max_depth=d['max_depth'] if d else None,
               cancel_ms=box.get('cancel_ms'), same_pid=box.get('same_pid', False))

    lt = _fg_local_timeout(ctx)
    ok_lt = (lt['sqlstate'] == exp['local_timeout_sqlstate']
             and 'statement timeout' in lt['message']
             and lt['blocked_by_ctrl'] and lt['healthy'] == (0, b'\xb0ok')
             and lt['same_pid'] and lt['audit_delta'] == 0)
    ev.observe('A05', 'spi-query-lock-local-timeout-recovery', False, ok_lt,
               sqlstate=lt['sqlstate'], blocked_by_ctrl=lt['blocked_by_ctrl'],
               same_pid=lt['same_pid'], audit_delta=lt['audit_delta'])


def _fg_formal_a06(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A06']
    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    r = _fg_vec(ctx.diag, ctx.adm_a, 3, 3, ctx.comp_a, b'')
    _fg_cmd(ctx.diag, 'COMMIT')
    d = _fg_diag(ctx.diag, case)
    ok = (r == (0, ctx.expected_stream)
          and d is not None and d['succeeded'] is True
          and d['root_retries'] >= exp['min_outer_retries'] and d['polls'] >= exp['min_outer_retries'])
    ev.observe('A06', 'producer-pending-to-consumer-progress-outer-turns', True, ok,
               status=r[0], payload_sha256=sha(r[1]),
               polls=d['polls'] if d else None,
               root_retries=d['root_retries'] if d else None,
               chunks=exp['stream_chunks_delivered'])

    trace_magic = bytes.fromhex(exp['trace_magic_hex'])
    trace_rows = []
    trace_ok = True
    for grain in (1, 16):
        case = _fg_next_case(ctx)
        _fg_begin_case(ctx.diag, case, 'observe_root')
        rt = _fg_vec(ctx.diag, ctx.adm_a, 7, grain, ctx.comp_a, b'')
        _fg_cmd(ctx.diag, 'COMMIT')
        dt = _fg_diag(ctx.diag, case)
        raw = rt[1]
        parsed_ok = (rt[0] == 0 and len(raw) >= 12 + 9 * 4
                     and raw[0:4] == trace_magic)
        stats = [0] * 9
        out = b''
        if parsed_ok:
            out_len = int.from_bytes(raw[4:8], 'big')
            parsed_ok = len(raw) == 8 + out_len + 9 * 4
            if parsed_ok:
                out = raw[8:8 + out_len]
                stats = [int.from_bytes(raw[8 + out_len + i * 4:8 + out_len + (i + 1) * 4], 'big')
                         for i in range(9)]
                parsed_ok = (out == ctx.expected_stream
                             and dt is not None and dt['succeeded'] is True
                             and stats[1] == exp['trace_expected_chunks']
                             and stats[3] == exp['trace_expected_eof']
                             and stats[4] == exp['trace_expected_bytes']
                             and stats[0] >= exp['trace_min_produce_calls']
                             and stats[7] >= exp['trace_min_capacity_samples']
                             and (not exp['trace_requires_pending_polls'] or stats[2] > 0)
                             and stats[5] >= 1 and stats[6] <= grain
                             and (grain != 1 or not exp['trace_requires_over_capacity_for_grain_one']
                                  or stats[8] > 0))
        trace_ok = trace_ok and parsed_ok
        trace_rows.append({
            'grain': grain, 'ok': parsed_ok, 'polls': dt['polls'] if dt else None,
            'produce_calls': stats[0], 'emitted_chunks': stats[1],
            'pending_polls': stats[2], 'eof_count': stats[3], 'produced_bytes': stats[4],
            'min_remaining': stats[5], 'max_remaining': stats[6],
            'capacity_samples': stats[7], 'over_capacity_chunks': stats[8],
        })
    ev.observe('A06', 'paced-stream-capacity-backpressure-trace', True, trace_ok,
               grains=trace_rows, trace_magic_hex=exp['trace_magic_hex'])

    pdoc = json.loads((W / 'async_child_profile.json').read_bytes())
    attempts = []
    both_ok = True
    for _ in range(2):
        case = _fg_next_case(ctx)
        _fg_begin_case(ctx.diag, case, 'observe_root')
        rr = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01ok')
        _fg_cmd(ctx.diag, 'COMMIT')
        dd = _fg_diag(ctx.diag, case)
        ok_i = (rr == (0, b'\xa0\xb0ok') and dd is not None and dd['succeeded'] is True
                and dd['child_pushed'] == 1 and dd['child_completed'] == 1 and dd['max_depth'] == 2)
        both_ok = both_ok and ok_i
        attempts.append(dd['attempt'] if dd else None)
    ev.observe('A06', 'per-root-child-call-depth-and-counters', True,
               both_ok and pdoc['limits']['max_child_depth'] == exp['max_child_depth']
               and pdoc['limits']['max_child_calls'] == exp['max_child_calls']
               and len(set(attempts)) == 2,
               attempts_distinct=len(set(attempts)) == 2,
               max_child_depth=exp['max_child_depth'], max_child_calls=exp['max_child_calls'])

    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    rv = _fg_v1(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
    _fg_cmd(ctx.diag, 'COMMIT')
    dv = _fg_diag(ctx.diag, case)
    ev.observe('A06', 'v1-profile-refuses-child-capability', False,
               rv == (0, b'\xa0\x00AB') and dv is not None
               and dv['child_pushed'] == 0 and dv['max_depth'] == 1,
               status=rv[0], child_pushed=dv['child_pushed'] if dv else None,
               max_depth=dv['max_depth'] if dv else None)


def _fg_formal_a07(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A07']
    child_input_error = b'\x06'
    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    rerr = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, child_input_error)
    _fg_cmd(ctx.diag, 'COMMIT')
    derr = _fg_diag(ctx.diag, case)
    healthy = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x00ok')
    ok_te = (rerr == (exp['child_typed_error_status'], ctx.expected_child_typed)
             and derr is not None and derr['succeeded'] is False
             and derr['child_pushed'] == 1 and derr['child_completed'] == 1
             and healthy == (0, b'\xb0ok'))
    ev.observe('A07', 'child-guest-typed-error-verbatim-and-recovery', False, ok_te,
               status=rerr[0], payload_sha256=sha(rerr[1]),
               child_pushed=derr['child_pushed'] if derr else None,
               child_completed=derr['child_completed'] if derr else None)

    audit_before = _fg_audit_count(ctx.obs)
    case = _fg_next_case(ctx)
    st_root = None
    _fg_begin_case(ctx.diag, case, 'pg_error_root')
    try:
        _fg_v1(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x02')
        st_root = 'returned'
    except Exception as exc:
        st_root = getattr(exc, 'pgcode', None)
        _fg_cmd(ctx.diag, 'ROLLBACK')
    d_root = _fg_diag(ctx.diag, case)
    healthy = _fg_v1(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x00ok')
    audit_after = _fg_audit_count(ctx.obs)
    ok_root = (st_root == exp['pg_error_sqlstate'] and d_root is not None
               and d_root['sqlstate'] == exp['pg_error_sqlstate']
               and d_root['fault_at_poll'] > 0 and d_root['succeeded'] is False
               and healthy == (0, b'\xb0ok') and audit_after == audit_before)
    ev.observe('A07', 'root-pg-error-22012-first-cause-preserved', False, ok_root,
               sqlstate=st_root, fault_at_poll=d_root['fault_at_poll'] if d_root else None,
               audit_delta=audit_after - audit_before, recovered=healthy == (0, b'\xb0ok'))

    case = _fg_next_case(ctx)
    st_child = None
    _fg_begin_case(ctx.diag, case, 'pg_error_child')
    try:
        _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x05')
        st_child = 'returned'
    except Exception as exc:
        st_child = getattr(exc, 'pgcode', None)
        _fg_cmd(ctx.diag, 'ROLLBACK')
    d_child = _fg_diag(ctx.diag, case)
    healthy = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x00ok')
    ok_child = (st_child == exp['child_pg_error_sqlstate'] and d_child is not None
                and d_child['sqlstate'] == exp['child_pg_error_sqlstate']
                and d_child['child_pushed'] == 1 and d_child['max_depth'] == 2
                and d_child['child_completed'] == 0 and d_child['succeeded'] is False
                and healthy == (0, b'\xb0ok'))
    ev.observe('A07', 'child-depth-two-pg-error-22012-and-recovery', False, ok_child,
               sqlstate=st_child,
               child_pushed=d_child['child_pushed'] if d_child else None,
               max_depth=d_child['max_depth'] if d_child else None,
               child_completed=d_child['child_completed'] if d_child else None,
               recovered=healthy == (0, b'\xb0ok'))

    lt = _fg_local_timeout(ctx)
    ok_lt = (lt['sqlstate'] == exp['timeout_sqlstate']
             and 'statement timeout' in lt['message']
             and lt['blocked_by_ctrl'] and lt['healthy'] == (0, b'\xb0ok')
             and lt['same_pid'] and lt['audit_delta'] == 0)
    ev.observe('A07', 'child-wait-local-statement-timeout-recovery', False, ok_lt,
               sqlstate=lt['sqlstate'], blocked_by_ctrl=lt['blocked_by_ctrl'],
               same_pid=lt['same_pid'], audit_delta=lt['audit_delta'])

    audit_before = _fg_audit_count(ctx.obs)
    postmaster_t0 = sql_one(ctx.obs, 'SELECT pg_postmaster_start_time()::text')
    case = _fg_next_case(ctx)
    appname = f'g9formal_fatal_{case}'
    _fg_cmd(ctx.ctrl, 'SELECT pg_advisory_lock(%s, 91)', (case,))
    ctrl_pid = int(sql_one(ctx.ctrl, 'SELECT pg_backend_pid()'))
    fbox = {}
    def fatal_worker():
        conn = ctx.cluster.connect(login='v29_g9_qual_diag')
        conn.autocommit = True
        try:
            fbox['pid'] = int(sql_one(conn, 'SELECT pg_backend_pid()'))
            _fg_begin_case(conn, case, 'cancel_copy_error_root')
            sql_one(conn, "SELECT set_config('application_name',%s,true)", (appname,))
            try:
                rr = _fg_child(conn, ctx.adm_a, ctx.comp_a, b'\x05')
                fbox['result'] = ('returned', rr[0])
            except Exception as exc:
                fbox['error_type'] = type(exc).__name__
                fbox['sqlstate'] = getattr(exc, 'pgcode', None)
                try:
                    _fg_cmd(conn, 'ROLLBACK')
                except Exception:
                    pass
        except Exception as exc:
            fbox['outer_error_type'] = type(exc).__name__
        finally:
            try:
                conn.close()
            except Exception:
                pass
    with ThreadPoolExecutor(1) as pool:
        fut = pool.submit(fatal_worker)
        try:
            qpid = _fg_wait_advisory_lock(ctx.obs, case, ctrl_pid)
            fbox['barrier_pid'] = qpid
            fbox['blocked_by_ctrl'] = ctrl_pid in sql_one(ctx.obs, 'SELECT pg_blocking_pids(%s)', (qpid,))
            assert sql_one(ctx.obs, 'SELECT pg_cancel_backend(%s)', (qpid,)) is True
            fut.result(timeout=12)
        finally:
            sql_one(ctx.ctrl, 'SELECT pg_advisory_unlock(%s, 91)', (case,))
    gone = _fg_wait_pid_gone(ctx.obs, qpid)
    postmaster_t1 = sql_one(ctx.obs, 'SELECT pg_postmaster_start_time()::text')
    audit_after = _fg_audit_count(ctx.obs)
    fresh = ctx.cluster.connect(login='v29_g9_qual_diag')
    fresh.autocommit = True
    try:
        fresh_diag = _fg_diag(fresh, case)
    finally:
        fresh.close()
    ok_fatal = (gone and postmaster_t0 == postmaster_t1
                and 'result' not in fbox and fresh_diag is None
                and audit_after == audit_before and fbox.get('blocked_by_ctrl') is True)
    ev.observe('A07', 'cleanup-secondary-error-single-backend-fatal-isolation', False, ok_fatal,
               old_pid_gone=gone, postmaster_unchanged=postmaster_t0 == postmaster_t1,
               cross_backend_diag_absent=fresh_diag is None,
               audit_delta=audit_after - audit_before,
               blocker_verified=fbox.get('blocked_by_ctrl', False))

    recovered = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x00ok')
    ev.observe('A07', 'same-pid-healthy-after-error-isolation', True,
               recovered == (0, b'\xb0ok'), status=recovered[0],
               payload_sha256=sha(recovered[1]))


def _fg_formal_a08(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A08']
    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    rok = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
    _fg_cmd(ctx.diag, 'COMMIT')
    dok = _fg_diag(ctx.diag, case)
    delta_ok = (dok['fuel_before_child'] - dok['fuel_after_child']) if dok else None
    ok = (rok == (0, b'\xa0\xb0AB') and dok is not None and dok['succeeded'] is True
          and dok['child_completed'] == 1
          and delta_ok is not None and 0 < delta_ok <= exp['success_max_deduction_delta'])
    ev.observe('A08', 'child-success-refunds-unused-slice-exact-deduction', True, ok,
               status=rok[0], fuel_delta=delta_ok,
               fuel_before_child=dok['fuel_before_child'] if dok else None,
               fuel_after_child=dok['fuel_after_child'] if dok else None)

    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    rfail = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x06')
    _fg_cmd(ctx.diag, 'COMMIT')
    dfail = _fg_diag(ctx.diag, case)
    delta_fail = (dfail['fuel_before_child'] - dfail['fuel_after_child']) if dfail else None
    healthy = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x00ok')
    ok_fail = (rfail == (ctx.exp['A07']['child_typed_error_status'], ctx.expected_child_typed)
               and dfail is not None and dfail['succeeded'] is False
               and dfail['child_pushed'] == 1 and dfail['child_completed'] == 1
               and delta_fail is not None and delta_fail >= exp['failure_min_nonrefund_delta']
               and healthy == (0, b'\xb0ok'))
    ev.observe('A08', 'child-failure-does-not-refund-reserved-slice', False, ok_fail,
               status=rfail[0], fuel_delta=delta_fail,
               fuel_before_child=dfail['fuel_before_child'] if dfail else None,
               fuel_after_child=dfail['fuel_after_child'] if dfail else None,
               recovered=healthy == (0, b'\xb0ok'))

    case = _fg_next_case(ctx)
    _fg_cmd(ctx.ctrl, 'BEGIN')
    _fg_cmd(ctx.ctrl, "SELECT pg_advisory_xact_lock(829051036, pg_catalog.hashtext(('async_child_pin_row:' || %s::text) COLLATE pg_catalog.\"C\"))",
            (str(ctx.pin_a),))
    ctrl_pid = int(sql_one(ctx.ctrl, 'SELECT pg_backend_pid()'))
    _fg_begin_case(ctx.diag, case, 'observe_root')
    t0 = time.monotonic()
    st_pub = None
    msg_pub = ''
    try:
        _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
        st_pub = 'returned'
    except Exception as exc:
        st_pub = getattr(exc, 'pgcode', None)
        msg_pub = str(getattr(exc, 'pgerror', '') or str(exc)).splitlines()[0][:160]
        _fg_cmd(ctx.diag, 'ROLLBACK')
    elapsed_ms = round((time.monotonic() - t0) * 1000, 2)
    d_pub = _fg_diag(ctx.diag, case)
    _fg_rollback(ctx.ctrl)
    healthy = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x00ok')
    ok_pub = (st_pub == '57014' and 'statement timeout' in msg_pub
              and 1500 <= elapsed_ms < 8000 and d_pub is not None
              and d_pub['succeeded'] is False and healthy == (0, b'\xb0ok'))
    ev.observe('A08', 'publish-lock-wait-enforces-root-deadline', False, ok_pub,
               sqlstate=st_pub, elapsed_ms=elapsed_ms,
               root_budget_ms=exp['root_budget_ms'],
               succeeded=d_pub['succeeded'] if d_pub else None,
               recovered=healthy == (0, b'\xb0ok'))

def _fg_revoke_wait_case(ctx, parent_adm: str, child_approval: str, edge_label: str) -> dict:
    audit_before = _fg_audit_count(ctx.obs)
    _fg_cmd(ctx.ctrl, 'BEGIN')
    _fg_cmd(ctx.ctrl, 'LOCK TABLE g7_query_fixture.scoped_rows IN ACCESS EXCLUSIVE MODE')
    ctrl_pid = int(sql_one(ctx.ctrl, 'SELECT pg_backend_pid()'))
    box = {}
    def worker():
        conn = ctx.cluster.connect(login='v29_g9_query_qual_executor')
        conn.autocommit = True
        try:
            box['pid'] = int(sql_one(conn, 'SELECT pg_backend_pid()'))
            _fg_cmd(conn, 'BEGIN')
            sql_one(conn, "SELECT set_config('statement_timeout','10s',true)")
            try:
                rr = _fg_child(conn, parent_adm, ctx.comp_a, bytes.fromhex(ctx.exp['A02']['query_input_hex']))
                box['result'] = ('returned', rr[0])
            except Exception as exc:
                box['sqlstate'] = getattr(exc, 'pgcode', None)
                box['msg'] = str(getattr(exc, 'pgerror', '') or str(exc)).splitlines()[0][:160]
                _fg_cmd(conn, 'ROLLBACK')
        finally:
            conn.close()
    with ThreadPoolExecutor(1) as pool:
        fut = pool.submit(worker)
        try:
            qpid = _fg_wait_relation_lock(ctx.obs, ctrl_pid)
            box['barrier_pid'] = qpid
            box['blocked_by_ctrl'] = ctrl_pid in sql_one(ctx.obs, 'SELECT pg_blocking_pids(%s)', (qpid,))
            t0 = time.monotonic()
            sql_one(ctx.loader, 'SELECT v29_cordis.wasm_artifact_approval_revoke(%s)',
                    (canonical({'v': 1, 'approval_id': child_approval}),))
            box['revoke_ms'] = round((time.monotonic() - t0) * 1000, 2)
            _fg_rollback(ctx.ctrl)
            fut.result(timeout=12)
        finally:
            if not ctx.ctrl.closed:
                _fg_rollback(ctx.ctrl)
    audit_after = _fg_audit_count(ctx.obs)
    box['audit_delta'] = audit_after - audit_before
    box['edge_label'] = edge_label
    return box


def _fg_isolated_revocation(ev, library: Path, label: str, target: str) -> dict:
    stack = ExitStack()
    tmp = tempfile.TemporaryDirectory(prefix='g9-formal-rev-')
    old_scratch = db.SCRATCH_ROOT
    old_database = ev.database
    ctx2 = None
    try:
        work = Path(tmp.name).resolve()
        db.SCRATCH_ROOT = work
        ctx2 = FormalContext()
        ctx2 = _fg_setup_environment(ev, library, stack, work, ctx2,
                                     label=label, update_database=False)
        ev.database = ctx2.cluster.database
        approval = ctx2.appr_b if target == 'child' else ctx2.appr_a
        admission = ctx2.adm_b if target == 'child' else ctx2.adm_a
        box = _fg_revoke_wait_case(ctx2, ctx2.adm_a, approval, target)
        gate = sql_one(ctx2.obs, 'SELECT pgagent_wasm.async_admission_gate(%s::uuid)', (admission,))
        box['gate_status'] = gate['status']
        box['isolated_cluster'] = True
        return box
    finally:
        if ctx2 is not None:
            try:
                stack.close()
            finally:
                ctx2.cluster.close()
                ctx2.cluster.destroy()
                ev.extra_cleanup.append(dict(ctx2.cluster.cleanup_proof))
        ev.database = old_database
        db.SCRATCH_ROOT = old_scratch
        tmp.cleanup()


def _fg_formal_b06(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['B06']
    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    qpid = int(sql_one(ctx.diag, 'SELECT pg_backend_pid()'))
    xid = int(sql_one(ctx.diag, 'SELECT pg_current_xact_id()::text'))
    r = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
    _fg_cmd(ctx.diag, 'COMMIT')
    d = _fg_diag(ctx.diag, case)
    ok_id = (r == (0, bytes.fromhex(exp['v2_payload_hex']))
             and d is not None and d['pid'] == qpid and d['xid'] == xid
             and d['attempt'] != 0 and d['succeeded'] is True
             and d['child_pushed'] == 1 and d['child_completed'] == 1
             and d['max_depth'] == 2)
    ev.observe('B06', 'parent-child-same-pid-xid-root-attempt', True, ok_id,
               status=r[0], payload_sha256=sha(r[1]),
               child_pushed=d['child_pushed'] if d else None,
               child_completed=d['child_completed'] if d else None,
               max_depth=d['max_depth'] if d else None)

    second = ctx.cluster.connect(login='v29_g9_qual_diag')
    second.autocommit = True
    try:
        other_diag = _fg_diag(second, case)
        other_pid = int(sql_one(second, 'SELECT pg_backend_pid()')) != qpid
    finally:
        second.close()
    st_obs, _ = _fg_refuse(ctx.obs, _FG_DIAG_SQL, (case,))
    ok_iso = other_diag is None and other_pid and st_obs == '42501'
    ev.observe('B06', 'cross-connection-diag-slot-isolated', False, ok_iso,
               second_qual_read_is_null=other_diag is None,
               distinct_backend_pid=other_pid,
               observer_sqlstate=st_obs)

    rv1 = _fg_v1(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
    rv2 = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
    ev.observe('B06', 'v1-echo-and-v2-real-child-payloads', True,
               rv1 == (0, bytes.fromhex(exp['v1_payload_hex']))
               and rv2 == (0, bytes.fromhex(exp['v2_payload_hex'])),
               v1_sha256=sha(rv1[1]), v2_sha256=sha(rv2[1]))

    box = _fg_isolated_revocation(ev, ctx.library, 'revoke-child', 'child')
    ok_child = (box.get('gate_status') == 'denied'
                and box.get('sqlstate') == exp['revoke_child_sqlstate']
                and box.get('blocked_by_ctrl') is True and box.get('audit_delta') == 0
                and box.get('revoke_ms', 99999) < 3000 and box.get('isolated_cluster') is True)
    ev.observe('B06', 'revoke-child-during-wait-zero-publication', False, ok_child,
               gate_status=box.get('gate_status'), sqlstate=box.get('sqlstate'),
               audit_delta=box.get('audit_delta'), revoke_ms=box.get('revoke_ms'),
               blocker_verified=box.get('blocked_by_ctrl', False),
               isolated_cluster=box.get('isolated_cluster', False))

    box = _fg_isolated_revocation(ev, ctx.library, 'revoke-parent', 'parent')
    ok_parent = (box.get('gate_status') == 'denied'
                 and box.get('sqlstate') == exp['revoke_parent_sqlstate']
                 and box.get('blocked_by_ctrl') is True and box.get('audit_delta') == 0
                 and box.get('revoke_ms', 99999) < 3000 and box.get('isolated_cluster') is True)
    ev.observe('B06', 'revoke-parent-during-wait-zero-publication', False, ok_parent,
               gate_status=box.get('gate_status'), sqlstate=box.get('sqlstate'),
               audit_delta=box.get('audit_delta'), revoke_ms=box.get('revoke_ms'),
               blocker_verified=box.get('blocked_by_ctrl', False),
               isolated_cluster=box.get('isolated_cluster', False))


def _fg_formal_a09(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A09']
    attempts = []
    outputs = []
    ok_fresh = True
    for _ in range(2):
        case = _fg_next_case(ctx)
        _fg_begin_case(ctx.diag, case, 'observe_root')
        rr = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
        _fg_cmd(ctx.diag, 'COMMIT')
        dd = _fg_diag(ctx.diag, case)
        outputs.append(rr)
        attempts.append(dd['attempt'] if dd else None)
        ok_fresh = ok_fresh and dd is not None and dd['child_pushed'] == 1 and dd['child_completed'] == 1
    ev.observe('A09', 'fresh-root-attempt-nonce-and-counters-per-step', True,
               ok_fresh and len(set(attempts)) == 2 and outputs[0] == outputs[1] == (0, b'\xa0\xb0AB'),
               attempts_distinct=len(set(attempts)) == 2,
               payload_sha256=sha(outputs[0][1]))

    _fg_cmd(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_close(%s::uuid)', (ctx.edge_ab,))
    case = _fg_next_case(ctx)
    _fg_begin_case(ctx.diag, case, 'observe_root')
    st_closed = None
    try:
        _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
        st_closed = 'returned'
    except Exception as exc:
        st_closed = getattr(exc, 'pgcode', None)
    finally:
        _fg_rollback(ctx.diag)
    d_closed = _fg_diag(ctx.diag, case)
    ev.observe('A09', 'closed-edge-reuse-refused', False,
               st_closed == exp['closed_edge_reuse_sqlstate'] and d_closed is not None
               and d_closed['succeeded'] is False and d_closed['child_pushed'] == 0,
               sqlstate=st_closed, child_pushed=d_closed['child_pushed'] if d_closed else None)

    edge2 = sql_one(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_bind(%s::uuid,%s::uuid,1,2)',
                    (ctx.pin_a, ctx.pin_b))
    _fg_cmd(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_open(%s::uuid)', (edge2,))
    old_edge = ctx.edge_ab
    ctx.edge_ab = edge2
    after = _fg_child(ctx.diag, ctx.adm_a, ctx.comp_a, b'\x01AB')
    ev.observe('A09', 'new-generation-edge-rebind-succeeds', True,
               edge2 != old_edge and after == (0, b'\xa0\xb0AB'),
               status=after[0], payload_sha256=sha(after[1]))

    edge_g1 = sql_one(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_bind(%s::uuid,%s::uuid,77,1)',
                      (ctx.pin_a, ctx.pin_b))
    edge_g2 = sql_one(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_bind(%s::uuid,%s::uuid,77,2)',
                      (ctx.pin_a, ctx.pin_b))
    _fg_cmd(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_open(%s::uuid)', (edge_g2,))
    _fg_cmd(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_close(%s::uuid)', (edge_g2,))
    st_roll, msg_roll = _fg_refuse(ctx.loader, 'SELECT pgagent_wasm.async_child_edge_open(%s::uuid)', (edge_g1,))
    ev.observe('A09', 'edge-generation-rollback-refused', False,
               st_roll == exp['rollback_generation_sqlstate'] and 'generation rollback' in msg_roll,
               sqlstate=st_roll)

    ctx.last_diag_case = case
    second = ctx.cluster.connect(login='v29_g9_qual_diag')
    second.autocommit = True
    try:
        cross_read = _fg_diag(second, case)
    finally:
        second.close()
    st_cross, _ = _fg_refuse(ctx.obs, _FG_DIAG_SQL, (case,))
    ev.observe('A09', 'cross-connection-diag-read-denied', False,
               cross_read is None and st_cross == exp['cross_connection_read_blocked_sqlstate'],
               other_diag_null=cross_read is None, observer_sqlstate=st_cross)


def _fg_formal_a09_pin_close(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A09']
    _fg_cmd(ctx.loader, 'SELECT pgagent_wasm.async_child_profile_pin_close(%s::uuid,%s)', (ctx.pin_b, 'close'))
    st_pin, _ = _fg_refuse(ctx.loader, 'SELECT pgagent_wasm.async_child_profile_pin_open(%s::uuid)', (ctx.pin_b,))
    ev.observe('A09', 'closed-pin-reopen-refused', False,
               st_pin == exp['closed_pin_reopen_sqlstate'], sqlstate=st_pin)


def _fg_formal_a10(ctx) -> None:
    ev, exp = ctx.evidence, ctx.exp['A10']
    qpid = int(sql_one(ctx.qual, 'SELECT pg_backend_pid()'))
    before = _fg_audit_count(ctx.obs)
    _fg_cmd(ctx.qual, 'BEGIN')
    rq = _fg_child(ctx.qual, ctx.adm_a, ctx.comp_a, bytes.fromhex(ctx.exp['A02']['query_input_hex']))
    during = _fg_audit_count(ctx.obs)
    _fg_cmd(ctx.qual, 'COMMIT')
    after = _fg_audit_count(ctx.obs)
    resid = _fg_residual_locks(ctx.obs, qpid)
    state = sql_one(ctx.obs, 'SELECT state FROM pg_stat_activity WHERE pid=%s', (qpid,))
    xid_after = sql_one(ctx.obs, 'SELECT backend_xid IS NULL FROM pg_stat_activity WHERE pid=%s', (qpid,))
    ok_commit = (rq == (0, ctx.expected_query) and during == before and after == before + 1
                 and resid == {'advisory': 0, 'relation': 0} and state == 'idle' and xid_after is True)
    ev.observe('A10', 'committed-query-audit-visible-and-resources-released', True, ok_commit,
               audit_delta=after - before, audit_during_tx=during - before,
               advisory_locks=resid['advisory'], relation_locks=resid['relation'],
               backend_idle=state == 'idle', xid_cleared=xid_after is True)

    before = _fg_audit_count(ctx.obs)
    _fg_cmd(ctx.qual, 'BEGIN')
    rr = _fg_child(ctx.qual, ctx.adm_a, ctx.comp_a, bytes.fromhex(ctx.exp['A02']['query_input_hex']))
    _fg_cmd(ctx.qual, 'ROLLBACK')
    after = _fg_audit_count(ctx.obs)
    resid = _fg_residual_locks(ctx.obs, qpid)
    ok_rollback = (rr == (0, ctx.expected_query) and after == before
                   and resid == {'advisory': 0, 'relation': 0})
    ev.observe('A10', 'rolled-back-query-leaves-no-audit-or-locks', False, ok_rollback,
               audit_delta=after - before, advisory_locks=resid['advisory'],
               relation_locks=resid['relation'])

    expected_tables = {
        'artifact', 'artifact_admission_rejections', 'artifact_admissions', 'artifact_build',
        'artifact_build_attestation', 'async_admission_attestations', 'async_admission_policy',
        'async_child_edge_events', 'async_child_edges', 'async_child_pin_events',
        'async_child_profile_pins', 'async_provisioning_identity', 'expected_wit_contracts',
        'host_callback_registrations', 'host_import_policy', 'query_registrations',
        'step_execution_links', 'step_query_logs', 'step_receipts',
    }
    with ctx.obs.cursor() as cur:
        cur.execute("SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE n.nspname='pgagent_wasm' AND c.relkind='r' ORDER BY c.relname")
        tables = [row[0] for row in cur.fetchall()]
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='pgagent_wasm' AND table_name='async_child_profile_pins' ORDER BY ordinal_position")
        pin_cols = [row[0] for row in cur.fetchall()]
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='pgagent_wasm' AND table_name='async_child_pin_events' ORDER BY ordinal_position")
        pin_event_cols = [row[0] for row in cur.fetchall()]
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='pgagent_wasm' AND table_name='async_child_edges' ORDER BY ordinal_position")
        edge_cols = [row[0] for row in cur.fetchall()]
        cur.execute("SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema='pgagent_wasm' AND table_name='async_child_edge_events' ORDER BY ordinal_position")
        edge_event_cols = [row[0] for row in cur.fetchall()]
        cur.execute("SELECT count(*) FROM information_schema.columns "
                    "WHERE table_schema='pgagent_wasm' AND (column_name ILIKE '%waitable%' "
                    "OR column_name ILIKE '%future%' OR column_name ILIKE '%stream%' "
                    "OR column_name ILIKE '%stack%' OR column_name ILIKE '%task%')")
        forbidden_cols = int(cur.fetchone()[0])
    expected_pin = ['pin_id', 'admission_id', 'approval_id', 'profile_id', 'profile_digest',
                    'op_registry_digest', 'artifact_digest', 'surface_digest', 'binding_generation',
                    'created_at', 'created_by']
    expected_pin_events = ['event_id', 'pin_id', 'event_kind', 'reason', 'created_at', 'actor']
    expected_edges = ['edge_id', 'parent_pin_id', 'child_pin_id', 'handle_id', 'operation',
                      'op_code', 'edge_generation', 'created_at']
    expected_edge_events = ['event_id', 'edge_id', 'event_kind', 'created_at', 'actor']
    ok_schema = (set(tables) == expected_tables
                 and pin_cols == expected_pin and pin_event_cols == expected_pin_events
                 and edge_cols == expected_edges and edge_event_cols == expected_edge_events
                 and forbidden_cols == 0)
    ev.observe('A10', 'persistent-schema-whitelist-no-durable-task-waitable', False, ok_schema,
               table_count=len(tables), forbidden_column_count=forbidden_cols,
               table_inventory_sha256=sha(canonical(sorted(tables))))

    second = ctx.cluster.connect(login='v29_g9_qual_diag')
    second.autocommit = True
    try:
        other = _fg_diag(second, ctx.last_diag_case)
    finally:
        second.close()
    st_other, _ = _fg_refuse(ctx.obs, _FG_DIAG_SQL, (ctx.last_diag_case,))
    pid_list = [qpid, int(sql_one(ctx.diag, 'SELECT pg_backend_pid()')),
                int(sql_one(ctx.exec_conn, 'SELECT pg_backend_pid()'))]
    residuals = {str(pid): _fg_residual_locks(ctx.obs, pid) for pid in set(pid_list)}
    zero_resid = all(v == {'advisory': 0, 'relation': 0} for v in residuals.values())
    ev.observe('A10', 'cross-backend-diag-isolated-and-net-zero-locks', False,
               other is None and st_other == '42501' and zero_resid
               and exp['residual_advisory_locks'] == 0 and exp['residual_relation_locks'] == 0,
               other_diag_null=other is None, observer_sqlstate=st_other,
               residual_lock_counts=list(residuals.values()),
               zero_residual=zero_resid)

def _fg_reference_protocol_rebuild() -> dict:
    env = {
        'HOME': os.environ['HOME'], 'PATH': os.environ['PATH'],
        'TMPDIR': os.environ.get('TMPDIR', tempfile.gettempdir()),
        'LC_ALL': 'C', 'LANG': 'C', 'TZ': 'UTC',
        'CARGO_NET_OFFLINE': 'true', 'RUSTUP_AUTO_INSTALL': '0',
    }
    with tempfile.TemporaryDirectory(prefix='g9-formal-ref-') as out_tmp:
        out_dir = Path(out_tmp).resolve()
        env['OUT_DIR'] = str(out_dir)
        proc = subprocess.run(
            ['/bin/bash', str(ROOT / 'v29/wasm/languages/rust/async/build.sh')],
            cwd=ROOT, env=env, capture_output=True, timeout=180)
        require(proc.returncode == 0, 'rust_reference_build_failed')
        build_path = out_dir / 'build.json'
        require(build_path.is_file(), 'rust_reference_build_json_absent')
        doc = json.loads(build_path.read_bytes())
        require(doc.get('schema') == 'v29-g9-rust-async-reference-build-v1', 'rust_reference_schema')
        require(doc.get('binary_byte_identical_across_rounds') is True, 'rust_reference_non_deterministic')
        require(doc.get('vectors_byte_identical_across_rounds') is True, 'rust_reference_vectors_non_deterministic')
        pin_sha = sha(pinned(ROOT / 'v29/wasm/vectors/g9-async.json', G9_ASYNC_VECTOR_JSON_SHA256))
        require(doc.get('vectors_sha256') == pin_sha, 'rust_reference_vectors_pin_mismatch')
        return {
            'status': 'PASS',
            'binary_sha256': doc.get('binary_sha256'),
            'vectors_sha256': doc.get('vectors_sha256'),
            'rounds': doc.get('rounds'),
            'build_json_sha256': sha(build_path.read_bytes()),
        }


def run_formal() -> int:
    """Formal G9-2 A01-A10 and B06 live PostgreSQL gate."""
    os.umask(0o077)
    for key in list(os.environ):
        if key not in ('PATH', 'HOME', 'TMPDIR', 'G9_ROUND', 'VIRTUAL_ENV',
                       'PGRX_PG_CONFIG_PATH', 'G9_ASYNC_EXECUTOR_LIBRARY'):
            del os.environ[key]
    os.environ.update(UV_OFFLINE='1', CARGO_NET_OFFLINE='true',
                      LC_ALL='en_US.UTF-8', LANG='en_US.UTF-8', TZ='UTC',
                      RUSTUP_AUTO_INSTALL='0')
    ev = FormalEvidence()
    require(ev.phase in ('r1', 'r2'), 'formal_round_must_be_r1_or_r2')
    info = {
        'candidate_sha': ev.head, 'dirty_tree_digest': ev.dirty,
        'round': ev.phase, 'argv': ['python', 'v29/tests/test_g9_async_live.py'],
        'run': ev.run, 'profile': 'g9', 'lane': 'g9-2-formal-A01-A10-B06',
        'cleanup_proof': None, 'failure': None, 'pins': {},
        'coverage': {}, 'reference_build': None,
    }
    code = 1
    old_scratch = db.SCRATCH_ROOT
    ctx = None
    stack = ExitStack()
    tmp_obj = None
    try:
        library = os.environ.get('G9_ASYNC_EXECUTOR_LIBRARY', '')
        require(library and Path(library).is_absolute() and Path(library).is_file(), 'async_library_absent')
        library = Path(library).resolve()
        require(not library.is_symlink() and not library.stat().st_mode & 0o022, 'async_library_permissions')
        catalog_raw = pinned(ROOT / 'v29/wasm/vectors/g9-async.json', G9_ASYNC_VECTOR_JSON_SHA256)
        catalog = json.loads(catalog_raw)
        expected_ids = ['A01', 'A02', 'A03', 'A04', 'A05', 'A06', 'A07', 'A08', 'A09', 'A10', 'B06']
        require([row['id'] for row in catalog['vectors']] == expected_ids, 'vector_catalog_ids')
        info['catalog_sha256'] = G9_ASYNC_VECTOR_JSON_SHA256
        info['library_sha256'] = sha(library.read_bytes())
        profile_path = W / 'async_child_profile.json'
        profile = json.loads(profile_path.read_bytes())
        info['pins'] = {
            'profile_file_sha256': sha(profile_path.read_bytes()),
            'profile_digest': profile['profile_digest'],
            'op_registry_digest': profile['op_registry_digest'],
            'sql_1_2_0_sha256': sha((W / 'sql/pgagent_wasm--1.2.0.sql').read_bytes()),
            'sql_upgrade_sha256': sha((W / 'sql/pgagent_wasm--1.1.0--1.2.0.sql').read_bytes()),
            'executor_manifest_sha256': sha((W / 'async_executor_ddl_manifest.json').read_bytes()),
            'child_manifest_sha256': sha((W / 'async_child_ddl_manifest.json').read_bytes()),
            'test_file_sha256': sha(Path(__file__).read_bytes()),
        }
        info['reference_build'] = _fg_reference_protocol_rebuild()
        ev.observe('A03', 'rust-reference-protocol-rebuild-matches-vector-pin', True,
                   info['reference_build']['vectors_sha256'] == G9_ASYNC_VECTOR_JSON_SHA256,
                   layer='static', binary_sha256=info['reference_build']['binary_sha256'],
                   vectors_sha256=info['reference_build']['vectors_sha256'])
        tmp_obj = tempfile.TemporaryDirectory(prefix='g9-formal-')
        ctx = FormalContext()
        ctx = _fg_setup_environment(ev, library, stack, Path(tmp_obj.name).resolve(), ctx)
        ev.stage = 'formal'
        for vec_id, fn in (
                ('A01', _fg_formal_a01), ('A02', _fg_formal_a02), ('A03', _fg_formal_a03),
                ('A04', _fg_formal_a04), ('A05', _fg_formal_a05), ('A06', _fg_formal_a06),
                ('A07', _fg_formal_a07), ('A08', _fg_formal_a08), ('B06', _fg_formal_b06),
                ('A09', _fg_formal_a09), ('A10', _fg_formal_a10)):
            fn(ctx)
            print(f'g9_formal_vector={vec_id} status=PASS', flush=True)
        _fg_formal_a09_pin_close(ctx)
        print('g9_formal_vector=A09 status=PASS (pin-close finalizer)', flush=True)
        coverage = {}
        for vec_id in expected_ids:
            vals = [pos for vid, pos in ev.observed if vid == vec_id]
            coverage[vec_id] = {
                'cases': len(vals),
                'positive': sum(1 for x in vals if x),
                'negative': sum(1 for x in vals if not x),
            }
        require(all(v['positive'] >= 1 and v['negative'] >= 1 for v in coverage.values()),
                'vector_positive_negative_coverage_missing')
        info['coverage'] = coverage
        info['judgement'] = {'status': 'PASS', 'scope': catalog['scope'],
                             'vectors': expected_ids, 'not_claimed': ['G9-S1', 'G9 PASS', 'L1+L2']}
        code = 0
    except Exception as exc:
        frames = traceback.extract_tb(exc.__traceback__)
        last = frames[-1]
        info['failure'] = {
            'type': type(exc).__name__, 'source': Path(last.filename).name, 'line': last.lineno,
            'frames': [(Path(f.filename).name, f.lineno) for f in frames[-6:]],
            'sqlstate': getattr(exc, 'pgcode', None),
            'error_digest': sha(str(exc).encode()),
        }
        if isinstance(exc, AssertionError):
            info['failure']['check'] = str(exc)[:120]
        if isinstance(exc, FileNotFoundError):
            code = 2
    finally:
        if ctx is not None:
            try:
                stack.close()
            except Exception:
                pass
            try:
                ctx.cluster.close()
            except Exception:
                pass
            try:
                ctx.cluster.destroy()
            except Exception:
                pass
            ev.cleanup = ctx.cluster.cleanup_proof
            info['cleanup_proof'] = ev.cleanup
        db.SCRATCH_ROOT = old_scratch
        if tmp_obj is not None:
            try:
                tmp_obj.cleanup()
            except Exception:
                pass
    extra_cleanup_ok = all(db._cleanup_proof_ok(x) for x in ev.extra_cleanup)
    cleanup_ok = bool(ev.cleanup) and db._cleanup_proof_ok(ev.cleanup) and extra_cleanup_ok
    if code == 0 and not cleanup_ok:
        code = 1
        info['failure'] = {'type': 'CleanupError', 'check': 'cleanup_proof_invalid',
                           'source': Path(__file__).name, 'line': 0, 'frames': []}
    status = {0: 'PASS', 1: 'FAIL', 2: 'BLOCKED'}[code]
    info.update(exit_code=code, cases=len(ev.cases), records=ev.cases, cleanup_proof=ev.cleanup,
                extra_cleanup_proofs=ev.extra_cleanup)
    info['judgement'] = {'status': status}
    if code == 0:
        info['judgement'].update(scope=ctx.catalog['scope'], vectors=list(ctx.exp),
                                 not_claimed=['G9-S1', 'G9 PASS', 'L1+L2'])
    checksum = ev.write('result.json', info)
    print(json.dumps({'run': ev.run, 'digest': checksum, 'cases': len(ev.cases),
                      'status': status, 'failure': info.get('failure'),
                      'cleanup': ev.cleanup}, sort_keys=True), flush=True)
    return code


def main() -> int:
    if not __debug__ or sys.argv[1:] not in ([], ['--preflight']):
        return 2
    if sys.argv[1:] == []:
        return run_formal()
    if os.environ.get('G9_ROUND', 'preflight') != 'preflight':
        print('g9_async_live=blocked reason=formal_vectors_not_implemented')
        return 2
    os.umask(0o077)
    for key in list(os.environ):
        if key not in ('PATH', 'HOME', 'TMPDIR', 'G9_ROUND', 'VIRTUAL_ENV', 'PGRX_PG_CONFIG_PATH',
                       'G9_ASYNC_EXECUTOR_LIBRARY', 'G9_E_BUNDLE'):
            del os.environ[key]
    os.environ.update(UV_OFFLINE='1', CARGO_NET_OFFLINE='true', LC_ALL='en_US.UTF-8', LANG='en_US.UTF-8', TZ='UTC')
    ev = Evidence()
    code = 1
    info = {'candidate_sha': ev.head, 'argv': ['uv', 'run', '--frozen', 'python', 'v29/tests/test_g9_async_live.py', '--preflight'],
            'run': ev.run, 'round': ev.phase, 'profile': 'g9', 'lane': 'async-executor'}
    try:
        library = os.environ.get('G9_ASYNC_EXECUTOR_LIBRARY', '')
        require(library and Path(library).is_absolute() and Path(library).is_file(), 'async_library_absent')
        library = Path(library).resolve()
        require(not library.is_symlink() and not library.stat().st_mode & 0o022, 'async_library_permissions')
        raw_component = pinned(SCRATCH / 'g9-0-followup/c17/review-v3-query/c17-20261231T154950-8fa99db8ea8a/component.wasm',
                               '30143ba94a3857e13fa6a22bd0ea1d9c5fce814790bc7633aaa148c9d4fc85d0')
        component = declare(raw_component)
        require(sha(component) == DECLARED['c17'], 'declared_component_drift')
        info.update(library=sha(library.read_bytes()), library_size=library.stat().st_size, component=sha(component))
        with tempfile.TemporaryDirectory(prefix='g9-live-') as tmp:
            work = Path(tmp).resolve()
            label = 'async-live'
            db.SCRATCH_ROOT = work
            cluster = db.ScratchCluster.create(ev.run, label, g9_qualification=True)
            ev.database = cluster.database
            try:
                ev.stage = 'install'
                db._stage_g5_executor_extension(cluster.install_dir)
                db._stage_async_executor(cluster.install_dir, library, W / 'sql')
                with ExitStack() as stack:
                    admin = stack.enter_context(closing(cluster.connect()))
                    require(db._check_server_version(admin)[1] == 180004, 'pg_version')
                    admin.rollback()
                    registry = db._load_step_registry(profile='g9')
                    applied = db._apply_registered_steps(admin, registry)
                    require(applied == [1, 2, 3, 4, 5, *range(7, 29), 34, 35, 36], 'applied_versions')
                    require(db._apply_registered_steps(admin, registry) == [], 'empty_replay')
                    conns = connect_roles(stack, cluster)
                    ev.stage = 'binding'
                    prepare_registration(conns['migration'])
                    admission, policy, approved, policy_id = admit_binding(conns, component)
                    with conns['reader'].cursor() as cur:
                        cur.execute("""SELECT p.probin, p.prosrc, pg_get_userbyid(p.proowner)
                            FROM pg_proc p WHERE p.oid=to_regprocedure('pgagent_wasm._execute_async_step_native(bytea)')""")
                        member = cur.fetchone()
                    info['member'] = member
                    ev.stage = 'execute'
                    # A01: the echo vector runs through the real async guest.
                    echo = frame(component, b'\x00abc')
                    raw = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                        (admission, echo)))
                    status, payload = decode_response(raw)
                    ev.observe('A01', 'echo-step', True, status == 0 and payload == b'\xb0abc',
                               status=status, return_digest=sha(payload))
                    # A01 negative: an unadmitted admission refuses before any guest.
                    missing = str(uuid.uuid4())
                    denied = False
                    try:
                        sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                (missing, echo))
                    except Exception:
                        denied = True
                    ev.observe('A01', 'unadmitted-refused', False, denied, admission=missing)
                    # A02: wrong component bytes behind a valid admission refuse.
                    wrong = frame(component[:100] + b'\x00' * (len(component) - 100), b'\x00abc')
                    try:
                        sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                (admission, wrong))
                    except Exception:
                        ev.observe('A02', 'artifact-digest-refused', False, True)
                    else:
                        ev.observe('A02', 'artifact-digest-refused', False, False)
                    # A03: the native member is private; only the gate role may reach it.
                    for label in ('plain', 'loader', 'executor'):
                        blocked = False
                        try:
                            sql_one(conns[label], 'SELECT pgagent_wasm._execute_async_step_native(%s)',
                                    (echo,))
                        except Exception:
                            blocked = True
                        ev.observe('A10', f'{label}-private-member', False, blocked)
                    # Authorized bootstrap can reach the private member for
                    # these negative checks; no application role is granted it.
                    native = 'SELECT pgagent_wasm._execute_async_step_native(%s)'
                    gate_digest = bytes(sql_one(
                        admin, "SELECT pg_catalog.sha256(pg_catalog.convert_to(pgagent_wasm.async_admission_gate(%s::uuid)::text, 'UTF8'))",
                        (admission,),
                    ))
                    admin.rollback()
                    trusted_prefix = uuid.UUID(admission).bytes
                    for name, wire, expected in (
                            ('short', b'\x00', '22023'),
                            ('wrong-binding', trusted_prefix + bytes(32) + echo, '55000'),
                            ('wrong-artifact', trusted_prefix + gate_digest + wrong, '55000')):
                        sqlstate = None
                        try:
                            sql_one(admin, native, (wire,))
                        except db.psycopg2.Error as error:
                            sqlstate = error.pgcode
                        finally:
                            admin.rollback()
                        ev.observe('A10', 'native-frame-' + name, False, sqlstate == expected,
                                   sqlstate=sqlstate)
                    # A04: plain roles cannot call the gate; the qualified executor can.
                    blocked = False
                    try:
                        sql_one(conns['plain'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                (admission, echo))
                    except Exception:
                        blocked = True
                    ev.observe('A10', 'plain-gate-denied', False, blocked)
                    # A01/A06: the 0E Rust reference guest exercises both the
                    # immediate and the host-suspend paths through the gate.
                    e3 = SCRATCH / 'g9-0-followup/engine/engine-20261231T234814-f641e250'
                    raw_ref = pinned(e3 / 'a.wasm', 'fd8f35c708824389750407641b1618c0143a5d48063cff5448101696676a34f9')
                    declared_ref = declare(raw_ref)
                    require(sha(declared_ref) == DECLARED['a'], 'declared_reference_drift')
                    from v29.wasm.pgagent_wasm import async_admission as aa_ref
                    ref_body = json.loads(aa_ref.build_async_envelope(declared_ref))
                    ref_policy = policy_doc(ref_body['artifact_digest'], str(uuid.uuid4()))
                    require(sql_bytes(conns['loader'], 'SELECT pgagent_wasm.async_admission_policy_publish(%s)',
                                      canonical(ref_policy))['disposition'] == 'committed', 'ref_policy')
                    ref_admit = sql_bytes(conns['loader'], 'SELECT pgagent_wasm.artifact_admit(%s)',
                                          canonical(ref_body))
                    require(ref_admit['disposition'] == 'committed', 'ref_admission')
                    ref_approval = {'v': 1, 'admission_id': ref_admit['admission_id'],
                                    'artifact_b64': ref_body['artifact_b64'],
                                    **{key: ref_policy[key] for key in ('build_id', 'environment', 'target')}}
                    ref_approved = sql_bytes(conns['loader'], 'SELECT pgagent_wasm.async_admission_approve(%s)',
                                             canonical(ref_approval))
                    require(ref_approved['disposition'] == 'committed', 'ref_approval')
                    ref_attest = {'approval_id': ref_approved['approval_id'], 'build_id': ref_policy['build_id'],
                                  'evidence_digest': sha(declared_ref), 'v': 1}
                    require(sql_bytes(conns['migration'], 'SELECT pgagent_wasm.async_admission_attest(%s)',
                                      canonical(ref_attest))['disposition'] == 'committed', 'ref_attestation')
                    immediate = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                              (ref_admit['admission_id'], frame(declared_ref, b'\x01'))))
                    status_i, payload_i = decode_response(immediate)
                    ev.observe('A01', 'reference-immediate', True, status_i == 0 and payload_i == b'\xa0\x00',
                               status=status_i, return_digest=sha(payload_i))
                    # Diagnostic probes run outside the SQL business entry. Its
                    # input is opaque guest data even at the former marker byte.
                    marker = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                            (ref_admit['admission_id'], frame(declared_ref, b'\xfe\x01'))))
                    marker_status, marker_payload = decode_response(marker)
                    ev.observe('A01', 'opaque-step-input', False,
                               marker_status != 0, status=marker_status,
                               return_digest=sha(marker_payload))
                    suspended = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                              (ref_admit['admission_id'], frame(declared_ref, b'\x04'))))
                    status_s, payload_s = decode_response(suspended)
                    ev.observe('A06', 'reference-suspend-resume', True,
                               status_s == 0 and payload_s == b'\x04', status=status_s, return_digest=sha(payload_s))
                    # A02: a synchronously completed host import returns a value
                    # the guest folds into its own reply (0xa0 + payload).
                    call = frame(component, b'\x01abc')
                    raw = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                        (admission, call)))
                    status, payload = decode_response(raw)
                    ev.observe('A02', 'host-invoke-value', True,
                               status == 0 and payload == b'\xa0\x00abc', status=status, return_digest=sha(payload))
                    # This C17 fixture tag still lowers to invoke(op 1), not
                    # WIT query; do not count its reply as SQL execution.
                    query = frame(component, b'\x02abc')
                    raw = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                        (admission, query)))
                    status, payload = decode_response(raw)
                    ev.observe('A02', 'invoke-tag-2-compatibility', True,
                               status == 0 and payload == b'\xa0\x00abc', status=status, return_digest=sha(payload))
                    # A02: the guest's own error frame is passed through unchanged.
                    err = frame(component, b'\x00\xee')
                    raw = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                        (admission, err)))
                    status, payload = decode_response(raw)
                    ev.observe('A02', 'guest-error-frame', False,
                               status == 1 and payload == bytes([1, 0, 7, 0, 0, 0, 1, 0xFF]),
                               status=status, return_digest=sha(payload))
                    # A03: diagnostics op returns a fixed counter block.
                    counters = frame(component, bytes([11]))
                    raw = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                        (admission, counters)))
                    status, payload = decode_response(raw)
                    counters_value = struct.unpack('<12I', payload) if len(payload) == 48 else ()
                    ev.observe('A03', 'counter-block', True,
                               status == 0 and counters_value == (0, 0, 0, 0, 1, 1, 0, 1, 0, 0, 0, 0),
                               status=status, length=len(payload), counters=list(counters_value))
                    # A04: repeated identical execution is deterministic.
                    first = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                          (admission, echo)))
                    second = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                           (admission, echo)))
                    ev.observe('A04', 'deterministic-repeat', True, first == second,
                               digest=sha(first))
                    # A05: maximum payload echoes; one byte over is refused by SQL.
                    # The C17 probe protocol caps one request at 256 bytes; the
                    # transport frame itself allows 64 KiB per field.
                    big = b'\x00' + b'z' * 255
                    raw = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                        (admission, frame(component, big))))
                    status, payload = decode_response(raw)
                    ev.observe('A05', 'max-guest-input', True, status == 0 and len(payload) == 256 and payload[0] == 0xB0,
                               status=status, length=len(payload))
                    # One byte over the guest arena traps; the bridge reports a
                    # closed trap status instead of a host crash.
                    over = b'\x00' + b'z' * 256
                    raw = bytes(sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                        (admission, frame(component, over))))
                    status, payload = decode_response(raw)
                    ev.observe('A05', 'over-guest-cap-trap', False, status == 4 and payload == b'guest_trap',
                               status=status, return_digest=sha(payload))
                    # The transport ceiling refuses before the guest.
                    huge = b'\x00' + b'z' * 65536
                    refused = False
                    try:
                        sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                (admission, frame(component, huge)))
                    except Exception:
                        refused = True
                    ev.observe('A05', 'transport-ceiling-refused', False, refused)
                    # A06: the extension keeps exactly the old members plus the new one.
                    with conns['reader'].cursor() as cur:
                        cur.execute("SELECT proname, probin FROM pg_proc WHERE proname IN "
                                    "('_execute_step_native','_execute_host_step_native','pgagent_wasm_smoke','_execute_async_step_native','_read_async_exec_diag','_execute_async_child_step_native','_execute_async_vector_probe_native') "
                                    "ORDER BY proname")
                        members = cur.fetchall()
                    ev.observe('A06', 'member-inventory', True,
                               [m[0] for m in members] == ['_execute_async_child_step_native', '_execute_async_step_native', '_execute_async_vector_probe_native', '_execute_host_step_native',
                                                           '_execute_step_native', '_read_async_exec_diag', 'pgagent_wasm_smoke'] and
                               all((m[1] == '$libdir/pgagent_async') == (m[0] in {'_execute_async_step_native', '_read_async_exec_diag', '_execute_async_child_step_native', '_execute_async_vector_probe_native'}) for m in members),
                               members=[(m[0], m[1]) for m in members])
                    # A06 negative: no hidden second execution entry exists.
                    hidden = sql_one(conns['reader'], """SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                        WHERE n.nspname='pgagent_wasm' AND p.proname LIKE 'execute\\_async\\_%%' AND p.proname NOT IN ('execute_async_step', 'execute_async_child_step')""")
                    ev.observe('A06', 'no-second-entry', False, hidden == 0, rows=hidden)
                    # A07: a real PostgreSQL module without the async wrapper is rejected.
                    decoy_module = sorted(db.G5_EXECUTOR_PACKAGE_DIR.rglob('pgagent_wasm.dylib'))
                    if decoy_module:
                        rejected = False
                        try:
                            db._assert_async_executor_staging(decoy_module[0], W / 'sql')
                        except Exception:
                            rejected = True
                        ev.observe('A07', 'wrong-symbol-real-module-refused', False, rejected)
                    # A07: staging rejects a library without the required exports.
                    with tempfile.TemporaryDirectory(prefix='g9-decoy-') as decoy_dir:
                        decoy = Path(decoy_dir) / 'decoy.dylib'
                        decoy.write_bytes(b'not a library')
                        rejected = False
                        try:
                            db._assert_async_executor_staging(decoy, W / 'sql')
                        except Exception:
                            rejected = True
                        ev.observe('A07', 'decoy-library-refused', False, rejected)
                        missing = Path(decoy_dir) / 'empty'
                        missing.mkdir()
                        rejected = False
                        try:
                            db._assert_async_executor_staging(library, missing)
                        except Exception:
                            rejected = True
                        ev.observe('A07', 'missing-scripts-refused', False, rejected)
                    # A08: revoking the policy closes the execution gate even for an
                    # already admitted and attested binding.
                    revoked = sql_bytes(conns['loader'], 'SELECT pgagent_wasm.async_admission_policy_revoke(%s)',
                                        canonical({'environment': 'qualification', 'policy_id': policy_id,
                                                   'reason_digest': sha(b'live-revoke'), 'v': 1}))
                    ev.observe('A08', 'policy-revoked', False, revoked['disposition'] == 'committed',
                               disposition=revoked['disposition'])
                    refused = False
                    try:
                        sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                (admission, echo))
                    except Exception:
                        refused = True
                    ev.observe('A08', 'revoked-execution-refused', False, refused)
                    # A05: malformed frames refuse before entering the guest.
                    for name, bad in [('short', b'\x00' * 4),
                                      ('mismatch', struct.pack('>II', len(component), 2) + component),
                                      ('zero-component', struct.pack('>II', 0, 1) + b'x')]:
                        refused = False
                        try:
                            sql_one(conns['executor'], 'SELECT pgagent_wasm.execute_async_step(%s::uuid,%s)',
                                    (admission, bad))
                        except Exception:
                            refused = True
                        ev.observe('A09', 'frame-' + name, False, refused)
            finally:
                ev.cleanup = cluster.cleanup_proof
                cluster.close()
                require(cluster.destroy() and db._cleanup_proof_ok(ev.cleanup), 'cluster_cleanup')
        code = 0
    except Exception as exc:
        frames = traceback.extract_tb(exc.__traceback__)
        last = frames[-1]
        info['failure'] = {'type': type(exc).__name__, 'source': Path(last.filename).name, 'line': last.lineno,
                           'frames': [(Path(f.filename).name, f.lineno) for f in frames[-5:]],
                           'sqlstate': getattr(exc, 'pgcode', None), 'error_digest': sha(str(exc).encode())}
        if isinstance(exc, AssertionError):
            info['failure']['check'] = str(exc)[:80]
        if isinstance(exc, FileNotFoundError):
            code = 2
    status = {0: 'PRECHECK_ONLY', 1: 'FAIL', 2: 'BLOCKED'}[code]
    info.update(exit_code=code, cases=len(ev.cases), records=ev.cases, cleanup_proof=ev.cleanup,
                judgement={'status': status})
    checksum = ev.write('result.json', info)
    print(json.dumps({'run': ev.run, 'digest': checksum, 'cases': len(ev.cases), 'status': status,
                      'failure': info.get('failure'), 'cleanup': ev.cleanup}, sort_keys=True))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
