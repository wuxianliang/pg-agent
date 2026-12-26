"""Immutable B1 request selection: 832 + 71 concrete, 5731 observed leaves."""
import json
from pathlib import Path
from v25.harness.common import canonical, sha256
from v25.harness.m1_a1_identity import require
from v25.tests.test_b1_contract import ROOT, CATALOG, pinned
from v25.harness.m1_b1_contracts import strict_json, expand_leaf


def load_ref(row):
    pinned(row)
    return strict_json((ROOT / row['path']).read_bytes())


def load_catalog():
    catalog = strict_json((ROOT / CATALOG).read_bytes())
    load_ref(catalog['authority'])
    lock = load_ref(catalog['coverage'])
    matrix = load_ref(catalog['matrix'])
    cases = []
    for ref in catalog['casefiles']:
        cases.extend(load_ref(ref)['cases'])
    require(len(cases) == 903, 'b1_concrete_count')
    bases = load_ref(catalog['page_bases'])['bases']
    mutations = load_ref(catalog['leaf_mutations'])['mutants']
    pinned(catalog['leaf_original_expected'])
    observations = [strict_json(line) for line in (ROOT / catalog['leaf_original_expected']['path']).read_bytes().splitlines()]
    original = {row['case_id']: row for row in observations}
    require(len(original) == len(observations) == len(mutations) == 5731, 'b1_leaf_count')
    for mutation in mutations:
        cid = mutation['case_id']
        request = expand_leaf(bases[mutation['base_index']], mutation)
        row = original[cid]
        # The frozen leaf observer hashed insertion-order JSON, not common's
        # sorted control canonicalization. Keep that historical byte identity.
        observed_request_bytes = json.dumps(request, ensure_ascii=True, separators=(',', ':')).encode()
        require(sha256(observed_request_bytes) == row['request_sha256'], 'b1_leaf_request_bytes')
        for domain in ('args', 'value'):
            raw = bytes.fromhex(request['input'][domain]['raw_hex'])
            require(row['raw_inputs_before_parse'][domain] == dict(size=len(raw), sha256=sha256(raw)), 'b1_leaf_public_input_bytes')
        require(row['source_before_equals_after'] and row['owned_group_gone'] and row['execution'] == 'ORIGINAL_PYTHON_OBSERVED_ONLY', 'b1_leaf_original_provenance')
        # The raw original source/chunk and complete restore mappings are pinned
        # separately in B1Inputs, including the original 4197 return / 1534 reject.
        cases.append(dict(case_id=cid, request=request, expected=row['expected_original_answer'], original_observation=row))
    ids = [row['case_id'] for row in cases]
    require(len(ids) == len(set(ids)) == 6634, 'b1_unique_cases')
    require(set(ids) == set(matrix['global_required_case_ids']) == set(lock['global_ids']), 'b1_global_case_closure')
    require(set(matrix['assertion_registry']) == set(lock['assertion_ids']) and len(lock['assertion_ids']) == 6679, 'b1_assertion_closure')
    require({r['preparation_case_id'] for r in matrix['obligations']} == set(lock['obligation_ids']) and len(lock['obligation_ids']) == 607, 'b1_obligation_closure')
    require(sum(r['expected_original_answer']['ok'] for r in observations) == 4197, 'b1_leaf_return_partition')
    require(sum(not r['expected_original_answer']['ok'] for r in observations) == 1534, 'b1_leaf_reject_partition')
    for row in cases:
        require(row['case_id'] == row['request']['case_id'], 'b1_request_case_binding')
    return catalog, matrix, cases


def integer_profile(request):
    profiles = set()
    limited_values = []
    stack = [request['input']]
    while stack:
        value = stack.pop()
        if isinstance(value, dict):
            if value.get('kind') == 'python_bytes':
                profile = value['int_max_str_digits']
                require(type(profile) is int and profile in (0, 4300), 'b1_unknown_integer_profile')
                profiles.add(profile)
                if profile == 4300:
                    limited_values.append(value)
            stack.extend(value.values())
        elif isinstance(value, list): stack.extend(value)
    if len(profiles) > 1:
        # An integer token cannot contain more digits than the complete raw
        # input has bytes. Only this sufficient proof permits a child0 parse
        # of a declared4300 value; the per-value recipe remains unchanged.
        require(all(len(bytes.fromhex(value['raw_hex'])) <= 4300 for value in limited_values),
            'b1_mixed_integer_profiles')
    return 0 if 0 in profiles else 4300


def case_role(case):
    # Only this adjudicated original direct investigation has a diagnostic role.
    # Every other resource response proceeds to compare_one and blocks exit 2.
    if case['case_id'] != 'B1.DRAFT03.RESOURCE.004.deep_enum':
        return 'EXACT_PUBLIC_COMPARISON'
    require(case['request']['op'] == 'schema.compile' and case['expected'] ==
        {'ok': False, 'failure': {'class': 'RecursionError', 'reason': None}}, 'b1_resource004_exact_role')
    projection = {key: case[key] for key in ('case_id', 'request', 'expected')}
    require(sha256(canonical(projection)) == '96bb1bd833d06cfbf3bc315d7248a73c9a954528e83685f7e07876f8a57f25e0', 'b1_resource004_frozen_recipe')
    for ref in (
        dict(path='prompt-exports/v25-m1-b1-source-draft-20261110-03/AUTHORITATIVE-INCREMENT-03-final.json', size=13016, sha256='ce4f144e8bedb74d985d6349465eb7e5bb680cd5b009b07b1e7e81ff3dfb4b23'),
        dict(path='docs/reviews/v25-m1-helper-resource-clarification-2026-11-09.md', size=12581, sha256='27ff8e7f4c5b30fa50b69b0a0897d545a5bbd2e972b95d99276bc53172105959'),
        dict(path='prompt-exports/v25-m1-b1-caller-profiles-20261110-01/RESOURCE004-PROVENANCE-final.json', size=8322, sha256='71e42f015bdb01e80466e0410b4ddcd3509ca02a1fa6a445a5e361ff7a9353e5')):
        pinned(ref)
    return 'RESOURCE_DIAGNOSTIC_ONLY'
