"""B1 closed response contracts. The old draft subset comparator is not acceptance.

The immutable original expectations remain mandatory. Complete reference responses
supply fields absent from those old observations; no Rust output supplies an oracle.
"""
import hashlib
import json
from pathlib import Path
from v25.harness.common import ContractError, Unverified, canonical, sha256
from v25.harness.m1_a1_identity import require

RESOURCE = frozenset(('RecursionError', 'MemoryError', 'ResourceFailure', 'UnverifiedDomain'))
FAILURE_KEYS = frozenset(('class', 'reason', 'stage', 'path_points', 'rule'))
DATA_KEYS = {
    'descriptor.parse': {'j_hex'},
    'descriptor.helper': {'helper_hex', 'helper_size', 'helper_sha256'},
    'descriptor.validate': {'j_hex', 'helper_hex', 'helper_bytes', 'helper_sha256', 'container_depth'},
    'schema.approve': {'metrics'}, 'schema.compile': {'metrics'},
    'schema.instance': {'metrics'}, 'schema.metrics': {'metrics'},
    'view.safe_int': {'safe'}, 'renderer.fault': set(),
    'renderer.render': {'content_hex', 'meta_hex'},
    'renderer.validate_result': {'content_hex', 'meta_hex'},
    'renderer.digest': {'golden_digest', 'render_digest'},
    'results.build_success': {'j_hex'}, 'results.build_failure': {'j_hex'},
    'results.build_unknown': {'j_hex'}, 'results.join': {'text_points'},
    'results.frame': {'frame'}, 'results.measure': {'args', 'value', 'content', 'meta', 'frame'},
    'results.classify': {'classification'},
    **{name: set() for name in ('page.validate', 'page.validate_non_renderer', 'results.success',
       'results.failure', 'results.unknown', 'results.usage', 'results.builtin_meta', 'results.dispatch')},
}


def strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'b1_duplicate_control_key')
            result[key] = value
        return result
    def constant(_):
        raise ContractError('b1_invalid_control_constant')
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=constant)


def typed_equal(left, right):
    require(type(left) is type(right), 'b1_response_type')
    if isinstance(left, dict):
        require(left.keys() == right.keys(), 'b1_response_fields')
        for key in left:
            typed_equal(left[key], right[key])
    elif isinstance(left, list):
        require(len(left) == len(right), 'b1_response_length')
        for a, b in zip(left, right, strict=True):
            typed_equal(a, b)
    else:
        require(left == right, 'b1_response_value')


def dependency_context(manifests):
    """Copy approved DependencySources.manifests into an immutable, pure context.

    The caller supplies the checksum-approved manifests, never receipt fields.
    No filesystem access or mutation of manifests/markers_seen occurs here.
    """
    return (sha256(canonical(manifests)), len(manifests),
            sum(len(manifest['files']) for manifest in manifests.values()),
            frozenset(manifests))


def dependency_snapshot(snapshot, approved):
    """Validate the exact four-field observation against approved archive inputs."""
    require(type(snapshot) is dict and set(snapshot) == {
        'archive_manifest_sha256', 'packages', 'files', 'cargo_markers'},
        'b1_dependency_snapshot_fields')
    digest, packages, files, names = approved
    require(type(snapshot['archive_manifest_sha256']) is str and
        snapshot['archive_manifest_sha256'] == digest, 'b1_dependency_manifest')
    for key, expected in (('packages', packages), ('files', files)):
        require(type(snapshot[key]) is int and snapshot[key] == expected,
            'b1_dependency_' + key)
    markers = snapshot['cargo_markers']
    require(type(markers) is list and all(type(name) is str for name in markers),
        'b1_dependency_marker_types')
    require(markers == sorted(set(markers)) and set(markers) <= names,
        'b1_dependency_marker_set')


def dependency_transition(before, after, approved):
    """One command may add approved markers; cross-observation state stays in verify()."""
    dependency_snapshot(before, approved)
    dependency_snapshot(after, approved)
    require(set(before['cargo_markers']) <= set(after['cargo_markers']),
        'b1_dependency_marker_removed')


def original_fields(expected, complete):
    """Validate every frozen field; only the separately observed reference may add fields."""
    if isinstance(expected, dict):
        require(isinstance(complete, dict) and expected.keys() <= complete.keys(), 'b1_original_fields')
        for key in expected:
            original_fields(expected[key], complete[key])
    else:
        typed_equal(expected, complete)


def validate_response(request, response):
    require(type(response) is dict and response.get('case_id') == request['case_id'], 'b1_response_id')
    require(type(response.get('ok')) is bool, 'b1_response_ok')
    if response['ok']:
        require(set(response) == {'case_id', 'ok', 'data'}, 'b1_success_envelope')
        data = response['data']
        require(type(data) is dict and request['op'] in DATA_KEYS and set(data) == DATA_KEYS[request['op']], 'b1_success_fields')
        for key in ('j_hex', 'content_hex', 'meta_hex', 'helper_hex'):
            if key in data:
                value = data[key]
                require(type(value) is str and len(value) % 2 == 0 and all(c in '0123456789abcdef' for c in value), 'b1_public_bytes')
        for key in ('golden_digest', 'render_digest', 'helper_sha256'):
            if key in data:
                require(type(data[key]) is str and len(data[key]) == 64 and all(c in '0123456789abcdef' for c in data[key]), 'b1_digest_shape')
        if 'helper_hex' in data:
            raw = bytes.fromhex(data['helper_hex'])
            require(data['helper_sha256'] == sha256(raw), 'b1_helper_digest')
            size = data['helper_size'] if 'helper_size' in data else data['helper_bytes']
            require(type(size) is int and size == len(raw), 'b1_helper_size')
        if 'metrics' in data:
            require(type(data['metrics']) is dict and set(data['metrics']) == {'depth', 'nodes', 'max_properties', 'max_enum'}, 'b1_metrics_fields')
            require(all(type(v) is int and v >= 0 for v in data['metrics'].values()), 'b1_metrics_types')
    else:
        require(set(response) == {'case_id', 'ok', 'failure'}, 'b1_failure_envelope')
        failure = response['failure']
        require(type(failure) is dict and set(failure) == FAILURE_KEYS, 'b1_failure_fields')
        require(type(failure['class']) is str and type(failure['stage']) is str and bool(failure['stage']), 'b1_failure_class_stage')
        require(failure['reason'] is None or type(failure['reason']) is str, 'b1_failure_reason')
        require(failure['rule'] is None or type(failure['rule']) is str, 'b1_failure_rule')
        points = failure['path_points']
        require(points is None or type(points) is list and all(type(v) is int and 0 <= v <= 0x10ffff for v in points), 'b1_failure_path')


def compare_one(case, original_response, rust_response):
    request = case['request']
    validate_response(request, original_response)
    validate_response(request, rust_response)
    original_fields(case['expected'], {k: v for k, v in original_response.items() if k != 'case_id'})
    for side, response in (('original', original_response), ('rust', rust_response)):
        if not response['ok'] and response['failure']['class'] in RESOURCE:
            raise Unverified('b1_' + side + '_resource_prerequisite')
    # Compare the COMPLETE public response, including all bytes and error fields.
    typed_equal(original_response, rust_response)
    return dict(case_id=case['case_id'], exit=0, public_response_sha256=sha256(canonical(rust_response)))


def read_responses(path, cases):
    expected = {c['case_id']: c for c in cases}
    require(len(expected) == len(cases), 'b1_duplicate_case')
    result = {}
    with Path(path).open('rb') as stream:
        for line in stream:
            row = strict_json(line)
            cid = row.get('case_id')
            require(cid in expected and cid not in result, 'b1_unknown_or_duplicate_response')
            validate_response(expected[cid]['request'], row)
            result[cid] = row
    require(result.keys() == expected.keys(), 'b1_missing_response')
    return result


def expand_leaf(base, mutation):
    """Frozen input recipe; no page validation or expected-value generation."""
    args = json.loads(bytes.fromhex(base['args']['raw_hex']))
    value = json.loads(bytes.fromhex(base['value']['raw_hex']))
    target = args if mutation['domain'] == 'args' else value
    for part in mutation['path'][:-1]:
        target = target[part]
    key = mutation['path'][-1]
    before = target[key]
    require(type(before).__name__ == mutation['before_type'] and before == mutation['before'], 'b1_leaf_base_drift')
    target[key] = mutation['replacement']
    def encode(v):
        raw = json.dumps(v, ensure_ascii=True, separators=(',', ':')).encode()
        return dict(kind='python_bytes', raw_hex=raw.hex(), int_max_str_digits=4300, max_container_depth=None)
    return dict(case_id=mutation['case_id'], op='page.validate', input=dict(ref=base['ref'], args=encode(args), value=encode(value)))


def check_overlay(matrix, proposal, resolutions, identity, assertion_receipts, *, proof_validator):
    blocked = {r['preparation_case_id']: r for r in matrix['obligations'] if r.get('external_blockers')}
    entries = {r['obligation_id']: r for r in proposal['entries']}
    require(len(blocked) == len(entries) == 6 and blocked.keys() == entries.keys(), 'b1_overlay_exact_six')
    require(type(resolutions) is dict and resolutions.keys() == blocked.keys(), 'b1_resolution_set')
    for cid, row in blocked.items():
        binding = entries[cid]
        require(sha256(canonical(row)) == binding['matrix_row_sha256'] and row['external_blockers'] == binding['exact_old_external_blockers'], 'b1_overlay_original_row')
        proof = resolutions[cid]
        require(proof.get('candidate_identity') == identity, 'b1_resolution_candidate')
        require(proof.get('resolution_id') == binding['id'] and proof.get('a4_release_sha256') == proposal['a4_release_sha256'], 'b1_resolution_authority')
        require(set(proof.get('proof_ids', [])) == set(binding['required_proof_ids']), 'b1_resolution_proof_set')
        for proof_id in binding['required_proof_ids']:
            receipt = assertion_receipts.get(proof_id)
            check_receipt(receipt, identity)
            require(receipt.get('assertion_id') == proof_id, 'b1_resolution_proof_id')
            # These new role/rebase proof IDs need their own semantic executor;
            # a result file plus exit=0 is insufficient to close an old blocker.
            require(proof_validator(proof_id, binding, receipt) is True, 'b1_resolution_semantic_proof')
        # Role resolution does not fabricate a successful original RESOURCE004 run.
        if cid == 'B1.RESOURCE.004':
            require(proof.get('role') == 'RESOURCE_DIAGNOSTIC_ONLY' and proof.get('original_direct_class') == 'RecursionError' and proof.get('business_acceptance') is False, 'b1_resource004_role')
        if cid == 'B1.RESOURCE.009':
            require(proof.get('B3_qualification') == 'NOT_GRANTED', 'b1_resource009_role')


def check_receipt(receipt, identity):
    if not receipt or receipt.get('exit') != 0 or receipt.get('candidate_identity') != identity:
        raise Unverified('b1_required_assertion_unexecuted')
    require(bool(receipt.get('result_files')), 'b1_assertion_no_result')
    for row in [*receipt['result_files'], *receipt.get('commands', [])]:
        path = Path(row['path'])
        require(path.is_absolute() and path.is_file() and not path.is_symlink(), 'b1_assertion_result_path')
        raw = path.read_bytes()
        require(len(raw) == row['size'] and sha256(raw) == row['sha256'], 'b1_assertion_result_drift')


def require_full_obligations(matrix, proposal, resolutions, receipts, identity, *, proof_validator=None):
    require(len(matrix['obligations']) == 607 and len(matrix['assertion_registry']) == 6679, 'b1_obligation_count')
    require(len(matrix['global_required_case_ids']) == len(set(matrix['global_required_case_ids'])) == 6634, 'b1_global_case_set')
    if proof_validator is None:
        raise Unverified('b1_semantic_proof_validator_required')
    require(len({r['preparation_case_id'] for r in matrix['obligations']}) == 607, 'b1_obligation_id_set')
    for key, spec in matrix['assertion_registry'].items():
        receipt = receipts.get(key)
        check_receipt(receipt, identity)
        require(proof_validator(key, spec, receipt) is True, 'b1_assertion_semantic_proof')
    for row in matrix['obligations']:
        require(set(row['required_assertion_ids']) <= receipts.keys(), 'b1_obligation_assertion_missing')
    check_overlay(matrix, proposal, resolutions, identity, receipts, proof_validator=proof_validator)
    return dict(status='B1_OBLIGATION_EVIDENCE_CHECKED', business_pass=False, obligations=607, assertions=6679, B3_qualification='NOT_GRANTED')
