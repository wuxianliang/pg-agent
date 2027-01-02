#!/usr/bin/env python3
"""K1.8 B-segment driver: real PostgreSQL trajectories and negative matrix.

One execution class (`RunDriver`) drives policy runs both for the in-process B
segment and for the fresh worker processes used by C. A worker process only ever
holds role connections (evaluation/execution) and runs the product binaries; it
never reads protected tables. Supervisor-side DB audits run only where `audit`
is provided.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / 'v30/contracts/tools'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_settle as k16  # noqa: E402

k15, k14, k13, k12, k11 = k16.k15, k16.k14, k16.k13, k16.k12, k16.k11
ROOT, SCHEMA = k16.ROOT, k16.SCHEMA
require = k11.require
ref = k13.ref

REVIEW_SQL = ROOT / 'v30/pg/migrations/0007_k1_review.sql'
MIGRATIONS = (k11.MIGRATION, k12.SQL, k13.SQL, k14.SQL, k15.SQL, k16.SQL, REVIEW_SQL)
PROXY_SCRIPT = Path(__file__).resolve().parent / 'k18_owner_proxy.py'
K16L_MAGIC = b'K16L\x01'
K17E_MAGIC = b'K17E\x01'
K17J_MAGIC = b'K17J\x01'


def sha256_bytes(raw: bytes) -> bytes:
    return hashlib.sha256(raw).digest()


def hex_sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def seed_of_payload(payload: bytes) -> int:
    """Offline seed formula: sha[0] of SHA256('K12I\\x01' || SHA256(payload)).

    Verified against host.c (model operand = sha[0]), settlement/main.c (operand
    stored at evidence bytes 119..122) and k17_batch_seed (byte 122).
    """
    return sha256_bytes(b'K12I\x01' + sha256_bytes(payload))[0]


def select_payloads() -> tuple[bytes, int, bytes, int]:
    """Deterministic offline choice of (affirmative, denial) Review payloads."""
    aff_payload = aff_seed = den_payload = den_seed = None
    for i in range(1000):
        if aff_payload is None:
            c = f'k18-review-affirm-{i}'.encode()
            s = seed_of_payload(c)
            if s % 4 != 2:
                aff_payload, aff_seed = c, s
        if den_payload is None:
            c = f'k18-review-deny-{i}'.encode()
            s = seed_of_payload(c)
            if s % 4 == 2:
                den_payload, den_seed = c, s
        if aff_payload is not None and den_payload is not None:
            break
    require(aff_payload is not None and den_payload is not None, 'PAYLOAD_SELECTION_FAILED')
    return aff_payload, aff_seed, den_payload, den_seed


def run_policy(normal, policy_file, policy_sha, frame, binding, env_run, cwd, timeout=30):
    """Run the product policy on a claimed frame; return (offer_id, state, op, projected)."""
    verified = ref.verify(frame, binding)
    fields, projected = verified.fields, ref.project(verified)
    payload = (k11.encoded({'op': 'frame', 'frame': frame.hex(), 'expected': binding.hex()})).encode()
    import subprocess as sp
    out = sp.check_output(
        [str(normal), str(k13.PROFILE), str(policy_file), policy_sha.hex()],
        input=payload, cwd=str(cwd), env=env_run, stderr=sp.PIPE, timeout=timeout)
    rows = [json.loads(line) for line in out.splitlines()]
    require(len(rows) == 2 and rows[0].get('admitted') is True, 'POLICY_NOT_ADMITTED')
    obs = rows[1]
    require(obs.get('call_started') is True and obs.get('class') == 'selection'
            and obs.get('code') is None,
            f'POLICY_NOT_SELECTION:{obs.get("class")}:{obs.get("code")}')
    sel = obs['selection']
    require(sel['point_no'] == str(fields[6]) and sel['revision'] == str(fields[7])
            and sel['binding'] == binding.hex(), 'POLICY_ECHO_MISMATCH')
    offer_id = int(sel['offer_id'])
    matching = [o for o in projected['offers'] if o['id'] == offer_id]
    require(len(matching) == 1, 'POLICY_UNOFFERED_CHOICE')
    return offer_id, bytes(sel['next_state']), matching[0]['operation'], projected


def invoke_process(argv, body=None, *, expected_exit=(0,), binary=False, cwd=None, env=None, timeout=40):
    import subprocess as sp
    result = sp.run(argv, input=body, capture_output=True, cwd=str(cwd) if cwd else None,
                    env=env, timeout=timeout)
    codes = expected_exit if isinstance(expected_exit, tuple) else (expected_exit,)
    if result.returncode not in codes:
        raise ValueError('PROC_EXIT:%s:%d:%s' % (
            Path(argv[0]).name, result.returncode,
            (result.stderr or result.stdout)[-160:].decode('utf-8', 'replace').replace('\n', ' ')))
    if binary:
        require(not result.stderr, 'READER_STDERR')
        return result.stdout
    require(b'K17 private candidate' not in result.stdout + result.stderr, 'OWNER_PRIVATE_LEAK')
    return json.loads(result.stdout)


def _ro_sql(db, conn, sql):
    """Execute a query inside an explicit READ ONLY transaction and clean up."""
    db.sql(conn, 'BEGIN READ ONLY')
    try:
        rows = db.sql(conn, sql)
        db.sql(conn, 'COMMIT')
        return rows
    finally:
        if db.transactionStatus(conn) != 0:
            db.sql(conn, 'ROLLBACK')


class RunDriver:
    """Runs points through SQL functions, product runner, and real owner binary.

    h is a plain JSON-serializable dict describing the run and file locators.
    `audit` is an optional callable (sql -> rows) on a supervisor-only admin
    connection; in worker subprocesses it is None.
    """

    def __init__(self, db, ev_conn, exec_conn, normal, root, env_run, settle_bin, *, audit=None):
        self.db, self.ev, self.exec_conn = db, ev_conn, exec_conn
        self.normal, self.root, self.env_run = Path(normal), Path(root), env_run
        self.settle = Path(settle_bin)
        self.audit = audit

    @classmethod
    def make(cls, db, ev_conn, exec_conn, normal, root, env_run, settle_bin, *, audit=None):
        return cls(db, ev_conn, exec_conn, normal, root, env_run, settle_bin, audit=audit)

    def sql_ev(self, sql):
        return self.db.sql(self.ev, sql)

    def audit_sql(self, sql):
        return None if self.audit is None else self.audit(sql)

    def owner(self, h, limit_or_mode, *, expected_exit=(0,), binary=False):
        base = list(h['owner_base'])
        run_env = dict(self.env_run)
        proxy_env = h.get('proxy_env')
        if proxy_env:
            # base[0] is the sender binary; proxy already knows K18_REAL_SENDER and
            # expects argv to start at store (argv[1] of agentd).
            run_env = run_env | proxy_env
            argv = [sys.executable, '-B', str(PROXY_SCRIPT), *base[1:], str(limit_or_mode)]
        else:
            argv = [*base, str(limit_or_mode)]
        return invoke_process(argv, expected_exit=expected_exit, binary=binary,
                              cwd=self.root, env=run_env, timeout=60)

    def viewer_read(self, h, expect_nonempty):
        argv = list(h['viewer_base']) + ['read-published']
        out = invoke_process(argv, expected_exit=0 if expect_nonempty else 1, binary=True,
                             cwd=self.root, env=self.env_run)
        if not expect_nonempty:
            require(out == b'', 'PUBLISH_EXPECTED_EMPTY')
        return out

    def port(self, h, op, key, body):
        exec_login = h['owner_base'][6]
        pw_file = h['owner_base'][7]
        full = [str(self.settle), op, key, h['owner_base'][3], h['owner_base'][4], 'postgres',
                exec_login, pw_file]
        out = invoke_process(full, body, cwd=self.root, env=self.env_run, timeout=30)
        require(out['status'] == 'accepted',
                f'PORT_NOT_ACCEPTED:{op}:{out["status"]}:{out.get("code")}')
        return bytes.fromhex(out['frame'])

    def claim_and_run(self, h, pno, expected_op=None, expected_next_state=None,
                      expected_frame_state=None, claim_key=None):
        run = h['run']
        ckey = claim_key or f'{h["kbase"]}c{pno}'
        rows = self.sql_ev(
            f"SELECT status,code,encode(result_frame,'hex') FROM "
            f"{SCHEMA}.claim_decision_v1('{run}',{pno},'{ckey}')")
        require(len(rows) == 1 and rows[0][0] == 'accepted' and rows[0][1] is None,
                f'CLAIM_REFUSED:p{pno}:{rows}')
        raw = bytes.fromhex(rows[0][2])
        frame, binding = raw[38:], raw[6:38]
        fields = ref.inspect(frame)
        require(fields[6] == pno, f'CLAIM_POINT_MISMATCH:expected={pno}:frame={fields[6]}')
        policy_sha = bytes(fields[9])
        require(policy_sha.hex() == h['policy_sha_hex'], f'CLAIM_POLICY_MISMATCH:p{pno}')
        policy_file = Path(h['profiles']) / policy_sha.hex()
        require(policy_file.is_file(), f'PROFILE_LEAF_MISSING:p{pno}')
        offer_id, state, op, projected = run_policy(
            self.normal, policy_file, policy_sha, frame, binding, self.env_run, self.root)
        if expected_op is not None:
            require(op == expected_op, f'POLICY_OP_MISMATCH:p{pno}:expected={expected_op}:got={op}')
        if expected_next_state is not None:
            require(state == expected_next_state, f'POLICY_NEXT_STATE_MISMATCH:p{pno}')
        if expected_frame_state is not None:
            require(bytes(projected['state']) == expected_frame_state,
                    f'SNAPSHOT_STATE_MISMATCH:p{pno}:{projected["state"]}')
        pt = k14.Point(run, pno, fields[7], raw[5], binding, frame, policy_sha, offer_id)
        return pt, state, op, projected

    def accept(self, h, pt, state, key):
        rows = self.sql_ev(pt.query(key, state=state))
        reply = k15.bytes_result(rows, 'accepted')
        if self.audit is not None:
            chk = self.audit(
                f"SELECT d.accepted_offer::text, d.accepted_try::text, d.revision::text, "
                f"encode(d.binding,'hex'), position(encode(d.binding,'hex') in "
                f"encode(a.proposal_frame,'hex')) FROM {SCHEMA}.decision d "
                f"JOIN {SCHEMA}.accept_once a ON (a.run_id,a.point_no)=(d.run_id,d.point_no) "
                f"WHERE d.run_id='{pt.run}' AND d.point_no={pt.point}")
            require(chk == [[str(pt.offer), str(pt.attempt), str(pt.revision),
                             pt.binding.hex(), '1']] or
                    (len(chk) == 1 and chk[0][:4] == [str(pt.offer), str(pt.attempt),
                     str(pt.revision), pt.binding.hex()] and int(chk[0][4]) > 0),
                    f'ACCEPT_ECHO_DB_MISMATCH:{chk}')
        return reply

    def run_non_answer_effects(self, h, pno, count):
        tag = f'{h["kbase"]}s{pno}'
        rep = self.owner(h, count)
        require(rep['sends'] == rep['effects'] == count and rep['trap'] == 0 and rep['receipts'] == 0
                and len(rep['results']) == count, f'OWNER_NON_ANSWER_SHAPE:p{pno}')
        results = sorted(rep['results'], key=lambda o: o['ordinal'])
        require([o['ordinal'] for o in results] == list(range(1, count + 1))
                and all(o['completed'] and not o['business_error'] for o in results),
                f'OWNER_NON_ANSWER_RESULTS:p{pno}')
        for idx, o in enumerate(results, start=1):
            eid = UUID(o['effect']).bytes
            dig = bytes.fromhex(o['request_sha256'])
            identity = self.port(h, 'identity', f'{tag}i{idx}', eid + k16.si(1, 4))
            observed = (K16L_MAGIC + eid + dig + k16.si(o['ordinal'], 4) + bytes([o['kind']])
                        + k16.si(o['operand'], 4) + k16.si(o['value'], 4) + b'\x00\x01')
            outcome = self.port(h, 'ingest', f'{tag}r{idx}', observed)
            receipt = self.port(h, 'settle', f'{tag}t{idx}', identity)
            require(identity[85:] == dig and receipt[117:149] == outcome[118:], f'RECEIPT_TUPLE:p{pno}')
            # Independent process read-only receipt readback via the settle CLI.
            exec_login = h['owner_base'][6]
            read_out = invoke_process(
                [str(self.settle), 'read', f'{tag}t{idx}', h['owner_base'][3], h['owner_base'][4],
                 'postgres', exec_login, h['owner_base'][7]],
                identity, cwd=self.root, env=self.env_run, timeout=30)
            require(read_out == {'status': 'replay', 'code': 'RECEIPT_READBACK',
                                 'frame': receipt.hex()}, f'SETTLE_READBACK:{read_out["code"]}')
        return len(results)

    def run_answer_effect(self, h):
        rep = self.owner(h, 1)
        require(rep['sends'] == rep['effects'] == rep['receipts'] == 1 and rep['trap'] == 0
                and len(rep['results']) == 1 and rep['results'][0]['kind'] == 5,
                'ANSWER_OWNER_SHAPE')
        a = self.audit_sql(
            f"SELECT o.outcome_kind, octet_length(o.evidence_bytes)::text, encode(r.settlement_frame,'hex') "
            f"FROM {SCHEMA}.send_outcome o JOIN {SCHEMA}.effect e USING (effect_id) "
            f"JOIN {SCHEMA}.receipt r ON (r.effect_id,r.attempt_no)=(o.effect_id,o.attempt_no) "
            f"WHERE e.run_id='{h['run']}' AND e.point_no=3")
        if a is not None:
            require(len(a) == 1 and a[0][0] == 'known', 'ANSWER_OUTCOME_MISSING')
            ev_len, frame_hex = int(a[0][1]), a[0][2]
            require(198 <= ev_len <= 202 and len(bytes.fromhex(frame_hex)) == 165,
                    'ANSWER_EVIDENCE_SHAPE')
        return rep['results'][0]['effect']

    def run_review_effect(self, h):
        rep = self.owner(h, 1)
        require(rep['sends'] == rep['effects'] == rep['receipts'] == 1 and rep['trap'] == 0
                and rep['results'][0]['kind'] == 6, 'REVIEW_OWNER_SHAPE')
        a = self.audit_sql(
            f"SELECT encode(o.evidence_bytes,'hex') FROM {SCHEMA}.send_outcome o "
            f"JOIN {SCHEMA}.effect e USING (effect_id) WHERE e.run_id='{h['run']}' AND e.point_no=4 "
            f"AND octet_length(o.evidence_bytes)=150")
        verdict = None
        if a is not None:
            require(len(a) == 1, 'REVIEW_EVIDENCE_COUNT')
            ev = bytes.fromhex(a[0][0])
            require(ev[:5] == K17J_MAGIC and ev[117] in (2, 4), 'REVIEW_VERDICT_ENCODING')
            verdict = ev[117]
        # When audit is None (worker subprocess without table read privilege), the
        # supervisor verifies the committed verdict row after the worker's barrier
        # or exit; workers never guess verdict bytes from unrelated report fields.
        return verdict, rep['results'][0]['effect']

    def publish_and_verify(self, h, pt, state):
        run, pno = h['run'], pt.point
        before_effects = self.audit_sql(
            f"SELECT effect_id::text FROM {SCHEMA}.effect WHERE run_id='{run}' ORDER BY 1")
        unverified = self.sql_ev(pt.query(f'{h["kbase"]}pu{pno}', state=state))
        require(unverified == [['rejected', 'PUBLISH_ARTIFACT_UNVERIFIED', None]],
                f'PUBLISH_UNVERIFIED_NOT_REFUSED:{unverified}')
        self.viewer_read(h, False)
        verified = self.owner(h, f'check-publish-{pno}')
        require(verified == {'artifact_verified': True}, f'PUBLISH_CHECK_FAILED:{verified}')
        rows_pre = self.sql_ev(pt.query(f'{h["kbase"]}p{pno}', state=state))
        if rows_pre[0][0] != 'accepted':
            diag = self.audit_sql(
                f"SELECT try_no::text, encode(binding,'hex'), encode(descriptor_digest,'hex'), "
                f"clock_timestamp()-checked_at FROM {SCHEMA}.publish_artifact_check "
                f"WHERE run_id='{run}' AND point_no={pno}") if self.audit else None
            raise ValueError(f'PUBLISH_ACCEPT_AFTER_CHECK:{rows_pre}:checks={diag}:'
                             f'pt=(try={pt.attempt},rev={pt.revision},bind={pt.binding.hex()})')
        reply = bytes.fromhex(rows_pre[0][2])
        a = self.audit_sql(
            f"SELECT (SELECT encode(public_frame,'hex') FROM {SCHEMA}.entry WHERE run_id='{run}' AND seq=1),"
            f" (SELECT encode(public_frame,'hex') FROM {SCHEMA}.entry WHERE run_id='{run}' AND seq=2),"
            f" (SELECT encode(c.descriptor,'hex') FROM {SCHEMA}.candidate_current k "
            f"  JOIN {SCHEMA}.candidate_private c USING (run_id,source_effect) WHERE k.run_id='{run}'),"
            f" (SELECT c.byte_length::text FROM {SCHEMA}.candidate_current k "
            f"  JOIN {SCHEMA}.candidate_private c USING (run_id,source_effect) WHERE k.run_id='{run}'),"
            f" (SELECT encode(c.object_digest,'hex') FROM {SCHEMA}.candidate_current k "
            f"  JOIN {SCHEMA}.candidate_private c USING (run_id,source_effect) WHERE k.run_id='{run}')")
        if a is not None:
            f1, f2, desc_hex, length_s, digest = a[0]
            desc = bytes.fromhex(desc_hex)
            length = int(length_s)
            part = b'K17P\x01' + k16.si(len(desc), 4) + desc
            labels = k16.si(1, 8) + k16.si(2, 8)
            seal = b'K17Z\x01' + UUID(run).bytes + labels + sha256_bytes(part)
            require(f1 == part.hex() and f2 == seal.hex(), 'PUBLISH_ENTRY_BYTES')
            require(reply == b'K17U\x01' + pt.binding + labels + sha256_bytes(part),
                    'PUBLISH_REPLY_BYTES')
            after_effects = self.audit_sql(
                f"SELECT effect_id::text FROM {SCHEMA}.effect WHERE run_id='{run}' ORDER BY 1")
            require(after_effects == before_effects, 'PUBLISH_NEW_EFFECT')
        term = self.audit_sql(
            f"SELECT (SELECT stage FROM {SCHEMA}.runs WHERE run_id='{run}'),"
            f" (SELECT encode(state_frame,'hex') FROM {SCHEMA}.runs WHERE run_id='{run}'),"
            f" (SELECT count(*)::text FROM {SCHEMA}.stream_head WHERE run_id='{run}' "
            f"  AND stream_epoch=1 AND hi=2 AND sealed),"
            f" (SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run}' "
            f"  AND status='consumed' AND point_no BETWEEN 1 AND {pno})")
        if term is not None:
            require(term[0] == ['succeeded', state.hex(), '1', str(pno)], f'PUBLISH_TERM:{term}')
        answer = self.viewer_read(h, True)
        if a is not None:
            require(len(answer) == length and hex_sha(answer) == digest, 'PUBLISH_READBACK_DIGEST')
        # Candidate content digest is run-independent; candidate_ref (offer arg)
        # is a local reference that legitimately differs per run.
        cand_digest = None
        if self.audit is not None:
            cand_digest = self.audit_sql(
                f"SELECT encode(c.object_digest,'hex') FROM {SCHEMA}.candidate_current k "
                f"JOIN {SCHEMA}.candidate_private c USING (run_id,source_effect) "
                f"WHERE k.run_id='{run}'")[0][0]
        out = {'publish_point': pno, 'sealed': True, 'entries': 2,
               'content_bytes': len(answer), 'readback_ok': True,
               'candidate_digest': cand_digest}
        return out


class RoundEnv:
    """One owned private PostgreSQL cluster and its role connections (B segment)."""

    def __init__(self, root, bundle, leaves, built):
        self.root = Path(root)
        self.bundle = Path(bundle)
        self.built = Path(built)
        self.leaves = list(leaves)
        manifest = json.loads((self.built / 'source-and-build.json').read_bytes())
        self.tools = self.built / 'build'
        self.normal = self.built / manifest['normal_runner']
        self.sender = self.built / 'agentd-candidate'
        self.settle = self.built / 'settle'
        for p in (self.tools / 'host', self.tools / 'cli', self.normal, self.sender, self.settle):
            require(p.is_file(), 'BUILT_BINARY_MISSING:' + str(p))
        self.pg_data_dir = self.root / 'pg' / 'data'
        self.env_run = k11.pg_boot.dev_env(self.root) | {
            'PGHOSTADDR': '127.0.0.1', 'PGSERVICE': 'not-admitted', 'TMPDIR': str(self.root)}
        self.accounts = {}
        self.intruders = {}
        self._n = 0

    def setup(self, cm):
        db, admin, secret = cm.__enter__()
        self._cm = cm
        self.db, self.admin, self.secret = db, admin, secret
        self.admin_pw = secret
        try:
            db.sql(admin, 'CREATE EXTENSION pgagent_blood')
            for path in MIGRATIONS:
                db.sql(admin, 'BEGIN;\n' + path.read_text() + '\nCOMMIT', label=path.name)
            obs = db.connect('postgres', 'k11_install', secret)
            require(db.backendPID(obs) != db.backendPID(admin), 'OBSERVER_NOT_INDEPENDENT')
            self.obs = obs
            specs = {
                'command': ('k18c', 'command'),
                'evaluation': ('k18e', 'evaluation'),
                'execution': ('k18x', 'execution'),
                'readonly': ('k18r', 'readonly'),
            }
            for role, (name, group) in specs.items():
                pw = db.create_login(admin, name, k11.GROUPS[group])
                k12.file_exclusive(self.root / (name + '.pw'), pw.encode())
                self.accounts[role] = (name, pw)
            for key, group in (('eval', 'evaluation'), ('exec', 'execution')):
                name = f'k18intr{key}'
                pw = db.create_login(admin, name, k11.GROUPS[group])
                k12.file_exclusive(self.root / (name + '.pw'), pw.encode())
                self.intruders[key] = (name, pw)
            self.ev = db.connect('postgres', self.accounts['evaluation'][0], self.accounts['evaluation'][1])
            self.exec_conn = db.connect('postgres', self.accounts['execution'][0], self.accounts['execution'][1])
            self.evil_ev = db.connect('postgres', self.intruders['eval'][0], self.intruders['eval'][1])
            self.evil_exec = db.connect('postgres', self.intruders['exec'][0], self.intruders['exec'][1])
            return self
        except BaseException:
            cm.__exit__(*sys.exc_info())
            raise

    def close_cm(self):
        self._cm.__exit__(None, None, None)

    def make_driver(self, audit=True):
        return RunDriver.make(self.db, self.ev, self.exec_conn, self.normal, self.root,
                              self.env_run, self.settle,
                              audit=(lambda sql: self.db.sql(self.obs, sql)) if audit else None)

    def next_n(self):
        self._n += 1
        return self._n

    def snapshot_run(self, run):
        by_effect = f"effect_id IN (SELECT effect_id FROM {SCHEMA}.effect WHERE run_id='{run}')"
        by_run = f"run_id='{run}'"
        by_session = f"session_id=(SELECT session_id FROM {SCHEMA}.runs WHERE run_id='{run}')"
        spec = {
            'runs': by_run, 'run_pin': by_run, 'input_snapshot': by_run, 'decision': by_run,
            'answer_freeze': by_run,
            'offer': by_run, 'evaluation': by_run, 'run_fact': by_run, 'effect': by_run,
            'accept_profile': by_run, 'accept_once': by_run, 'batch_member': by_run,
            'run_budget': by_run, 'budget_hold': by_run, 'command_request': by_session,
            'stream_head': by_run, 'entry': by_run, 'attempt': by_effect,
            'send_authorization': by_effect, 'send_outcome': by_effect, 'receipt': by_effect,
            'candidate_private': by_run, 'candidate_current': by_run, 'candidate_review': by_run,
            'publish_artifact_check': by_run, 'execution_owner': by_session,
            'sessions': by_session, 'session_record': by_session, 'session_binding': by_session,
            'start_profile': by_session,
        }
        return {t: self.db.sql(self.obs, f'SELECT to_jsonb(x)::text FROM {SCHEMA}.{t} x '
                                       f'WHERE {w} ORDER BY 1') for t, w in spec.items()}

    def provision(self, n, artifact, payload, review_required, tag):
        tuned = [artifact, *self.leaves[1:]]
        abi = k14.DeployedGate(self.db, self.admin, self.root, self.tools, tuned)
        abi.seq = 1000 * n  # disjoint host-workspace numbering across all runs
        abi.provision(n, self.accounts['command'][0])
        roles = ', '.join(f"'{self.accounts[r][0]}'" for r in ('evaluation', 'execution', 'readonly'))
        self.db.sql(self.admin,
                    f"INSERT INTO {SCHEMA}.session_binding SELECT '{k12.sid(n)}','{k12.sid(n + 100)}',"
                    f"oid,rolname,true FROM pg_roles WHERE rolname IN ({roles});"
                    f"INSERT INTO {SCHEMA}.execution_owner SELECT '{k12.sid(n)}',oid,rolname,"
                    f"'{k12.sid(1000 + n)}',7 FROM pg_roles WHERE rolname='{self.accounts['execution'][0]}'")
        payload_file = abi.input(f'input-{n}', payload)
        started = abi.once(n, 'start', login=self.accounts['command'][0], payload=payload_file, mask='3')
        run = started['run_id']
        pins = dict(self.db.sql(self.obs,
            f"SELECT requirement, encode(artifact_digest,'hex') FROM {SCHEMA}.run_pin "
            f"WHERE run_id='{run}' AND consumer='agent'"))
        policy_sha = bytes.fromhex(pins['policy'])
        require(policy_sha == sha256_bytes(artifact), 'PIN_POLICY_NOT_ARTIFACT')
        bundle_hex = pins['bundle']
        self.db.sql(self.admin,
                    f"INSERT INTO {SCHEMA}.accept_profile (run_id,bundle_digest,review_required,tool_cap) "
                    f"VALUES ('{run}',decode('{bundle_hex}','hex'),{str(review_required).lower()},2)")
        store, _admission, profiles = abi.workspace[n]
        exec_login = self.accounts['execution'][0]
        pw_file = str(self.root / (exec_login + '.pw'))
        viewer = self.accounts['readonly'][0]
        v_pw = str(self.root / (viewer + '.pw'))
        h = {
            'n': n, 'tag': tag, 'run': run, 'store': str(store), 'profiles': str(profiles),
            'payload': payload.decode('latin1') if isinstance(payload, bytes) else payload,
            'payload_hex': payload.hex(),
            'policy_sha_hex': policy_sha.hex(),
            'artifact_sha_hex': hex_sha(artifact),
            'owner_base': [str(self.sender), str(store), run, str(self.db.sock), str(k11.PORT),
                           'postgres', exec_login, pw_file],
            'viewer_base': [str(self.sender), str(store), run, str(self.db.sock), str(k11.PORT),
                            'postgres', viewer, v_pw],
            'kbase': f'{tag}{run[:8]}',
            'proxy_env': None,
        }
        return h


def drive_to_p4(drv, h):
    """Drive p1..p3 with real policy + real owner, leaving p4 open and unclaimed."""
    run = h['run']
    pt1, st1, op1, _ = drv.claim_and_run(h, 1, {'op': 'ask', 'arg': 'normal'}, b'', b'')
    drv.accept(h, pt1, st1, f'{h["kbase"]}a1')
    drv.run_non_answer_effects(h, 1, 1)
    if drv.audit is not None:
        db_seed = int(drv.audit(
            f"SELECT get_byte(o.evidence_bytes,122)::text FROM {SCHEMA}.send_outcome o "
            f"JOIN {SCHEMA}.effect e USING (effect_id) WHERE e.run_id='{run}' AND e.point_no=1")[0][0])
        require(db_seed == seed_of_payload(bytes.fromhex(h['payload_hex'])),
                f'SEED_FORMULA_MISMATCH:{db_seed}')

    pt2, st2, op2, _ = drv.claim_and_run(h, 2, None, b'', b'')
    require(op2['op'] == 'run-batch', f'P2_OP:{op2}')
    drv.accept(h, pt2, st2, f'{h["kbase"]}a2')
    drv.run_non_answer_effects(h, 2, 2)

    # p3 on `tools-done` is the second Normal model call (ask mode `normal`); Accept
    # turns it into the candidate-producing answer effect via tools context.
    pt3, st3, op3, _ = drv.claim_and_run(h, 3, {'op': 'ask', 'arg': 'normal'}, b'', b'')
    drv.accept(h, pt3, st3, f'{h["kbase"]}a3')
    drv.run_answer_effect(h)

    a = drv.audit_sql(
        f"SELECT point_no::text, status FROM {SCHEMA}.decision WHERE run_id='{run}' ORDER BY point_no")
    if a is not None:
        require([(r[0], r[1]) for r in a] == [('1', 'consumed'), ('2', 'consumed'),
                                             ('3', 'consumed'), ('4', 'open')],
                f'P4_OPEN_SHAPE:{a}')
    return [op1, op2, op3]


def semantic_ops(ops):
    """Normalize run-local candidate_ref out of comparison, keeping op identity."""
    out = []
    for o in ops:
        if o['op'] == 'publish':
            out.append({'op': 'publish', 'target': 'candidate'})
        else:
            out.append(dict(o))
    return out


def trajectory_for_combo(drv, h, mode, expect):
    ops = drive_to_p4(drv, h)
    pt4, st4, op4, _ = drv.claim_and_run(h, 4)
    if expect == 'publish':
        require(op4['op'] == 'publish' and st4 == b'', f'DIRECT_P4_NOT_PUBLISH:{op4}')
        # publish_and_verify tests the unverified refusal, runs host check, then accepts.
        pub = drv.publish_and_verify(h, pt4, st4)
        ops.append(op4)
        stages = drv.audit_sql(f"SELECT stage FROM {SCHEMA}.runs WHERE run_id='{h['run']}'")
        return {'outcome': 'published', 'ops': ops,
                'stage': stages[0][0] if stages else 'succeeded', 'publication': pub}

    require(op4 == {'op': 'ask', 'arg': 'review-only'} and st4 == b'\x01',
            f'REVIEW_P4_NOT_REVIEW_ONLY:{op4}:{st4.hex()}')
    drv.accept(h, pt4, st4, f'{h["kbase"]}a4')
    verdict, _review_eid = drv.run_review_effect(h)
    if verdict is not None:
        require(verdict == (4 if expect == 'deny' else 2), f'REVIEW_VERDICT_MISMATCH:{verdict}')
    drv.viewer_read(h, False)
    if expect == 'deny':
        # Verdict and table state audited by the supervisor when drv.audit is set;
        # when called inside a worker the supervisor checks it after exit too.
        a = drv.audit_sql(
            f"SELECT (SELECT stage FROM {SCHEMA}.runs WHERE run_id='{h['run']}'),"
            f" (SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{h['run']}' AND point_no=5),"
            f" (SELECT count(*)::text FROM {SCHEMA}.entry WHERE run_id='{h['run']}'),"
            f" (SELECT count(*)::text FROM {SCHEMA}.k17_qualifying_review('{h['run']}'))")
        if a is not None:
            require(a[0] == ['failed', '0', '0', '0'], f'DENIAL_STATE_WRONG:{a}')
        again = drv.owner(h, 1, expected_exit=(0, 1))
        require(again['sends'] == 0 and again['effects'] == 0, f'DENIAL_REDISPATCHED:{again}')
        ops.append(op4)
        return {'outcome': 'denied', 'ops': ops,
                'verdict': 4 if verdict is None else verdict,
                'no_p5': True, 'no_stream': True, 'no_redispatch': True}
    a = drv.audit_sql(f"SELECT count(*)::text FROM {SCHEMA}.k17_qualifying_review('{h['run']}')")
    if a is not None:
        require(a == [['1']], 'AFFIRMATIVE_NOT_QUALIFIED')
    pt5, st5, op5, proj5 = drv.claim_and_run(h, 5, None, b'', b'\x01')
    require(op5['op'] == 'publish' and st5 == b'', f'P5_NOT_PUBLISH:{op5}')
    require(proj5['state'] == [1], 'P5_STATE_NOT_ONE')
    pub = drv.publish_and_verify(h, pt5, st5)
    ops.extend([op4, op5])
    return {'outcome': 'published_after_review', 'ops': ops,
            'stage': 'succeeded', 'verdict': 2 if verdict is None else verdict,
            'p5_state_was_one': True, 'publication': pub}


def run_card_counterfactuals(env, artifacts):
    """Card K1.8 counterfactuals that need SQL/refcodec and isolated run stores.

    Covers:
      - single-variable binding counterfactual (change only snapshot field 9);
      - missing pinned artifact blocks without substituting another store file;
      - wrong-version artifact at the pinned path is refused by ARTIFACT_DIGEST;
      - restoring the exact pinned bytes makes the same run proceed normally.
    """
    import subprocess as sp
    out = {'binding_counterfactual': {}, 'pin_artifact_controls': {}}
    drv = env.make_driver(audit=True)

    for kind, mode in (('blood', 'direct'), ('rust', 'review')):
        art = artifacts[(kind, mode)]
        other = artifacts[('rust', 'review')] if (kind, mode) != ('rust', 'review') else artifacts[('blood', 'direct')]
        tag = f'{kind}{mode[0]}'
        h = env.provision(env.next_n(), art, b'k18-pin-binding-check', False, f'pin{tag}')
        pt, st, _op, _ = drv.claim_and_run(h, 1, None, b'')
        psha = bytes.fromhex(h['policy_sha_hex'])

        # 1) Single-variable counterfactual: replace ONLY field 9 (policy digest).
        f2 = dict(ref.inspect(pt.frame))
        f2.pop(11)
        other_sha = sha256_bytes(other)
        require(other_sha != psha, 'COUNTERFACTUAL_SAME_POLICY')
        f2[9] = other_sha
        s2 = ref.seal(f2)
        require(s2.binding != pt.binding, 'COUNTERFACTUAL_BINDING_UNCHANGED')
        try:
            ref.verify(s2.canonical, pt.binding)
            raise ValueError('COUNTERFACTUAL_OLD_BINDING_ACCEPTED')
        except ref.FrameError as exc:
            require(exc.code == 'BINDING_MISMATCH', f'COUNTERFACTUAL_WRONG_ERR:{exc.code}')
        ref.verify(s2.canonical, s2.binding)  # positive control: new binding verifies
        # And submitting another frame's real binding (s2.binding, unmodified) for
        # this run's frozen frame in SQL accept_v1 must be refused as BAD_BINDING.
        row = env.db.sql(env.ev, pt.query(f'{h["kbase"]}cb', binding=s2.binding))
        require(row[0][:2] == ['rejected', 'BAD_BINDING'], f'COUNTERFACTUAL_SQL:{row}')
        out['binding_counterfactual'][f'{kind}:{mode}'] = {
            'changed_only_key9_changes_binding': True,
            'old_binding_on_new_frame_rejected_offline': True,
            'other_frame_binding_on_db_frame_rejected_sql': True}

        # 2) Pinned artifact missing at pinned path while other leaves remain.
        leaf_path = Path(h['profiles']) / h['policy_sha_hex']
        require(leaf_path.is_file() and hex_sha(leaf_path.read_bytes()) == h['policy_sha_hex'],
                'PIN_LEAF_NOT_FOUND_INITIALLY')
        moved_path = leaf_path.with_name(leaf_path.name + '.moved')
        leaf_path.rename(moved_path)
        env_run = dict(env.env_run)

        def try_driver():
            payload = (k11.encoded({'op': 'frame', 'frame': pt.frame.hex(),
                                   'expected': pt.binding.hex()})).encode()
            p = sp.run([str(env.normal), str(k13.PROFILE), str(leaf_path), psha.hex()],
                       input=payload, capture_output=True, cwd=str(env.root),
                       env=env_run, timeout=30)
            rows = [json.loads(x) for x in p.stdout.splitlines()] if p.stdout else []
            selected = any(isinstance(r, dict) and r.get('class') == 'selection'
                           and r.get('call_started') for r in rows)
            return p.returncode, selected, rows

        rc_missing, selected_missing, _ = try_driver()
        require(not selected_missing and rc_missing != 0, f'MISSING_PIN_ARTIFACT_SELECTED:{rc_missing}')

        # 3) Wrong-version bytes at the pinned filename with true pinned digest.
        leaf_path.write_bytes(other)
        rc_wrong, selected_wrong, rows_wrong = try_driver()
        require(not selected_wrong, f'WRONG_VERSION_SUBSTITUTED:{rows_wrong}')
        if rc_wrong == 0 and rows_wrong:
            adm = rows_wrong[0]
            require(adm.get('admitted') is False and adm.get('code') == 'ARTIFACT_DIGEST',
                    f'WRONG_VERSION_CODE:{adm}')
        else:
            require(rc_wrong != 0, 'WRONG_VERSION_ACCEPTED')

        # 4) Restore exact pinned bytes: same run executes normally again.
        leaf_path.unlink()
        k12.file_exclusive(leaf_path, art, mode=0o400)
        require(sha256_bytes(leaf_path.read_bytes()) == psha, 'RESTORE_DIGEST_MISMATCH')
        rc_ok, selected_ok, rows_ok = try_driver()
        require(rc_ok == 0 and selected_ok, f'RESTORED_POLICY_DID_NOT_RUN:{rc_ok}')
        obs_ok = rows_ok[-1]
        require(int(obs_ok['selection']['offer_id']) == pt.offer
                and bytes(obs_ok['selection']['next_state']) == st,
                'RESTORED_POLICY_OUTPUT_DIFF')
        out['pin_artifact_controls'][f'{kind}:{mode}'] = {
            'missing_pinned_leaf_blocked_no_substitution': True,
            'wrong_version_at_path_refused_artifact_digest': True,
            'restored_exact_bytes_ran_normally': True}
    return out


def run_negatives(env, artifacts):
    """PG negative matrix on real SQL functions; every case asserts zero row writes."""
    results = []
    db, ev = env.db, env.ev

    def run_case(name, fn, expected, target_run):
        before = env.snapshot_run(target_run)
        rows = fn()
        after = env.snapshot_run(target_run)
        got = (rows[0][0], rows[0][1]) if rows else (None, None)
        require(got == expected, f'NEG_CODE:{name}:expected={expected}:got={got}')
        require(before == after, f'NEG_WROTE_STATE:{name}')
        results.append({'case': name, 'status': got[0], 'code': got[1], 'rows_unchanged': True})

    art_direct = artifacts[('blood', 'direct')]
    h1 = env.provision(env.next_n(), art_direct, b'k18-neg-p1', False, 'n1')
    drv = env.make_driver()
    pt1, _st1, _op1, _proj = drv.claim_and_run(h1, 1, {'op': 'ask', 'arg': 'normal'}, b'')
    run = h1['run']
    q = lambda key, **kw: pt1.query(key, **kw)
    bad_binding = bytearray(pt1.binding)
    bad_binding[0] ^= 1
    other_sha = sha256_bytes(artifacts[('rust', 'review')])

    run_case('accept-bad-binding', lambda: db.sql(ev, q('nbb', binding=bytes(bad_binding))),
             ('rejected', 'BAD_BINDING'), run)
    run_case('accept-wrong-loaded-policy', lambda: db.sql(ev, q('nblp', policy=other_sha)),
             ('rejected', 'BAD_LOADED_POLICY'), run)
    run_case('accept-stale-revision', lambda: db.sql(ev, q('nsr', revision=pt1.revision + 1)),
             ('rejected', 'STALE_REVISION'), run)
    run_case('accept-stale-try', lambda: db.sql(ev, q('nst', attempt=pt1.attempt + 1)),
             ('rejected', 'STALE_TRY'), run)
    run_case('accept-bad-offer', lambda: db.sql(ev, q('nbo', offer=4294967295)),
             ('rejected', 'BAD_OFFER'), run)
    proj1 = ref.project(ref.verify(pt1.frame, pt1.binding))
    json_text = json.dumps(proj1, sort_keys=True, separators=(',', ':')).encode()
    json_binding = sha256_bytes(b'pgagent:v30:point.binding:v1\x00' + json_text)
    require(json_binding != pt1.binding, 'JSONB_BINDING_ACCIDENTALLY_EQUAL')
    run_case('accept-binding-recomputed-from-jsonb-text',
             lambda: db.sql(ev, q('njb', binding=json_binding)),
             ('rejected', 'BAD_BINDING'), run)
    run_case('accept-invalid-key',
             lambda: db.sql(ev, f"SELECT status,code FROM {SCHEMA}.accept_v1("
                                f"'{run}',1,{pt1.attempt},{pt1.revision},{k16.lit(pt1.binding)},"
                                f"{k16.lit(pt1.policy)},{pt1.offer},{k16.lit(b'')},'bad key!')"),
             ('rejected', 'INVALID_REQUEST'), run)
    run_case('accept-unbound-eval-login', lambda: db.sql(env.evil_ev, q('nub')),
             ('rejected', 'UNAVAILABLE'), run)
    claim_key = f'{h1["kbase"]}c1'
    run_case('accept-cross-operation-key-reuse', lambda: db.sql(ev, q(claim_key)),
             ('conflict', 'KEY_CONFLICT'), run)
    run_case('claim-unbound-eval-login',
             lambda: db.sql(env.evil_ev,
                            f"SELECT status,code FROM {SCHEMA}.claim_decision_v1('{run}',1,'nclaimbad')"),
             ('rejected', 'UNAVAILABLE'), run)

    # --- R2: accepted point, claimed + authorized effect, then settled ---
    h2 = env.provision(env.next_n(), art_direct, b'k18-neg-effects', False, 'n2')
    run2 = h2['run']
    pt_a, st_a, _o, _ = drv.claim_and_run(h2, 1)
    acc_rows = db.sql(ev, pt_a.query(f'{h2["kbase"]}a1', state=st_a))
    k15.bytes_result(acc_rows, 'accepted')
    acc_result_hex = acc_rows[0][2]

    run_case('claim-round-one-after-consume',
             lambda: db.sql(ev, f"SELECT status,code FROM {SCHEMA}.claim_decision_v1('{run2}',1,'nrerun1')"),
             ('rejected', 'POINT_NOT_OPEN'), run2)
    run_case('accept-different-proposal-after-accept',
             lambda: db.sql(ev, pt_a.query(f'{h2["kbase"]}conflict', state=b'other')),
             ('conflict', 'PROPOSAL_CONFLICT'), run2)
    before2 = env.snapshot_run(run2)
    rep_rows = db.sql(ev, pt_a.query(f'{h2["kbase"]}a1', state=st_a))
    after2 = env.snapshot_run(run2)
    require(rep_rows == [['replay', None, acc_result_hex]] and before2 == after2,
            'ACCEPT_REPLAY_NOT_IDEMPOTENT')
    results.append({'case': 'accept-same-key-replay', 'status': 'replay', 'code': None,
                    'rows_unchanged': True})

    run_case('claim-effect-invalid-key',
             lambda: db.sql(env.exec_conn,
                            f"SELECT status,code FROM {SCHEMA}.claim_effect_v1('{run2}','bad key!')"),
             ('rejected', 'INVALID_REQUEST'), run2)
    run_case('claim-effect-unbound-owner',
             lambda: db.sql(env.evil_exec,
                            f"SELECT status,code FROM {SCHEMA}.claim_effect_v1('{run2}','nvalidkey1')"),
             ('rejected', 'UNAVAILABLE'), run2)

    k15.bytes_result(db.sql(env.exec_conn,
        f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.claim_effect_v1('{run2}','ncleffect1')"),
        'accepted')
    eff_row = db.sql(env.obs,
        f"SELECT e.effect_id::text, encode(e.request_frame,'hex'), a.owner_epoch::text, a.fence::text "
        f"FROM {SCHEMA}.effect e JOIN {SCHEMA}.attempt a ON a.effect_id=e.effect_id "
        f"WHERE e.run_id='{run2}' AND e.point_no=1")[0]
    eid_s, wire_hex, epoch_s, fence_s = eff_row
    wire = bytes.fromhex(wire_hex)
    epoch, fence = int(epoch_s), int(fence_s)

    def auth_sql(key, ep=epoch, fn=fence, w=wire, conn=None):
        conn = env.exec_conn if conn is None else conn
        return db.sql(conn, f"SELECT status,code,encode(result_frame,'hex') FROM "
                            f"{SCHEMA}.authorize_once_v1('{eid_s}',1,{ep},{fn},{k16.lit(w)},'{key}')")

    run_case('authorize-wrong-fence', lambda: auth_sql('nawf1', fn=fence + 1),
             ('rejected', 'STALE_ATTEMPT'), run2)
    run_case('authorize-wrong-epoch', lambda: auth_sql('nawe1', ep=epoch + 1),
             ('rejected', 'STALE_ATTEMPT'), run2)
    bad_wire = bytearray(wire)
    bad_wire[-1] ^= 1
    run_case('authorize-request-mismatch', lambda: auth_sql('nawr1', w=bytes(bad_wire)),
             ('rejected', 'REQUEST_MISMATCH'), run2)
    run_case('authorize-unbound-owner', lambda: auth_sql('nauo1', conn=env.evil_exec),
             ('rejected', 'UNAVAILABLE'), run2)

    auth_rows = auth_sql('nauthok1')
    k15.bytes_result(auth_rows, 'accepted')
    auth_frame_hex = auth_rows[0][2]
    before_w = env.snapshot_run(run2)
    live = _ro_sql(db, env.exec_conn,
                   f"SELECT status,code,encode(result_frame,'hex') FROM "
                   f"{SCHEMA}.authorize_once_v1('{eid_s}',1,{epoch},{fence},{k16.lit(wire)},'nauthok1')")
    after_w = env.snapshot_run(run2)
    require(live == [['replay', 'LIVE_WITNESS', auth_frame_hex]] and before_w == after_w,
            f'LIVE_WITNESS_FAILED:{live}')
    results.append({'case': 'authorize-live-witness-readonly', 'status': 'replay',
                    'code': 'LIVE_WITNESS', 'rows_unchanged': True})

    run_case('authorize-again-new-key', lambda: auth_sql('nauthok2'),
             ('rejected', 'ALREADY_AUTHORIZED'), run2)
    run_case('settle-before-outcome',
             lambda: db.sql(env.exec_conn,
                            f"SELECT status,code FROM {SCHEMA}.settle_v1('{eid_s}',1,{epoch},{fence},'nsettleno1')"),
             ('rejected', 'NO_KNOWN_OUTCOME'), run2)
    bad_ev = b'K16X\x01' + b'\x00' * 113
    run_case('outcome-bad-evidence',
             lambda: db.sql(env.exec_conn, f"SELECT status,code FROM {SCHEMA}.record_outcome_v1("
                                           f"'{eid_s}',1,{epoch},{fence},{k16.lit(bad_ev)},'nbadev1')"),
             ('rejected', 'BAD_EVIDENCE'), run2)

    id_rows = _ro_sql(db, env.exec_conn,
        f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settlement_identity_v1('{eid_s}',1)")
    identity = k15.bytes_result(id_rows, 'accepted')
    require(len(identity) == 117 and identity[:5] == b'K16I\x01', 'IDENTITY_FRAME_SHAPE')
    operand = wire[133]
    amount = 0x53030400 + operand
    evidence = (b'K16E\x01' + identity[5:117] + b'\x01' + b'\x00'
                + k16.si(operand, 4) + k16.si(amount, 4) + b'\x01')
    require(len(evidence) == 128, 'EVIDENCE_LEN')
    require(db.sql(env.obs, f"SELECT {SCHEMA}.k16_result_matches({k16.lit(wire)},{k16.lit(evidence)})")
            == [['t']], 'K16_RESULT_MATCHES_SELF_CHECK')
    k15.bytes_result(db.sql(env.exec_conn,
        f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.record_outcome_v1("
        f"'{eid_s}',1,{epoch},{fence},{k16.lit(evidence)},'nrecok1')"), 'accepted')
    settle_res = k15.bytes_result(db.sql(env.exec_conn,
        f"SELECT status,code,encode(result_frame,'hex') FROM "
        f"{SCHEMA}.settle_v1('{eid_s}',1,{epoch},{fence},'nsettleok1')"), 'accepted')
    require(len(settle_res) == 165, 'SETTLE_FRAME_LEN')

    run_case('settle-readback-wrong-key-ro',
             lambda: _ro_sql(db, env.exec_conn,
                 f"SELECT status,code FROM {SCHEMA}.settle_v1('{eid_s}',1,{epoch},{fence},'notherkey1')"),
             ('rejected', 'RECEIPT_NOT_VISIBLE'), run2)
    before_rb = env.snapshot_run(run2)
    rb_rows = _ro_sql(db, env.exec_conn,
        f"SELECT status,code,encode(result_frame,'hex') FROM "
        f"{SCHEMA}.settle_v1('{eid_s}',1,{epoch},{fence},'nsettleok1')")
    after_rb = env.snapshot_run(run2)
    require(rb_rows == [['replay', 'RECEIPT_READBACK', settle_res.hex()]] and before_rb == after_rb,
            f'SETTLE_READBACK_FAILED:{rb_rows}')
    results.append({'case': 'settle-receipt-readback-ro', 'status': 'replay',
                    'code': 'RECEIPT_READBACK', 'rows_unchanged': True})
    run_case('authorize-after-settle-ro',
             lambda: _ro_sql(db, env.exec_conn,
                 f"SELECT status,code FROM {SCHEMA}.authorize_once_v1("
                 f"'{eid_s}',1,{epoch},{fence},{k16.lit(wire)},'nauthok1')"),
             ('rejected', 'AUTH_NOT_VISIBLE'), run2)
    return results


def run_b_segment(env, artifacts):
    """Full B segment: four-way trajectories, Review denial coverage, PG negatives."""
    aff_payload, aff_seed, den_payload, den_seed = select_payloads()
    require(aff_seed % 4 != 2 and den_seed % 4 == 2, 'PAYLOAD_MOD4_WRONG')
    drv = env.make_driver()
    out = {'matrix': {}, 'review_denial': {}, 'negatives': None,
           'payload_mod4': {'affirm': aff_seed % 4, 'deny': den_seed % 4}}

    for kind in ('blood', 'rust'):
        for mode in ('direct', 'review'):
            expect = 'publish' if mode == 'direct' else 'affirmative'
            h = env.provision(env.next_n(), artifacts[(kind, mode)], aff_payload, False, f'{kind}{mode[0]}')
            r = trajectory_for_combo(drv, h, mode, expect)
            r['ops'] = semantic_ops(r['ops'])
            r['seed_mod4'] = aff_seed % 4
            out['matrix'][f'{kind}:{mode}'] = r

    for kind in ('blood', 'rust'):
        h = env.provision(env.next_n(), artifacts[(kind, 'review')], den_payload, False, f'{kind}rd')
        r = trajectory_for_combo(drv, h, 'review', 'deny')
        r['ops'] = semantic_ops(r['ops'])
        r['seed_mod4'] = den_seed % 4
        out['review_denial'][f'{kind}:review'] = r

    require(out['matrix']['blood:direct']['ops'] == out['matrix']['rust:direct']['ops'],
            f'B_CROSS_LANGUAGE_DIRECT_DIFF:{out["matrix"]["blood:direct"]["ops"]}:{out["matrix"]["rust:direct"]["ops"]}')
    require(out['matrix']['blood:review']['ops'] == out['matrix']['rust:review']['ops'],
            f'B_CROSS_LANGUAGE_REVIEW_DIFF:{out["matrix"]["blood:review"]["ops"]}:{out["matrix"]["rust:review"]["ops"]}')
    require(out['matrix']['blood:direct']['ops'] != out['matrix']['blood:review']['ops'],
            'B_MODES_IDENTICAL_NO_DIFF')
    require(out['review_denial']['blood:review']['ops'] == out['review_denial']['rust:review']['ops'],
            'DENIAL_CROSS_LANGUAGE_DIFF')
    digests = [v['publication']['candidate_digest'] for v in out['matrix'].values()]
    require(all(d is not None for d in digests) and len(set(digests)) == 1,
            f'CANDIDATE_DIGEST_CROSS_LANGUAGE_DIFF:{digests}')
    out['candidate_digest_shared'] = digests[0]

    out['negatives'] = run_negatives(env, artifacts)
    out['card_counterfactuals'] = run_card_counterfactuals(env, artifacts)
    return out
