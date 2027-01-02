#!/usr/bin/env python3
"""K1.8 C-segment: cross-process restart, no prefix rerun and no resend.

Two cut points are exercised by SIGKILLing a real worker subprocess (never PG):

  cut1  after the first model effect is settled and its receipt read back in a
        separate read-only transaction, before point 2 is claimed (all 4 combos).
  cut2  after point 4 review-only has been accepted and its review effect settled
        and confirmed, while point 5 is open and unclaimed (Review combos). The
        replacement worker receives only locating information and must recover
        state [1] from the frozen snapshot on its own.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess as sp
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / 'contracts/tools'))

from k18_pg import (RunDriver, drive_to_p4, k11, ref, sha256_bytes,
                    select_payloads, require, SCHEMA)  # noqa: E402
from k18_owner_proxy import verify_chain  # noqa: E402


def _atomic_write_json(path: Path, data):
    tmp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(data, sort_keys=True) + '\n', encoding='utf-8')
    os.replace(tmp, path)


def _write_barrier(spec, data, db):
    require(all(db.transactionStatus(c) == 0 for c in db.connections),
            'WORKER_NOT_IDLE_AT_BARRIER')
    _atomic_write_json(Path(spec['barrier_out']), data)
    # Hold all committed state and keep every connection idle; supervisor kills us.
    while True:
        signal.pause()


def _worker_driver(spec):
    db = k11.DB(Path(spec['bundle']), Path(spec['sock']))
    ev = db.connect('postgres', spec['eval_login'], Path(spec['eval_pw']).read_text())
    ex = db.connect('postgres', spec['exec_login'], Path(spec['exec_pw']).read_text())
    require(ev is not None and ex is not None, 'WORKER_CONNECT_FAILED')
    root = Path(spec['workdir'])
    root.mkdir(parents=True, exist_ok=True)
    env_run = k11.pg_boot.dev_env(root) | {
        'PGHOSTADDR': '127.0.0.1', 'PGSERVICE': 'not-admitted', 'TMPDIR': str(root)}
    drv = RunDriver.make(db, ev, ex, spec['normal'], root, env_run, spec['settle'], audit=None)
    return db, drv


def _continue_from_p2(drv, h):
    """Continue a resumed run from p2 through sealed publication by real policy."""
    ops = []
    pt2, st2, op2, _ = drv.claim_and_run(h, 2, None, b'', b'')
    require(pt2.point == 2 and pt2.attempt == 1, 'RESUME_P2_TRY_NOT_FIRST')
    require(op2['op'] == 'run-batch', f'RESUME_P2_OP:{op2}')
    drv.accept(h, pt2, st2, f'{h["kbase"]}r2')
    drv.run_non_answer_effects(h, 2, 2)
    ops.append(op2)

    pt3, st3, op3, _ = drv.claim_and_run(h, 3, {'op': 'ask', 'arg': 'normal'}, b'', b'')
    drv.accept(h, pt3, st3, f'{h["kbase"]}r3')
    drv.run_answer_effect(h)
    ops.append(op3)

    pt4, st4, op4, _ = drv.claim_and_run(h, 4, None, None)
    ops.append(op4)
    if op4['op'] == 'publish':
        drv.publish_and_verify(h, pt4, st4)
        return {'final_point': 4, 'ops': ops, 'route': 'direct'}
    require(op4 == {'op': 'ask', 'arg': 'review-only'} and st4 == b'\x01',
            f'RESUME_P4_OP:{op4}:{st4.hex()}')
    drv.accept(h, pt4, st4, f'{h["kbase"]}r4')
    drv.run_review_effect(h)
    pt5, st5, op5, _ = drv.claim_and_run(h, 5, None, b'', b'\x01')
    require(op5['op'] == 'publish' and st5 == b'', f'RESUME_P5_OP:{op5}')
    drv.publish_and_verify(h, pt5, st5)
    ops.append(op5)
    return {'final_point': 5, 'ops': ops, 'route': 'review'}


def run_worker(spec_path):
    # libpq role connections in this worker must use the unix socket (not TCP).
    # Hostile PGHOSTADDR/PGSERVICE values are kept ONLY in drv.env_run for product
    # binaries, which deliberately scrub PG* and prove they ignore them.
    for key in list(os.environ):
        if key.startswith('PG'):
            del os.environ[key]
    spec = json.loads(Path(spec_path).read_text())
    h = spec['h']
    db, drv = _worker_driver(spec)
    phase = spec['phase']
    try:
        if phase == 'until-cut1':
            pt1, st1, op1, _ = drv.claim_and_run(h, 1, {'op': 'ask', 'arg': 'normal'}, b'', b'')
            drv.accept(h, pt1, st1, f'{h["kbase"]}w1')
            drv.run_non_answer_effects(h, 1, 1)
            _write_barrier(spec, {'phase': phase, 'pid': os.getpid(), 'p1_binding': pt1.binding.hex(),
                                  'p1_op': op1}, db)
        elif phase == 'resume-cut1':
            res = _continue_from_p2(drv, h)
            res['resumed_first_point'] = 2
            _atomic_write_json(Path(spec['done_out']), res)
        elif phase == 'until-cut2':
            drive_to_p4(drv, h)
            pt4, st4, _op4, _ = drv.claim_and_run(h, 4, {'op': 'ask', 'arg': 'review-only'}, b'\x01', b'')
            drv.accept(h, pt4, st4, f'{h["kbase"]}w4')
            drv.run_review_effect(h)
            _write_barrier(spec, {'phase': phase, 'pid': os.getpid(), 'p4_next_state': st4.hex()}, db)
        elif phase == 'resume-cut2':
            # Fresh process, fresh connections: state [1] must come from PG's
            # claimed snapshot, never from anything passed in the spec.
            require('state' not in spec and 'state' not in h, 'SPEC_LEAKS_STATE')
            pt5, st5, op5, proj5 = drv.claim_and_run(h, 5, None, b'', b'\x01')
            require(pt5.attempt == 1 and proj5['state'] == [1], 'CUT2_STATE_NOT_ONE')
            fields = ref.inspect(pt5.frame)
            require(bytes(fields[11]) == sha256_bytes(b'\x01') and bytes(fields[21]) == b'\x01',
                    'CUT2_STATE_DIGEST')
            require(op5['op'] == 'publish' and st5 == b'', f'CUT2_NOT_PUBLISH:{op5}')
            drv.publish_and_verify(h, pt5, st5)
            _atomic_write_json(Path(spec['done_out']),
                               {'resumed_first_point': 5, 'restored_state': proj5['state'],
                                'final_point': 5})
        else:
            raise ValueError('UNKNOWN_WORKER_PHASE:' + str(phase))
    finally:
        db.close_all()
    return 0


def _wait_barrier(proc, barrier: Path, err_file: Path, timeout_s=120):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if barrier.exists():
            return json.loads(barrier.read_text())
        if proc.poll() is not None:
            tail = err_file.read_text(errors='replace')[-600:]
            raise ValueError(f'WORKER_EXITED_BEFORE_BARRIER:rc={proc.returncode}:{tail}')
        time.sleep(0.05)
    raise ValueError('WORKER_BARRIER_TIMEOUT')


def _postmaster_pid(env):
    data_dir = Path(env.pg_data_dir)
    pidfile = data_dir / 'postmaster.pid'
    first = pidfile.read_text().splitlines()[0]
    return int(first)


def _sql_in(keys):
    return ','.join("'" + str(k).replace("'", "''") + "'" for k in keys) if keys else "''"


def _prefix_snapshot(env, run, max_point, max_seq=None, keys=None):
    """Byte-level protected state belonging to already-consumed prefix points."""
    db, obs = env.db, env.obs
    by_point = f"run_id='{run}' AND point_no<={max_point}"
    by_effect = (f"effect_id IN (SELECT effect_id FROM {SCHEMA}.effect "
                 f"WHERE run_id='{run}' AND point_no<={max_point})")
    session_key = f"session_id=(SELECT session_id FROM {SCHEMA}.runs WHERE run_id='{run}')"
    if max_seq is None:
        max_seq = int(db.sql(obs, f"SELECT coalesce(max(fact_seq),0)::text FROM {SCHEMA}.run_fact "
                                 f"WHERE run_id='{run}'")[0][0])
    out = {
        '_max_point': max_point,
        '_max_seq': max_seq,
        'decision': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.decision x WHERE {by_point} ORDER BY point_no"),
        'offer': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.offer x WHERE {by_point} ORDER BY offer_id"),
        'evaluation': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.evaluation x WHERE {by_point} ORDER BY try_no"),
        'accept_once': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.accept_once x WHERE {by_point} ORDER BY point_no"),
        'effect': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.effect x WHERE {by_point} ORDER BY point_no, ordinal"),
        'attempt': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.attempt x WHERE {by_effect} ORDER BY effect_id, attempt_no"),
        'send_authorization': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.send_authorization x WHERE {by_effect} ORDER BY effect_id, attempt_no"),
        'send_outcome': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.send_outcome x WHERE {by_effect} ORDER BY effect_id, attempt_no, outcome_kind"),
        'receipt': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.receipt x WHERE {by_effect} ORDER BY effect_id, attempt_no, outcome_kind"),
        'run_pin': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.run_pin x WHERE run_id='{run}' ORDER BY consumer, requirement"),
        'input_snapshot': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.input_snapshot x WHERE run_id='{run}' ORDER BY consumer, requirement"),
        # Candidate/review rows belong to a prefix point only when their source
        # effect (or review effect) is a prefix-point effect; candidates produced
        # later by P3/P4 are new post-cut facts and must not be counted as prefix.
        'candidate_private': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.candidate_private x "
            f"WHERE x.run_id='{run}' AND x.source_effect IN (SELECT effect_id FROM {SCHEMA}.effect "
            f"WHERE run_id='{run}' AND point_no<={max_point}) ORDER BY source_effect"),
        'candidate_current': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.candidate_current x "
            f"WHERE x.run_id='{run}' AND x.source_effect IN (SELECT effect_id FROM {SCHEMA}.effect "
            f"WHERE run_id='{run}' AND point_no<={max_point}) ORDER BY source_effect"),
        'candidate_review': db.sql(obs, f"SELECT to_jsonb(x)::text FROM {SCHEMA}.candidate_review x "
            f"WHERE x.run_id='{run}' AND x.review_effect IN (SELECT effect_id FROM {SCHEMA}.effect "
            f"WHERE run_id='{run}' AND point_no<={max_point}) ORDER BY review_effect"),
        'run_fact': db.sql(obs, f"SELECT fact_seq::text, encode(private_frame,'hex'), kind FROM {SCHEMA}.run_fact "
                                f"WHERE run_id='{run}' AND fact_seq<={max_seq} ORDER BY fact_seq"),
    }
    # Only command_request rows whose request_key existed at barrier time belong
    # to the immutable prefix; later points write NEW keys (new rows).
    if keys is None:
        keys = [r[0] for r in db.sql(
            obs, f"SELECT request_key FROM {SCHEMA}.command_request WHERE {session_key} ORDER BY request_key")]
    out['_keys'] = list(keys)
    out['command_request'] = db.sql(
        obs, f"SELECT request_key, to_jsonb(x)::text FROM {SCHEMA}.command_request x "
             f"WHERE {session_key} AND request_key IN ({_sql_in(keys)}) ORDER BY request_key")
    return out


def _check_prefix_immutable(env, run, snap):
    now = _prefix_snapshot(env, run, snap['_max_point'], snap['_max_seq'], keys=snap['_keys'])
    diffs = {}
    for k in snap:
        if now[k] == snap[k]:
            continue
        if isinstance(snap[k], list) and isinstance(now[k], list):
            sample = []
            for i in range(max(len(snap[k]), len(now[k]))):
                a = snap[k][i] if i < len(snap[k]) else '<absent>'
                b = now[k][i] if i < len(now[k]) else '<absent>'
                if a != b:
                    sample.append({'idx': i, 'old': str(a)[:260], 'new': str(b)[:260]})
                    if len(sample) >= 2:
                        break
            diffs[k] = {'len_old': len(snap[k]), 'len_new': len(now[k]), 'sample': sample}
        else:
            diffs[k] = {'old': str(snap[k]), 'new': str(now[k])}
    require(not diffs, f'PREFIX_STATE_NOT_BYTE_IDENTICAL:{json.dumps(diffs)[:1800]}')


def _verify_snapshot_process(spec_path):
    """Fresh process entry: recompute binding and run policy on a frozen frame."""
    from k18_pg import run_policy
    spec = json.loads(Path(spec_path).read_text())
    frame = bytes.fromhex(spec['frame_hex'])
    binding = ref.verify(frame, bytes.fromhex(spec['expected_binding_hex'])).binding
    policy_sha = bytes.fromhex(spec['policy_sha_hex'])
    env_run = k11.pg_boot.dev_env(Path(spec['workdir'])) | {
        'PGHOSTADDR': '127.0.0.1', 'PGSERVICE': 'not-admitted', 'TMPDIR': spec['workdir']}
    Path(spec['workdir']).mkdir(parents=True, exist_ok=True)
    offer_id, state, op, _ = run_policy(
        spec['normal'], spec['policy_file'], policy_sha, frame, binding,
        env_run, spec['workdir'])
    return {'binding_hex': binding.hex(), 'offer_id': offer_id,
            'next_state_hex': state.hex(), 'op': op, 'revision': spec['expected_rev']}


def _cross_process_and_continuity(env, h, run, cdir, expected_final):
    db, obs = env.db, env.obs
    rows = db.sql(obs, f"SELECT point_no::text, predecessor_point_no::text, revision::text, "
                       f"encode(binding,'hex'), encode(snapshot_frame,'hex'), accepted_offer::text "
                       f"FROM {SCHEMA}.decision WHERE run_id='{run}' ORDER BY point_no")
    require(len(rows) == expected_final, f'CONTINUITY_POINT_COUNT:{len(rows)}')
    for idx, (pno, pred, rev, bound, frame_hex, offer_s) in enumerate(rows, start=1):
        require(int(pno) == idx and ((pred is None and idx == 1) or (pred is not None and int(pred) == idx - 1)), f'CONTINUITY_POINT_CHAIN:{rows}')
        snap = bytes.fromhex(frame_hex)
        calc_b = sha256_bytes(b'pgagent:v30:point.binding:v1\x00' + snap).hex()
        require(calc_b == bound, f'CONTINUITY_BINDING_NOT_DOMAIN_SHA256:{idx}')
        fields = ref.inspect(snap)
        require(fields[6] == idx and str(fields[7]) == rev, f'CONTINUITY_REVISION_FRAME:{idx}')
    p1 = rows[0]
    psha = bytes.fromhex(h['policy_sha_hex'])
    vspec = {
        'frame_hex': p1[4], 'expected_binding_hex': p1[3], 'policy_sha_hex': h['policy_sha_hex'],
        'policy_file': str(Path(h['profiles']) / psha.hex()), 'normal': str(env.normal),
        'workdir': str(cdir / 'vsnap-work'), 'expected_offer': int(offer_s),
        'expected_rev': int(p1[2]),
    }
    vp = cdir / 'verify_snap.json'
    vp.write_text(json.dumps(vspec), encoding='utf-8')
    proc = sp.run([sys.executable, '-B', str(Path(__file__).resolve()), '--verify-snapshot', str(vp)],
                  capture_output=True, cwd=str(cdir), env=env.env_run, timeout=60)
    require(proc.returncode == 0, f'VERIFY_SNAPSHOT_PROC:{proc.stderr.decode("utf-8","replace")[-400:]}')
    got = json.loads(proc.stdout.decode('utf-8'))
    require(got['binding_hex'] == p1[3] and got['offer_id'] == int(p1[5]), 'CROSS_PROCESS_BINDING_DIFF')
    return {'point_count': len(rows), 'chain_continuous': True,
            'cross_process_binding_identical': True, 'all_bindings_verified': True}


def run_c_segment(env, artifacts):
    aff_payload, aff_seed, _den_p, _den_s = select_payloads()
    require(aff_seed % 4 != 2, 'C_PAYLOAD_NOT_AFFIRMATIVE')
    results = {}

    scenarios = [
        ('cut1', 'blood', 'direct'),
        ('cut1', 'rust', 'direct'),
        ('cut1', 'blood', 'review'),
        ('cut1', 'rust', 'review'),
        ('cut2', 'blood', 'review'),
        ('cut2', 'rust', 'review'),
    ]
    pm_before = _postmaster_pid(env)
    for idx, (cut, kind, mode) in enumerate(scenarios, start=1):
        name = f'{cut}:{kind}:{mode}'
        cdir = env.root / f'cseg-{idx}'
        cdir.mkdir(mode=0o700)
        log_path, chain_path = cdir / 'proxy.jsonl', cdir / 'proxy.chain'
        h = env.provision(env.next_n(), artifacts[(kind, mode)], aff_payload, False, f'c{idx}')
        h['proxy_env'] = {
            'K18_PROXY_LOG': str(log_path),
            'K18_PROXY_CHAIN': str(chain_path),
            'K18_REAL_SENDER': str(env.sender),
        }
        run = h['run']
        max_point = 1 if cut == 'cut1' else 4
        next_pno = max_point + 1

        spec1 = {
            'phase': 'until-cut1' if cut == 'cut1' else 'until-cut2',
            'bundle': str(env.bundle), 'sock': str(env.db.sock),
            'normal': str(env.normal), 'settle': str(env.settle),
            'eval_login': env.accounts['evaluation'][0],
            'eval_pw': str(env.root / (env.accounts['evaluation'][0] + '.pw')),
            'exec_login': env.accounts['execution'][0],
            'exec_pw': str(env.root / (env.accounts['execution'][0] + '.pw')),
            'workdir': str(cdir / 'w1work'),
            'h': h, 'barrier_out': str(cdir / 'barrier.json'),
            'done_out': str(cdir / 'done1.json'),
        }
        s1p = cdir / 'spec1.json'
        s1p.write_text(json.dumps(spec1), encoding='utf-8')
        out1 = (cdir / 'w1.out').open('wb')
        err1 = (cdir / 'w1.err').open('wb')
        proc1 = sp.Popen([sys.executable, '-B', str(Path(__file__).resolve()), '--worker', str(s1p)],
                         env=env.env_run, cwd=str(cdir), stdout=out1, stderr=err1, stdin=sp.DEVNULL)
        proc2 = None
        out2 = err2 = None
        try:
            barrier = _wait_barrier(proc1, Path(spec1['barrier_out']), cdir / 'w1.err')
            require(barrier['pid'] == proc1.pid, 'BARRIER_PID_MISMATCH')
            db, obs = env.db, env.obs
            stage_row = db.sql(obs, f"SELECT stage, encode(state_frame,'hex') FROM {SCHEMA}.runs "
                                    f"WHERE run_id='{run}'")[0]
            require(stage_row[0] == 'deciding', f'C_BARRIER_STAGE:{stage_row}')
            nxt = db.sql(obs, f"SELECT status, snapshot_frame IS NULL, "
                              f"(SELECT count(*)::text FROM {SCHEMA}.evaluation e "
                              f"  WHERE e.run_id=d.run_id AND e.point_no=d.point_no) "
                              f"FROM {SCHEMA}.decision d WHERE run_id='{run}' AND point_no={next_pno}")[0]
            require(nxt[0] == 'open' and nxt[1] == 't' and nxt[2] == '0', f'C_NEXT_NOT_UNCLAIMED:{nxt}')
            if cut == 'cut2':
                require(stage_row[1] == '01', f'C_CUT2_STATE_NOT_ONE:{stage_row}')
                require(db.sql(obs, f"SELECT count(*)::text FROM {SCHEMA}.k17_qualifying_review('{run}')")
                        == [['1']], 'C_CUT2_NO_QUALIFIED_REVIEW')
                verdict = db.sql(obs, f"SELECT get_byte(o.evidence_bytes,117)::text FROM {SCHEMA}.send_outcome o "
                                      f"JOIN {SCHEMA}.effect e USING (effect_id) "
                                      f"WHERE e.run_id='{run}' AND e.point_no=4")
                require(verdict == [['2']], f'C_CUT2_VERDICT_NOT_TWO:{verdict}')

            snap_before = _prefix_snapshot(env, run, max_point)
            prefix_eids_before = sorted(r[0] for r in db.sql(
                obs, f"SELECT effect_id::text FROM {SCHEMA}.effect "
                     f"WHERE run_id='{run}' AND point_no<={max_point}"))
            eval_before = db.sql(obs, f"SELECT point_no::text, try_no::text FROM {SCHEMA}.evaluation "
                                      f"WHERE run_id='{run}' AND point_no<={max_point} ORDER BY point_no, try_no")
            entries_pre = verify_chain(str(log_path), str(chain_path))
            lines_at_kill = len(entries_pre)
            require({e['worker_pid'] for e in entries_pre} == {proc1.pid},
                    'PROXY_UNEXPECTED_WORKER_PID_AT_BARRIER')

            os.kill(proc1.pid, signal.SIGKILL)
            rc1 = proc1.wait(timeout=20)
            out1.close()
            err1.close()
            out1 = err1 = None
            require(rc1 == -signal.SIGKILL, f'WORKER1_NOT_SIGKILLED:{rc1}')
            require(_postmaster_pid(env) == pm_before, 'POSTMASTER_DIED_ON_KILL')
            _check_prefix_immutable(env, run, snap_before)

            spec2 = dict(spec1)
            spec2.update({'phase': 'resume-cut1' if cut == 'cut1' else 'resume-cut2',
                          'workdir': str(cdir / 'w2work'), 'done_out': str(cdir / 'done2.json')})
            s2p = cdir / 'spec2.json'
            s2p.write_text(json.dumps(spec2), encoding='utf-8')
            out2, err2 = (cdir / 'w2.out').open('wb'), (cdir / 'w2.err').open('wb')
            proc2 = sp.Popen([sys.executable, '-B', str(Path(__file__).resolve()), '--worker', str(s2p)],
                             env=env.env_run, cwd=str(cdir), stdout=out2, stderr=err2, stdin=sp.DEVNULL)
            rc2 = proc2.wait(timeout=300)
            out2.close()
            err2.close()
            out2 = err2 = None
            if rc2 != 0:
                tail = (cdir / 'w2.err').read_text(errors='replace')[-800:]
                raise ValueError(f'WORKER2_FAILED:{name}:rc={rc2}:{tail}')
            require(proc2.pid != proc1.pid, 'WORKER2_SAME_PID')
            done2 = json.loads(Path(spec2['done_out']).read_text())

            require(_postmaster_pid(env) == pm_before, 'POSTMASTER_RESTARTED')
            # Card K1.8 counterexample "rerun from round one": after restart, asking
            # to claim point 1 again must be refused with POINT_NOT_OPEN and write
            # nothing at all (prefix snapshot and command_request keys unchanged).
            before_rerun = _prefix_snapshot(env, run, max_point)
            rerun_rows = env.db.sql(env.ev,
                f"SELECT status,code,encode(result_frame,'hex') FROM "
                f"{SCHEMA}.claim_decision_v1('{run}',1,'postRestartRerun1')")
            require(rerun_rows == [['rejected', 'POINT_NOT_OPEN', None]],
                    f'POST_RESTART_RERUN_P1_NOT_REFUSED:{rerun_rows}')
            after_rerun = _prefix_snapshot(env, run, max_point)
            require(before_rerun == after_rerun, 'POST_RESTART_RERUN_WROTE_STATE')
            _check_prefix_immutable(env, run, snap_before)
            eval_after = db.sql(obs, f"SELECT point_no::text, try_no::text FROM {SCHEMA}.evaluation "
                                     f"WHERE run_id='{run}' AND point_no<={max_point} ORDER BY point_no, try_no")
            require(eval_after == eval_before, f'PREFIX_EVAL_CHANGED:{eval_before}:{eval_after}')
            effect_ids_after = sorted(r[0] for r in db.sql(
                obs, f"SELECT effect_id::text FROM {SCHEMA}.effect "
                     f"WHERE run_id='{run}' AND point_no<={max_point}"))
            require(effect_ids_after == prefix_eids_before, 'PREFIX_EFFECT_IDS_CHANGED')

            entries_all = verify_chain(str(log_path), str(chain_path))
            require(entries_all[:lines_at_kill] == entries_pre, 'PROXY_PREFIX_LINES_REWRITTEN')
            pids_seen = {e['worker_pid'] for e in entries_all}
            require(pids_seen == {proc1.pid, proc2.pid}, f'PROXY_THIRD_PARTY_WORKER:{pids_seen}')

            pre_eids, post_eids = [], []
            for e in entries_all:
                rep = e.get('report')
                items = rep.get('results') if isinstance(rep, dict) else None
                if items:
                    bucket = pre_eids if e['seq'] < lines_at_kill else post_eids
                    for o in items:
                        bucket.append(o['effect'])
            w2_entries = [e for e in entries_all if e['worker_pid'] == proc2.pid]
            require(w2_entries, 'WORKER2_NEVER_INVOKED_PROXY')
            require(set(prefix_eids_before).issubset(set(pre_eids)), 'PREFIX_EFFECT_NEVER_SENT_BY_WORKER1')
            require(not (set(post_eids) & set(prefix_eids_before)), 'PREFIX_EFFECT_RESENT_BY_WORKER2')
            all_sent = pre_eids + post_eids
            require(len(all_sent) == len(set(all_sent)), 'DUPLICATE_EFFECT_EXECUTION')

            if cut == 'cut1':
                require(post_eids, 'WORKER2_SENT_NO_POST_CUT_EFFECTS')
                unique_post = sorted(set(post_eids))
                pts_post = [int(r[0]) for r in db.sql(
                    obs, f"SELECT point_no::text FROM {SCHEMA}.effect "
                         f"WHERE effect_id IN ({_sql_in(unique_post)})")]
                require(len(pts_post) == len(unique_post) and all(p > max_point for p in pts_post),
                        f'WORKER2_EXECUTED_PREFIX_POINT:{pts_post}')
            else:
                # After P4 review settled, only internal Publish remains: zero
                # external effects may be sent, and check-publish-5 must have run.
                require(post_eids == [], f'CUT2_SENT_EXTERNAL_EFFECTS:{post_eids}')
                modes_w2 = {str(e.get('mode')) for e in w2_entries}
                require('check-publish-5' in modes_w2, f'CUT2_NO_PUBLISH_CHECK:{modes_w2}')

            final = db.sql(obs, f"SELECT stage, encode(state_frame,'hex'), "
                                f"(SELECT count(*)::text FROM {SCHEMA}.entry WHERE run_id='{run}') "
                                f"FROM {SCHEMA}.runs WHERE run_id='{run}'")[0]
            require(final == ['succeeded', '', '2'], f'C_FINAL_NOT_PUBLISHED:{final}')
            require(done2['resumed_first_point'] == next_pno, 'WRONG_FIRST_RESUMED_POINT')

            continuity = _cross_process_and_continuity(env, h, run, cdir, done2['final_point'])
            results[name] = {
                'cut': cut, 'kind': kind, 'mode': mode,
                'continuity': continuity,
                'worker_sigkilled': True, 'worker_pids_distinct': True,
                'postmaster_pid_unchanged': True,
                'first_resumed_point': done2['resumed_first_point'],
                'restored_state': done2.get('restored_state', []),
                'prefix_rows_byte_identical': True, 'prefix_eval_unchanged': True,
                'proxy_chain_valid': True, 'proxy_only_two_workers': True,
                'no_prefix_effect_resent': True, 'no_duplicate_effect_execution': True,
                'published_after_restart': True, 'final_point': done2['final_point'],
            }
        finally:
            for f in (out1, err1, out2, err2):
                if f is not None and not f.closed:
                    f.close()
            for p in (proc1, proc2):
                if p is not None and p.poll() is None:
                    os.kill(p.pid, signal.SIGKILL)
                    p.wait(timeout=15)
    return {'postmaster_survived_all': True, 'scenarios': results}


if __name__ == '__main__':
    if '--verify-snapshot' in sys.argv:
        vp = sys.argv[sys.argv.index('--verify-snapshot') + 1]
        print(json.dumps(_verify_snapshot_process(vp), sort_keys=True))
        sys.exit(0)
    if '--worker' in sys.argv:
        spec_path = sys.argv[sys.argv.index('--worker') + 1]
        try:
            sys.exit(run_worker(spec_path))
        except Exception as exc:
            import traceback
            traceback.print_exc()
            print(f'WORKER_FAIL {type(exc).__name__}: {exc}', file=sys.stderr, flush=True)
            sys.exit(1)
