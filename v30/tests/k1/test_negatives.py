#!/usr/bin/env python3
"""K1.9 mandatory concurrency, ordering and rollback negative gates.

Single new gate file. Imports (never modifies) frozen K1.1-K1.8 helpers and
migrations. Architecture: one offline pinned build, two fresh sandboxed rounds
each with its own private PostgreSQL cluster, 12 mandatory negative cases with
exact subcase coverage, independent libpq workers for races, budget identities,
in-harness positive paths, per-case count deltas and canonical round equality.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time
from types import SimpleNamespace
from uuid import UUID

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / 'v30/tests/k1'), str(ROOT / 'v30/tests/k0'), str(ROOT / 'v30/contracts/tools')]

import test_review_batch as k17  # noqa: E402
import test_settle as k16  # noqa: E402
import k18_pg as pgmod  # noqa: E402

k15, k14, k13, k12, k11 = k16.k15, k16.k14, k16.k13, k16.k12, k16.k11
require, SCHEMA = k11.require, k11.SCHEMA
lit = k14.lit
ref = k13.ref

REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
DEFAULT_SCRATCH = Path('/Volumes/develop/temp/pg-agent')
PEAK_GIB = 3
RESERVE_GIB = 10
GIB = 1024 ** 3

REQUIRED_NEGATIVES = (
    'same-key-replay', 'same-key-diff-content', 'two-worker-point-race',
    'out-of-order-tools', 'batch-budget', 'forced-review-publish', 'review-denied',
    'cross-process-state', 'zero-draft', 'protected-surface',
    'fact-append-rollback', 'same-backend-rollback-continue',
)

REQUIRED_SUBCASES = {
    'same-key-replay': (
        'start', 'claim_p1', 'claim_p2', 'accept_p1', 'claim_effect',
        'authorize_once', 'record_outcome', 'settle_readwrite',
        'settle_readonly_receipt', 'accept_newkey_alias'),
    'same-key-diff-content': (
        'start', 'claim_pno', 'accept_state', 'claim_effect_op',
        'authorize_ref', 'record_wire', 'settle_identity'),
    'two-worker-point-race': (
        'claim_same_key_fresh', 'claim_distinct_key_fresh', 'claim_third_try_limit',
        'accept_p2_distinct_proposal', 'checkpoint_a_single_batch',
        'last_tool_settle_race', 'checkpoint_b_single_successor'),
    'out-of-order-tools': (
        'inverse_mid_barrier_closed', 'inverse_final_single_tools_done',
        'inverse_tools_done_frame_decode', 'forward_structure_match',
        'settle_key_replay_no_dup'),
    'batch-budget': (
        'budget_exceeded_batch', 'zero_partial_write_on_budget',
        'restore_cap_same_p2_accepted', 'bad_budget_cap_mismatch',
        'bad_reservation_mismatch'),
    'forced-review-publish': (
        'only_review_offer_present', 'inject_publish_review_required',
        'pre_approval_stream_absent', 'valid_review_accept_after_refusal'),
    'review-denied': (
        'verdict4_known_evidence', 'review_settled_and_failed',
        'denial_fact_and_empty_seal', 'zero_entry_and_qualifying',
        'holds_released_balanced', 'no_redispatch_and_no_read'),
    'cross-process-state': (
        'worker_killed_before_p5_claim', 'postmaster_and_backend_evidence',
        'fresh_process_claim_p5_state_one', 'publish_p5_and_prefix_intact'),
    'zero-draft': (
        'draft_files_verified_three_runs', 'pg14x3_42_cells_zero_hit',
        'viewer_outsider_read_boundaries', 'stream_and_entry_scoped_counts',
        'postgres_log_no_draft_bytes'),
    'protected-surface': (
        'acl_750_base_cells_42501', 'catalog_privilege_crosscheck_750_false',
        'public_stream_view_per_role', 'cross_group_function_44_cells_42501',
        'private_function_40_cells_42501', 'intruder_unavailable_3_rows_zero_write'),
    'fact-append-rollback': (
        'settled_pk_23505_autocommit', 'zero_partial_vs_fixture_baseline',
        'fixture_removed_restores_exact', 'same_key_same_pid_retry_accepted',
        'tools_done_pk_23505_in_tx', 'tools_done_zero_partial_rollback',
        'tools_done_retry_completes_once'),
    'same-backend-rollback-continue': (
        'savepoint_rollback_same_key_accepted_not_replay',
        'explicit_tx_invisible_then_rollback', 'explicit_rollback_then_commit',
        'sqlstate_42501_abort_then_recover', 'all_same_backend_pid'),
    'normal-positive': ('direct_full_publish', 'review_full_affirmative_publish'),
}

NOT_RUN = [
    'k2_process_termination', 'k2_pg_crash', 'k2_old_owner_or_epoch_expiry',
    'k2_backup_restore', 'k2_delegation_concurrency', 'k2_delegation_groups',
    'k2_blind_retry_negative_control', 'k2_durable_wait', 'k2_revocation',
    'k2_activation_replacement', 'k2_cleanup_debt', 'k2_send_window_sigkill',
    'k2_real_owner', 'c17_differential', 'real_provider', 'external_network',
    'snapshot_export_surface_absent', 'successor_inconsistent_corrupt_guard',
]
ABSENT_SURFACES = ['snapshot_export']

BASE_TABLES = (
    'runs', 'run_pin', 'input_snapshot', 'decision', 'offer', 'evaluation',
    'run_fact', 'effect', 'accept_profile', 'accept_once', 'batch_member',
    'run_budget', 'budget_hold', 'answer_freeze', 'command_request',
    'stream_head', 'entry', 'attempt', 'send_authorization', 'send_outcome',
    'receipt', 'candidate_private', 'candidate_current', 'candidate_review',
    'publish_artifact_check', 'execution_owner', 'sessions', 'session_record',
    'session_binding', 'start_profile',
)
GROUPS = ('command', 'evaluation', 'execution', 'recovery', 'readonly')
PRIVS = ('SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE')

DRAFT_COLS = (
    ('run_fact', 'private_frame'), ('send_outcome', 'evidence_bytes'),
    ('effect', 'request_frame'), ('effect', 'reservation_frame'),
    ('command_request', 'request_frame'), ('command_request', 'result_frame'),
    ('entry', 'public_frame'), ('candidate_private', 'descriptor'),
    ('offer', 'offer_frame'), ('decision', 'snapshot_frame'),
    ('evaluation', 'charge_frame'), ('receipt', 'settlement_frame'),
    ('run_pin', 'pin_frame'), ('input_snapshot', 'input_frame'),
)

PUBLIC_FUNC_ACL = {
    'start_v1': ('uuid,text,bytea', ('start_v1',), ('command',)),
    'status_v1': ('uuid,text', ('status_v1',), ('command',)),
    'claim_decision_v1': ('uuid,bigint,text', ('claim_decision_v1',), ('evaluation',)),
    'accept_v1': (
        'uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text', ('accept_v1',), ('evaluation',)),
    'claim_effect_v1': ('uuid,text', ('claim_effect_v1',), ('execution',)),
    'authorize_once_v1': (
        'uuid,integer,bigint,bigint,bytea,text', ('authorize_once_v1',), ('execution',)),
    'record_outcome_v1': (
        'uuid,integer,bigint,bigint,bytea,text', ('record_outcome_v1',), ('execution',)),
    'settle_v1': ('uuid,integer,bigint,bigint,text', ('settle_v1',), ('execution',)),
    'settlement_identity_v1': ('uuid,integer', ('settlement_identity_v1',), ('execution',)),
    'publish_check_target_v1': ('uuid,bigint', ('publish_check_target_v1',), ('execution',)),
    'record_publish_check_v1': (
        'uuid,bigint,bytea', ('record_publish_check_v1',), ('execution',)),
}

PRIVATE_FUNC_ACL = {
    'k17_claim_started': ('uuid,bigint,text', 'pgagent_v30.k17_claim_started(%Z)'),
    'k17_accept_legacy': (
        'uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text',
        'pgagent_v30.k17_accept_legacy(%Z)'),
    'k17_tools_context': ('uuid,bigint', 'pgagent_v30.k17_tools_context(%Z)'),
    'k17_batch_seed': ('uuid,bigint,bytea', 'pgagent_v30.k17_batch_seed(%Z)'),
    'k17_review_class': ('uuid,uuid,bytea', 'pgagent_v30.k17_review_class(%Z)'),
    'k15_payload': ('uuid,uuid', 'pgagent_v30.k15_payload(%Z)'),
    'k14_balanced': ('uuid', 'pgagent_v30.k14_balanced(%Z)'),
    'k16_identity': ('uuid,integer', 'pgagent_v30.k16_identity(%Z)'),
}

ZERO_UUID = '00000000-0000-0000-0000-000000000000'


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(p: Path) -> str:
    return sha(p.read_bytes())




def key_ok(key: str):
    require(re.fullmatch(r'[A-Za-z0-9]{1,56}', key) is not None, 'BAD_TEST_KEY:' + key)
    return key


def sql_triple(rows):
    require(len(rows) == 1 and len(rows[0]) == 3, 'SQL_REPLY_SHAPE:' + str(rows[:2]))
    return rows[0][0], rows[0][1], rows[0][2]


def expect_triple(rows, status, code):
    st, cd, frame = sql_triple(rows)
    require((st, cd) == (status, code), f'SQL_TRIPLE:{st}:{cd}:expected={status}:{code}')
    return None if frame is None else bytes.fromhex(frame)


def write_exclusive_json(path: Path, obj, mode=0o600):
    with path.open('x', encoding='utf-8') as f:
        f.write(json.dumps(obj, sort_keys=True, ensure_ascii=False, indent=2) + '\n')
        f.flush()
    os.chmod(path, mode)


SELF_HASHED_SOURCES = (
    'v30/tests/k1/test_negatives.py',
    'v30/tests/k1/k18_pg.py',
    'v30/tests/k1/test_review_batch.py',
    'v30/tests/k1/test_settle.py',
    'v30/tests/k1/test_effect_boundary.py',
    'v30/tests/k1/test_accept_branches.py',
    'v30/tests/k1/test_claim_snapshot.py',
    'v30/tests/k1/test_start_pin.py',
    'v30/tests/k1/test_schema_writer.py',
    'v30/tests/k0/test_engine_admission.py',
    'v30/tests/k0/test_pg_boot.py',
    'v30/tests/k0/test_native_boundary.py',
    'v30/contracts/tools/rebuild.py',
) + tuple(p.relative_to(ROOT).as_posix() for p in sorted(pgmod.MIGRATIONS, key=lambda x: x.name))


def test_code_digests():
    return {rel: sha_file(ROOT / rel) for rel in SELF_HASHED_SOURCES}


def ns_from_dict(d):
    return SimpleNamespace(
        pgembed_source=Path(d['pgembed_source']).resolve(),
        native_install=Path(d['native_install']).resolve(),
        policy_delivery=Path(d['delivery']).resolve(),
        clang=Path(d['clang']).resolve(),
        rustc=Path(d['rustc']).resolve(),
        engine_deps=Path(d['deps']).resolve(),
        wasm_tools=Path(d['wasm_tools']).resolve(),
        blood_kit=Path(d['blood_kit']).resolve(),
    )


def verify_built(built: Path, ns):
    built = Path(built)
    manifest = json.loads((built / 'source-and-build.json').read_bytes())
    _b, _c, _s, leaves, pins, _tc = k13.inputs(ns)
    require(manifest['prerequisites'] == pins, 'BUILT_PREREQUISITES_DRIFT')
    for rel, expected in manifest['sources'].items():
        require(sha_file(ROOT / rel) == expected, 'BUILT_SOURCE_DRIFT:' + rel)
    for rel, expected in manifest['artifacts'].items():
        require(sha_file(built / rel) == expected, 'BUILT_ARTIFACT_DRIFT:' + rel)
    comp_manifest = json.loads((built / 'k17-component-manifest.json').read_bytes())
    for name, expected in comp_manifest['sender'].items():
        require(sha_file(built / name) == expected, 'BUILT_SENDER_DRIFT:' + name)
    pin_hashes = {rel: sha_file(built / rel) for rel in sorted(manifest['artifacts'])}
    pin_hashes['source-and-build.json'] = sha_file(built / 'source-and-build.json')
    pin_hashes['k17-component-manifest.json'] = sha_file(built / 'k17-component-manifest.json')
    return leaves, sha(json.dumps(pin_hashes, sort_keys=True, separators=(',', ':')).encode())


def run_owned_child(argv, cwd, timeout_s, path_dirs=()):
    clean_env = {
        'PATH': ':'.join(str(p) for p in path_dirs) + ':/usr/bin:/bin:/usr/sbin:/sbin',
        'LC_ALL': 'C', 'HOME': str(cwd), 'TMPDIR': str(cwd),
        'RUSTUP_AUTO_INSTALL': '0', 'CARGO_NET_OFFLINE': 'true',
        'GIT_NO_LAZY_FETCH': '1', 'GIT_ALLOW_PROTOCOL': '',
    }
    child = sp.Popen(argv, env=clean_env, cwd=str(cwd),
                     stdout=sp.PIPE, stderr=sp.PIPE)
    timed_out = False
    try:
        stdout, stderr = child.communicate(timeout=timeout_s)
    except sp.TimeoutExpired:
        timed_out = True
        child.terminate()
        try:
            stdout, stderr = child.communicate(timeout=40)
        except sp.TimeoutExpired as exc:
            raise ValueError('CHILD_SHUTDOWN_UNCONFIRMED') from exc
    (Path(cwd) / 'child.stdout').write_bytes(stdout)
    (Path(cwd) / 'child.stderr').write_bytes(stderr)
    if timed_out:
        raise ValueError('CHILD_TIMEOUT')
    return child.returncode, stdout, stderr


# ---------------------------------------------------------------------------
# Snapshot / diff / budget helpers
# ---------------------------------------------------------------------------

def snap(env, run):
    """Normalize RoundEnv.snapshot_run rows to hashable to_jsonb strings."""
    raw = env.snapshot_run(run)
    out = {}
    for table, rows in raw.items():
        vals = []
        for row in rows:
            if isinstance(row, list) and len(row) == 1:
                vals.append(row[0])
            else:
                vals.append(json.dumps(row, sort_keys=True))
        out[table] = sorted(vals)
    return out


def diff_summary(before, after):
    require(isinstance(before, dict) and isinstance(after, dict), 'SNAPSHOT_DICT_REQUIRED')
    per = {}
    ins_sum = rem_sum = d_sum = changed = 0
    for t in sorted(before):
        b, a = before[t], after[t]
        if b == a:
            continue
        changed += 1
        bc, ac = Counter(b), Counter(a)
        ins = sum((ac - bc).values())
        rem = sum((bc - ac).values())
        ins_sum += ins
        rem_sum += rem
        d_sum += len(a) - len(b)
        per[t] = [len(b), len(a), ins, rem]
    return {
        'zero_write': before == after,
        'tables_changed': changed,
        'ins_total': ins_sum,
        'rem_total': rem_sum,
        'delta_total': d_sum,
        'protected_rows_before': sum(len(v) for v in before.values()),
        'protected_rows_after': sum(len(v) for v in after.values()),
        'per_table': per,
    }


def run_budget_check(env, run):
    """Assert all three budget identities for a run; return per-unit 5-tuples."""
    pt = SimpleNamespace(run=run)
    totals = k14.totals(env.db, env.obs, pt)
    row_bad = env.db.sql(
        env.obs,
        f"SELECT count(*)::text FROM {SCHEMA}.budget_hold WHERE run_id='{run}' "
        f"AND reserved <> used + released + held")
    require(row_bad == [['0']], 'HOLD_ROW_CONSERVATION:' + str(row_bad))
    bal = env.db.scalar(env.obs, f"SELECT pgagent_v30.k14_balanced('{run}')")
    require(bal == 't', 'K14_BALANCED_SQL_FALSE:' + run)
    return {u: totals[u] for u in sorted(totals)}


def all_budget_runs_check(env):
    runs = [r[0] for r in env.db.sql(env.obs, f'SELECT run_id::text FROM {SCHEMA}.runs ORDER BY 1')]
    budgeted = 0
    for run in runs:
        has_b = env.db.scalar(env.obs, f"SELECT EXISTS(SELECT FROM {SCHEMA}.run_budget WHERE run_id='{run}')")
        if has_b == 't':
            run_budget_check(env, run)
            budgeted += 1
    return {'total_runs': len(runs), 'budget_checked_runs': budgeted}


# ---------------------------------------------------------------------------
# Case recorder: per-observation evidence + exact subcase coverage
# ---------------------------------------------------------------------------

class CaseRec:
    def __init__(self, env, case_id):
        self.env, self.case_id = env, case_id
        self.required = tuple(REQUIRED_SUBCASES[case_id])
        self.subcases = {}
        self.observations = []
        self._cur = None

    def begin(self, sub):
        require(sub in self.required, f'UNKNOWN_SUBCASE:{self.case_id}:{sub}')
        require(sub not in self.subcases, f'DUPLICATE_SUBCASE:{self.case_id}:{sub}')
        self._cur = sub

    def end(self, ok=True):
        require(ok is True and self._cur is not None, 'SUBCASE_END')
        self.subcases[self._cur] = True
        self._cur = None

    def step(self, label, status, code, **extra):
        require(self._cur is not None, 'STEP_OUTSIDE_SUBCASE')
        entry = {'subcase': self._cur, 'label': label, 'status': status, 'code': code}
        entry.update(extra)
        self.observations.append(entry)
        return entry

    def observe_sql(self, label, rows):
        st, cd, _ = sql_triple(rows)
        self.step(label, st, cd)
        return rows

    def finish(self):
        require(set(self.subcases) == set(self.required),
                f'SUBCASE_MISSING:{self.case_id}:{sorted(set(self.required) - set(self.subcases))}')
        return {
            'case_id': self.case_id, 'passed': True,
            'required_subcases': list(self.required),
            'observed_subcase_count': len(self.subcases),
            'observation_count': len(self.observations),
            'observations': self.observations,
        }


def new_probe_db(env):
    return k11.DB(env.bundle, env.db.sock)


# ---------------------------------------------------------------------------
# Concurrency gate: two independent DB wrappers / PGconns + real Lock waits
# ---------------------------------------------------------------------------

def lock_gate_race(env, holder_w, holder_c, sid, worker_specs, label):
    """worker_specs: list of 2 (w_wrapper, conn, sql_string). Returns (rows1, rows2, proof)."""
    w1, c1, sql1 = worker_specs[0]
    w2, c2, sql2 = worker_specs[1]
    obs = env.obs
    p1 = int(w1.backendPID(c1))
    p2 = int(w2.backendPID(c2))
    hp = int(holder_w.backendPID(holder_c))
    op = int(env.db.backendPID(obs))
    require(len({p1, p2, hp, op}) == 4, f'RACE_PIDS_NOT_DISTINCT:{p1}:{p2}:{hp}:{op}')
    require(p1 != p2, 'RACE_SAME_BACKEND')

    holder_w.sql(holder_c, 'BEGIN')
    locked = holder_w.sql(holder_c, f"SELECT session_id::text FROM {SCHEMA}.sessions WHERE session_id='{sid}' FOR UPDATE")
    require(len(locked) == 1, 'GATE_SESSION_LOCK_ROWS')
    pool = ThreadPoolExecutor(max_workers=2)
    released = False
    futures = []
    try:
        futures = [pool.submit(w1.sql, c1, sql1), pool.submit(w2.sql, c2, sql2)]
        deadline = time.monotonic() + 3.0
        proven = False
        while time.monotonic() < deadline:
            rows = env.db.sql(
                obs,
                f"SELECT pid::text, state, coalesce(wait_event_type,''), "
                f"cardinality(pg_blocking_pids(pid))::text FROM pg_stat_activity "
                f"WHERE pid IN ({p1},{p2}) ORDER BY pid")
            if (len(rows) == 2 and all(r[1] == 'active' and r[2] == 'Lock' and int(r[3]) >= 1 for r in rows)):
                # Verify both workers' blocking chains reach the gate holder.
                ok_chain = True
                for start in (p1, p2):
                    frontier = [start]
                    seen = {start}
                    reached = False
                    for _depth in range(6):
                        if not frontier:
                            break
                        nxt = []
                        for f_pid in frontier:
                            blockers = env.db.sql(obs, f'SELECT unnest(pg_blocking_pids({int(f_pid)}))::text')
                            for (b,) in blockers:
                                b = int(b)
                                if b == hp:
                                    reached = True
                                if b not in seen:
                                    seen.add(b)
                                    nxt.append(b)
                        frontier = nxt
                        if reached:
                            break
                    if not reached:
                        ok_chain = False
                        break
                if ok_chain:
                    proven = True
                    break
            time.sleep(0.01)
        holder_w.sql(holder_c, 'COMMIT')
        released = True
        require(holder_w.transactionStatus(holder_c) == 0, 'GATE_NOT_IDLE_AFTER_COMMIT')
        require(proven, f'LOCK_WAIT_NOT_PROVEN:{label}')
        r1 = futures[0].result(timeout=20)
        r2 = futures[1].result(timeout=20)
        require(w1.transactionStatus(c1) == 0 and w2.transactionStatus(c2) == 0, 'WORKER_NOT_IDLE_AFTER_RACE')
        proof = {'lock_waiters_observed': 2, 'blocking_chains_to_holder': 2,
                 'distinct_backends': True, 'gate_released_cleanly': True}
        return r1, r2, proof
    finally:
        if not released and holder_w.transactionStatus(holder_c) != 0:
            holder_w.sql(holder_c, 'ROLLBACK')
        pool.shutdown(wait=True)


def make_race_workers(env, login, pw):
    w1, w2 = new_probe_db(env), new_probe_db(env)
    c1 = w1.connect('postgres', login, pw)
    c2 = w2.connect('postgres', login, pw)
    require(c1 is not None and c2 is not None, 'RACE_CONNECT_FAILED')
    require(w1.backendPID(c1) != w2.backendPID(c2), 'RACE_WORKERS_SAME_BACKEND')
    return (w1, c1), (w2, c2)


def close_pair(pair):
    for w, _c in pair:
        try:
            w.close_all()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Trajectory helpers
# ---------------------------------------------------------------------------

def sql_claim(env, run, pno, key):
    return env.db.sql(
        env.ev, f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.claim_decision_v1('{run}',{pno},'{key}')")


def sql_settle(env, eid, num, epoch, fence, key, conn=None):
    c = env.exec_conn if conn is None else conn
    return env.db.sql(
        c, f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{eid}',{num},{epoch},{fence},'{key}')")


def effect_attempt_info(env, eid):
    rows = env.db.sql(
        env.obs, f"SELECT a.attempt_no::text, a.owner_epoch::text, a.fence::text, encode(e.request_frame,'hex') "
                 f"FROM {SCHEMA}.attempt a JOIN {SCHEMA}.effect e USING (effect_id) "
                 f"WHERE a.effect_id='{eid}' ORDER BY a.attempt_no LIMIT 1")
    require(len(rows) == 1, 'ATTEMPT_INFO_MISSING:' + eid)
    n, ep, f, req_hex = rows[0]
    return int(n), int(ep), int(f), bytes.fromhex(req_hex)


def p2_effects_by_ordinal(env, run):
    rows = env.db.sql(
        env.obs, f"SELECT effect_id::text, ordinal::text FROM {SCHEMA}.effect "
                 f"WHERE run_id='{run}' AND point_no=2 ORDER BY ordinal::integer")
    require([int(r[1]) for r in rows] == [1, 2], 'P2_TWO_EFFECTS_EXPECTED:' + str(rows))
    return [r[0] for r in rows]


def tools_done_count(env, run):
    return int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.run_fact WHERE run_id='{run}' AND kind='tools-done'"))




def ingest_single_tool(drv, h, o, tag):
    eid_b = UUID(o['effect']).bytes
    dig = bytes.fromhex(o['request_sha256'])
    ordinal = int(o['ordinal'])
    ident = drv.port(h, 'identity', key_ok(f"{h['kbase']}{tag}i{ordinal}"), eid_b + k16.si(1, 4))
    observed = (pgmod.K16L_MAGIC + eid_b + dig + k16.si(ordinal, 4) + bytes([o['kind']])
                + k16.si(o['operand'], 4) + k16.si(o['value'], 4) + b'\x00\x01')
    drv.port(h, 'ingest', key_ok(f"{h['kbase']}{tag}g{ordinal}"), observed)
    require(ident[5:21] == eid_b, 'INGEST_IDENTITY_EID')
    return ident


def owner_two_tools(drv, h):
    rep = drv.owner(h, 2)
    require(rep['sends'] == rep['effects'] == 2 and rep['trap'] == 0 and rep['receipts'] == 0
            and len(rep['results']) == 2, f'OWNER_TWO_SHAPE:{rep.get("sends")}:{rep.get("effects")}')
    results = sorted(rep['results'], key=lambda o: o['ordinal'])
    require([o['ordinal'] for o in results] == [1, 2], 'OWNER_TWO_ORDINALS')
    return results


def drive_to_p2_accepted(drv, h):
    pt1, st1, _op1, _ = drv.claim_and_run(h, 1, {'op': 'ask', 'arg': 'normal'}, b'', b'')
    drv.accept(h, pt1, st1, key_ok(f"{h['kbase']}pa1"))
    drv.run_non_answer_effects(h, 1, 1)
    pt2, st2, op2, _ = drv.claim_and_run(h, 2, None, b'', b'')
    require(op2['op'] == 'run-batch', 'P2_NOT_RUN_BATCH:' + str(op2))
    drv.accept(h, pt2, st2, key_ok(f"{h['kbase']}pa2"))
    return pt2


def drive_to_p4_collect(drv, h):
    """Same steps as k18_pg.drive_to_p4, also returning ordinal-sorted p2 tool results."""
    run = h['run']
    pt1, st1, op1, _ = drv.claim_and_run(h, 1, {'op': 'ask', 'arg': 'normal'}, b'', b'')
    drv.accept(h, pt1, st1, key_ok(f"{h['kbase']}da1"))
    drv.run_non_answer_effects(h, 1, 1)
    db_seed = int(drv.audit_sql(
        f"SELECT get_byte(o.evidence_bytes,122)::text FROM {SCHEMA}.send_outcome o "
        f"JOIN {SCHEMA}.effect e USING (effect_id) WHERE e.run_id='{run}' AND e.point_no=1")[0][0])
    require(db_seed == pgmod.seed_of_payload(bytes.fromhex(h['payload_hex'])), 'SEED_FORMULA_MISMATCH')

    pt2, st2, op2, _ = drv.claim_and_run(h, 2, None, b'', b'')
    require(op2['op'] == 'run-batch', 'P2_OP:' + str(op2))
    drv.accept(h, pt2, st2, key_ok(f"{h['kbase']}da2"))
    rep2 = drv.owner(h, 2)
    require(rep2['sends'] == rep2['effects'] == 2 and rep2['receipts'] == 0, 'P2_OWNER_SHAPE')
    results2 = sorted(rep2['results'], key=lambda o: o['ordinal'])
    # Settle in normal order 1 then 2 through real settle CLI ports.
    for idx, o in enumerate(results2, start=1):
        eid = UUID(o['effect']).bytes
        dig = bytes.fromhex(o['request_sha256'])
        identity = drv.port(h, 'identity', key_ok(f"{h['kbase']}di{idx}"), eid + k16.si(1, 4))
        observed = (pgmod.K16L_MAGIC + eid + dig + k16.si(o['ordinal'], 4) + bytes([o['kind']])
                    + k16.si(o['operand'], 4) + k16.si(o['value'], 4) + b'\x00\x01')
        outcome = drv.port(h, 'ingest', key_ok(f"{h['kbase']}dr{idx}"), observed)
        receipt = drv.port(h, 'settle', key_ok(f"{h['kbase']}dt{idx}"), identity)
        require(receipt[117:149] == outcome[118:], 'RECEIPT_TUPLE_P2')

    pt3, st3, op3, _ = drv.claim_and_run(h, 3, {'op': 'ask', 'arg': 'normal'}, b'', b'')
    drv.accept(h, pt3, st3, key_ok(f"{h['kbase']}da3"))
    drv.run_answer_effect(h)
    rows = drv.audit_sql(f"SELECT point_no::text, status FROM {SCHEMA}.decision WHERE run_id='{run}' ORDER BY point_no::bigint")
    require(rows == [['1', 'consumed'], ['2', 'consumed'], ['3', 'consumed'], ['4', 'open']], 'P4_OPEN_SHAPE:' + str(rows))
    return results2


def verify_draft_object(env, h, results2):
    draft = (b'K17 private candidate\n'
             + ''.join(f"{name}:{1 + o['business_error']:x}:{o['operand']:02x}:{o['value']:08x}\n"
                       for name, o in zip('AB', results2, strict=True)).encode('ascii'))
    digest = hashlib.sha256(draft).digest()
    src_eid = env.db.scalar(
        env.obs, f"SELECT source_effect::text FROM {SCHEMA}.candidate_private WHERE run_id='{h['run']}'")
    require(src_eid is not None, 'CANDIDATE_PRIVATE_SOURCE_MISSING:' + h['run'])
    cand_root = Path(h['store']) / 'candidates-v1'
    stored = cand_root / UUID(h['run']).hex / '1' / UUID(src_eid).hex / digest.hex()
    require(stored.is_file() and not stored.is_symlink() and stored.stat().st_mode & 0o777 == 0o400
            and stored.read_bytes() == draft, 'PRIVATE_STORE_OBJECT_MISMATCH')
    drow = env.db.sql(
        env.obs, f"SELECT byte_length::text, encode(object_digest,'hex') FROM {SCHEMA}.candidate_private "
                 f"WHERE run_id='{h['run']}' AND source_effect='{src_eid}'")[0]
    require(int(drow[0]) == len(draft) and drow[1] == digest.hex(), 'CANDIDATE_DESCRIPTOR_META')
    return draft


def read_published_exact(env, h, login, pw_file, expect_answer):
    argv = [str(env.sender), h['store'], h['run'], str(env.db.sock), str(k11.PORT),
            'postgres', login, str(pw_file), 'read-published']
    r = sp.run(argv, capture_output=True, cwd=str(env.root), env=env.env_run, timeout=30)
    expected_rc = 0 if expect_answer else 1
    expected_out = expect_answer
    require(r.returncode == expected_rc and r.stderr == b'',
            f'READER_BOUNDARY_RC:{r.returncode}:stderr_len={len(r.stderr)}')
    if not expect_answer:
        require(r.stdout == b'', 'READER_LEAK_BYTES')
    return r.stdout


def query_fact_private(env, run, kind):
    rows = env.db.sql(
        env.obs, f"SELECT fact_seq::text, encode(private_frame,'hex') FROM {SCHEMA}.run_fact "
                 f"WHERE run_id='{run}' AND kind='{kind}' ORDER BY fact_seq")
    return rows


# ---------------------------------------------------------------------------
# Per-operation observation with count deltas
# ---------------------------------------------------------------------------

def obs_diff(rec, label, before, after, st, code, **extra):
    entry = {'subcase': rec._cur, 'label': label, 'status': st, 'code': code,
             'diff': diff_summary(before, after)}
    entry.update(extra)
    rec.observations.append(entry)
    return entry


def obs_plain(rec, label, status, code, **extra):
    entry = {'subcase': rec._cur, 'label': label, 'status': status, 'code': code}
    entry.update(extra)
    rec.observations.append(entry)
    return entry


def case_01_same_key_replay(env, ctx):
    rec = CaseRec(env, 'same-key-replay')
    art = ctx['blood_direct']
    h = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19a1')
    drv = env.make_driver(audit=True)
    run = h['run']

    # 1. claim_p1 replay while p1 open
    k_c1 = key_ok(f"{h['kbase']}c1")
    pt1, st1, _op1, _ = drv.claim_and_run(h, 1, claim_key=k_c1)
    orig_c1 = env.db.scalar(env.obs, f"SELECT encode(result_frame,'hex') FROM {SCHEMA}.command_request "
                                     f"WHERE request_key='{k_c1}' AND operation='claim_decision'")
    rec.begin('claim_p1')
    b = snap(env, run)
    rows = sql_claim(env, run, 1, k_c1)
    f = expect_triple(rows, 'replay', None)
    require(rows[0][2] == orig_c1, 'P1_CLAIM_REPLAY_FRAME')
    a = snap(env, run)
    require(a == b, 'P1_CLAIM_REPLAY_WROTE')
    obs_diff(rec, 'claim_p1_replay', b, a, rows[0][0], rows[0][1], frame_matches=True)
    rec.end()

    # 2. accept_p1 replay and accept_newkey_alias
    rec.begin('accept_p1')
    reply1 = drv.accept(h, pt1, st1, key_ok(f"{h['kbase']}a1"))
    k_a1 = key_ok(f"{h['kbase']}a1")
    b = snap(env, run)
    rows = env.db.sql(env.ev, pt1.query(k_a1, state=st1))
    f = expect_triple(rows, 'replay', None)
    require(f == reply1, 'P1_ACCEPT_REPLAY_BYTES')
    a = snap(env, run)
    require(a == b, 'P1_ACCEPT_REPLAY_WROTE')
    obs_diff(rec, 'accept_p1_replay', b, a, rows[0][0], rows[0][1], frame_matches=True)
    rec.end()

    rec.begin('accept_newkey_alias')
    alias_k = key_ok(f"{h['kbase']}al1")
    b = snap(env, run)
    rows = env.db.sql(env.ev, pt1.query(alias_k, state=st1))
    expect_triple(rows, 'replay', None)
    require(rows[0][2] == reply1.hex(), 'ALIAS_REPLY_FRAME')
    a = snap(env, run)
    added = list((Counter(a['command_request']) - Counter(b['command_request'])).elements())
    require(len(added) == 1 and len(a['command_request']) == len(b['command_request']) + 1, 'ALIAS_ROW_COUNT')
    stripped = list(a['command_request'])
    stripped.remove(added[0])
    require(stripped == b['command_request'], 'ALIAS_OTHER_ROWS_CHANGED')
    for t in b:
        if t != 'command_request':
            require(a[t] == b[t], 'ALIAS_TOUCHED_TABLE:' + t)
    fields_eq = env.db.sql(
        env.obs, f"SELECT (SELECT operation FROM {SCHEMA}.command_request WHERE request_key='{alias_k}') = "
                 f"(SELECT operation FROM {SCHEMA}.command_request WHERE request_key='{k_a1}'), "
                 f"(SELECT request_frame FROM {SCHEMA}.command_request WHERE request_key='{alias_k}') = "
                 f"(SELECT request_frame FROM {SCHEMA}.command_request WHERE request_key='{k_a1}'), "
                 f"(SELECT result_frame FROM {SCHEMA}.command_request WHERE request_key='{alias_k}') = "
                 f"(SELECT result_frame FROM {SCHEMA}.command_request WHERE request_key='{k_a1}')")
    require(fields_eq == [['t', 't', 't']], 'ALIAS_BYTE_COLUMNS_DIFFER')
    obs_diff(rec, 'accept_alias_row', b, a, 'replay', None, expected_alias_rows=1)
    rec.end()

    # 3. claim_p2 replay
    drv.run_non_answer_effects(h, 1, 1)
    k_c2 = key_ok(f"{h['kbase']}c2")
    pt2, st2, _op2, _ = drv.claim_and_run(h, 2, claim_key=k_c2)
    rec.begin('claim_p2')
    b = snap(env, run)
    rows = sql_claim(env, run, 2, k_c2)
    expect_triple(rows, 'replay', None)
    a = snap(env, run)
    require(a == b, 'P2_CLAIM_REPLAY_WROTE')
    obs_diff(rec, 'claim_p2_replay', b, a, rows[0][0], rows[0][1], frame_matches=True)
    rec.end()
    drv.accept(h, pt2, st2, key_ok(f"{h['kbase']}a2"))

    # 4. start replay on same session (original 54B wire inside 331B envelope)
    rec.begin('start')
    srow = env.db.sql(
        env.obs, f"SELECT request_key, encode(request_frame,'hex'), encode(result_frame,'hex') "
                 f"FROM {SCHEMA}.command_request WHERE operation='start' AND "
                 f"session_id=(SELECT session_id FROM {SCHEMA}.runs WHERE run_id='{run}')")[0]
    sk, wire_hex, sres_hex = srow
    wire = bytes.fromhex(wire_hex)
    require(len(wire) == 54, 'START_WIRE_LEN')
    envelope = b'K12A\x01' + wire + b'\x00' * (331 - 59)
    require(len(envelope) == 331, 'START_ENVELOPE_LEN')
    b = snap(env, run)
    rows = env.db.sql(ctx['cmd_conn'], f"SELECT status,code,encode(result_frame,'hex') FROM "
                                     f"{SCHEMA}.start_v1('{h_session(env, run)}',{lit_text(sk)},{lit(envelope)})")
    expect_triple(rows, 'replay', None)
    require(rows[0][2] == sres_hex, 'START_REPLAY_FRAME')
    a = snap(env, run)
    require(a == b, 'START_REPLAY_WROTE')
    obs_diff(rec, 'start_replay', b, a, rows[0][0], rows[0][1], frame_matches=True)
    rec.end()

    # 5-6. claim_effect and authorize_once replays on p2 tool effects (SQL direct)
    rec.begin('claim_effect')
    ce_key = key_ok(f"{h['kbase']}ce1")
    r1 = env.db.sql(env.exec_conn, f"SELECT status,code,encode(result_frame,'hex') FROM "
                                   f"{SCHEMA}.claim_effect_v1('{run}','{ce_key}')")
    expect_triple(r1, 'accepted', None)
    b = snap(env, run)
    r2 = env.db.sql(env.exec_conn, f"SELECT status,code,encode(result_frame,'hex') FROM "
                                   f"{SCHEMA}.claim_effect_v1('{run}','{ce_key}')")
    expect_triple(r2, 'replay', None)
    require(r2[0][2] == r1[0][2], 'CE_REPLAY_FRAME')
    a = snap(env, run)
    require(a == b, 'CE_REPLAY_WROTE')
    obs_diff(rec, 'claim_effect_replay', b, a, r2[0][0], r2[0][1], frame_matches=True)
    rec.end()

    eid_ce = env.db.scalar(env.obs, f"SELECT effect_id::text FROM {SCHEMA}.effect "
                                    f"WHERE run_id='{run}' AND state='claimed' AND point_no=2")
    require(eid_ce is not None, 'CLAIMED_EFFECT_NOT_FOUND')
    num, ep, fc, req_frame = effect_attempt_info(env, eid_ce)

    rec.begin('authorize_once')
    au_key = key_ok(f"{h['kbase']}au1")
    q_auth = (f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.authorize_once_v1("
              f"'{eid_ce}',{num},{ep},{fc},{lit(req_frame)},'{au_key}')")
    r1 = env.db.sql(env.exec_conn, q_auth)
    expect_triple(r1, 'accepted', None)
    b = snap(env, run)
    r2 = env.db.sql(env.exec_conn, q_auth)
    expect_triple(r2, 'replay', None)
    require(r2[0][2] == r1[0][2], 'AUTH_REPLAY_FRAME')
    a = snap(env, run)
    require(a == b, 'AUTH_REPLAY_WROTE')
    obs_diff(rec, 'authorize_once_replay', b, a, r2[0][0], r2[0][1], frame_matches=True)
    rec.end()

    # 7-9. record_outcome and settle replays on real owner tool batch on a second run
    h2 = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19a1b')
    drv2 = env.make_driver(audit=True)
    run2 = h2['run']
    drive_to_p2_accepted(drv2, h2)
    results2 = owner_two_tools(drv2, h2)
    o1 = results2[0]
    e1 = o1['effect']
    ingest_single_tool(drv2, h2, o1, 'r1')
    num1, ep1, fc1, _ = effect_attempt_info(env, e1)

    rec.begin('record_outcome')
    rrow = env.db.sql(
        env.obs, f"SELECT request_key, encode(request_frame,'hex') FROM {SCHEMA}.command_request "
                 f"WHERE operation='record_outcome' AND session_id=(SELECT session_id FROM {SCHEMA}.runs "
                 f"WHERE run_id='{run2}') AND request_frame=(SELECT evidence_bytes FROM {SCHEMA}.send_outcome "
                 f"WHERE effect_id='{e1}')")
    require(len(rrow) == 1, 'RECORD_CR_ROW_LOOKUP:' + str(len(rrow)))
    rk_rec, ev_wire_hex = rrow[0]
    ev_wire = bytes.fromhex(ev_wire_hex)
    b = snap(env, run2)
    q_ro = (f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.record_outcome_v1("
            f"'{e1}',{num1},{ep1},{fc1},{lit(ev_wire)},'{rk_rec}')")
    r2 = env.db.sql(env.exec_conn, q_ro)
    expect_triple(r2, 'replay', None)
    a = snap(env, run2)
    require(a == b, 'RECORD_REPLAY_WROTE')
    obs_diff(rec, 'record_outcome_replay', b, a, r2[0][0], r2[0][1], frame_matches=True)
    rec.end()

    rec.begin('settle_readwrite')
    st_key = key_ok(f"{h2['kbase']}st1")
    rs = sql_settle(env, e1, num1, ep1, fc1, st_key)
    receipt1 = expect_triple(rs, 'accepted', None)
    b = snap(env, run2)
    rs2 = sql_settle(env, e1, num1, ep1, fc1, st_key)
    expect_triple(rs2, 'replay', None)
    require(rs2[0][2] == receipt1.hex(), 'SETTLE_REPLAY_RECEIPT')
    a = snap(env, run2)
    require(a == b, 'SETTLE_REPLAY_WROTE')
    obs_diff(rec, 'settle_replay_rw', b, a, rs2[0][0], rs2[0][1], frame_matches=True)
    rec.end()

    rec.begin('settle_readonly_receipt')
    ro_w = new_probe_db(env)
    ctx['extra_dbs'].append(ro_w)
    ro_c = ro_w.connect('postgres', h2['owner_base'][6], ctx['exec_pw'])
    pid_ro = ro_w.backendPID(ro_c)
    b = snap(env, run2)
    ro_w.sql(ro_c, 'BEGIN READ ONLY')
    rro = ro_w.sql(ro_c, f"SELECT status,code,encode(result_frame,'hex') FROM "
                         f"{SCHEMA}.settle_v1('{e1}',{num1},{ep1},{fc1},'{st_key}')")
    expect_triple(rro, 'replay', 'RECEIPT_READBACK')
    require(rro[0][2] == receipt1.hex(), 'READBACK_RECEIPT_FRAME')
    ro_w.sql(ro_c, 'COMMIT')
    require(ro_w.transactionStatus(ro_c) == 0 and ro_w.backendPID(ro_c) == pid_ro, 'RO_XACT_NOT_IDLE')
    a = snap(env, run2)
    require(a == b, 'READBACK_WROTE')
    obs_diff(rec, 'settle_readonly_readback', b, a, rro[0][0], rro[0][1], frame_matches=True)
    rec.end()

    run_budget_check(env, run)
    run_budget_check(env, run2)
    return rec.finish()


def lit_text(s):
    require("'" not in s and '\\' not in s, 'UNSAFE_TEXT_LITERAL')
    return f"'{s}'"


def h_session(env, run):
    sid = env.db.scalar(env.obs, f"SELECT session_id::text FROM {SCHEMA}.runs WHERE run_id='{run}'")
    require(sid is not None and UUID(sid).hex == sid.replace('-', ''), 'SID_INVALID')
    return sid


def case_02_same_key_diff_content(env, ctx):
    rec = CaseRec(env, 'same-key-diff-content')
    art = ctx['blood_direct']
    h = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19b2')
    drv = env.make_driver(audit=True)
    run = h['run']
    sid = h_session(env, run)

    # Subcase start: same session/key, mutated wire input digest byte (0-based index 30)
    rec.begin('start')
    sk, wire_hex = env.db.sql(
        env.obs, f"SELECT request_key, encode(request_frame,'hex') FROM {SCHEMA}.command_request "
                 f"WHERE operation='start' AND session_id='{sid}'")[0]
    w = bytearray(bytes.fromhex(wire_hex))
    w[30] ^= 0x01
    env_mut = b'K12A\x01' + bytes(w) + b'\x00' * (331 - 59)
    b = snap(env, run)
    rows = env.db.sql(ctx['cmd_conn'], f"SELECT status,code,encode(result_frame,'hex') FROM "
                                     f"{SCHEMA}.start_v1('{sid}','{sk}',{lit(env_mut)})")
    f = expect_triple(rows, 'conflict', 'CONFLICT')
    require(f is None, 'START_CONFLICT_FRAME_NOT_NULL')
    a = snap(env, run)
    require(a == b, 'START_CONFLICT_WROTE')
    obs_diff(rec, 'start_key_conflict', b, a, 'conflict', 'CONFLICT')
    rec.end()

    # Subcase claim_pno: p1 claim key reused for open p2 in same session
    pt1, st1, _o1, _ = drv.claim_and_run(h, 1, claim_key=key_ok(f"{h['kbase']}k1"))
    k_p1 = key_ok(f"{h['kbase']}k1")
    drv.accept(h, pt1, st1, key_ok(f"{h['kbase']}a1"))
    drv.run_non_answer_effects(h, 1, 1)
    rec.begin('claim_pno')
    b = snap(env, run)
    rows = sql_claim(env, run, 2, k_p1)
    f = expect_triple(rows, 'conflict', 'CONFLICT')
    require(f is None, 'CLAIM_CONFLICT_FRAME')
    a = snap(env, run)
    require(a == b, 'CLAIM_CONFLICT_WROTE')
    obs_diff(rec, 'claim_key_on_p2', b, a, 'conflict', 'CONFLICT')
    rec.end()

    # Subcase accept_state: accept p2 with key K, then same K with different state
    pt2, st2, _op2, _ = drv.claim_and_run(h, 2, claim_key=key_ok(f"{h['kbase']}c2"))
    k_a2 = key_ok(f"{h['kbase']}a2")
    drv.accept(h, pt2, st2, k_a2)
    rec.begin('accept_state')
    b = snap(env, run)
    alt_state = b'\xfe' if st2 != b'\xfe' else b'\xfd'
    rows = env.db.sql(env.ev, pt2.query(k_a2, state=alt_state))
    f = expect_triple(rows, 'conflict', 'KEY_CONFLICT')
    require(f is None, 'ACCEPT_CONFLICT_FRAME')
    a = snap(env, run)
    require(a == b, 'ACCEPT_CONFLICT_WROTE')
    obs_diff(rec, 'accept_same_key_diff_state', b, a, 'conflict', 'KEY_CONFLICT')
    rec.end()

    # Subcase claim_effect_op: reuse this session's accept key in claim_effect_v1
    rec.begin('claim_effect_op')
    b = snap(env, run)
    rows = env.db.sql(env.exec_conn, f"SELECT status,code,encode(result_frame,'hex') FROM "
                                     f"{SCHEMA}.claim_effect_v1('{run}','{k_a2}')")
    f = expect_triple(rows, 'conflict', 'KEY_CONFLICT')
    require(f is None, 'CE_CONFLICT_FRAME')
    a = snap(env, run)
    require(a == b, 'CE_CONFLICT_WROTE')
    obs_diff(rec, 'claim_effect_key_op_mismatch', b, a, 'conflict', 'KEY_CONFLICT')
    rec.end()

    # Run real owner so two p2 tools get authorized and their authorize_once keys exist
    results2 = owner_two_tools(drv, h)
    o1, o2 = results2[0], results2[1]
    e1, e2 = o1['effect'], o2['effect']

    rec.begin('authorize_ref')
    # Find an existing authorize_once request key for e1 from command_request
    # Locate the real authorize_once request_key recorded for e1 in this session.
    wire_hex1 = env.db.scalar(env.obs, f"SELECT encode(request_frame,'hex') FROM {SCHEMA}.effect WHERE effect_id='{e1}'")
    wire1 = bytes.fromhex(wire_hex1)
    akey_rows = env.db.sql(
        env.obs, f"SELECT c.request_key FROM {SCHEMA}.command_request c WHERE c.operation='authorize_once' "
                 f"AND c.session_id='{sid}' AND substring(c.request_frame FROM 6 FOR 16) = "
                 f"(SELECT uuid_send(e.effect_id) FROM {SCHEMA}.effect e WHERE e.effect_id='{e1}')")
    require(len(akey_rows) == 1, 'AUTH_KEY_LOOKUP:' + str(akey_rows))
    au_rk = akey_rows[0][0]
    num1, ep1, fc1, _ = effect_attempt_info(env, e1)
    mut_wire1 = wire1[:-1] + bytes([wire1[-1] ^ 0x01])
    b = snap(env, run)
    rows = env.db.sql(
        env.exec_conn, f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.authorize_once_v1("
                       f"'{e1}',{num1},{ep1},{fc1},{lit(mut_wire1)},'{au_rk}')")
    f = expect_triple(rows, 'conflict', 'KEY_CONFLICT')
    require(f is None, 'AUTH_CONFLICT_FRAME')
    a = snap(env, run)
    require(a == b, 'AUTH_CONFLICT_WROTE')
    obs_diff(rec, 'authorize_same_key_diff_ref', b, a, 'conflict', 'KEY_CONFLICT')
    rec.end()

    # Ingest both tools so record_outcome and settle have real known outcomes
    ingest_single_tool(drv, h, o1, 'c2x')
    ingest_single_tool(drv, h, o2, 'c2y')

    rec.begin('record_wire')
    rrow = env.db.sql(
        env.obs, f"SELECT request_key, encode(request_frame,'hex') FROM {SCHEMA}.command_request "
                 f"WHERE operation='record_outcome' AND session_id='{sid}' AND request_frame="
                 f"(SELECT evidence_bytes FROM {SCHEMA}.send_outcome WHERE effect_id='{e1}')")[0]
    rk_rec, ev_hex = rrow
    ev_b = bytes.fromhex(ev_hex)
    ev_mut = ev_b[:-1] + bytes([ev_b[-1] ^ 0x01])
    num_e1, ep_e1, fc_e1, _ = effect_attempt_info(env, e1)
    b = snap(env, run)
    rows = env.db.sql(
        env.exec_conn, f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.record_outcome_v1("
                       f"'{e1}',{num_e1},{ep_e1},{fc_e1},{lit(ev_mut)},'{rk_rec}')")
    f = expect_triple(rows, 'conflict', 'KEY_CONFLICT')
    require(f is None, 'REC_CONFLICT_FRAME')
    a = snap(env, run)
    require(a == b, 'REC_CONFLICT_WROTE')
    obs_diff(rec, 'record_outcome_same_key_diff_evidence', b, a, 'conflict', 'KEY_CONFLICT')
    rec.end()

    rec.begin('settle_identity')
    set_k = key_ok(f"{h['kbase']}sk1")
    num_e1, ep_e1, fc_e1, _ = effect_attempt_info(env, e1)
    rs = sql_settle(env, e1, num_e1, ep_e1, fc_e1, set_k)
    expect_triple(rs, 'accepted', None)
    num_e2, ep_e2, fc_e2, _ = effect_attempt_info(env, e2)
    b = snap(env, run)
    rows = sql_settle(env, e2, num_e2, ep_e2, fc_e2, set_k)
    f = expect_triple(rows, 'conflict', 'KEY_CONFLICT')
    require(f is None, 'SETTLE_CONFLICT_FRAME')
    a = snap(env, run)
    require(a == b, 'SETTLE_CONFLICT_WROTE')
    obs_diff(rec, 'settle_same_key_other_identity', b, a, 'conflict', 'KEY_CONFLICT')
    rec.end()

    run_budget_check(env, run)
    return rec.finish()


# ---------------------------------------------------------------------------
# Case 03: two-worker races over independent libpq connections
# ---------------------------------------------------------------------------

def race_codes(r1, r2):
    return sorted([[r1[0][0], r1[0][1]], [r2[0][0], r2[0][1]]], key=lambda x: x[0])


def case_03_two_worker_point_race(env, ctx):
    rec = CaseRec(env, 'two-worker-point-race')
    art = ctx['blood_direct']
    drv = env.make_driver(audit=True)
    ev_login, ev_pw = env.accounts['evaluation']
    ex_login, ex_pw = env.accounts['execution']
    holder_w = ctx['holder_w']

    # 3a: fresh never-claimed p1, same key from two independent connections
    h_a = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19r3a')
    run_a, sid_a = h_a['run'], h_session(env, h_a['run'])
    k_shared = key_ok(f"{h_a['kbase']}sh")
    sql_a = f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.claim_decision_v1('{run_a}',1,'{k_shared}')"
    w1c, w2c = make_race_workers(env, ev_login, ev_pw)
    rec.begin('claim_same_key_fresh')
    b = snap(env, run_a)
    try:
        r1, r2, proof = lock_gate_race(
            env, holder_w, ctx['holder_c'], sid_a,
            [(w1c[0], w1c[1], sql_a), (w2c[0], w2c[1], sql_a)], 'claim_same_key')
    finally:
        close_pair((w1c, w2c))
    a = snap(env, run_a)
    require(race_codes(r1, r2) == [['accepted', None], ['replay', None]], 'CLAIM_SAME_KEY_RACE:' + str(race_codes(r1, r2)))
    require(r1[0][2] == r2[0][2], 'CLAIM_SAME_KEY_FRAME_DIFF')
    require(len(a['evaluation']) - len(b['evaluation']) == 1, 'CLAIM_SAME_KEY_EVAL_COUNT')
    require(len(a['command_request']) - len(b['command_request']) == 1, 'CLAIM_SAME_KEY_CR_COUNT')
    cur_try = env.db.scalar(env.obs, f"SELECT current_try::text FROM {SCHEMA}.decision WHERE run_id='{run_a}' AND point_no=1")
    require(cur_try == '1', 'CLAIM_SAME_KEY_CURRENT_TRY:' + str(cur_try))
    obs_diff(rec, 'claim_same_key_race', b, a, 'race', 'accepted+replay',
             race_codes=race_codes(r1, r2), race_proof=proof)
    rec.end()

    # 3c part 1: fresh never-claimed p1, distinct keys from two connections
    h_b = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19r3b')
    run_b, sid_b = h_b['run'], h_session(env, h_b['run'])
    kb1, kb2 = key_ok(f"{h_b['kbase']}ka"), key_ok(f"{h_b['kbase']}kb")
    q_b1 = f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.claim_decision_v1('{run_b}',1,'{kb1}')"
    q_b2 = f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.claim_decision_v1('{run_b}',1,'{kb2}')"
    w1c, w2c = make_race_workers(env, ev_login, ev_pw)
    rec.begin('claim_distinct_key_fresh')
    b = snap(env, run_b)
    try:
        r1, r2, proof = lock_gate_race(
            env, holder_w, ctx['holder_c'], sid_b,
            [(w1c[0], w1c[1], q_b1), (w2c[0], w2c[1], q_b2)], 'claim_distinct_key')
    finally:
        close_pair((w1c, w2c))
    a = snap(env, run_b)
    require(race_codes(r1, r2) == [['accepted', None], ['accepted', None]], 'CLAIM_DISTINCT_RACE:' + str(race_codes(r1, r2)))
    tries = env.db.sql(env.obs, f"SELECT try_no::text FROM {SCHEMA}.evaluation WHERE run_id='{run_b}' AND point_no=1 ORDER BY try_no::integer")
    require(tries == [['1'], ['2']], 'CLAIM_DISTINCT_TRIES:' + str(tries))
    require(len(a['evaluation']) - len(b['evaluation']) == 2, 'CLAIM_DISTINCT_EVAL_DELTA')
    obs_diff(rec, 'claim_distinct_key_race', b, a, 'race', 'accepted+accepted',
             race_codes=race_codes(r1, r2), race_proof=proof)
    rec.end()

    rec.begin('claim_third_try_limit')
    k3 = key_ok(f"{h_b['kbase']}kc")
    b = snap(env, run_b)
    rows = sql_claim(env, run_b, 1, k3)
    expect_triple(rows, 'rejected', 'TRY_LIMIT')
    a = snap(env, run_b)
    require(a == b, 'TRY_LIMIT_WROTE')
    obs_diff(rec, 'third_claim_try_limit', b, a, 'rejected', 'TRY_LIMIT')
    rec.end()

    # 3b: p2 accept race with two distinct proposals (new keys) on same claimed p2
    h_c = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19r3c')
    run_c, sid_c = h_c['run'], h_session(env, h_c['run'])
    pt1c, st1c, _o1, _ = drv.claim_and_run(h_c, 1)
    drv.accept(h_c, pt1c, st1c, key_ok(f"{h_c['kbase']}a1"))
    drv.run_non_answer_effects(h_c, 1, 1)
    pt2, st2, op2, _ = drv.claim_and_run(h_c, 2)
    require(op2['op'] == 'run-batch', 'RACE_P2_NOT_BATCH:' + str(op2))
    k_acc1, k_acc2 = key_ok(f"{h_c['kbase']}ra"), key_ok(f"{h_c['kbase']}rb")
    qa1 = pt2.query(k_acc1, state=b'\x11')
    qa2 = pt2.query(k_acc2, state=b'\x22')
    w1c, w2c = make_race_workers(env, ev_login, ev_pw)
    rec.begin('accept_p2_distinct_proposal')
    b_acc = snap(env, run_c)
    try:
        r1, r2, proof = lock_gate_race(
            env, holder_w, ctx['holder_c'], sid_c,
            [(w1c[0], w1c[1], qa1), (w2c[0], w2c[1], qa2)], 'accept_p2_distinct')
    finally:
        close_pair((w1c, w2c))
    a_acc = snap(env, run_c)
    expected_race = sorted([['accepted', None], ['conflict', 'PROPOSAL_CONFLICT']], key=lambda x: x[0])
    require(race_codes(r1, r2) == expected_race, 'ACCEPT_RACE_CODES:' + str(race_codes(r1, r2)))
    obs_diff(rec, 'accept_race_outcome', b_acc, a_acc, 'race', 'accepted+PROPOSAL_CONFLICT',
             race_codes=race_codes(r1, r2), race_proof=proof)
    rec.end()

    rec.begin('checkpoint_a_single_batch')
    rows = env.db.sql(
        env.obs, f"SELECT "
                 f"(SELECT count(*)::text FROM {SCHEMA}.accept_once WHERE run_id='{run_c}' AND point_no=2),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.run_fact WHERE run_id='{run_c}' AND kind='accepted' AND fact_seq=(SELECT fact_seq FROM {SCHEMA}.accept_once WHERE run_id='{run_c}' AND point_no=2)),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.effect WHERE run_id='{run_c}' AND point_no=2),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.effect WHERE run_id='{run_c}' AND point_no=2 AND state='ready'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run_c}' AND point_no=3),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run_c}' AND status='open'),"
                 f"(SELECT stage FROM {SCHEMA}.runs WHERE run_id='{run_c}'),"
                 f"(SELECT revision::text FROM {SCHEMA}.runs WHERE run_id='{run_c}'),"
                 f"(SELECT fact_hi::text FROM {SCHEMA}.runs WHERE run_id='{run_c}'),"
                 f"(SELECT encode(state_frame,'hex') FROM {SCHEMA}.runs WHERE run_id='{run_c}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.command_request WHERE request_key IN ('{k_acc1}','{k_acc2}'))")
    r = rows[0]
    require(r[0] == '1' and r[1] == '1', 'CHECKPOINT_A_ACCEPT_ONCE')
    require(r[2] == '2' and r[3] == '2', 'CHECKPOINT_A_TWO_READY_EFFECTS')
    require(r[4] == '0' and r[5] == '0' and r[6] == 'executing', 'CHECKPOINT_A_NO_P3_YET')
    # Compare revision/fact_hi deltas against pre-accept point revision values
    pre_rh = env.db.scalar(env.obs, f"SELECT (SELECT revision FROM {SCHEMA}.decision WHERE run_id='{run_c}' AND point_no=2)::text")
    require(pre_rh == str(pt2.revision), 'P2_DECISION_REVISION')
    require(int(r[7]) == pt2.revision + 1, 'RUN_REVISION_DELTA:' + r[7])
    require(int(r[8]) >= 1 and a_acc['run_fact'] != b_acc['run_fact'], 'RUN_FACT_HI_ADVANCE')
    require(r[9] in ('11', '22'), 'WINNER_STATE_NOT_OURS:' + r[9])
    require(r[10] == '1', 'LOSER_KEY_IN_COMMAND_REQUEST')
    win_state = bytes.fromhex(r[9])
    win_key = k_acc1 if win_state == b'\x11' else k_acc2
    win_cr = env.db.sql(env.obs, f"SELECT request_key FROM {SCHEMA}.command_request WHERE request_key IN ('{k_acc1}','{k_acc2}')")
    require(win_cr == [[win_key]], 'WINNER_KEY_MISMATCH')
    require(a_acc['evaluation'] == b_acc['evaluation'], 'EVAL_CHANGED_ON_ACCEPT_RACE')
    d_p2 = env.db.sql(env.obs, f"SELECT status, accepted_try::text, accepted_offer::text FROM {SCHEMA}.decision WHERE run_id='{run_c}' AND point_no=2")
    require(d_p2 == [['consumed', str(pt2.attempt), str(pt2.offer)]], 'P2_DECISION_ACCEPT_FIELDS:' + str(d_p2))
    ords = [int(x[0]) for x in env.db.sql(env.obs, f"SELECT ordinal::text FROM {SCHEMA}.effect WHERE run_id='{run_c}' AND point_no=2 ORDER BY ordinal::bigint")]
    require(ords == [1, 2], 'EFFECT_ORDINALS_NOT_1_2')
    eff_ids = env.db.sql(env.obs, f"SELECT encode(uuid_send(effect_id),'hex') FROM {SCHEMA}.effect WHERE run_id='{run_c}' AND point_no=2")
    res_hex = env.db.scalar(env.obs, f"SELECT encode(result_frame,'hex') FROM {SCHEMA}.accept_once WHERE run_id='{run_c}' AND point_no=2")
    prop_hex = env.db.scalar(env.obs, f"SELECT encode(proposal_frame,'hex') FROM {SCHEMA}.accept_once WHERE run_id='{run_c}' AND point_no=2")
    require(all(e[0] in res_hex for e in eff_ids), 'EFFECT_UUID_MISSING_IN_ACCEPT_RESULT')
    require(bytes.fromhex(prop_hex)[-1:] == win_state, 'PROPOSAL_FRAME_STATE_NOT_WINNER')
    holds = {x[0]: (int(x[1]), int(x[2])) for x in env.db.sql(
        env.obs, f"SELECT unit, coalesce(sum(reserved),0)::text, coalesce(sum(held),0)::text "
                 f"FROM {SCHEMA}.budget_hold WHERE run_id='{run_c}' AND point_no=2 AND purpose='member' GROUP BY unit")}
    require(holds.get('steps') == (2, 2) and holds.get('tool_calls') == (2, 2), 'MEMBER_HOLD_SUMS:' + str(holds))
    require(holds.get('tokens', (0, 0)) == (0, 0), 'TOKEN_HOLD_UNEXPECTED:' + str(holds))
    totals_a = run_budget_check(env, run_c)
    obs_diff(rec, 'checkpoint_a_verify', b_acc, a_acc, 'accepted', 'checkpoint-a',
             totals=totals_a, ready_effects=2, open_decisions=0, p3_decisions=0)
    rec.end()

    # Drive same run to both tools known_outcome, settle ordinal 1, race ordinal 2 settle
    results_c = owner_two_tools(drv, h_c)
    e1_id, e2_id = p2_effects_by_ordinal(env, run_c)
    by_ord = {int(o['ordinal']): o for o in results_c}
    for ordinal in (1, 2):
        ingest_single_tool(drv, h_c, by_ord[ordinal], f'c3o{ordinal}')
    n1, ep1, fc1, _ = effect_attempt_info(env, e1_id)
    n2, ep2, fc2, _ = effect_attempt_info(env, e2_id)
    r_s1 = sql_settle(env, e1_id, n1, ep1, fc1, key_ok(f"{h_c['kbase']}s1"))
    expect_triple(r_s1, 'accepted', None)
    require(tools_done_count(env, run_c) == 0, 'TOOLS_DONE_BEFORE_LAST_SETTLE')

    set_rk = key_ok(f"{h_c['kbase']}srace")
    qs = f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{e2_id}',{n2},{ep2},{fc2},'{set_rk}')"
    e1w, e2w = make_race_workers(env, ex_login, ex_pw)
    rec.begin('last_tool_settle_race')
    b_sr = snap(env, run_c)
    try:
        sr1, sr2, proof = lock_gate_race(
            env, holder_w, ctx['holder_c'], sid_c,
            [(e1w[0], e1w[1], qs), (e2w[0], e2w[1], qs)], 'settle_same_key')
    finally:
        close_pair((e1w, e2w))
    a_sr = snap(env, run_c)
    require(race_codes(sr1, sr2) == [['accepted', None], ['replay', None]], 'SETTLE_RACE_CODES:' + str(race_codes(sr1, sr2)))
    require(sr1[0][2] == sr2[0][2], 'SETTLE_RACE_FRAME_DIFF')
    obs_diff(rec, 'settle_race_last_tool', b_sr, a_sr, 'race', 'accepted+replay',
             race_codes=race_codes(sr1, sr2), race_proof=proof)
    rec.end()

    rec.begin('checkpoint_b_single_successor')
    a_b = snap(env, run_c)
    chk = env.db.sql(
        env.obs, f"SELECT "
                 f"(SELECT count(*)::text FROM {SCHEMA}.run_fact WHERE run_id='{run_c}' AND kind='tools-done'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run_c}' AND point_no=3 AND predecessor_point_no=2),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run_c}' AND status='open'),"
                 f"(SELECT min(point_no)::text FROM {SCHEMA}.decision WHERE run_id='{run_c}' AND status='open'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision p3 JOIN {SCHEMA}.run_fact f ON f.run_id=p3.run_id AND f.fact_seq=p3.trigger_fact_seq "
                 f" WHERE p3.run_id='{run_c}' AND p3.point_no=3 AND f.kind='tools-done'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.effect WHERE run_id='{run_c}' AND point_no=2 AND state='settled'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.receipt r JOIN {SCHEMA}.effect e USING(effect_id) WHERE e.run_id='{run_c}' AND e.point_no=2),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.command_request WHERE request_key='{set_rk}')")
    require(chk == [['1', '1', '1', '3', '1', '2', '2', '1']], 'CHECKPOINT_B_FAIL:' + str(chk))
    run_budget_check(env, run_c)
    obs_diff(rec, 'checkpoint_b_verify', b_sr, a_b, 'accepted', 'checkpoint-b',
             tools_done=1, successor_decisions=1, open_decisions=1)
    rec.end()
    return rec.finish()


# ---------------------------------------------------------------------------
# Case 04: out-of-order last-two tool receipts -> exactly one tools-done
# ---------------------------------------------------------------------------

def case_04_out_of_order_tools(env, ctx):
    rec = CaseRec(env, 'out-of-order-tools')
    art = ctx['blood_direct']

    def prepare(run_tag, h):
        drv = env.make_driver(audit=True)
        run = h['run']
        drive_to_p2_accepted(drv, h)
        results = owner_two_tools(drv, h)
        for o in results:
            ingest_single_tool(drv, h, o, run_tag)
        eids = p2_effects_by_ordinal(env, run)
        a_seq = int(env.db.scalar(env.obs, f"SELECT fact_seq::text FROM {SCHEMA}.accept_once WHERE run_id='{run}' AND point_no=2"))
        fh0 = int(env.db.scalar(env.obs, f"SELECT fact_hi::text FROM {SCHEMA}.runs WHERE run_id='{run}'"))
        require(fh0 == a_seq and tools_done_count(env, run) == 0, 'ORDER_PRECONDITION_FACT_HI')
        open0 = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.decision WHERE run_id='{run}' AND status='open'"))
        require(open0 == 0, 'ORDER_OPEN_DECISION_NOT_ZERO')
        return drv, eids, a_seq

    # A. Inverse order: settle ordinal 2 first, then ordinal 1.
    h_inv = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19o1')
    run_i = h_inv['run']
    _drv_i, eids_i, a_i = prepare('inv', h_inv)

    # First settlement: ordinal 2 only, snapshot before and right after.
    b_mid = snap(env, run_i)
    n2, ep2, fc2, _ = effect_attempt_info(env, eids_i[1])
    rows_o2 = sql_settle(env, eids_i[1], n2, ep2, fc2, key_ok(f"{h_inv['kbase']}o2"))
    expect_triple(rows_o2, 'accepted', None)
    a_mid = snap(env, run_i)

    rec.begin('inverse_mid_barrier_closed')
    mid_counts = env.db.sql(
        env.obs, f"SELECT "
                 f"(SELECT count(*)::text FROM {SCHEMA}.run_fact WHERE run_id='{run_i}' AND kind='tools-done'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run_i}' AND point_no=3),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run_i}' AND status='open'),"
                 f"(SELECT state FROM {SCHEMA}.effect WHERE effect_id='{eids_i[1]}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.receipt WHERE effect_id='{eids_i[1]}'),"
                 f"(SELECT state FROM {SCHEMA}.effect WHERE effect_id='{eids_i[0]}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.receipt WHERE effect_id='{eids_i[0]}'),"
                 f"(SELECT fact_hi::text FROM {SCHEMA}.runs WHERE run_id='{run_i}'),"
                 f"(SELECT stage FROM {SCHEMA}.runs WHERE run_id='{run_i}')")
    require(mid_counts == [['0', '0', '0', 'settled', '1', 'known_outcome', '0', str(a_i + 1), 'executing']],
            'INVERSE_MID_STATE_WRONG:' + str(mid_counts))
    obs_diff(rec, 'inverse_after_ord2_settle', b_mid, a_mid, rows_o2[0][0], rows_o2[0][1],
             tools_done_mid=0, p3_mid=0, open_mid=0, settled_ordinals=[2])
    rec.end()

    # Second settlement: ordinal 1 completes the barrier.
    n1, ep1, fc1, _ = effect_attempt_info(env, eids_i[0])
    rows_o1 = sql_settle(env, eids_i[0], n1, ep1, fc1, key_ok(f"{h_inv['kbase']}o1"))
    receipt_o1 = expect_triple(rows_o1, 'accepted', None)
    a_fin = snap(env, run_i)

    rec.begin('inverse_final_single_tools_done')
    fin_counts = env.db.sql(
        env.obs, f"SELECT "
                 f"(SELECT count(*)::text FROM {SCHEMA}.run_fact WHERE run_id='{run_i}' AND kind='tools-done'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run_i}' AND point_no=3 AND predecessor_point_no=2),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run_i}' AND status='open'),"
                 f"(SELECT min(point_no)::text FROM {SCHEMA}.decision WHERE run_id='{run_i}' AND status='open'),"
                 f"(SELECT fact_hi::text FROM {SCHEMA}.runs WHERE run_id='{run_i}'),"
                 f"(SELECT stage FROM {SCHEMA}.runs WHERE run_id='{run_i}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.effect WHERE run_id='{run_i}' AND point_no=2 AND state='settled')")
    require(fin_counts == [['1', '1', '1', '3', str(a_i + 3), 'deciding', '2']], 'INVERSE_FINAL_COUNTS:' + str(fin_counts))
    td_rows = query_fact_private(env, run_i, 'tools-done')
    require(len(td_rows) == 1 and int(td_rows[0][0]) == a_i + 3, 'TOOLS_DONE_SEQ_NOT_A3')
    frame = bytes.fromhex(td_rows[0][1])
    obs_diff(rec, 'inverse_barrier_complete', a_mid, a_fin, rows_o1[0][0], rows_o1[0][1],
             tools_done=1, p3=1, open_decisions=1, fact_hi_minus_accept=3)
    rec.end()

    rec.begin('inverse_tools_done_frame_decode')
    require(len(frame) == 385 and frame[:5] == b'K16G\x01', 'TOOLS_DONE_FRAME_LEN_OR_MAGIC:' + str(len(frame)))
    members = k16.decode_next(frame)
    require(len(members) == 2 and [m[0] for m in members] == [1, 2], 'DECODE_NEXT_ORDINALS')
    for ordinal, effect_b, rcpt_sha, data in members:
        expected_eid = eids_i[ordinal - 1]
        require(effect_b == UUID(expected_eid).bytes, 'TOOLS_DONE_EID_ORDER')
        rcpt_hex, ev_hex = env.db.sql(
            env.obs, f"SELECT encode(r.settlement_frame,'hex'), encode(o.evidence_bytes,'hex') "
                     f"FROM {SCHEMA}.receipt r JOIN {SCHEMA}.send_outcome o USING(effect_id) "
                     f"WHERE r.effect_id='{expected_eid}'")[0]
        require(rcpt_sha == hashlib.sha256(bytes.fromhex(rcpt_hex)).digest(), 'TOOLS_DONE_RCPT_SHA')
        require(data == bytes.fromhex(ev_hex) and len(data) == 128, 'TOOLS_DONE_EVIDENCE_BYTES')
    obs_plain(rec, 'decode_inverse_tools_done', 'verified', '385B-K16G',
             frame_bytes=len(frame), member_count=len(members), member_ordinals=[1, 2], each_evidence_bytes=128)
    rec.end()

    # B. Forward order control: ordinal 1 then ordinal 2 on a separate run.
    h_fwd = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19o2')
    run_f = h_fwd['run']
    _drv_f, eids_f, a_f = prepare('fwd', h_fwd)
    nf1, epf1, fcf1, _ = effect_attempt_info(env, eids_f[0])
    expect_triple(sql_settle(env, eids_f[0], nf1, epf1, fcf1, key_ok(f"{h_fwd['kbase']}o1")), 'accepted', None)
    fwd_mid = env.db.sql(
        env.obs, f"SELECT (SELECT count(*)::text FROM {SCHEMA}.run_fact WHERE run_id='{run_f}' AND kind='tools-done'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run_f}' AND point_no=3),"
                 f"(SELECT state FROM {SCHEMA}.effect WHERE effect_id='{eids_f[0]}'),"
                 f"(SELECT state FROM {SCHEMA}.effect WHERE effect_id='{eids_f[1]}')")
    require(fwd_mid == [['0', '0', 'settled', 'known_outcome']], 'FWD_MID_WRONG:' + str(fwd_mid))
    nf2, epf2, fcf2, _ = effect_attempt_info(env, eids_f[1])
    expect_triple(sql_settle(env, eids_f[1], nf2, epf2, fcf2, key_ok(f"{h_fwd['kbase']}o2")), 'accepted', None)
    fwd_td = query_fact_private(env, run_f, 'tools-done')
    require(len(fwd_td) == 1 and int(fwd_td[0][0]) == a_f + 3, 'FWD_TOOLS_DONE_COUNT_OR_SEQ')
    fwd_frame = bytes.fromhex(fwd_td[0][1])
    fwd_members = k16.decode_next(fwd_frame)
    fwd_open = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.decision WHERE run_id='{run_f}' AND status='open'"))
    fwd_p3 = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.decision WHERE run_id='{run_f}' AND point_no=3 AND predecessor_point_no=2"))

    rec.begin('forward_structure_match')
    struct_inv = (len(frame), int(td_rows[0][0]) - a_i, 1, 1, [m[0] for m in members])
    struct_fwd = (len(fwd_frame), int(fwd_td[0][0]) - a_f, fwd_open, fwd_p3, [m[0] for m in fwd_members])
    require(struct_inv == struct_fwd, 'INVERSE_FORWARD_STRUCTURE_DIFF:' + str((struct_inv, struct_fwd)))
    obs_plain(rec, 'forward_vs_inverse_structure', 'verified', 'structure-equal',
             structure_equal=True, frame_bytes=struct_fwd[0], fact_seq_minus_accept=struct_fwd[1],
             open_decisions=struct_fwd[2], p3_decisions=struct_fwd[3])
    rec.end()

    rec.begin('settle_key_replay_no_dup')
    last_k = key_ok(f"{h_inv['kbase']}o1")  # ordinal 1 was settled last in inverse run
    b = snap(env, run_i)
    rows = sql_settle(env, eids_i[0], n1, ep1, fc1, last_k)
    expect_triple(rows, 'replay', None)
    a = snap(env, run_i)
    require(a == b, 'REPLAY_AFTER_BARRIER_WROTE')
    require(tools_done_count(env, run_i) == 1, 'TOOLS_DONE_DUP_AFTER_REPLAY')
    run_budget_check(env, run_i)
    run_budget_check(env, run_f)
    obs_diff(rec, 'settle_key_replay_after_barrier', b, a, 'replay', None, tools_done=1)
    rec.end()
    return rec.finish()


# ---------------------------------------------------------------------------
# Case 05: budget insufficient -> whole batch refused; BAD_BUDGET; BAD_RESERVATION
# ---------------------------------------------------------------------------

def case_05_batch_budget(env, ctx):
    rec = CaseRec(env, 'batch-budget')
    art = ctx['blood_direct']

    # A. BUDGET_EXCEEDED on p2 batch after claim with tool_cap=2, then restore and succeed on same p2
    h = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19bud')
    drv = env.make_driver(audit=True)
    run = h['run']
    pt1, st1, _o1, _ = drv.claim_and_run(h, 1)
    drv.accept(h, pt1, st1, key_ok(f"{h['kbase']}a1"))
    drv.run_non_answer_effects(h, 1, 1)
    pt2, st2, op2, _ = drv.claim_and_run(h, 2)
    require(op2['op'] == 'run-batch', 'BUDGET_P2_NOT_BATCH')
    s_before_cap = snap(env, run)
    env.db.sql(
        env.admin, f"BEGIN; UPDATE {SCHEMA}.accept_profile SET tool_cap=1 WHERE run_id='{run}'; "
                   f"UPDATE {SCHEMA}.run_budget SET cap=1 WHERE run_id='{run}' AND unit='tool_calls'; COMMIT")
    s_cap1 = snap(env, run)
    d_cap = diff_summary(s_before_cap, s_cap1)
    require(set(d_cap['per_table']) <= {'accept_profile', 'run_budget'}, 'CAP_UPDATE_TOUCHED_OTHER_TABLES')
    run_budget_check(env, run)

    rec.begin('budget_exceeded_batch')
    b = snap(env, run)
    rows = env.db.sql(env.ev, pt2.query(key_ok(f"{h['kbase']}b1"), state=st2))
    expect_triple(rows, 'rejected', 'BUDGET_EXCEEDED')
    a = snap(env, run)
    require(a == b, 'BUDGET_EXCEEDED_WROTE_PARTIAL')
    obs_diff(rec, 'batch_budget_exceeded', b, a, 'rejected', 'BUDGET_EXCEEDED')
    rec.end()

    rec.begin('zero_partial_write_on_budget')
    cnts = env.db.sql(
        env.obs, f"SELECT (SELECT count(*)::text FROM {SCHEMA}.effect WHERE run_id='{run}' AND point_no=2),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.accept_once WHERE run_id='{run}' AND point_no=2),"
                 f"(SELECT status FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=2),"
                 f"(SELECT current_try::text FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=2)")
    require(cnts == [['0', '0', 'open', str(pt2.attempt)]], 'BUDGET_PARTIAL_RESIDUE:' + str(cnts))
    b2 = snap(env, run)
    obs_diff(rec, 'budget_refusal_clean_state', b, b2, 'rejected', 'BUDGET_EXCEEDED',
             p2_effects=0, p2_accept_once=0, decision_still_open=True)
    rec.end()

    rec.begin('restore_cap_same_p2_accepted')
    env.db.sql(
        env.admin, f"BEGIN; UPDATE {SCHEMA}.accept_profile SET tool_cap=2 WHERE run_id='{run}'; "
                   f"UPDATE {SCHEMA}.run_budget SET cap=2 WHERE run_id='{run}' AND unit='tool_calls'; COMMIT")
    b3 = snap(env, run)
    rows_ok = env.db.sql(env.ev, pt2.query(key_ok(f"{h['kbase']}bok"), state=st2))
    expect_triple(rows_ok, 'accepted', None)
    a3 = snap(env, run)
    chk_e = env.db.sql(env.obs, f"SELECT ordinal::text, state FROM {SCHEMA}.effect WHERE run_id='{run}' AND point_no=2 ORDER BY ordinal::integer")
    require(chk_e == [['1', 'ready'], ['2', 'ready']], 'RESTORE_ACCEPT_EFFECTS:' + str(chk_e))
    totals = run_budget_check(env, run)
    obs_diff(rec, 'restore_and_accept_same_frame', b3, a3, 'accepted', None,
             p2_effects_created=2, budget_totals=totals)
    rec.end()

    # B. BAD_BUDGET on run_budget.tool_calls.cap mismatch (profile untouched)
    h_bad = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19budb')
    drvb = env.make_driver(audit=True)
    run_b = h_bad['run']
    pt1b, st1b, _o, _ = drvb.claim_and_run(h_bad, 1)
    drvb.accept(h_bad, pt1b, st1b, key_ok(f"{h_bad['kbase']}a1"))
    drvb.run_non_answer_effects(h_bad, 1, 1)
    pt2b, st2b, _o2, _ = drvb.claim_and_run(h_bad, 2)
    env.db.sql(env.admin, f"UPDATE {SCHEMA}.run_budget SET cap=3 WHERE run_id='{run_b}' AND unit='tool_calls'")
    run_budget_check(env, run_b)
    rec.begin('bad_budget_cap_mismatch')
    b = snap(env, run_b)
    rows = env.db.sql(env.ev, pt2b.query(key_ok(f"{h_bad['kbase']}bb"), state=st2b))
    expect_triple(rows, 'rejected', 'BAD_BUDGET')
    a = snap(env, run_b)
    require(a == b, 'BAD_BUDGET_WROTE')
    obs_diff(rec, 'bad_budget_rejected', b, a, 'rejected', 'BAD_BUDGET')
    rec.end()
    env.db.sql(env.admin, f"UPDATE {SCHEMA}.run_budget SET cap=2 WHERE run_id='{run_b}' AND unit='tool_calls'")
    run_budget_check(env, run_b)

    # C. BAD_RESERVATION via reservation_frame mismatch at 07:1440 (returns row, not SQL exception)
    h_res = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19resv')
    drvr = env.make_driver(audit=True)
    run_r = h_res['run']
    drive_to_p2_accepted(drvr, h_res)
    res_r = owner_two_tools(drvr, h_res)
    ingest_single_tool(drvr, h_res, res_r[0], 'rr')
    eid_r = res_r[0]['effect']
    env.db.sql(env.admin, f"UPDATE {SCHEMA}.effect SET reservation_frame = reservation_frame || {lit(b'\\x00')} WHERE effect_id='{eid_r}'")
    nr, epr, fcr, _ = effect_attempt_info(env, eid_r)
    rec.begin('bad_reservation_mismatch')
    b = snap(env, run_r)
    rows = sql_settle(env, eid_r, nr, epr, fcr, key_ok(f"{h_res['kbase']}rs"))
    expect_triple(rows, 'rejected', 'BAD_RESERVATION')
    a = snap(env, run_r)
    require(a == b, 'BAD_RESERVATION_WROTE')
    require(ctx_conn_idle(env), 'ENV_CONN_NOT_IDLE_AFTER_BAD_RESERVATION')
    obs_diff(rec, 'bad_reservation_rejected', b, a, 'rejected', 'BAD_RESERVATION')
    rec.end()
    return rec.finish()


def ctx_conn_idle(env):
    return all(env.db.transactionStatus(c) == 0 for c in env.db.connections)


# ---------------------------------------------------------------------------
# Case 06: forced review (review_required=True) publish injection refused
# ---------------------------------------------------------------------------

def case_06_forced_review_publish(env, ctx):
    rec = CaseRec(env, 'forced-review-publish')
    h = env.provision(env.next_n(), ctx['blood_review'], ctx['aff_payload'], True, 'k19f6')
    drv = env.make_driver(audit=True)
    run = h['run']
    results2 = drive_to_p4_collect(drv, h)
    draft = verify_draft_object(env, h, results2)
    pt4, st4, op4, _ = drv.claim_and_run(h, 4)
    require(op4 == {'op': 'ask', 'arg': 'review-only'} and st4 == b'\x01', 'FORCED_P4_OP:' + str(op4))

    rec.begin('only_review_offer_present')
    offers = env.db.sql(env.obs, f"SELECT offer_id::text FROM {SCHEMA}.offer WHERE run_id='{run}' AND point_no=4 ORDER BY offer_id::bigint")
    require(len(offers) == 1 and offers[0][0] == str(pt4.offer), 'FORCED_OFFERS_NOT_SINGLE:' + str(offers))
    run_budget_check(env, run)
    obs_plain(rec, 'p4_offer_set', 'accepted', None, offer_rows=1, matches_policy_offer=True)
    rec.end()

    rec.begin('inject_publish_review_required')
    b = snap(env, run)
    q = pt4.query(key_ok(f"{h['kbase']}inj"), state=b'\x01', offer=1)
    rows = env.db.sql(env.ev, q)
    expect_triple(rows, 'rejected', 'REVIEW_REQUIRED')
    a = snap(env, run)
    require(a == b, 'REVIEW_REQUIRED_WROTE')
    obs_diff(rec, 'inject_offer_id_1', b, a, 'rejected', 'REVIEW_REQUIRED')
    rec.end()

    rec.begin('pre_approval_stream_absent')
    cnt = env.db.sql(
        env.obs, f"SELECT (SELECT count(*)::text FROM {SCHEMA}.stream_head WHERE run_id='{run}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.entry WHERE run_id='{run}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.candidate_review WHERE run_id='{run}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.effect WHERE run_id='{run}' AND point_no=4)")
    require(cnt == [['0', '0', '0', '0']], 'PRE_APPROVAL_COUNTS:' + str(cnt))
    v_login = h['viewer_base'][6]
    v_pw = Path(h['viewer_base'][7])
    out_v = read_published_exact(env, h, v_login, v_pw, False)
    out_o = read_published_exact(env, h, ctx['outsider_login'], ctx['outsider_pw_file'], False)
    require(out_v == b'' and out_o == b'', 'PRE_APPROVAL_READ_NOT_EMPTY')
    obs_plain(rec, 'pre_approval_zero_exposure', 'reader-boundary', 'empty-ok',
             stream_head_rows=0, entry_rows=0, viewer_exit=1, outsider_exit=1)
    rec.end()

    rec.begin('valid_review_accept_after_refusal')
    b = snap(env, run)
    reply = drv.accept(h, pt4, st4, key_ok(f"{h['kbase']}va4"))
    require(isinstance(reply, (bytes, bytearray)) and len(reply) > 0, 'VALID_REVIEW_ACCEPT_REPLY')
    a = snap(env, run)
    p4_effects = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.effect WHERE run_id='{run}' AND point_no=4"))
    require(p4_effects == 1, 'REVIEW_EFFECT_NOT_SINGLE:' + str(p4_effects))
    run_budget_check(env, run)
    obs_diff(rec, 'valid_review_accept', b, a, 'accepted', None, review_effects_created=1)
    rec.end()

    # Retain this unpublished draft run reference for Case 09 cross-checks.
    ctx['draft_runs']['pre_approval'] = {'h': h, 'draft': draft, 'state': 'pre_approval'}
    return rec.finish()


# ---------------------------------------------------------------------------
# Case 07: review denial (verdict=4) -> terminal failure, seal empty, no leak
# ---------------------------------------------------------------------------

def case_07_review_denied(env, ctx):
    rec = CaseRec(env, 'review-denied')
    h = env.provision(env.next_n(), ctx['blood_review'], ctx['den_payload'], True, 'k19d7')
    drv = env.make_driver(audit=True)
    run = h['run']
    results2 = drive_to_p4_collect(drv, h)
    draft = verify_draft_object(env, h, results2)
    pt4, st4, op4, _ = drv.claim_and_run(h, 4)
    require(op4 == {'op': 'ask', 'arg': 'review-only'} and st4 == b'\x01', 'DENY_P4_OP:' + str(op4))
    drv.accept(h, pt4, st4, key_ok(f"{h['kbase']}a4"))
    verdict, review_eid = drv.run_review_effect(h)
    require(verdict == 4, 'OWNER_REVIEW_VERDICT_NOT_4:' + str(verdict))

    rec.begin('verdict4_known_evidence')
    ev_rows = env.db.sql(
        env.obs, f"SELECT outcome_kind, octet_length(evidence_bytes)::text, get_byte(evidence_bytes,117)::text, "
                 f"encode(evidence_bytes,'hex') FROM {SCHEMA}.send_outcome WHERE effect_id='{review_eid}'")
    require(len(ev_rows) == 1 and ev_rows[0][:3] == ['known', '150', '4'], 'DENY_EVIDENCE_ROW:' + str(ev_rows))
    ev_wire = bytes.fromhex(ev_rows[0][3])
    require(ev_wire[:5] == b'K17J\x01' and ev_wire[117] == 4, 'DENY_K17J_MAGIC')
    cls = env.db.scalar(env.obs, f"SELECT pgagent_v30.k17_review_class('{run}','{review_eid}',{lit(ev_wire)})::text")
    require(cls == '4', 'REVIEW_CLASS_HELPER_NOT_4:' + str(cls))
    obs_plain(rec, 'verdict4_verified', 'known', 'verdict=4', byte_offset_117=4, k17_review_class=4)
    rec.end()

    rec.begin('review_settled_and_failed')
    st_rows = env.db.sql(
        env.obs, f"SELECT "
                 f"(SELECT stage FROM {SCHEMA}.runs WHERE run_id='{run}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.receipt WHERE effect_id='{review_eid}'),"
                 f"(SELECT octet_length(settlement_frame)::text FROM {SCHEMA}.receipt WHERE effect_id='{review_eid}'),"
                 f"(SELECT status FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=4),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=5),"
                 f"(SELECT fact_hi::text FROM {SCHEMA}.runs WHERE run_id='{run}')")
    fh_raw = env.db.sql(env.obs, f"SELECT kind, fact_seq::text FROM {SCHEMA}.run_fact WHERE run_id='{run}' AND kind IN ('settled','review-denied') ORDER BY fact_seq::bigint")
    fh = sorted(fh_raw, key=lambda r: int(r[1]))
    last2 = fh[-2:]
    require(len(last2) == 2 and [x[0] for x in last2] == ['settled', 'review-denied'], 'DENY_FACT_KINDS:' + str(last2))
    require(int(last2[1][1]) == int(last2[0][1]) + 1 and int(st_rows[0][5]) == int(last2[1][1]), 'DENY_FACT_SEQ_ADJACENCY')
    require(st_rows[0][0] == 'failed' and st_rows[0][1] == '1' and st_rows[0][2] == '165', 'DENY_STAGE_OR_RECEIPT')
    require(st_rows[0][3] == 'consumed' and st_rows[0][4] == '0', 'DENY_P4_OR_P5')
    obs_plain(rec, 'denial_terminal_state', 'verified', 'stage=failed', p5_rows=0, receipts_for_review=1)
    rec.end()

    rec.begin('denial_fact_and_empty_seal')
    den_row = env.db.sql(env.obs, f"SELECT encode(private_frame,'hex') FROM {SCHEMA}.run_fact WHERE run_id='{run}' AND kind='review-denied'")
    require(len(den_row) == 1, 'DENIAL_FACT_NOT_UNIQUE')
    den_frame = bytes.fromhex(den_row[0][0])
    rcpt_hex, ev_dig_hex = env.db.sql(
        env.obs, f"SELECT encode(r.settlement_frame,'hex'), encode(o.evidence_digest,'hex') "
                 f"FROM {SCHEMA}.receipt r JOIN {SCHEMA}.send_outcome o USING(effect_id) WHERE r.effect_id='{review_eid}'")[0]
    expected_den = b'K17N\x01' + hashlib.sha256(bytes.fromhex(rcpt_hex)).digest() + bytes.fromhex(ev_dig_hex)
    require(den_frame == expected_den, 'DENIAL_FACT_BYTES_FORMULA')
    sh = env.db.sql(env.obs, f"SELECT stream_epoch::text, hi::text, sealed FROM {SCHEMA}.stream_head WHERE run_id='{run}'")
    require(sh == [['1', '0', 't']], 'DENIAL_STREAM_HEAD:' + str(sh))
    obs_plain(rec, 'denial_seal_and_fact', 'verified', 'empty-seal', stream_hi=0, stream_sealed=True)
    rec.end()

    rec.begin('zero_entry_and_qualifying')
    zq = env.db.sql(
        env.obs, f"SELECT (SELECT count(*)::text FROM {SCHEMA}.entry WHERE run_id='{run}'),"
                 f"(SELECT count(*)::text FROM pgagent_v30.k17_qualifying_review('{run}')),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.decision WHERE run_id='{run}' AND status='open')")
    require(zq == [['0', '0', '0']], 'DENIAL_ENTRY_OR_QUALIFYING:' + str(zq))
    obs_plain(rec, 'denial_zero_public', 'verified', 'zero-entry', entry=0, qualifying_review=0, open_decisions=0)
    rec.end()

    rec.begin('holds_released_balanced')
    held_cnt = env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.budget_hold WHERE run_id='{run}' AND held<>0")
    require(held_cnt == '0', 'DENIAL_HELD_NOT_ZERO:' + str(held_cnt))
    bal = env.db.scalar(env.obs, f"SELECT pgagent_v30.k14_balanced('{run}')")
    require(bal == 't', 'DENIAL_K14_BALANCED_FALSE')
    totals = run_budget_check(env, run)
    obs_plain(rec, 'denial_budget_balanced', 'verified', 'budget-ok',
             nonzero_held_holds=0, k14_balanced=True, budget_totals=totals)
    rec.end()

    rec.begin('no_redispatch_and_no_read')
    before_re = snap(env, run)
    again = drv.owner(h, 1, expected_exit=(0, 1))
    require(again['sends'] == 0 and again['effects'] == 0, 'DENIAL_REDISPATCHED:' + str(again))
    after_re = snap(env, run)
    require(after_re == before_re, 'DENIAL_REDISPATCH_WROTE')
    out_v = read_published_exact(env, h, h['viewer_base'][6], Path(h['viewer_base'][7]), False)
    out_o = read_published_exact(env, h, ctx['outsider_login'], ctx['outsider_pw_file'], False)
    require(out_v == b'' and out_o == b'', 'DENIAL_READ_NOT_EMPTY')
    run_budget_check(env, run)
    obs_diff(rec, 'denial_no_redispatch_no_read', before_re, after_re, 'verified', 'no-redispatch',
             sends_again=0, effects_again=0, viewer_exit=1, outsider_exit=1)
    rec.end()

    ctx['draft_runs']['denied'] = {'h': h, 'draft': draft, 'state': 'denied'}
    return rec.finish()


# ---------------------------------------------------------------------------
# Case 08: cross-process policy-state recovery (own harness, SIGKILL + fresh PID)
# ---------------------------------------------------------------------------

def _postmaster_pid(env):
    return (env.pg_data_dir / 'postmaster.pid').read_text().splitlines()[0].strip()


def worker_child_main(spec_path):
    spec = json.loads(Path(spec_path).read_text(encoding='utf-8'))
    require('state' not in spec and 'state' not in spec['h'] and 'projected' not in spec, 'SPEC_LEAKS_STATE')
    if spec['phase'] == 'resume':
        require('payload' not in spec['h'], 'SPEC_LEAKS_PAYLOAD')
    workdir = Path(spec['workdir'])
    workdir.mkdir(mode=0o700, parents=True, exist_ok=True)
    bundle = Path(spec['bundle'])
    sock = Path(spec['sock'])
    for k in list(os.environ):
        if k.startswith('PG'):
            os.environ.pop(k, None)
    db = k11.DB(bundle, sock)
    h = spec['h']
    eval_login = spec['eval_login']
    ev = db.connect('postgres', eval_login, Path(spec['eval_pw_file']).read_text().strip())
    ex_login = h['owner_base'][6]
    exec_conn = db.connect('postgres', ex_login, Path(h['owner_base'][7]).read_text().strip())
    require(ev is not None and exec_conn is not None, 'WORKER_DB_CONNECT')
    drv = pgmod.RunDriver.make(db, ev, exec_conn, spec['normal'], workdir, spec['env_run'], spec['settle'], audit=None)
    run = h['run']

    if spec['phase'] == 'first':
        pt1, st1, _o1, _ = drv.claim_and_run(h, 1)
        drv.accept(h, pt1, st1, key_ok(f"{h['kbase']}w1"))
        drv.run_non_answer_effects(h, 1, 1)
        pt2, st2, _o2, _ = drv.claim_and_run(h, 2)
        drv.accept(h, pt2, st2, key_ok(f"{h['kbase']}w2"))
        drv.run_non_answer_effects(h, 2, 2)
        pt3, st3, _o3, _ = drv.claim_and_run(h, 3)
        drv.accept(h, pt3, st3, key_ok(f"{h['kbase']}w3"))
        drv.run_answer_effect(h)
        pt4, st4, _o4, _ = drv.claim_and_run(h, 4)
        require(st4 == b'\x01', 'WORKER_P4_STATE_NOT_ONE')
        drv.accept(h, pt4, st4, key_ok(f"{h['kbase']}w4"))
        drv.run_review_effect(h)
        info = {'worker_pid': os.getpid(), 'backend_pids': [int(db.backendPID(c)) for c in db.connections]}
        with (Path(spec['ready_file'])).open('x', encoding='utf-8') as f:
            f.write(json.dumps(info, sort_keys=True))
            f.flush()
            os.fsync(f.fileno())
        for _ in range(900):
            time.sleep(0.2)
        raise SystemExit(9)
    elif spec['phase'] == 'resume':
        key5 = key_ok(f"{h['kbase']}c5")
        rows = db.sql(ev, f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.claim_decision_v1('{run}',5,'{key5}')")
        raw = expect_triple(rows, 'accepted', None)
        binding, frame = raw[6:38], raw[38:]
        fields = ref.inspect(frame)
        require(int(fields[6]) == 5, 'P5_FIELD_POINT')
        require(bytes(fields[21]) == b'\x01', 'P5_FIELD21_NOT_01')
        require(bytes(fields[11]) == hashlib.sha256(b'\x01').digest(), 'P5_FIELD11_HASH')
        policy_sha = bytes(fields[9])
        policy_file = Path(h['profiles']) / policy_sha.hex()
        offer_id, st5, op5, proj5 = pgmod.run_policy(
            drv.normal, policy_file, policy_sha, frame, binding, spec['env_run'], workdir)
        require(st5 == b'' and op5['op'] == 'publish' and proj5['state'] == [1], 'P5_POLICY_NOT_PUBLISH')
        pt5 = k14.Point(run, 5, int(fields[7]), int(raw[5]), binding, frame, policy_sha, offer_id)
        pub = drv.publish_and_verify(h, pt5, st5)
        out = {
            'worker_pid': os.getpid(),
            'backend_pids': [int(db.backendPID(c)) for c in db.connections],
            'field21_hex': bytes(fields[21]).hex(),
            'field11_hex': bytes(fields[11]).hex(),
            'projected_state': list(proj5['state']),
            'publish_point': int(pub['publish_point']),
            'viewer_content_bytes': int(pub['content_bytes']),
        }
        with Path(spec['done_file']).open('x', encoding='utf-8') as f:
            f.write(json.dumps(out, sort_keys=True))
            f.flush()
            os.fsync(f.fileno())
        db.close_all()
        return 0
    raise ValueError('BAD_WORKER_PHASE:' + str(spec['phase']))


def case_08_cross_process_state(env, ctx):
    rec = CaseRec(env, 'cross-process-state')
    h = env.provision(env.next_n(), ctx['blood_review'], ctx['aff_payload'], False, 'k19c8')
    run = h['run']
    drv = env.make_driver(audit=True)
    cdir = env.root / f"case08-{env.next_n()}"
    cdir.mkdir(mode=0o700)
    ready = cdir / 'ready.json'
    done2 = cdir / 'done2.json'

    base_spec = {
        'run': run, 'h': dict(h), 'bundle': str(env.bundle), 'sock': str(env.db.sock),
        'normal': str(drv.normal), 'settle': str(drv.settle), 'env_run': dict(env.env_run),
        'eval_login': env.accounts['evaluation'][0],
        'eval_pw_file': str(env.root / (env.accounts['evaluation'][0] + '.pw')),
    }
    spec1 = dict(base_spec, phase='first', workdir=str(cdir / 'w1'), ready_file=str(ready))
    s1p = cdir / 'spec1.json'
    write_exclusive_json(s1p, spec1, mode=0o600)

    out1, err1 = (cdir / 'w1.out').open('wb'), (cdir / 'w1.err').open('wb')
    p1 = sp.Popen([sys.executable, '-B', str(Path(__file__).resolve()), '--child-worker', str(s1p)],
                  env=k11.pg_boot.dev_env(cdir / 'w1'), cwd=str(cdir), stdout=out1, stderr=err1, stdin=sp.DEVNULL)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline and not ready.exists():
        if p1.poll() is not None:
            break
        time.sleep(0.05)
    if not ready.exists():
        rc_early = p1.poll()
        if rc_early is None:
            os.kill(p1.pid, signal.SIGKILL)
            p1.wait(timeout=10)
        out1.close()
        err1.close()
        err_tail = (cdir / 'w1.err').read_text(errors='replace')[-1200:]
        raise ValueError(f'WORKER1_READY_MISSING:rc={rc_early}:{err_tail}')

    b_kill = snap(env, run)
    ready_obj = json.loads(ready.read_text())
    pm_before = _postmaster_pid(env)
    pre_dec = env.db.sql(env.obs, f"SELECT point_no::text, status, coalesce(accepted_try::text,''), coalesce(current_try::text,'') FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no<=4 ORDER BY point_no::bigint")
    pre_eval = env.db.sql(env.obs, f"SELECT point_no::text, try_no::text, encode(charge_frame,'hex') FROM {SCHEMA}.evaluation WHERE run_id='{run}' AND point_no<=4 ORDER BY point_no::bigint, try_no")
    pre_offer = env.db.sql(env.obs, f"SELECT offer_id::text, encode(offer_frame,'hex') FROM {SCHEMA}.offer WHERE run_id='{run}' AND point_no<=4 ORDER BY offer_id::bigint")
    pre_counts = env.db.sql(
        env.obs, f"SELECT (SELECT count(*)::text FROM {SCHEMA}.receipt r JOIN {SCHEMA}.effect e USING(effect_id) WHERE e.run_id='{run}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.send_authorization z JOIN {SCHEMA}.effect e USING(effect_id) WHERE e.run_id='{run}')")
    # Confirm committed state before SIGKILL on supervisor side
    pre_p5 = env.db.sql(
        env.obs, f"SELECT (SELECT encode(r.state_frame,'hex') FROM {SCHEMA}.runs r WHERE r.run_id='{run}'),"
                 f"(SELECT status FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=5),"
                 f"(SELECT binding IS NULL FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=5),"
                 f"(SELECT current_try IS NULL FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=5),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.evaluation WHERE run_id='{run}' AND point_no=5),"
                 f"(SELECT count(*)::text FROM pgagent_v30.k17_qualifying_review('{run}'))")
    require(pre_p5 == [['01', 'open', 't', 't', '0', '1']], 'PRE_KILL_P5_NOT_READY:' + str(pre_p5))

    os.kill(p1.pid, signal.SIGKILL)
    rc1 = p1.wait(timeout=20)
    out1.close()
    err1.close()
    require(rc1 == -signal.SIGKILL, 'WORKER1_NOT_SIGKILL:' + str(rc1))
    a_kill = snap(env, run)
    require(a_kill == b_kill, 'KILL_BETWEEN_OPS_CHANGED_DB')

    rec.begin('worker_killed_before_p5_claim')
    require(pre_p5[0][0] == '01', 'PRE_KILL_STATE_NOT_01')
    obs_diff(rec, 'sigkill_at_p5_unclaimed', b_kill, a_kill, 'process', 'sigkill-before-claim',
             worker_exit=rc1, p5_status='open', p5_eval_before=0, state_hex='01')
    rec.end()

    rec.begin('postmaster_and_backend_evidence')
    pm_after = _postmaster_pid(env)
    require(pm_after == pm_before, 'POSTMASTER_PID_CHANGED')
    b_pids = [int(x) for x in ready_obj['backend_pids']]
    require(len(b_pids) >= 2 and int(ready_obj['worker_pid']) == p1.pid, 'READY_PID_OR_BACKENDS')
    gone_deadline = time.monotonic() + 10.0
    remaining = len(b_pids)
    while time.monotonic() < gone_deadline:
        in_list = ','.join(str(x) for x in b_pids)
        remaining = int(env.db.scalar(env.obs, f"SELECT count(*) FROM pg_stat_activity WHERE pid IN ({in_list})"))
        if remaining == 0:
            break
        time.sleep(0.05)
    require(remaining == 0, 'OLD_BACKENDS_STILL_ALIVE:' + str(remaining))
    obs_diff(rec, 'postmaster_survived_backends_gone', b_kill, a_kill, 'verified', 'postmaster-alive',
             postmaster_same_pid=True, old_backends_remaining=0)
    rec.end()

    # Fresh child process with locator-only spec (no state, no payload)
    h2_clean = {k: v for k, v in h.items() if k not in ('payload', 'payload_hex')}
    spec2 = dict(base_spec, phase='resume', h=h2_clean, workdir=str(cdir / 'w2'), done_file=str(done2))
    require('state' not in spec2 and 'state' not in spec2['h'] and 'payload' not in spec2['h'], 'SPEC2_LEAKS')
    s2p = cdir / 'spec2.json'
    write_exclusive_json(s2p, spec2, mode=0o600)
    out2, err2 = (cdir / 'w2.out').open('wb'), (cdir / 'w2.err').open('wb')
    p2 = sp.Popen([sys.executable, '-B', str(Path(__file__).resolve()), '--child-worker', str(s2p)],
                  env=k11.pg_boot.dev_env(cdir / 'w2'), cwd=str(cdir), stdout=out2, stderr=err2, stdin=sp.DEVNULL)
    rc2 = p2.wait(timeout=240)
    out2.close()
    err2.close()
    require(rc2 == 0, f'WORKER2_FAILED:rc={rc2}:' + (cdir / 'w2.err').read_text(errors='replace')[-1200:])
    d2 = json.loads(done2.read_text())
    require(d2['field21_hex'] == '01' and d2['field11_hex'] == hashlib.sha256(b'\x01').hexdigest()
            and d2['projected_state'] == [1] and d2['publish_point'] == 5, 'RESUME_DONE_FIELDS:' + str(d2))
    a_resume = snap(env, run)

    rec.begin('fresh_process_claim_p5_state_one')
    eval_p5 = env.db.sql(env.obs, f"SELECT try_no::text FROM {SCHEMA}.evaluation WHERE run_id='{run}' AND point_no=5")
    require(eval_p5 == [['1']], 'P5_EVAL_COUNT:' + str(eval_p5))
    obs_diff(rec, 'fresh_process_p5_recovery', a_kill, a_resume, 'verified', 'state=[1] from PG',
             new_process_worker=True, field21='01', projected_state=[1], p5_eval_rows=len(eval_p5),
             scope_note='p5 pre-claim process recovery only; not k2_send_window_sigkill')
    rec.end()

    rec.begin('publish_p5_and_prefix_intact')
    term = env.db.sql(
        env.obs, f"SELECT (SELECT stage FROM {SCHEMA}.runs WHERE run_id='{run}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.stream_head WHERE run_id='{run}' AND stream_epoch=1 AND hi=2 AND sealed),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.entry WHERE run_id='{run}'),"
                 f"(SELECT status FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no=5)")
    require(term == [['succeeded', '1', '2', 'consumed']], 'P5_PUBLISH_TERM:' + str(term))
    post_dec = env.db.sql(env.obs, f"SELECT point_no::text, status, coalesce(accepted_try::text,''), coalesce(current_try::text,'') FROM {SCHEMA}.decision WHERE run_id='{run}' AND point_no<=4 ORDER BY point_no::bigint")
    post_eval = env.db.sql(env.obs, f"SELECT point_no::text, try_no::text, encode(charge_frame,'hex') FROM {SCHEMA}.evaluation WHERE run_id='{run}' AND point_no<=4 ORDER BY point_no::bigint, try_no")
    post_offer = env.db.sql(env.obs, f"SELECT offer_id::text, encode(offer_frame,'hex') FROM {SCHEMA}.offer WHERE run_id='{run}' AND point_no<=4 ORDER BY offer_id::bigint")
    post_counts = env.db.sql(
        env.obs, f"SELECT (SELECT count(*)::text FROM {SCHEMA}.receipt r JOIN {SCHEMA}.effect e USING(effect_id) WHERE e.run_id='{run}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.send_authorization z JOIN {SCHEMA}.effect e USING(effect_id) WHERE e.run_id='{run}')")
    require(post_dec == pre_dec and post_eval == pre_eval and post_offer == pre_offer and post_counts == pre_counts,
            'HISTORICAL_PREFIX_OR_RECEIPTS_CHANGED')
    meta = env.db.sql(env.obs, f"SELECT byte_length::text, encode(object_digest,'hex') FROM {SCHEMA}.candidate_private WHERE run_id='{run}'")[0]
    ans = read_published_exact(env, h, h['viewer_base'][6], Path(h['viewer_base'][7]), True)
    require(len(ans) == int(meta[0]) and sha(ans) == meta[1], 'P5_ANSWER_DIGEST_MISMATCH')
    a_pub8 = snap(env, run)
    obs_diff(rec, 'publish_p5_prefix_intact', a_kill, a_pub8, 'accepted', 'published',
             prefix_tables_identical=True, receipts_unchanged=True, entries=2, sealed_hi=2,
             scope_note='p5 pre-claim process recovery only; not k2_send_window_sigkill')
    rec.end()
    return rec.finish()


# ---------------------------------------------------------------------------
# Case 09: zero private draft leakage (4 subcases here; log subcase after PG stop)
# ---------------------------------------------------------------------------

def case_09_zero_draft(env, ctx):
    rec = CaseRec(env, 'zero-draft')
    pre = ctx['draft_runs']['pre_approval']
    den = ctx['draft_runs']['denied']

    # Third draft run: affirmative review published via full real product path
    h_pub = env.provision(env.next_n(), ctx['blood_review'], ctx['aff_payload'], False, 'k19zd3')
    drv = env.make_driver(audit=True)
    results2 = drive_to_p4_collect(drv, h_pub)
    draft_pub = verify_draft_object(env, h_pub, results2)
    pt4, st4, _op4, _ = drv.claim_and_run(h_pub, 4)
    drv.accept(h_pub, pt4, st4, key_ok(f"{h_pub['kbase']}a4"))
    v, _reid = drv.run_review_effect(h_pub)
    require(v == 2, 'CASE09_PUB_REVIEW_VERDICT:' + str(v))
    pt5, st5, _op5, proj5 = drv.claim_and_run(h_pub, 5)
    require(proj5['state'] == [1] and st5 == b'', 'CASE09_P5_STATE')
    drv.publish_and_verify(h_pub, pt5, st5)

    three = [
        ('pre_approval', pre['h'], pre['draft']),
        ('denied', den['h'], den['draft']),
        ('published', h_pub, draft_pub),
    ]

    rec.begin('draft_files_verified_three_runs')
    lens = []
    for _tag, hh, dr in three:
        # Re-verify stored private object bytes, mode and non-symlink for each run
        src_eid = env.db.scalar(env.obs, f"SELECT source_effect::text FROM {SCHEMA}.candidate_private WHERE run_id='{hh['run']}'")
        digest = hashlib.sha256(dr).digest()
        p = Path(hh['store']) / 'candidates-v1' / UUID(hh['run']).hex / '1' / UUID(src_eid).hex / digest.hex()
        require(p.is_file() and not p.is_symlink() and p.stat().st_mode & 0o777 == 0o400 and p.read_bytes() == dr,
                'DRAFT_STORE_FILE_VERIFY_FAILED')
        require(dr.startswith(b'K17 private candidate\nA:'), 'DRAFT_PREFIX')
        lens.append(len(dr))
    require(len({hh['run'] for _t, hh, _d in three}) == 3, 'THREE_DISTINCT_RUNS_REQUIRED')
    obs_plain(rec, 'drafts_verified_on_disk', 'verified', '3-drafts',
             verified_draft_files=3, draft_byte_length=lens[0])
    rec.end()

    rec.begin('pg14x3_42_cells_zero_hit')
    # Positive control of the scanner itself: draft inside itself must be found at position 1.
    d0 = three[0][2]
    pos_self = env.db.scalar(env.obs, f"SELECT position(encode({lit(d0)},'hex') in encode({lit(d0)},'hex'))::text")
    require(pos_self == '1', 'SCANNER_POSITIVE_CONTROL_FAILED')
    checked = 0
    for _tag, _hh, dr in three:
        for table, col in DRAFT_COLS:
            ok = env.db.scalar(
                env.obs, f"SELECT NOT EXISTS(SELECT FROM {SCHEMA}.{table} WHERE position(encode({lit(dr)},'hex') "
                         f"in encode({col},'hex'))>0)")
            require(ok == 't', f'DRAFT_LEAK_IN_{table}.{col}')
            checked += 1
    require(checked == 42 and len(DRAFT_COLS) == 14, 'SCAN_CELL_COUNT:' + str(checked))
    obs_plain(rec, 'scan_42_cells', 'verified', '0-hits',
             scanned_columns=14, draft_runs=3, cells_checked=checked, matches=0)
    rec.end()

    rec.begin('viewer_outsider_read_boundaries')
    empty_verified = 0
    for _tag, hh, _dr in three[:2]:
        read_published_exact(env, hh, hh['viewer_base'][6], Path(hh['viewer_base'][7]), False)
        read_published_exact(env, hh, ctx['outsider_login'], ctx['outsider_pw_file'], False)
        empty_verified += 2
    hh_p, dr_p = three[2][1], three[2][2]
    ans_v = read_published_exact(env, hh_p, hh_p['viewer_base'][6], Path(hh_p['viewer_base'][7]), True)
    require(ans_v == dr_p, 'PUBLISHED_VIEWER_NOT_EXACT_DRAFT')
    read_published_exact(env, hh_p, ctx['outsider_login'], ctx['outsider_pw_file'], False)
    empty_verified += 1
    require(empty_verified == 5, 'EMPTY_READ_COUNT:' + str(empty_verified))
    obind = env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.session_binding WHERE login_name='{ctx['outsider_login']}'")
    require(obind == '0', 'OUTSIDER_HAS_BINDING:' + str(obind))
    obs_plain(rec, 'reader_boundaries', 'verified', 'reader-ok', empty_reads_verified=empty_verified, published_exact_reads=1,
             outsider_binding_rows=0)
    rec.end()

    rec.begin('stream_and_entry_scoped_counts')
    r_pre, r_den, r_pub = three[0][1]['run'], three[1][1]['run'], three[2][1]['run']
    e_pre = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.entry WHERE run_id='{r_pre}'"))
    e_den = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.entry WHERE run_id='{r_den}'"))
    e_pub = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.entry WHERE run_id='{r_pub}'"))
    require((e_pre, e_den, e_pub) == (0, 0, 2), 'SCOPED_ENTRY_COUNTS:' + str((e_pre, e_den, e_pub)))
    # public_stream_v1 per session_user: bound viewer sees 2 for published run; unbound outsider sees 0
    v_rows = env.db.sql(ctx['viewer_conn'], f"SELECT seq::text FROM {SCHEMA}.public_stream_v1 WHERE run_id='{r_pub}' ORDER BY seq::bigint")
    require(v_rows == [['1'], ['2']], 'VIEWER_PUBLIC_STREAM_ROWS:' + str(v_rows))
    o_rows = env.db.sql(ctx['outsider_conn'], f"SELECT seq::text FROM {SCHEMA}.public_stream_v1 WHERE run_id='{r_pub}'")
    require(o_rows == [], 'OUTSIDER_PUBLIC_STREAM_NONEMPTY:' + str(len(o_rows)))
    run_budget_check(env, r_pub)
    obs_plain(rec, 'scoped_stream_counts', 'verified', 'scoped-counts',
             pre_entry=0, denied_entry=0, published_entry=2, viewer_view_rows=2, outsider_view_rows=0)
    rec.end()

    # Hand retained closure inputs to round finisher so postgres.log is checked AFTER clean PG shutdown.
    ctx['pending_zero_draft_log'] = (rec, [t[2] for t in three], ctx['pg_log_path'])
    return None


# ---------------------------------------------------------------------------
# Case 10: protected surface ACL refusals (750 base + view + 44 fn + 40 priv + 3 intruder)
# ---------------------------------------------------------------------------

def typed_args(sig):
    parts = []
    for t in sig.split(','):
        t = t.strip()
        if t == 'uuid':
            parts.append(f"'{ZERO_UUID}'::uuid")
        elif t in ('bigint', 'integer'):
            parts.append(f'1::{t}')
        elif t == 'bytea':
            parts.append(lit(b'\x00'))
        elif t == 'text':
            parts.append("'k1'::text")
        else:
            raise ValueError('UNEXPECTED_SIG_TYPE:' + t)
    return ', '.join(parts)


def case_10_protected_surface(env, ctx):
    rec = CaseRec(env, 'protected-surface')
    acl_w = new_probe_db(env)
    ctx['extra_dbs'].append(acl_w)
    logins = {
        'command': env.accounts['command'],
        'evaluation': env.accounts['evaluation'],
        'execution': env.accounts['execution'],
        'recovery': (ctx['rec_login'], ctx['rec_pw']),
        'readonly': env.accounts['readonly'],
    }
    conns = {}
    for g in GROUPS:
        login, pw = logins[g]
        c = acl_w.connect('postgres', login, pw)
        require(c is not None, 'ACL_CONN_FAILED:' + g)
        conns[g] = c
    pids = {g: acl_w.backendPID(conns[g]) for g in GROUPS}
    require(len(set(pids.values())) == len(GROUPS), 'ACL_ROLE_PIDS_NOT_DISTINCT')

    # 1. Catalog privilege crosscheck for all 750 combinations (static expectation: all denied)
    rec.begin('catalog_privilege_crosscheck_750_false')
    checked_cat = 0
    for g in GROUPS:
        login = logins[g][0]
        for t in BASE_TABLES:
            for priv in PRIVS:
                val = env.db.scalar(env.obs, f"SELECT has_table_privilege('{login}', '{SCHEMA}.{t}'::regclass, '{priv}')")
                require(val == 'f', f'CATALOG_PRIV_UNEXPECTEDLY_TRUE:{g}:{t}:{priv}')
                checked_cat += 1
    require(checked_cat == 750 and len(BASE_TABLES) == 30, 'CAT_COUNT:' + str(checked_cat))
    obs_plain(rec, 'catalog_crosscheck', 'verified', 'all-false',
             combinations_checked=checked_cat, privileges_true=0)
    rec.end()

    # 2. Execute 750 real statements each inside BEGIN -> expected 42501 -> INERROR -> ROLLBACK
    rec.begin('acl_750_base_cells_42501')
    first_cols = {}
    for t in BASE_TABLES:
        col = env.db.scalar(env.obs, f"SELECT column_name FROM information_schema.columns "
                                     f"WHERE table_schema='{SCHEMA}' AND table_name='{t}' ORDER BY ordinal_position LIMIT 1")
        require(col is not None and re.fullmatch(r'[a-z_][a-z0-9_]*', col), 'FIRST_COL_INVALID:' + t)
        first_cols[t] = col

    before_states = len(acl_w.states)
    hits_42501 = 0
    h_acl = env.provision(env.next_n(), ctx['blood_direct'], ctx['aff_payload'], False, 'k19acl')
    snap_before_acl = snap(env, h_acl['run'])
    for g in GROUPS:
        c = conns[g]
        col_map = first_cols
        for t in BASE_TABLES:
            col = col_map[t]
            for priv in PRIVS:
                if priv == 'SELECT':
                    stmt = f'SELECT * FROM {SCHEMA}.{t}'
                elif priv == 'INSERT':
                    stmt = f'INSERT INTO {SCHEMA}.{t} DEFAULT VALUES'
                elif priv == 'UPDATE':
                    stmt = f'UPDATE {SCHEMA}.{t} SET {col} = {col}'
                elif priv == 'DELETE':
                    stmt = f'DELETE FROM {SCHEMA}.{t}'
                else:
                    stmt = f'TRUNCATE {SCHEMA}.{t}'
                lbl = f'acl.{g}.{t}.{priv}'
                acl_w.sql(c, 'BEGIN')
                acl_w.sql(c, stmt, label=lbl, expected='42501')
                require(acl_w.transactionStatus(c) == 3, 'ACL_NOT_INERROR:' + lbl)
                acl_w.sql(c, 'ROLLBACK')
                require(acl_w.transactionStatus(c) == 0 and acl_w.backendPID(c) == pids[g], 'ACL_ROLLBACK_PID:' + lbl)
                hits_42501 += 1
    require(hits_42501 == 750, 'ACL_750_HITS:' + str(hits_42501))
    require(len(acl_w.states) - before_states == 750, 'ACL_STATES_LEDGER_LEN')
    require(all(acl_w.states[f'acl.{g}.{t}.{p}'] == '42501' for g in GROUPS for t in BASE_TABLES for p in PRIVS),
            'ACL_LEDGER_VALUES')
    a_acl = snap(env, h_acl['run'])
    require(a_acl == snap_before_acl, 'ACL_750_TOUCHED_RUN_ROWS')
    obs_diff(rec, 'acl_750_cells', snap_before_acl, a_acl,
             'sqlstate', '42501', cells_42501=hits_42501, all_inerror_then_idle=True, pids_unchanged=True)
    rec.end()

    # 3. public_stream_v1 per group + unbound outsider
    rec.begin('public_stream_view_per_role')
    view_ok = 0
    view_42501 = 0
    for g in GROUPS:
        c = conns[g]
        if g == 'readonly':
            rows = acl_w.sql(c, f'SELECT * FROM {SCHEMA}.public_stream_v1')
            require(isinstance(rows, list), 'READONLY_VIEW_NOT_LIST')
            view_ok += 1
        else:
            lbl = f'viewacl.{g}.SELECT'
            acl_w.sql(c, 'BEGIN')
            acl_w.sql(c, f'SELECT * FROM {SCHEMA}.public_stream_v1', label=lbl, expected='42501')
            acl_w.sql(c, 'ROLLBACK')
            require(acl_w.transactionStatus(c) == 0, 'VIEW_ACL_NOT_IDLE')
            view_42501 += 1
    out_view_rows = env.db.sql(ctx['outsider_conn'], f'SELECT * FROM {SCHEMA}.public_stream_v1')
    require(out_view_rows == [], 'OUTSIDER_DIRECT_VIEW_NOT_EMPTY')
    require(view_ok == 1 and view_42501 == 4, 'VIEW_MATRIX_COUNTS')
    obs_plain(rec, 'view_acl', 'verified', 'view-acl',
             readonly_select_ok=view_ok, non_readonly_42501=view_42501, unbound_outsider_view_rows=0)
    rec.end()

    # 4. Cross-group public function calls -> 44 cells all 42501
    rec.begin('cross_group_function_44_cells_42501')
    for name, (sig, _n, _allowed) in PUBLIC_FUNC_ACL.items():
        is_reg = env.db.scalar(env.obs, f"SELECT to_regprocedure('{SCHEMA}.{name}({sig})') IS NOT NULL")
        require(is_reg == 't', 'PUBLIC_SIG_MISSING:' + name)
    expected_fn = sum(len(GROUPS) - len(allowed) for _n, (_s, _x, allowed) in PUBLIC_FUNC_ACL.items())
    require(expected_fn == 44, 'EXPECTED_CROSS_FN_COUNT:' + str(expected_fn))
    fn_hits = 0
    for name, (sig, _n, allowed) in PUBLIC_FUNC_ACL.items():
        call = f"{SCHEMA}.{name}({typed_args(sig)})"
        for g in GROUPS:
            if g in allowed:
                continue
            c = conns[g]
            lbl = f'fnacl.{g}.{name}'
            acl_w.sql(c, 'BEGIN')
            acl_w.sql(c, 'SELECT ' + call, label=lbl, expected='42501')
            require(acl_w.transactionStatus(c) == 3, 'FN_ACL_NOT_INERROR:' + lbl)
            acl_w.sql(c, 'ROLLBACK')
            require(acl_w.transactionStatus(c) == 0 and acl_w.backendPID(c) == pids[g], 'FN_ACL_PID:' + lbl)
            fn_hits += 1
    require(fn_hits == 44, 'FN_HITS:' + str(fn_hits))
    obs_plain(rec, 'cross_group_fn_acl', 'sqlstate', '42501', cells_42501=fn_hits)
    rec.end()

    # 5. Private helper functions -> 40 cells all 42501
    rec.begin('private_function_40_cells_42501')
    for name, (sig, _tmpl) in PRIVATE_FUNC_ACL.items():
        is_reg = env.db.scalar(env.obs, f"SELECT to_regprocedure('{SCHEMA}.{name}({sig})') IS NOT NULL")
        require(is_reg == 't', 'PRIV_SIG_MISSING:' + name)
    priv_hits = 0
    for name, (sig, _tmpl) in PRIVATE_FUNC_ACL.items():
        # Build fully-typed call string by substituting %Z placeholders
        arg_list = [x.strip() for x in sig.split(',')]
        vals = []
        for t in arg_list:
            if t == 'uuid':
                vals.append(f"'{ZERO_UUID}'::uuid")
            elif t in ('bigint', 'integer'):
                vals.append(f'1::{t}')
            elif t == 'bytea':
                vals.append(lit(b'\x00'))
            elif t == 'text':
                vals.append("'k1'::text")
            else:
                raise ValueError('PRIV_TYPE:' + t)
        call = f'{SCHEMA}.{name}(' + ', '.join(vals) + ')'
        for g in GROUPS:
            c = conns[g]
            lbl = f'privacl.{g}.{name}'
            acl_w.sql(c, 'BEGIN')
            acl_w.sql(c, 'SELECT ' + call, label=lbl, expected='42501')
            require(acl_w.transactionStatus(c) == 3, 'PRIV_ACL_NOT_INERROR:' + lbl)
            acl_w.sql(c, 'ROLLBACK')
            require(acl_w.transactionStatus(c) == 0 and acl_w.backendPID(c) == pids[g], 'PRIV_ACL_PID:' + lbl)
            priv_hits += 1
    require(priv_hits == 40, 'PRIV_HITS:' + str(priv_hits))
    obs_plain(rec, 'private_fn_acl', 'sqlstate', '42501', cells_42501=priv_hits)
    rec.end()

    # 6. Intruders (EXECUTE granted, no session binding) get rejected/UNAVAILABLE rows with zero writes
    rec.begin('intruder_unavailable_3_rows_zero_write')
    h_t = ctx['draft_runs']['pre_approval']['h']
    run_t = h_t['run']
    evil_ev_login = env.intruders['eval'][0]
    evil_ex_login = env.intruders['exec'][0]
    unb = env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.session_binding WHERE session_id='{h_session(env, run_t)}' "
                                 f"AND login_name IN ('{evil_ev_login}','{evil_ex_login}')")
    require(unb == '0', 'INTRUDER_IS_BOUND')
    b = snap(env, run_t)
    r_ev = env.db.sql(env.evil_ev, f"SELECT status,code,encode(result_frame,'hex') FROM "
                                   f"{SCHEMA}.claim_decision_v1('{run_t}',4,'intr1ev')")
    expect_triple(r_ev, 'rejected', 'UNAVAILABLE')
    r_ce = env.db.sql(env.evil_exec, f"SELECT status,code,encode(result_frame,'hex') FROM "
                                     f"{SCHEMA}.claim_effect_v1('{run_t}','intr2ex')")
    expect_triple(r_ce, 'rejected', 'UNAVAILABLE')
    some_eid = env.db.scalar(env.obs, f"SELECT e.effect_id::text FROM {SCHEMA}.effect e JOIN {SCHEMA}.attempt a USING (effect_id) WHERE e.run_id='{run_t}' ORDER BY e.point_no, e.ordinal LIMIT 1")
    require(some_eid is not None, 'INTRUDER_TARGET_EFFECT')
    nn, ee, ff, _ = effect_attempt_info(env, some_eid)
    r_st = env.db.sql(env.evil_exec, f"SELECT status,code,encode(result_frame,'hex') FROM "
                                     f"{SCHEMA}.settle_v1('{some_eid}',{nn},{ee},{ff},'intr3st')")
    expect_triple(r_st, 'rejected', 'UNAVAILABLE')
    a = snap(env, run_t)
    require(a == b, 'INTRUDER_UNAVAILABLE_WROTE')
    require(env.db.transactionStatus(env.evil_ev) == 0 and env.db.transactionStatus(env.evil_exec) == 0,
            'INTRUDER_CONN_NOT_IDLE')
    obs_diff(rec, 'intruder_rejected_unavailable', b, a, 'rejected', 'UNAVAILABLE',
             unavailable_calls=3, sqlstate_42501_for_intruders=0)
    rec.end()
    return rec.finish()


# ---------------------------------------------------------------------------
# Case 11: real fact-append 23505 failures and rollback -> zero partial commit
# ---------------------------------------------------------------------------

def run_fact_pk_name(env):
    row = env.db.sql(
        env.obs, "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                 "WHERE conrelid='pgagent_v30.run_fact'::regclass AND contype='p'")
    require(len(row) == 1 and 'run_id, fact_seq' in row[0][1], 'RUN_FACT_PK_DEF:' + str(row))
    return row[0][0]


def insert_fixture_fact(env, run, seq):
    env.db.sql(
        env.admin, f"INSERT INTO {SCHEMA}.run_fact (run_id, fact_seq, producer_id, kind, private_frame) "
                   f"VALUES ('{run}', {seq}, gen_random_uuid(), 'fixture-collision', {lit(b'\\x00')})")


def delete_fixture_fact(env, run, seq):
    env.db.sql(
        env.admin, f"DELETE FROM {SCHEMA}.run_fact WHERE run_id='{run}' AND fact_seq={seq} AND kind='fixture-collision'")


def case_11_fact_append_rollback(env, ctx):
    rec = CaseRec(env, 'fact-append-rollback')
    art = ctx['blood_direct']
    pk_name = run_fact_pk_name(env)

    exec_w = new_probe_db(env)
    ctx['extra_dbs'].append(exec_w)
    ec = exec_w.connect('postgres', env.accounts['execution'][0], env.accounts['execution'][1])
    pid_e = exec_w.backendPID(ec)

    # 11a. Single-statement autocommit 23505 on `settled` fact insert (PK (run_id, fact_seq))
    h_a = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19fa')
    drv_a = env.make_driver(audit=True)
    run_a = h_a['run']
    drive_to_p2_accepted(drv_a, h_a)
    res_a = owner_two_tools(drv_a, h_a)
    ingest_single_tool(drv_a, h_a, res_a[0], 'fa11')
    e1 = res_a[0]['effect']
    n1, ep1, fc1, _ = effect_attempt_info(env, e1)
    st_key_a = key_ok(f"{h_a['kbase']}st")
    q_settle_a = f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{e1}',{n1},{ep1},{fc1},'{st_key_a}')"
    fh_a = int(env.db.scalar(env.obs, f"SELECT fact_hi FROM {SCHEMA}.runs WHERE run_id='{run_a}'"))
    s_orig = snap(env, run_a)
    insert_fixture_fact(env, run_a, fh_a + 1)
    s_fix = snap(env, run_a)
    require(s_orig != s_fix and diff_summary(s_orig, s_fix)['ins_total'] == 1, 'FIXTURE_INSERT_DELTA')

    rec.begin('settled_pk_23505_autocommit')
    exec_w.sql(ec, q_settle_a, label='c11.11a.autocommit23505', expected='23505', field=('n', pk_name))
    status_after_err = exec_w.transactionStatus(ec)
    if status_after_err != 0:
        exec_w.sql(ec, 'ROLLBACK')
    require(exec_w.transactionStatus(ec) == 0 and exec_w.backendPID(ec) == pid_e, '11A_BACKEND_OR_TX_STATUS')
    s_after_err = snap(env, run_a)
    obs_diff(rec, 'settle_23505_autocommit', s_fix, s_after_err, 'sqlstate', '23505',
             constraint_name=pk_name, tx_status_after=status_after_err, same_backend_pid=True)
    rec.end()

    rec.begin('zero_partial_vs_fixture_baseline')
    require(s_after_err == s_fix, '11A_PARTIAL_COMMIT_DETECTED')
    rc_e1 = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.receipt WHERE effect_id='{e1}'"))
    require(rc_e1 == 0, '11A_RECEIPT_LEAKED:' + str(rc_e1))
    obs_diff(rec, '11a_zero_partial_verified', s_fix, s_after_err, 'verified', 'zero-partial',
             receipts_created=0, fixture_rows_present=1)
    rec.end()

    rec.begin('fixture_removed_restores_exact')
    b_del = snap(env, run_a)
    delete_fixture_fact(env, run_a, fh_a + 1)
    s_clean = snap(env, run_a)
    require(s_clean == s_orig, 'FIXTURE_DELETE_NOT_RESTORE_ORIGINAL')
    obs_diff(rec, 'fixture_deleted_exact', b_del, s_clean, 'verified', 'restored', restored_exact=True)
    rec.end()

    rec.begin('same_key_same_pid_retry_accepted')
    require(exec_w.backendPID(ec) == pid_e, 'PID_CHANGED_BEFORE_RETRY')
    b_retry = snap(env, run_a)
    r_ok = exec_w.sql(ec, q_settle_a)
    receipt_ok = expect_triple(r_ok, 'accepted', None)
    require(len(receipt_ok) == 165, '11A_RETRY_RECEIPT_LEN')
    a_retry = snap(env, run_a)
    require(exec_w.backendPID(ec) == pid_e and exec_w.transactionStatus(ec) == 0, 'RETRY_BACKEND_OR_IDLE')
    chk_a = env.db.sql(
        env.obs, f"SELECT (SELECT count(*)::text FROM {SCHEMA}.receipt WHERE effect_id='{e1}'),"
                 f"(SELECT count(*)::text FROM {SCHEMA}.command_request WHERE request_key='{st_key_a}' AND operation='settle'),"
                 f"(SELECT state FROM {SCHEMA}.effect WHERE effect_id='{e1}')")
    require(chk_a == [['1', '1', 'settled']], '11A_RETRY_STATE:' + str(chk_a))
    require(tools_done_count(env, run_a) == 0, '11A_SIBLING_UNSETTLED_BUT_ADVANCED')
    run_budget_check(env, run_a)
    obs_diff(rec, '11a_retry_same_key_same_pid', b_retry, a_retry, r_ok[0][0], r_ok[0][1],
             same_backend_pid=True, receipts_now=1, settled_facts_for_e1=True)
    rec.end()

    # 11b. Explicit transaction failure on tools-done fact insert (seq+1) rolls back whole settle
    h_b = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19fb')
    drv_b = env.make_driver(audit=True)
    run_b = h_b['run']
    drive_to_p2_accepted(drv_b, h_b)
    res_b = owner_two_tools(drv_b, h_b)
    for o in res_b:
        ingest_single_tool(drv_b, h_b, o, 'fb11')
    eids_b = p2_effects_by_ordinal(env, run_b)
    a_seq_b = int(env.db.scalar(env.obs, f"SELECT fact_seq FROM {SCHEMA}.accept_once WHERE run_id='{run_b}' AND point_no=2"))
    n_b1, ep_b1, fc_b1, _ = effect_attempt_info(env, eids_b[0])
    k_b1 = key_ok(f"{h_b['kbase']}b1")
    expect_triple(sql_settle(env, eids_b[0], n_b1, ep_b1, fc_b1, k_b1), 'accepted', None)
    fh_b = int(env.db.scalar(env.obs, f"SELECT fact_hi FROM {SCHEMA}.runs WHERE run_id='{run_b}'"))
    require(fh_b == a_seq_b + 1 and tools_done_count(env, run_b) == 0, '11B_AFTER_FIRST_SETTLE')

    # Next settle of ordinal 2: settled at seq=fh_b+1 (=a+2), tools-done at seq+1 (=a+3 = fh_b+2)
    tools_done_slot = fh_b + 2
    s_b_orig = snap(env, run_b)
    insert_fixture_fact(env, run_b, tools_done_slot)
    s_b_fix = snap(env, run_b)
    n_b2, ep_b2, fc_b2, _ = effect_attempt_info(env, eids_b[1])
    k_b2 = key_ok(f"{h_b['kbase']}b2")
    q_settle_b2 = f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{eids_b[1]}',{n_b2},{ep_b2},{fc_b2},'{k_b2}')"

    rec.begin('tools_done_pk_23505_in_tx')
    exec_w.sql(ec, 'BEGIN')
    exec_w.sql(ec, q_settle_b2, label='c11.11b.toolsdone23505', expected='23505', field=('n', pk_name))
    require(exec_w.transactionStatus(ec) == 3, '11B_NOT_INERROR_INSIDE_TX')
    s_in_err = snap(env, run_b)
    exec_w.sql(ec, 'ROLLBACK')
    require(exec_w.transactionStatus(ec) == 0 and exec_w.backendPID(ec) == pid_e, '11B_ROLLBACK_NOT_IDLE')
    obs_diff(rec, 'tools_done_23505_in_tx', s_b_fix, s_in_err, 'sqlstate', '23505',
             constraint_name=pk_name, explicit_tx_aborted=True, rolled_back=True)
    rec.end()

    rec.begin('tools_done_zero_partial_rollback')
    s_after_rb = snap(env, run_b)
    require(s_after_rb == s_b_fix, '11B_PARTIAL_ROLLBACK_LEAK')
    td_still = tools_done_count(env, run_b)
    p3_still = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.decision WHERE run_id='{run_b}' AND point_no=3"))
    require(td_still == 0 and p3_still == 0, '11B_TOOLS_DONE_LEAK')
    obs_diff(rec, '11b_rollback_zero_partial', s_b_fix, s_after_rb, 'verified', 'rolled-back-clean',
             tools_done=0, p3_decisions=0)
    rec.end()

    rec.begin('tools_done_retry_completes_once')
    delete_fixture_fact(env, run_b, tools_done_slot)
    require(snap(env, run_b) == s_b_orig, '11B_FIXTURE_CLEANUP_NOT_EXACT')
    b_r2 = snap(env, run_b)
    r2 = exec_w.sql(ec, q_settle_b2)
    expect_triple(r2, 'accepted', None)
    a_r2 = snap(env, run_b)
    fh_end = int(env.db.scalar(env.obs, f"SELECT fact_hi FROM {SCHEMA}.runs WHERE run_id='{run_b}'"))
    require(fh_end == a_seq_b + 3 and tools_done_count(env, run_b) == 1, '11B_RETRY_TOOLS_DONE_OR_FH')
    p3_end = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.decision WHERE run_id='{run_b}' AND point_no=3"))
    require(p3_end == 1 and exec_w.backendPID(ec) == pid_e, '11B_RETRY_P3_OR_PID')
    run_budget_check(env, run_b)
    obs_diff(rec, '11b_retry_completes_once', b_r2, a_r2, r2[0][0], r2[0][1],
             same_backend_pid=True, tools_done=1, p3_decisions=1, fact_hi_minus_accept=3)
    rec.end()
    return rec.finish()


# ---------------------------------------------------------------------------
# Case 12: same backend PID continues after SAVEPOINT / ROLLBACK / 42501 abort
# ---------------------------------------------------------------------------

def prepare_one_known_tool(env, drv, h, tag):
    drive_to_p2_accepted(drv, h)
    results = owner_two_tools(drv, h)
    ingest_single_tool(drv, h, results[0], tag)
    eid = results[0]['effect']
    n, ep, fc, _ = effect_attempt_info(env, eid)
    return eid, n, ep, fc


def case_12_same_backend_rollback_continue(env, ctx):
    rec = CaseRec(env, 'same-backend-rollback-continue')
    art = ctx['blood_direct']
    w = new_probe_db(env)
    ctx['extra_dbs'].append(w)
    c = w.connect('postgres', env.accounts['execution'][0], env.accounts['execution'][1])
    pid0 = w.backendPID(c)
    pids_seen = [pid0]
    drv = env.make_driver(audit=True)

    # 12a. SAVEPOINT rollback on product settle_v1, same key retried -> accepted (not replay)
    rec.begin('savepoint_rollback_same_key_accepted_not_replay')
    h_a = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19s12')
    run_a = h_a['run']
    eid_a, na, epa, fca = prepare_one_known_tool(env, drv, h_a, 's12a')
    k_a = key_ok(f"{h_a['kbase']}sp")
    q_a = f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{eid_a}',{na},{epa},{fca},'{k_a}')"
    b_a = snap(env, run_a)
    w.sql(c, 'BEGIN')
    w.sql(c, 'SAVEPOINT sp1')
    r1 = w.sql(c, q_a)
    expect_triple(r1, 'accepted', None)
    invis_a = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.receipt WHERE effect_id='{eid_a}'"))
    require(invis_a == 0, 'SP_UNCOMMITTED_WORK_VISIBLE')
    w.sql(c, 'ROLLBACK TO SAVEPOINT sp1')
    after_sp_cnt = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.receipt WHERE effect_id='{eid_a}'"))
    require(after_sp_cnt == 0, 'SP_ROLLBACK_STILL_HAS_RECEIPT')
    r2 = w.sql(c, q_a)
    f2 = expect_triple(r2, 'accepted', None)
    require(r2[0][1] is None and r2[0][2] == r1[0][2], 'SP_RETRY_FRAME_DIFF')
    w.sql(c, 'COMMIT')
    require(w.transactionStatus(c) == 0 and w.backendPID(c) == pid0, 'SP_COMMIT_NOT_SAME_PID')
    pids_seen.append(w.backendPID(c))
    a_a = snap(env, run_a)
    rcnt_a = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.receipt WHERE effect_id='{eid_a}'"))
    cr_a = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.command_request WHERE request_key='{k_a}' AND operation='settle'"))
    require(rcnt_a == 1 and cr_a == 1 and f2 is not None, 'SP_FINAL_COUNT:' + str((rcnt_a, cr_a)))
    run_budget_check(env, run_a)
    obs_diff(rec, 'savepoint_settle_rollback_retry', b_a, a_a, r2[0][0], r2[0][1],
             retry_status_is_accepted_not_replay=True, receipt_rows=rcnt_a,
             mid_uncommitted_visible=invis_a, after_sp_receipt_rows=after_sp_cnt)
    rec.end()

    # 12b. Explicit transaction settle accepted -> obs cannot see -> ROLLBACK -> identical snapshot
    h_b = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19r12')
    run_b = h_b['run']
    eid_b, nb, epb, fcb = prepare_one_known_tool(env, drv, h_b, 'r12b')
    k_b = key_ok(f"{h_b['kbase']}rb")
    q_b = f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{eid_b}',{nb},{epb},{fcb},'{k_b}')"
    s0 = snap(env, run_b)
    w.sql(c, 'BEGIN')
    rb1 = w.sql(c, q_b)
    expect_triple(rb1, 'accepted', None)
    mid_vis_b = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.receipt WHERE effect_id='{eid_b}'"))
    w.sql(c, 'ROLLBACK')
    require(w.transactionStatus(c) == 0 and w.backendPID(c) == pid0, 'RB_AFTER_ROLLBACK_NOT_IDLE')
    pids_seen.append(w.backendPID(c))
    s_after_rb = snap(env, run_b)
    require(s_after_rb == s0 and mid_vis_b == 0, 'TX_ROLLBACK_NOT_EXACT')

    rec.begin('explicit_tx_invisible_then_rollback')
    obs_diff(rec, 'tx_uncommitted_invisible_then_rollback', s0, s_after_rb, 'rollback', 'exact-restore',
             mid_tx_receipt_visible_to_obs=mid_vis_b, snapshot_restored_exact=True)
    rec.end()

    rec.begin('explicit_rollback_then_commit')
    b2 = snap(env, run_b)
    rb2 = w.sql(c, q_b)
    expect_triple(rb2, 'accepted', None)
    require(w.transactionStatus(c) == 0 and w.backendPID(c) == pid0, 'AUTOCOMMIT_AFTER_RB_NOT_IDLE')
    pids_seen.append(w.backendPID(c))
    a2 = snap(env, run_b)
    rcnt_b = int(env.db.scalar(env.obs, f"SELECT count(*) FROM {SCHEMA}.receipt WHERE effect_id='{eid_b}'"))
    require(rcnt_b == 1, 'RB_FINAL_RECEIPT_COUNT')
    run_budget_check(env, run_b)
    obs_diff(rec, 'rollback_then_autocommit_commit', b2, a2, rb2[0][0], rb2[0][1],
             same_backend_pid=True, receipts_now=rcnt_b)
    rec.end()

    # 12c. 42501 SQLSTATE aborts explicit tx -> ROLLBACK -> same backend runs settle successfully
    h_c = env.provision(env.next_n(), art, ctx['aff_payload'], False, 'k19x12')
    run_c = h_c['run']
    eid_c, nc, epc, fcc = prepare_one_known_tool(env, drv, h_c, 'x12c')
    k_c = key_ok(f"{h_c['kbase']}xc")
    q_c = f"SELECT status,code,encode(result_frame,'hex') FROM {SCHEMA}.settle_v1('{eid_c}',{nc},{epc},{fcc},'{k_c}')"
    b_c = snap(env, run_c)
    w.sql(c, 'BEGIN')
    w.sql(c, f"UPDATE {SCHEMA}.runs SET stage=stage WHERE run_id='{run_c}'", label='c12.forced42501', expected='42501')
    st_in_err = w.transactionStatus(c)
    require(st_in_err == 3, 'C12_EXPECTED_INERROR:' + str(st_in_err))
    w.sql(c, 'ROLLBACK')
    require(w.transactionStatus(c) == 0 and w.backendPID(c) == pid0, 'C12_AFTER_42501_ROLLBACK')
    pids_seen.append(w.backendPID(c))
    r_ok_c = w.sql(c, q_c)
    expect_triple(r_ok_c, 'accepted', None)
    a_c = snap(env, run_c)
    run_budget_check(env, run_c)

    rec.begin('sqlstate_42501_abort_then_recover')
    obs_diff(rec, 'after_42501_rollback_settle_ok', b_c, a_c, r_ok_c[0][0], r_ok_c[0][1],
             prior_tx_status_during_abort=st_in_err, recovered_same_connection=True)
    rec.end()

    rec.begin('all_same_backend_pid')
    pids_seen.append(w.backendPID(c))
    all_same = all(int(pid) == int(pid0) for pid in pids_seen)
    require(all_same and w.transactionStatus(c) == 0, 'SAME_BACKEND_PID_FAILED')
    obs_plain(rec, 'same_pid_samples_check', 'verified', 'same-backend',
              pid_samples=len(pids_seen), all_same_backend_pid=all_same, final_tx_status=0)
    rec.end()
    return rec.finish()


def case_normal_positive(env, ctx):
    rec = CaseRec(env, 'normal-positive')
    drv = env.make_driver(audit=True)

    rec.begin('direct_full_publish')
    h_d = env.provision(env.next_n(), ctx['blood_direct'], ctx['aff_payload'], False, 'k19pd')
    b0 = snap(env, h_d['run'])
    results2 = drive_to_p4_collect(drv, h_d)
    draft_d = verify_draft_object(env, h_d, results2)
    pt4, st4, op4, _ = drv.claim_and_run(h_d, 4)
    require(op4['op'] == 'publish' and st4 == b'', f'DIRECT_POS_P4:{op4}:{st4.hex()}')
    pub_d = drv.publish_and_verify(h_d, pt4, st4)
    ans_d = read_published_exact(env, h_d, h_d['viewer_base'][6], Path(h_d['viewer_base'][7]), True)
    require(ans_d == draft_d, 'DIRECT_POSITIVE_READBACK_NOT_DRAFT')
    read_published_exact(env, h_d, ctx['outsider_login'], ctx['outsider_pw_file'], False)
    run_budget_check(env, h_d['run'])
    a1 = snap(env, h_d['run'])
    obs_diff(rec, 'direct_normal_publish', b0, a1, 'accepted', 'published',
             publish_point=pub_d['publish_point'], entries=pub_d['entries'], sealed=True,
             readback_equals_draft=True)
    rec.end()

    rec.begin('review_full_affirmative_publish')
    h_r = env.provision(env.next_n(), ctx['blood_review'], ctx['aff_payload'], False, 'k19pr')
    b1 = snap(env, h_r['run'])
    results2r = drive_to_p4_collect(drv, h_r)
    draft_r = verify_draft_object(env, h_r, results2r)
    pt4r, st4r, op4r, _ = drv.claim_and_run(h_r, 4)
    require(op4r == {'op': 'ask', 'arg': 'review-only'} and st4r == b'\x01', 'POS_REVIEW_P4_OP')
    drv.accept(h_r, pt4r, st4r, key_ok(f"{h_r['kbase']}a4"))
    verdict, _ = drv.run_review_effect(h_r)
    require(verdict == 2, 'POS_REVIEW_VERDICT:' + str(verdict))
    pt5, st5, op5, proj5 = drv.claim_and_run(h_r, 5)
    require(op5['op'] == 'publish' and st5 == b'' and proj5['state'] == [1], 'POS_P5_CLAIM')
    pub_r = drv.publish_and_verify(h_r, pt5, st5)
    ans_r = read_published_exact(env, h_r, h_r['viewer_base'][6], Path(h_r['viewer_base'][7]), True)
    require(ans_r == draft_r, 'REVIEW_POSITIVE_READBACK_NOT_DRAFT')
    read_published_exact(env, h_r, ctx['outsider_login'], ctx['outsider_pw_file'], False)
    run_budget_check(env, h_r['run'])
    a2 = snap(env, h_r['run'])
    obs_diff(rec, 'review_normal_publish_after_verdict', b1, a2, 'accepted', 'published-after-review',
             publish_point=pub_r['publish_point'], review_verdict=2, entries=pub_r['entries'], sealed=True)
    rec.end()
    return rec.finish()


# ---------------------------------------------------------------------------
# Round child (runs under sandbox-exec offline profile, owns one private PG cluster)
# ---------------------------------------------------------------------------

def finish_zero_draft_after_pg_stop(rec, drafts, log_path):
    log_bytes = Path(log_path).read_bytes()
    require(len(log_bytes) > 0, 'POSTGRES_LOG_EMPTY_OR_MISSING')
    for dr in drafts:
        require(dr not in log_bytes, 'DRAFT_BYTES_IN_POSTGRES_LOG')
        require(dr.hex().encode('ascii') not in log_bytes, 'DRAFT_HEX_IN_POSTGRES_LOG')
    require(b'K17 private candidate' not in log_bytes, 'DRAFT_MARKER_IN_POSTGRES_LOG')
    rec.begin('postgres_log_no_draft_bytes')
    obs_plain(rec, 'postgres_log_clean_after_stop', 'verified', 'no-draft-in-log',
              log_bytes_present=True, drafts_checked=len(drafts), hex_form_checked=True, marker_checked=True)
    rec.end()
    return rec.finish()


def run_round_child(round_root: Path, args_dict, built: Path):
    import traceback

    round_root = Path(round_root).resolve()
    built = Path(built).resolve()
    tim = round_root / 'timedout'

    def _sig(signum, _frame):
        tim.write_text('SIGTERM\n')
        raise OSError('ROUND_CHILD_SIGTERM')

    signal.signal(signal.SIGTERM, _sig)

    allowed = round_root / 'wit-allowed'
    allowed.mkdir(mode=0o700)
    denied = round_root.with_name(round_root.name + '-denied')
    denied.mkdir(mode=0o700, exist_ok=False)
    offline = k11.witness(allowed, denied)
    require(offline == {'inet_denials': 8, 'private_unix': True, 'outside_unix_denied': True},
            'OFFLINE_WITNESS:' + str(offline))

    ns = ns_from_dict(args_dict)
    engine_lock = json.loads((ROOT / 'v30/contracts/runner/engine.lock.json').read_bytes())
    require(sha_file(ns.rustc) == engine_lock['rustc_sha256'], 'HOST_RUSTC_PIN_DRIFT')
    b_direct_p = ns.policy_delivery / 'direct.wasm'
    b_review_p = ns.policy_delivery / 'review.wasm'
    require(sha_file(b_direct_p) == engine_lock['artifact_sha256']['direct'], 'BLOOD_DIRECT_DRIFT')
    require(sha_file(b_review_p) == engine_lock['artifact_sha256']['review'], 'BLOOD_REVIEW_DRIFT')

    leaves, built_fp_before = verify_built(built, ns)
    bundle = ns.pgembed_source / 'src/pgembed/pginstall'
    require(bundle.is_dir(), 'BUNDLE_DIR_MISSING')

    pg_dir = round_root / 'pg'
    pg_dir.mkdir(mode=0o700)
    cm = k11.cluster(pg_dir, bundle, ns.native_install)
    env = pgmod.RoundEnv(round_root, bundle, leaves, built)
    env.setup(cm)
    env.pg_data_dir = pg_dir / 'data'

    sysid = env.db.scalar(env.obs, 'SELECT system_identifier::text FROM pg_control_system()')
    extra_dbs = []
    results_list = []
    budget_summary = None
    env_closed = False
    ctx = None
    try:
        # Extra logins (one per cluster): recovery group + unbound readonly outsider
        rec_login = 'k19rec'
        rec_pw = env.db.create_login(env.admin, rec_login, k11.GROUPS['recovery'])
        outsider_login = 'k19out'
        outsider_pw = env.db.create_login(env.admin, outsider_login, k11.GROUPS['readonly'])
        k12.file_exclusive(env.root / (rec_login + '.pw'), rec_pw.encode())
        k12.file_exclusive(env.root / (outsider_login + '.pw'), outsider_pw.encode())
        require((env.root / (outsider_login + '.pw')).is_file(), 'OUTSIDER_PW_FILE')

        cmd_w = new_probe_db(env)
        cmd_conn = cmd_w.connect('postgres', env.accounts['command'][0], env.accounts['command'][1])
        extra_dbs.append(cmd_w)
        viewer_w = new_probe_db(env)
        viewer_conn = viewer_w.connect('postgres', env.accounts['readonly'][0], env.accounts['readonly'][1])
        extra_dbs.append(viewer_w)
        outsider_w = new_probe_db(env)
        outsider_conn = outsider_w.connect('postgres', outsider_login, outsider_pw)
        extra_dbs.append(outsider_w)
        holder_w = new_probe_db(env)
        holder_c = holder_w.connect('postgres', 'k11_install', env.secret)
        extra_dbs.append(holder_w)
        for c in (cmd_conn, viewer_conn, outsider_conn, holder_c):
            require(c is not None, 'EXTRA_LOGIN_CONNECT_FAILED')

        aff_payload, aff_seed, den_payload, den_seed = pgmod.select_payloads()
        require(aff_seed % 4 != 2 and den_seed % 4 == 2, 'PAYLOAD_MOD4')

        ctx = {
            'blood_direct': b_direct_p.read_bytes(), 'blood_review': b_review_p.read_bytes(),
            'aff_payload': aff_payload, 'den_payload': den_payload,
            'exec_pw': env.accounts['execution'][1],
            'cmd_conn': cmd_conn, 'viewer_conn': viewer_conn, 'outsider_conn': outsider_conn,
            'outsider_login': outsider_login, 'outsider_pw_file': env.root / (outsider_login + '.pw'),
            'rec_login': rec_login, 'rec_pw': rec_pw,
            'holder_w': holder_w, 'holder_c': holder_c, 'extra_dbs': extra_dbs,
            'draft_runs': {}, 'pg_log_path': pg_dir / 'postgres.log',
        }

        case_dir = round_root / 'cases'
        case_dir.mkdir(mode=0o700)

        plan = [
            ('same-key-replay', case_01_same_key_replay),
            ('same-key-diff-content', case_02_same_key_diff_content),
            ('two-worker-point-race', case_03_two_worker_point_race),
            ('out-of-order-tools', case_04_out_of_order_tools),
            ('batch-budget', case_05_batch_budget),
            ('forced-review-publish', case_06_forced_review_publish),
            ('review-denied', case_07_review_denied),
            ('cross-process-state', case_08_cross_process_state),
            ('protected-surface', case_10_protected_surface),
            ('fact-append-rollback', case_11_fact_append_rollback),
            ('same-backend-rollback-continue', case_12_same_backend_rollback_continue),
            ('normal-positive', case_normal_positive),
        ]
        for expected_id, fn in plan:
            out = fn(env, ctx)
            cid = out['case_id']
            require(cid == expected_id, f'CASE_ID_MISMATCH:{cid}:expected={expected_id}')
            results_list.append(out)
            # Private per-case summary (deterministic content only; no UUID/PID/draft bytes)
            write_exclusive_json(case_dir / f'{cid}.json', out, mode=0o600)

        # Zero-draft case: runs 4 subcases now, 5th (postgres.log) after clean PG shutdown.
        z_out = case_09_zero_draft(env, ctx)
        require(z_out is None, 'CASE09_DEFER_PROTOCOL')

        # Full-cluster budget identity sweep while PG still up and all product conns idle.
        require(ctx_conn_idle(env), 'ENV_CONNECTIONS_NOT_IDLE_BEFORE_BUDGET_SWEEP')
        extra_probe_conns = sum(len(w.connections) for w in extra_dbs)
        require(all(w.transactionStatus(c) == 0 for w in extra_dbs for c in w.connections),
                'EXTRA_PROBE_CONNECTIONS_NOT_IDLE_BEFORE_SWEEP')
        budget_summary = all_budget_runs_check(env)
        budget_summary['extra_probe_connections_idle_checked'] = extra_probe_conns
        require(budget_summary['budget_checked_runs'] >= 20, 'BUDGET_COVERAGE_TOO_SMALL:' + str(budget_summary))

        # Collect all run/session ids for leak self-audit (never written into result.json)
        run_uuids = [r[0] for r in env.db.sql(env.obs, f'SELECT run_id::text FROM {SCHEMA}.runs ORDER BY 1')]
        sess_uuids = [r[0] for r in env.db.sql(env.obs, f'SELECT session_id::text FROM {SCHEMA}.sessions ORDER BY 1')]

        # Close extra probe DBs before stopping cluster, then close cluster cleanly.
        for w in extra_dbs:
            try:
                w.close_all()
            except Exception:
                pass
        extra_dbs.clear()
        env.close_cm()
        env_closed = True

        # Now postgres.log is closed and flushed: finish zero-draft 5th subcase.
        z_rec, drafts, log_path = ctx['pending_zero_draft_log']
        z_finished = finish_zero_draft_after_pg_stop(z_rec, drafts, log_path)
        require(z_finished['case_id'] == 'zero-draft', 'CASE09_FINISHED_ID')
        results_list.append(z_finished)
        write_exclusive_json(case_dir / 'zero-draft.json', z_finished, mode=0o600)

        # Verify 12 mandatory cases exact coverage + normal-positive
        by_id = {c['case_id']: c for c in results_list}
        require(len(results_list) == len(by_id), 'DUPLICATE_CASE_RESULT')
        require(set(REQUIRED_NEGATIVES) <= set(by_id), 'REQUIRED_12_NOT_ALL_PRESENT:' + str(sorted(set(REQUIRED_NEGATIVES) - set(by_id))))
        for cid in REQUIRED_NEGATIVES + ('normal-positive',):
            entry = by_id[cid]
            require(entry['passed'] is True and entry['observed_subcase_count'] == len(REQUIRED_SUBCASES[cid])
                    and entry['observation_count'] > 0, 'CASE_EMPTY_OR_INCOMPLETE:' + cid)
            sub_seen = {o['subcase'] for o in entry['observations']}
            require(set(REQUIRED_SUBCASES[cid]) <= sub_seen, 'SUBCASE_WITHOUT_OBSERVATION:' + cid)

        # Anti-impersonation: not_run items never overlap executed case/subcase labels
        executed_labels = set(REQUIRED_NEGATIVES) | {'normal-positive'}
        for c in results_list:
            executed_labels |= set(c['required_subcases'])
        require(not (set(NOT_RUN) & executed_labels), 'NOT_RUN_MASQUERADING_AS_EXECUTED')

        # Verify test code unchanged during round and built fingerprint unchanged
        tc_now = test_code_digests()
        _l2, built_fp_after = verify_built(built, ns)
        require(built_fp_after == built_fp_before, 'BUILT_FINGERPRINT_CHANGED_DURING_ROUND')

        ordered_cases = sorted(results_list, key=lambda c: c['case_id'])
        result = {
            'status': 'pass',
            'schema': 'v30-k1-9-round-v1',
            'offline': offline,
            'negative_case_count': len(REQUIRED_NEGATIVES),
            'required_negative_ids': sorted(REQUIRED_NEGATIVES),
            'cases': ordered_cases,
            'budget_summary': budget_summary,
            'not_run': list(NOT_RUN),
            'absent_surfaces': list(ABSENT_SURFACES),
            'test_code_sha256': tc_now,
            'built_fingerprint': built_fp_before,
        }
        raw = (json.dumps(result, sort_keys=True, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')
        # Self-audit: result.json contains no cluster UUIDs and no credential strings
        txt = raw.decode('utf-8')
        for u in run_uuids + sess_uuids:
            require(u not in txt, 'RUN_UUID_IN_RESULT_JSON')
        for pw in (env.accounts['command'][1], env.accounts['execution'][1], env.accounts['evaluation'][1],
                   env.secret, outsider_pw, rec_pw):
            require(str(pw) not in txt, 'PASSWORD_IN_RESULT_JSON')
        with (round_root / 'result.json').open('xb') as f:
            f.write(raw)
        write_exclusive_json(round_root / 'round-identity.json', {
            'system_identifier': sysid,
            'runs_in_cluster': len(run_uuids),
            'run_ids_sha256': sha('\n'.join(sorted(run_uuids)).encode('utf-8')),
        }, mode=0o600)
        return 0
    except BaseException:
        (round_root / 'round-error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        raise
    finally:
        for w in extra_dbs:
            try:
                w.close_all()
            except Exception:
                pass
        if not env_closed:
            try:
                env.close_cm()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# Outer supervisor: preflight on actual scratch volume, 1 offline build, 2 rounds
# ---------------------------------------------------------------------------

def forward_args_dict(args, built_path):
    return {
        'pgembed_source': str(Path(args.pgembed_source).resolve()),
        'native_install': str(Path(args.native_install).resolve()),
        'delivery': str(Path(args.delivery).resolve()),
        'clang': str(Path(args.clang).resolve()),
        'rustc': str(Path(args.rustc).resolve()),
        'deps': str(Path(args.deps).resolve()),
        'wasm_tools': str(Path(args.wasm_tools).resolve()),
        'blood_kit': str(Path(args.blood_kit).resolve()),
        'built': str(Path(built_path).resolve()),
    }


def parse_args(argv):
    home = REAL_HOME
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rounds', type=int, default=2)
    p.add_argument('--rustc', type=Path, default=home / '.rustup/toolchains/1.99.1-aarch64-apple-darwin/bin/rustc')
    p.add_argument('--deps', type=Path,
                   default=home / 'Library/Caches/pg-agent/v30/wasmtime-inputs/wasmtime-52.0.1-78f68bff4b8befc3c/deps')
    p.add_argument('--delivery', '--policy-delivery', dest='delivery', type=Path,
                   default=home / 'Library/Caches/pg-agent/v30/vigoo-inputs/k02-delivery-965224086079fcef')
    p.add_argument('--wasm-tools', type=Path, default=Path('/opt/homebrew/bin/wasm-tools'))
    p.add_argument('--pgembed-source', type=Path, default=Path('/Volumes/develop/Projects/pgembed'))
    p.add_argument('--native-install', type=Path,
                   default=home / '.local/share/pg-agent/offline/v30-pgagent-blood-0.1.0-82b1898ebb5c7f86')
    p.add_argument('--blood-kit', type=Path,
                   default=home / '.local/share/pg-agent/offline/v30-vigoo-5c2edd8c3fb591af12fa96e59875c5dc6dc8fff5')
    p.add_argument('--clang', type=Path, default=Path('/opt/homebrew/opt/llvm/bin/clang'))
    p.add_argument('--scratch', type=Path, default=DEFAULT_SCRATCH)
    p.add_argument('--child-build', type=Path, help=argparse.SUPPRESS)
    p.add_argument('--child-round', type=Path, help=argparse.SUPPRESS)
    p.add_argument('--child-worker', type=Path, help=argparse.SUPPRESS)
    p.add_argument('--built', type=Path, default=None, help=argparse.SUPPRESS)
    p.add_argument('--args-json', type=Path, help=argparse.SUPPRESS)
    return p.parse_args(argv)


def run_child_build(built: Path, args_dict):
    built = Path(built)
    built.mkdir(mode=0o700, parents=False, exist_ok=False)
    ns = ns_from_dict(args_dict)
    k17.build(ns, built)
    _leaves, fp = verify_built(built, ns)
    write_exclusive_json(built / 'k19-build-fingerprint.json', {'fingerprint': fp}, mode=0o600)
    return 0


def supervisor_main(args):
    require(args.rounds == 2, 'OFFICIAL_GATE_REQUIRES_TWO_ROUNDS')
    scratch = Path(args.scratch)
    require(scratch.is_absolute(), 'SCRATCH_NOT_ABSOLUTE')
    scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(scratch, 0o700)
    scratch = scratch.resolve(strict=True)
    st = scratch.stat()
    require(st.st_uid == os.getuid() and (st.st_mode & 0o077) == 0, 'SCRATCH_MODE_OR_OWNER')
    require(scratch.is_relative_to(Path('/Volumes/develop/temp/pg-agent')), 'SCRATCH_MUST_BE_ON_DEVELOP_VOLUME')

    # Capacity preflight per v30/AGENTS.md section 2.1: judge on actual landing volume.
    vol_free = shutil.disk_usage(str(scratch)).free
    need_bytes = (PEAK_GIB + RESERVE_GIB) * GIB
    require(vol_free >= need_bytes, f'DEVELOP_VOLUME_PREFLIGHT_FAILED:free={vol_free}')
    repo_free_before = shutil.disk_usage(str(ROOT)).free

    run_base = Path(tempfile.mkdtemp(prefix='k1.9-gate-', dir=str(scratch))).resolve()
    os.chmod(run_base, 0o700)

    clang_dir = Path(args.clang).resolve().parent
    wasm_dir = Path(args.wasm_tools).resolve().parent
    path_dirs = (clang_dir, wasm_dir)

    built = run_base / 'built'
    b_args = forward_args_dict(args, built)
    b_args_path = run_base / 'build-args.json'
    write_exclusive_json(b_args_path, b_args, mode=0o600)
    built_argv = ['/usr/bin/sandbox-exec', '-p', '(version 1) (allow default) (deny network*)',
                  sys.executable, '-B', str(Path(__file__).resolve()),
                  '--child-build', str(built), '--args-json', str(b_args_path)]
    rc, _so, se = run_owned_child(built_argv, run_base, 1500, path_dirs)
    require(rc == 0 and (built / 'k19-build-fingerprint.json').is_file(),
            'BUILD_CHILD_FAILED:' + se.decode('utf-8', 'replace')[-500:])
    built_fp = json.loads((built / 'k19-build-fingerprint.json').read_text())['fingerprint']
    expected_tc = test_code_digests()

    round_dirs = []
    data_list = []
    identities = []
    for r in (1, 2):
        require(test_code_digests() == expected_tc, 'TEST_CODE_CHANGED_BEFORE_ROUND')
        round_root = run_base / f'round-{r}'
        round_root.mkdir(mode=0o700)
        args_dict = forward_args_dict(args, built)
        args_file = round_root / 'args.json'
        write_exclusive_json(args_file, args_dict, mode=0o600)
        profile = round_root / 'offline.sb'
        with profile.open('x', encoding='utf-8') as f:
            f.write(k11.offline_profile(round_root))
        child_argv = [str(k11.SANDBOX), '-f', str(profile), sys.executable, '-B',
                      str(Path(__file__).resolve()), '--child-round', str(round_root),
                      '--args-json', str(args_file), '--built', str(built)]
        rc, _so, se = run_owned_child(child_argv, round_root, 2400, path_dirs)
        result_file = round_root / 'result.json'
        require(rc == 0 and result_file.is_file(),
                f'ROUND_{r}_FAILED:rc={rc}:' + se.decode('utf-8', 'replace')[-900:])
        data = json.loads(result_file.read_text())
        require(data.get('status') == 'pass', f'ROUND_{r}_STATUS')
        require(data.get('test_code_sha256') == expected_tc, f'TEST_CODE_HASH_MISMATCH_ROUND:{r}')
        require(data.get('built_fingerprint') == built_fp, f'BUILT_FP_MISMATCH_ROUND:{r}')
        ident = json.loads((round_root / 'round-identity.json').read_text())
        round_dirs.append(round_root)
        data_list.append(data)
        identities.append(ident)

    require(test_code_digests() == expected_tc, 'TEST_CODE_CHANGED_DURING_GATE')
    ns = ns_from_dict(forward_args_dict(args, built))
    _l, fp_final = verify_built(built, ns)
    require(fp_final == built_fp, 'BUILT_DRIFT_AFTER_ROUNDS')

    raw1 = (round_dirs[0] / 'result.json').read_bytes()
    raw2 = (round_dirs[1] / 'result.json').read_bytes()
    require(raw1 == raw2, 'ROUNDS_RESULT_JSON_NOT_BYTE_IDENTICAL')
    require(identities[0]['system_identifier'] != identities[1]['system_identifier'], 'CLUSTERS_NOT_DISTINCT_SYSTEM_ID')
    require(identities[0]['run_ids_sha256'] != identities[1]['run_ids_sha256'], 'RUN_UUIDS_REUSED_ACROSS_CLUSTERS')

    repo_free_after = shutil.disk_usage(str(ROOT)).free
    base = data_list[0]
    by_case = {c['case_id']: c for c in base['cases']}
    case_brief = {}
    for cid in sorted(REQUIRED_NEGATIVES) + ['normal-positive']:
        c = by_case[cid]
        case_brief[cid] = {'subcases': c['observed_subcase_count'],
                           'required_subcases': len(REQUIRED_SUBCASES[cid]),
                           'observations': c['observation_count']}

    return {
        'status': 'pass',
        'schema': 'v30-k1-9-negatives-v1',
        'rounds': 2,
        'rounds_identical': True,
        'rounds_result_byte_identical': True,
        'rounds_result_sha256': sha(raw1),
        'result_json_bytes': len(raw1),
        'negative_cases': len(REQUIRED_NEGATIVES),
        'case_ids': sorted(REQUIRED_NEGATIVES),
        'case_brief': case_brief,
        'offline': base['offline'],
        'budget_summary': base['budget_summary'],
        'not_run': base['not_run'],
        'absent_surfaces': base['absent_surfaces'],
        'test_code_sha256': base['test_code_sha256'],
        'built_fingerprint': base['built_fingerprint'],
        'capacity_check': {
            'volume': '/Volumes/develop',
            'peak_gib': PEAK_GIB,
            'reserve_gib': RESERVE_GIB,
            'passed_on_actual_volume': True,
            'repo_free_delta_bytes': repo_free_after - repo_free_before,
        },
        'evidence_root': str(run_base),
    }


def main(argv):
    import traceback
    args = parse_args(argv)
    try:
        if args.child_worker is not None:
            return int(worker_child_main(args.child_worker))
        args_dict = json.loads(Path(args.args_json).read_text(encoding='utf-8')) if args.args_json else {}
        if args.child_build is not None:
            return int(run_child_build(args.child_build, args_dict))
        if args.child_round is not None:
            built = Path(args.built).resolve()
            return int(run_round_child(args.child_round, args_dict, built))
        out = supervisor_main(args)
        print(json.dumps(out, sort_keys=True, ensure_ascii=False))
        return 0
    except BaseException as exc:
        err = {
            'status': 'fail',
            'error_type': type(exc).__name__,
            'error': str(exc)[-1800:],
            'trace_tail': traceback.format_exc()[-2400:],
        }
        print(json.dumps(err, sort_keys=True, ensure_ascii=False), file=sys.stderr)
        print(json.dumps({'status': 'fail', 'error': err['error'][:600]}, sort_keys=True, ensure_ascii=False))
        return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
