"""Independent A2 family entry: Rust codecs/types, complete frozen corpus.

No PG fixture. Uses a new verified cache/home/target and real OS network guard.
This does not claim A3/A4/B/C behavior or complete M1 acceptance.
"""
import argparse
from copy import deepcopy
from unittest.mock import patch
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from v25.harness.common import EvidenceStore, Unverified, sha256, ContractError, canonical
from v25.harness.m1_a1_identity import require, validate_workspace as validate_a1
from v25.harness.m1_a2_identity import validate_workspace as validate_a2, A2Inputs, python_input_identity, RUST_FILES
from v25.harness.m1_a2_build import A2Build, stable_reason
from v25.harness.m1_a2_contracts import (Cases, prepare, compare, matches, oracle, OracleFailure,
    registry_codec_cases, registry_projections, review_boundaries, snapshot_expectation)


def controls(builder):
    # All mutations are on a disposable private source copy, never the sealed
    # build workspace or the user's tree. A1 retains its historical exact set.
    root = builder.store.path / 'closure-controls'
    shutil.copytree(builder.crate, root)
    validate_a2(root, builder.recipe)
    try:
        validate_a1(root, builder.recipe)
    except Exception as error:
        require(str(error) == 'a1_workspace_file_set', 'a2_a1_wrong_rejection')
    else:
        raise AssertionError('A1 accepted A2 files')
    extra = root / 'crates/pump/src/undeclared.rs'
    extra.write_text('// negative control\n')
    try:
        validate_a2(root, builder.recipe)
    except Exception as error:
        require(str(error) == 'a2_workspace_file_set', 'a2_workspace_wrong_rejection')
    else:
        raise AssertionError('A2 accepted undeclared source')
    extra.unlink()
    extra.symlink_to(root / 'crates/pump/src/lib.rs')
    try:
        validate_a2(root, builder.recipe)
    except Exception as error:
        require(str(error) == 'a2_workspace_symlink', 'a2_symlink_wrong_rejection')
    else:
        raise AssertionError('A2 accepted symlink')
    extra.unlink()
    for path in (root, *root.rglob('*')):
        path.chmod(0o700 if path.is_dir() else 0o600)
    builder.store.write('closure-controls.json', dict(status='PASS',
        cases=['a2_exact_positive', 'a1_still_rejects_a2', 'undeclared_source_rejected', 'source_symlink_rejected']))


def comparator_controls(store):
    mini = Cases()
    mini.add('control', 'py', b'1', expected=b'1')
    good = dict(id='control', output=dict(hex='31'))
    rows = [
        ('positive', [good], None),
        ('missing', [], 'a2_response_missing'),
        ('duplicate', [good, good], 'a2_response_duplicate'),
        ('unknown', [dict(id='unknown', output=dict(hex='31'))], 'a2_response_unknown'),
    ]
    results = []
    for name, values, reason in rows:
        relative = 'detectors/' + name + '.jsonl'
        store.write(relative, b''.join(canonical(value) + b'\n' for value in values), raw=True)
        try:
            mismatches = compare(mini, store.path / relative)
        except ContractError as error:
            require(reason is not None and str(error) == reason, 'a2_comparator_wrong_rejection')
            observed = str(error)
        else:
            require(reason is None and not mismatches, 'a2_comparator_false_acceptance')
            observed = 'accepted'
        results.append(dict(id=name, expected=reason or 'accepted', observed=observed))
    negative = Cases()
    negative.add('wrong-domain', 'py', b'1.2300', expected=b'1.2300', negative=True, negative_actual=b'1.23')
    for name, output, rejects in [
        ('actual-wrong-bytes', dict(hex=b'1.23'.hex()), False),
        ('unrelated-error', dict(reason='invalid_json'), True),
        ('unexpected-wrong-bytes', dict(hex='00'), True),
        ('unexpected-correct-bytes', dict(hex=b'1.2300'.hex()), True),
    ]:
        relative = 'detectors/' + name + '.jsonl'
        store.write(relative, canonical(dict(id='wrong-domain', output=output)) + b'\n', raw=True)
        mismatches = compare(negative, store.path / relative)
        require(bool(mismatches) == rejects, 'a2_negative_detector_false_acceptance')
        results.append(dict(id=name, expected_rejection=rejects, mismatches=len(mismatches)))
    store.write('detectors/results.json', results)
    return results


def source_controls(store):
    """Small Python oracle/comparator controls; never a Rust product verdict."""
    positives = [(b'null',b'null'),(b'1',b'1'),(b'{}',b'{}'),(b'{"b":2,"a":1}',b'{"a":1,"b":2}')]
    for raw, expected in positives:
        require(oracle(raw,'j') == expected, 'a2_j_positive_oracle')
    store.write('j-positive-controls.json',[dict(source_hex=raw.hex(),actual_hex=oracle(raw,'j').hex()) for raw,_ in positives])
    document = json.loads((ROOT / 'v25/vectors/v6/canonical/pg_numeric.json').read_bytes())
    selected = {c['id']: c for c in document['cases'] if c['id'] in {
        'NUMERIC-069', 'SOURCE-high-surrogate', 'SOURCE-low-surrogate', 'SOURCE-invalid-utf8'}}
    require(len(selected) == 4, 'a2_source_control_frozen_ids')
    checks = [
        ('NUMERIC-069:VIEW', 'py', bytes.fromhex(selected['NUMERIC-069']['pg']['text_hex']),
            'non_finite_number', dict(failure_phase='python_canonical_encode', error='ValueError')),
        ('SOURCE-high-surrogate:PY-SOURCE', 'py', bytes.fromhex(selected['SOURCE-high-surrogate']['source']['hex']),
            'lone_surrogate', dict(failure_phase='python_canonical_encode', error='UnicodeEncodeError')),
        ('SOURCE-low-surrogate:PY-SOURCE', 'py', bytes.fromhex(selected['SOURCE-low-surrogate']['source']['hex']),
            'lone_surrogate', dict(failure_phase='python_canonical_encode', error='UnicodeEncodeError')),
        ('SOURCE-invalid-utf8:PY-SOURCE', 'py', bytes.fromhex(selected['SOURCE-invalid-utf8']['source']['hex']),
            'invalid_utf8', dict(failure_phase='python_decode', error='UnicodeDecodeError')),
        ('SOURCE-invalid-utf8:J', 'j', bytes.fromhex(selected['SOURCE-invalid-utf8']['source']['hex']),
            'invalid_utf8', None),
        ('J-NEG-22ff22', 'j', b'"\xff"', 'invalid_utf8', None),
        ('PY-INT-LIMIT', 'py', b'7' * 4301, 'python_integer_limit',
            dict(failure_phase='python_decode', error='ValueError')),
    ]
    frozen = selected['NUMERIC-069']['python_view']
    require(frozen['status'] == 'rejected' and
        {key: frozen[key] for key in ('failure_phase', 'error')} == checks[0][4],
        'a2_source_control_frozen_failure')
    results = []
    for case_id, codec, raw, reason, failure in checks:
        try:
            oracle(raw, codec)
        except OracleFailure as error:
            require(error.reason == reason and error.failure == failure, 'a2_oracle_wrong_failure')
        else:
            raise AssertionError('oracle accepted a required failure')
        mini = Cases()
        mini.add(case_id, codec, raw, reason=reason, failure=failure)
        good = dict(reason=reason, **{'class':'data'}, **(failure or {}))
        variants = [('positive', good, False),
            ('wrong-reason', dict(good, reason='unrelated_failure'), True),
            ('resource-class', dict(good, **{'class':'resource'}), True),
            ('missing-error-classification', {k:v for k,v in good.items() if k != 'class'}, True)]
        if failure is not None:
            variants.extend([
                ('wrong-phase', dict(good, failure_phase='unrelated_phase'), True),
                ('wrong-class', dict(good, error='UnrelatedError'), True),
                ('missing-phase', {k: v for k, v in good.items() if k != 'failure_phase'}, True),
                ('missing-class', {k: v for k, v in good.items() if k != 'error'}, True),
            ])
        for name, output, rejects in variants:
            relative = 'failure-controls/' + case_id.replace(':', '_') + '-' + name + '.jsonl'
            store.write(relative, canonical(dict(id=case_id, output=output)) + b'\n', raw=True)
            mismatches = compare(mini, store.path / relative)
            require(bool(mismatches) == rejects, 'a2_failure_comparator_false_acceptance')
            results.append(dict(id=case_id, mutation=name, expected_rejection=rejects,
                mismatches=len(mismatches), reason=reason, python_failure=failure))
    store.write('failure-controls/results.json', results)
    return dict(oracle_failures=len(checks), comparator_checks=len(results), j_positive_checks=len(positives))


def review_controls(store):
    results = []
    def reject(name, reason, call):
        try: call()
        except ContractError as error:
            require(str(error) == reason, 'a2_review_control_wrong_reason')
        else: raise AssertionError(name + ' accepted corruption')
        results.append(dict(id=name, observed=reason))
    document = json.loads((ROOT/'v25/vectors/v6/registry/pg_numeric_identity.json').read_bytes())
    positive = Cases()
    registry_codec_cases(positive, document)
    require(len(positive.requests) == 96, 'a2_registry_projection_count')
    for mutation, reason in [('delete','a2_registry_ids'),('duplicate','a2_registry_duplicate'),('replace','a2_registry_ids')]:
        changed = deepcopy(document)
        if mutation == 'delete': changed['cases'].pop()
        elif mutation == 'duplicate': changed['cases'].append(changed['cases'][0])
        else: changed['cases'][0]['id'] = 'unknown'
        reject('registry-'+mutation,reason,lambda:registry_codec_cases(Cases(),changed))
    positive.coverage.pop()
    reject('registry-projection-missing','a2_registry_projection_set',lambda:registry_projections(positive))
    for name in ('version','truncation','path'):
        reason = {'version':'jsonb_wire_version','truncation':'invalid_json','path':'source_path_missing'}[name]
        mini = Cases();mini.add(name,'snapshot',b'',reason=reason)
        for output in (dict(reason=reason,**{'class':'data'}),dict(reason='unrelated_failure',**{'class':'data'}),dict(reason='allocation_failed',sqlstate='22P02',**{'class':'resource'})):
            require(matches(mini.expected[name],output,mini.requests[0]) == (output['reason']==reason), 'a2_exact_negative_detector')
        results.append(dict(id='snapshot-'+name,observed='exact reason only'))
    require(not matches(dict(reason='numeric_out_of_range',sqlstate='22003'),dict(reason='allocation_failed',sqlstate='22003',**{'class':'resource'}),{}), 'a2_resource_as_data')
    require(not matches(dict(reason='numeric_out_of_range',sqlstate='22003'),dict(reason='invalid_json',sqlstate='22003',**{'class':'data'}),{}), 'a2_wrong_reason_sqlstate')
    results.append(dict(id='resource-sqlstate',observed='resource and unrelated reasons rejected'))
    # Both controls use the actual source/input guards in a private small tree,
    # not the approved cache or a sealed historical build workspace.
    root = store.path/'private-root';root.mkdir(mode=0o700)
    (root/'v25').mkdir(mode=0o700)
    gate = root/'v25/gate';gate.mkdir(mode=0o700)
    for name in ('rust_deps.json','a2_python_profile.json'):
        shutil.copyfile(ROOT/'v25/gate'/name,gate/name)
    crate = root/'v25/rust'
    shutil.copytree(ROOT/'v25/rust',crate)
    manifest = json.loads((ROOT/'v25/gate/source_manifest_a2.json').read_bytes())
    manifest['include'] = ['v25/gate/*.json']+['v25/rust/'+p for p in sorted(RUST_FILES)]
    manifest['normative_documents'] = []
    (gate/'source_manifest_a2.json').write_bytes(canonical(manifest))
    inputs = A2Inputs.capture(root=root)
    inputs.check()
    extra = crate/'crates/pump/src/extra.rs';extra.write_text('// control\n')
    reject('workspace-added','a2_workspace_file_set',inputs.check);extra.unlink()
    original = crate/'crates/pump/src/lib.rs';raw=original.read_bytes();original.unlink();original.symlink_to(crate/'crates/pump/src/types.rs')
    reject('workspace-symlink','a2_workspace_symlink',inputs.check);original.unlink();original.write_bytes(raw)
    original.write_bytes(raw+b'\n// changed after preparation\n')
    reject('source-prepare-drift','a2_source_drift',inputs.check);original.write_bytes(raw)
    private_input = store.path/'private-python-input';private_input.write_bytes(b'original')
    fake = dict(provenance=[dict(path=str(private_input),size=8,sha256=sha256(b'original'))])
    verifier = lambda **kwargs: python_input_identity(profile=fake,verify_runtime=False)
    with patch('v25.harness.m1_a2_identity.python_input_identity',side_effect=verifier):
        guarded_inputs = A2Inputs.capture(root=root)
        guarded_inputs.check()
        private_input.write_bytes(b'changed!')
        dummy = A2Build.__new__(A2Build);dummy.input_snapshot = guarded_inputs
        reject('provenance-at-build-boundary','a2_python_provenance',dummy.assert_stable)
    profile = json.loads((ROOT/'v25/gate/a2_python_profile.json').read_bytes())
    wrong = deepcopy(profile);wrong['provenance'][0] = deepcopy(wrong['provenance'][1])
    reject('declared-executable-mismatch','a2_python_process_image',lambda:python_input_identity(profile=wrong))
    wrong = deepcopy(profile);wrong['provenance'][2] = deepcopy(wrong['provenance'][1])
    reject('loaded-library-mismatch','a2_python_loaded_library',lambda:python_input_identity(profile=wrong))
    dummy = A2Build.__new__(A2Build)
    reject('inherited-freeze','a2_a1_freeze_forbidden',dummy.freeze)
    reject('inherited-verify','a2_a1_verify_forbidden',dummy.verify)
    for path in (root,*root.rglob('*'),private_input): path.chmod(0o700 if path.is_dir() else 0o600)
    small = Cases(); profile = review_boundaries(small,all_powers=False)
    store.write('review-controls/specifications.json',dict(profile=profile,requests=small.requests,expected=small.expected,coverage=small.coverage))
    # Source proof controls must detect source changes even if canonical bytes
    # and the descriptor range remain unchanged.
    snapshot = next(r for r in small.requests if r['id']=='SNAPSHOT-LEXICAL')
    expected = small.expected[snapshot['id']]
    actual = {k:v for k,v in expected.items() if k != 'negative'}
    require(matches(expected,actual,snapshot), 'a2_source_detector_positive')
    for name, value in [('source_hex','00'),('slice_hex','00'),('wire_hex','00'),('numbers',[])]:
        require(not matches(expected,dict(actual,**{name:value}),snapshot), 'a2_source_detector_false_acceptance')
        results.append(dict(id='source-proof-'+name,observed='rejected exact source corruption'))
    store.write('review-controls/results.json',results)
    return dict(controls=len(results),small_case_specifications=len(small.requests),registry_projections=96)


def helper_controls(store):
    """Actual fixed-context observations plus HR-N1/2/3/6/7/8 detectors.

    These diagnostic cases are not silently promoted into business acceptance.
    B3 constructor and pin/entry controls HR-N4/N5 remain B3's responsibility.
    """
    from v25.harness.m1_a2_helper import run_oracle, validate_observations
    requests = [dict(id='shallow',codec='helper',hex=b'{"a":[1]}'.hex()),
        dict(id='context-pair',codec='helper',hex=(b'['*480+b'1'+b']'*480).hex()),
        dict(id='resource',codec='helper',hex=(b'['*600+b'1'+b']'*600).hex()),
        dict(id='data-rejection',codec='helper',hex=b'Infinity'.hex()),
        dict(id='decode-rejection',codec='helper',hex=b'['.hex()),
        dict(id='integer-policy',codec='helper',hex=(b'7'*641).hex(),int_limit=640)]
    expected = {r['id']:dict(helper_pending=True,negative=False) for r in requests}
    document,binding = run_oracle(requests,store,prefix='helper-controls/primary')
    result = validate_observations(requests,expected,document,binding)
    require(result['resources'] == ['resource'] and result['blocked'] and
        not result['oracle_complete'] and not result['product_differential_complete'] and
        not result['registry_qualification'], 'a2_helper_resource_control')
    rows = {r['id']:r for r in document['observations']}
    require(rows['context-pair']['status']=='accepted' and rows['shallow']['hex']==b'{"a": [1]}'.hex() and
        rows['data-rejection']['status']=='rejected' and rows['data-rejection']['reason']=='non_finite_number',
        'a2_helper_positive_control')
    padded,padded_binding = run_oracle([requests[1]],store,prefix='helper-controls/padded',padding=64)
    padded_result = validate_observations([requests[1]],{'context-pair':expected['context-pair']},padded,padded_binding)
    require(padded_result['resources']==['context-pair'] and binding['id'] != padded_binding['id'] and
        padded_binding['context']['role']=='diagnostic-only', 'a2_helper_context_control')
    mutations = []
    def reject(name,reason,changed,*,wanted_requests=requests,wanted_binding=binding):
        try: validate_observations(wanted_requests,deepcopy(expected),changed,wanted_binding)
        except ContractError as error:
            require(str(error)==reason,'a2_helper_detector_wrong_reason')
        else: raise AssertionError(name+' accepted corruption')
        mutations.append(dict(id=name,observed=reason))
    require(rows['resource']['entry_frame_depth']==4 and rows['data-rejection']['entry_frame_depth']==4 and
        rows['decode-rejection']['entry_frame_depth']=='not_entered' and rows['integer-policy']['effective_int_limit']==640,
        'a2_helper_actual_entry_control')
    for name,fields in [('stable-reason',dict(reason='depth_exceeded')),
            ('data-rejection',dict(status='rejected',reason='descriptor_mismatch')),
            ('expected-negative-pass',{'pass':True}),('skip',{'skip':True}),
            ('rust-substitution',dict(rust_hex='31')),('qualification',dict(eligible=True))]:
        changed=deepcopy(document)
        next(r for r in changed['observations'] if r['id']=='resource').update(fields)
        reject(name,'a2_helper_conclusion' if name in ('expected-negative-pass','skip','rust-substitution','qualification') else
            'a2_helper_resource_classification',changed)
    changed=deepcopy(document);changed['observations']=[r for r in changed['observations'] if r['id']!='resource']
    reject('required-deletion','a2_helper_missing',changed)
    reject('required-case-downgrade','a2_helper_required_set',changed,
        wanted_requests=[r for r in requests if r['id']!='resource'])
    changed=deepcopy(document);changed['observations'].append(deepcopy(changed['observations'][0]))
    reject('duplicate','a2_helper_duplicate',changed)
    changed=deepcopy(document);changed['observations'][0]['id']='unknown'
    reject('unknown','a2_helper_unknown',changed)
    changed=deepcopy(document);changed['profile']['context']['declared']['recursion_limit']=2000
    reject('raised-recursionlimit','a2_helper_profile_identity',changed)
    changed=deepcopy(document);changed['observations'][0]['profile_id']='missing'
    reject('lost-profile','a2_helper_profile_identity',changed)
    changed=deepcopy(document);changed['observations'][0]['source_sha256']='00'
    reject('input-replacement','a2_helper_source_identity',changed)
    changed=deepcopy(document);changed['observations'][0]['request_sha256']='00'
    reject('request-policy-replacement','a2_helper_request_identity',changed)
    changed=deepcopy(document);changed['observations'][0]['effective_int_limit']=0
    reject('effective-integer-policy','a2_helper_integer_policy',changed)
    changed=deepcopy(document);next(r for r in changed['observations'] if r['id']=='resource')['entry_frame_depth']='not_entered'
    reject('unmeasured-resource-entry','a2_helper_call_chain',changed)
    changed=deepcopy(document);changed['observations'][0]['entry_frames']=['unknown']
    reject('wrong-actual-entry-chain','a2_helper_call_chain',changed)
    changed=deepcopy(document);next(r for r in changed['observations'] if r['id']=='decode-rejection')['entry_frame_depth']=4
    reject('invented-decode-entry','a2_helper_call_chain',changed)
    for name,fields in [('wrong-phase',dict(phase='python_decode',entry_frame_depth='not_entered',entry_frames=[])),
            ('wrong-exception-class',dict(error='UnicodeEncodeError'))]:
        changed=deepcopy(document);next(r for r in changed['observations'] if r['id']=='data-rejection').update(fields)
        reject(name,'a2_helper_failure_mismatch',changed)
    reject('merged-context','a2_helper_profile_identity',padded,wanted_requests=[requests[1]])
    changed=deepcopy(document);changed['observations'][0]['hex']='00'
    reject('normal-bytes-mismatch','a2_helper_bytes_mismatch',changed)
    # No array-derived cap is applied to object/mixed or J: these are actual
    # shallow H successes and the existing J 50000-depth business cases remain.
    shapes=[dict(id='object',codec='helper',hex=(b'{"a":'*32+b'1'+b'}'*32).hex()),
        dict(id='mixed',codec='helper',hex=(b'[{"a":'*16+b'1'+b'}]'*16).hex())]
    shaped,shaped_binding=run_oracle(shapes,store,prefix='helper-controls/shapes')
    shape_result=validate_observations(shapes,{r['id']:dict(helper_pending=True) for r in shapes},shaped,shaped_binding)
    require(not shape_result['resources'] and shape_result['oracle_complete'] and
        not shape_result['product_differential_complete'] and not shape_result['registry_qualification'],
        'a2_helper_shape_control')
    store.write('helper-controls/result.json',dict(diagnostic_observations=len(requests)+1+len(shapes),
        negative_controls=mutations,primary=result,padded=padded_result,shapes=shape_result,
        full_required_h_replay=False,b3_qualification=False))
    return dict(diagnostic_observations=len(requests)+1+len(shapes),negative_controls=len(mutations))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seeds', default='0,1,25', choices=['0,1,25'])
    parser.add_argument('--prepared-cargo-home', type=Path)
    parser.add_argument('--source-controls-only', action='store_true',
        help='Run only small Python oracle/comparator controls; no build, PG or Rust PASS claim')
    parser.add_argument('--evidence-dir', required=True, type=Path)
    args = parser.parse_args()
    store = EvidenceStore(args.evidence_dir)
    builder = None
    try:
        inputs = A2Inputs.capture()
        store.write('inputs-before.json', dict(source=inputs.source, python=inputs.python))
        if args.source_controls_only:
            detector_results = comparator_controls(store)
            checks = source_controls(store)
            review = review_controls(store)
            helper = helper_controls(store)
            inputs.check()
            store.write('inputs-after.json', dict(source=inputs.source, python=inputs.python))
            result = dict(status='PASS_SOURCE_CONTROLS_ONLY', detector_checks=len(detector_results), **checks, review_controls=review,
                helper_controls=helper, full_rust_build_after_repairs=False, full_a2_pass=False,
                milestone_acceptance=False, m1_complete=False)
            store.write('result.json', result)
            print(json.dumps(result))
            return 0
        require(args.prepared_cargo_home is not None, 'a2_prepared_cargo_home_required')
        free = shutil.disk_usage(ROOT).free
        store.write('disk-before-inputs.json', dict(free_bytes=free, minimum_free_bytes=2 * 1024**3))
        if free < 2 * 1024**3:
            raise Unverified('a2_disk_floor')
        comparator_controls(store)
        source_controls(store)
        review_controls(store)
        helper_controls(store)
        inputs.check()
        cases, request = prepare(store)
        inputs.check()
        builder = A2Build(args.prepared_cargo_home.absolute(), store, inputs=inputs)
        response = store.path / 'responses.jsonl'
        builder.verify_a2(request, response)
        controls(builder)
        mismatches = compare(cases, response)
        inputs.check()
        store.write('mismatches.json', mismatches)
        require(not mismatches, 'a2_rust_differential_mismatch')
        # Comparator must reject omitted, duplicate and wrong-ID output, as
        # well as exact bytes, SQLSTATE and source-span corruption.
        first = next(r for r in cases.requests if 'hex' in cases.expected[r['id']])
        expected = cases.expected[first['id']]
        require(not matches(expected, dict(hex='00'), first), 'a2_detector_bytes')
        require(not matches(dict(sqlstate='22003'), dict(reason='invalid_json', sqlstate='22P02'), first), 'a2_detector_sqlstate')
        snapshot = next(r for r in cases.requests if r['codec'] == 'snapshot' and 'span' in cases.expected[r['id']])
        require(not matches(cases.expected[snapshot['id']], dict(hex=cases.expected[snapshot['id']]['hex'], span=[0, 0]), snapshot), 'a2_detector_span')
        builder.seal('final-build-identity.json', 'PASS_A2_CONTRACTS')
        raw = response.read_bytes()
        store.write('response-identity.json', dict(size=len(raw), sha256=sha256(raw)))
        result = dict(status='PASS_A2_CONTRACTS', cases=len(cases.expected), source_aggregate=builder.source['aggregate'],
            pgnum_cases=24672, seeds=[0, 1, 25], actual='Rust pump library via gate-only integration test',
            milestone_acceptance=False, m1_complete=False)
        code = 0
    except Exception as error:
        code = 2 if isinstance(error, Unverified) else 1
        result = dict(status='UNVERIFIED' if code == 2 else 'FAIL', reason=stable_reason(error),
            milestone_acceptance=False, m1_complete=False)
    finally:
        if builder is not None:
            builder.close()
    if not store.poisoned:
        store.write('result.json', result)
    print(json.dumps(result))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
