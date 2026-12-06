#!/usr/bin/env python3
"""Non-authoritative smoke for Lane A gate runner registration/observations."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
from v26.w5.lane_a.gate_runners import register_w5_runners,A_CELL_IDS
from v26.w5.lane_c.registry import CellRunnerRegistry
from v26.w5.lane_c.inventory import CELLS_BY_ID
from v26.w5.lane_c.comparator import compare_cell
from v26.w5.lane_a.narrow import run_narrow

def main(t):
    conns=[]; registration_calls=[]
    def register_conn(conn):
        registration_calls.append(conn)
        if conn not in conns:
            conns.append(conn)
    reg=CellRunnerRegistry(); ctx={'register_connection':register_conn}
    register_w5_runners(reg,ctx)
    expected=tuple(A_CELL_IDS)
    t.check('gate_runner_registration','exactly 14 Lane A cells registered in inventory order',reg.registered_cell_ids()==expected,registered=reg.registered_cell_ids())
    lane_violations=[c for c in reg.registered_cell_ids() if CELLS_BY_ID[c].lane!='A']
    t.check('gate_runner_registration','no cross-lane registration',lane_violations==[],violations=lane_violations)
    results={}; raws={}
    for cell in expected:
        raw=reg.get(cell).runner(ctx)
        raws[cell]=raw
        comp=compare_cell(CELLS_BY_ID[cell],raw)
        results[cell]={'observation_kind':raw.get('observation_kind'),'comparison_status':comp.status,'missing_keys':comp.missing_evidence_keys,'missing_variants':comp.missing_variants,'schema_errors':comp.schema_errors}
    bad={c:r for c,r in results.items() if r['observation_kind']!='observed_pass' or r['comparison_status']!='pass' or r['missing_keys'] or r['missing_variants'] or r['schema_errors']}
    t.check('gate_runner_observations','all Lane A runner observations satisfy Lane C evidence/variant schema',bad=={},bad=bad,results=results)
    forbidden={'status','pass','fail','facts'}
    contract_violations={cell: sorted(forbidden & set(raw)) for cell,raw in raws.items() if forbidden & set(raw)}
    try:
        json.dumps(raws, sort_keys=True)
        serializable=True
    except (TypeError, ValueError):
        serializable=False
    t.check('gate_runner_contract','runner envelopes are JSON serializable observations without status pass fail or facts fields',not contract_violations and serializable,contract_violations=contract_violations,json_serializable=serializable)

    stale_ok=[]
    for cell in ('W5-01a-two-generation-stale','W5-01b-one-generation-stale'):
        ev=raws[cell]['evidence']
        suffix=ev.get('suffix_measurement',{})
        positions=ev.get('positional_suffix_construction',{}).get('positions',[])
        stale_ok.append(
            ev.get('suffix_blocked') is True
            and suffix.get('measured_zero_write') is True
            and suffix.get('outcome') == 'BLOCKED_INVERSE_FAILED'
            and [row.get('seq') for row in positions] == [2,1]
            and ev.get('c_target_preservation',{}).get('current_c_row_unchanged') is True
        )
    t.check('gate_runner_evidence_strength','stale cells use measured seq-DESC positional suffix and independent C pre/post preservation',all(stale_ok),stale_ok=stale_ok)

    positive_ok=[]
    for cell in ('W5-01c-positive-current-owner','W5-02d-positive-exact-reclaim'):
        ev=raws[cell]['evidence']
        atomic=ev.get('atomic_triple_system_columns',{}).get('same_top_level_transaction_measurement',{})
        positive_ok.append(
            ev.get('unrelated_preservation',{}).get('unchanged') is True
            and ev.get('unrelated_preservation',{}).get('outside_observed_domain') is True
            and ev.get('full_target_diff',{}).get('unexpected_write_keys_outside_sql_whitelist') == []
            and ev.get('full_target_diff',{}).get('independent_write_keys_match_sql_whitelist') is True
            and atomic.get('post_commit_visibility_all_four_writes') is True
            and 'claim_limitation' in atomic
        )
    t.check('gate_runner_evidence_strength','positive cells retain independent full target diff unrelated preservation and honest atomic system columns',all(positive_ok),positive_ok=positive_ok)

    ownership_ok=[]
    for cell in ('W5-02a-missing-target','W5-02b-same-id-different-version'):
        audit=raws[cell]['evidence'].get('ownership_failure_audit',{})
        ownership_ok.append(
            audit.get('boundary_no_compensation',{}).get('no_compensation_boundary_observed') is True
            and audit.get('failure_row_exactness',{}).get('exactly_one_failure_row') is True
            and audit.get('failure_row_exactness',{}).get('absent_ok_present_in_result_or_auditor_rows') is False
        )
    partial_details=raws['W5-02c-partial-domain-mismatch']['evidence'].get('target_key_order',[])
    ownership_ok.append(
        len(partial_details) == 2
        and all(row.get('target_key_order_evidence',{}).get('sql_output_present') is True for row in partial_details)
        and all(row.get('target_key_order_evidence',{}).get('sql_matches_independent_probe') is True for row in partial_details)
    )
    t.check('gate_runner_evidence_strength','ownership failures retain independent exact rows no-compensation evidence and no target-order fallback',all(ownership_ok),ownership_ok=ownership_ok)

    retry_ok=[]
    for cell in ('W5-02g-consumed-retry-adopt','W5-02h-identity-mismatch-rejected'):
        retry_ok.append(raws[cell]['evidence'].get('independent_zero_write',{}).get('all_tables_unchanged') is True)
    resume=raws['W5-02i-failed-resume-no-auto-retry']['evidence']
    retry_ok.append(
        len(resume.get('repeated_resume_evidence',[])) == 2
        and all(row.get('measured_blocked_without_retry') is True for row in resume.get('repeated_resume_evidence',[]))
        and resume.get('suffix_measurement',{}).get('measured_zero_write') is True
        and resume.get('suffix_blocked') is True
    )
    t.check('gate_runner_evidence_strength','retry identity and failed-resume zero-write claims use independent before/after auditor measurements',all(retry_ok),retry_ok=retry_ok)

    abort_zero=raws['W5-02f-outer-abort-control']['evidence'].get('zero_residue',{})
    abort_ok=(
        abort_zero.get('zero_new_authoritative_residue') is True
        and 'pre_scenario_fixture_baseline' in abort_zero
        and 'post_abort_independent_auditor' in abort_zero
        and 'compensation_local_projection' in abort_zero.get('post_abort_independent_auditor',{})
        and all('fixture_injected input' in row.get('label','') for row in abort_zero.get('fixture_injected_inputs',{}).values())
    )
    corrupt_rows=raws['W5-02j-corrupt-stop-regression']['evidence'].get('independent_ledger_before_after',[])
    corrupt_ok=len(corrupt_rows) == 3 and all(row.get('no_fill_skip_reorder_observed') is True and 'before' in row and 'after' in row for row in corrupt_rows)
    t.check('gate_runner_evidence_strength','outer abort broad residue baseline and corrupt-stop ledger before/after snapshots are retained',abort_ok and corrupt_ok,abort_ok=abort_ok,corrupt_variants=len(corrupt_rows))

    sweep_observed=len({id(conn) for conn in registration_calls}) < len(registration_calls)
    t.check('gate_runner_connections','Lane B-style final scratch-wide registration sweep is exercised before teardown',sweep_observed,registration_callback_count=len(registration_calls),unique_connection_count=len(conns))
    t.check('gate_runner_connections','all unique registered scratch connections closed before runner return',len(conns) >= 42 and all(c.closed for c in conns),connection_count=len(conns))

if __name__=='__main__': raise SystemExit(run_narrow('test_gate_runners',main))
