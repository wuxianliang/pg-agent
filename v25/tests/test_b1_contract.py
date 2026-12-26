#!/usr/bin/env python3
"""Resource-efficient B1 offline build, L1 replay, and E3 controls gate.

Replay and controls exit 0 never assert B1 acceptance or L2 admission. E3
executes the real consumer-edge controls, exact native profile, isolated
mutants, and bounded fake-child harness self-tests without PG or a provider.
"""
from __future__ import annotations

import argparse
import base64
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import random
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tomllib
import traceback

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
# m1_b1_catalog imports the pin behavior from this gate. Preserve one module
# instance when this file is executed as a script rather than imported.
if __name__ == '__main__':
    sys.modules['v25.tests.test_b1_contract'] = sys.modules[__name__]

from v24.host import canonical as v24_canonical
from v25.harness.common import ContractError, Unverified, canonical, sha256
from v25.harness.m1_a1_identity import package_rows, require

CATALOG = 'v25/gate/b1_input_catalog.json'
MANIFEST = 'v25/gate/b1_identity_manifest.json'
OVERLAY = 'v25/gate/b1_resolution_overlay.json'
MUTANT_OVERLAY = 'v25/gate/b1_mutant_control_overlay_20261112.json'
PROFILE = 'v25/gate/b1_build_profile.json'
EXPECTED_HEAD = '6f01f0c81bf3809f9a568677645212e34d12e889'
SIGNATURE_COMMIT = 'dc73fdfe2558ac0c4a629ac46bf9152f5049bc3f'
BRANCH = 'v25/m1-b1-closeout-2026-11-15'
S_PATH = 'docs/reviews/v25-m1-b1-acceptance-contract-supersede-2026-11-24.md'
D_PATH = 'docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md'
PLAN_PATH = 'docs/plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md'
OWNER_RECORD = 'prompt-exports/v25-b1-e0-20261124-33121b607070/owner-approval-budget-units-20261125.json'
S_SHA256 = '6054ec3d732868b208a62d43346f459b1d52232ff1d1ec621ddd4bd3497476c8'
D_SHA256 = '64be40c308dd4cd0b48bf694712212cf8eb42b3ac33de6118519facf5e23b8e5'
CACHE_HOME_REL = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/cargo-home'
A2_BUILD = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/build-identity.json'
A2_CACHE_COPY = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/cache/copy.json'
A2_TOOLS = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/tools.json'
A2_TOOLS_RESOLVED = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/tools-resolved.json'
A2_SOURCE_INVENTORY = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/cache/source-inventory.json'
A2_DEPENDENCY_FILES = 'prompt-exports/v25-m1-a2-20261109-01/candidate-01/dependency-archive-files.json'
A2_PASS_MANIFEST = 'prompt-exports-archives/v25-m1-a2-20261110-01.g0001.manifest.jsonl'
A2_PASS_RECEIPT = 'prompt-exports-archives/v25-m1-a2-20261110-01.g0001.receipt.json'
A2_COORD_MANIFEST = 'prompt-exports-archives/v25-m1-a2-resume-coordinator-20261110-01.g0001.manifest.jsonl'
A2_COORD_RECEIPT = 'prompt-exports-archives/v25-m1-a2-resume-coordinator-20261110-01.g0001.receipt.json'
PYTHON_PROFILE = 'v25/gate/a2_python_profile.json'
CALLER = 'prompt-exports/v25-m1-b1-caller-profiles-20261110-01/'
FIXTURES = 'prompt-exports/v25-m1-b1-source-draft-20261110-03/inputs/descriptor-fixtures-02.json'
ACCEPTANCE_CONTROL = {
    'negative': {
        'fixture': dict(path='prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/FORWARD-CAPACITY-ACCEPTANCE-R17-REVIEW.json',
            size=5535, sha256='c3323969bc526cd2dc435e74c4e7a4638ba117830d6bf0a4e5867e029b5b589c'),
        'authority': dict(path='prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/FINAL-CAPACITY-SEAL.json',
            size=9071, sha256='260b93d07fd450bd0a3ec1a2753b6ab012beed94cf08a19a95d933dadddfdf49')},
    'positive': {
        'fixture': dict(path='prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17i-full1-release-01/FORWARD-CAPACITY-ACCEPTANCE-R17I.json',
            size=7145, sha256='4141a5ba68a2c4852d282eeeceb561b465f716b883f2d396b13ab719a20d6269'),
        'authority': dict(path='prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17i-full1-release-01/CLOSURE-PINS.json',
            size=3649, sha256='89c013945b73132d3a210e549999ab598c031d208c9231d4852b5f1820ca6b8d')},
}
RESOURCE004 = 'B1.DRAFT03.RESOURCE.004.deep_enum'
REGISTRY = 'index.crates.io-1949cf8c6b5b557f'
TOOLBIN = Path('/Users/wxl/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin')
REFERENCE_PATHS = [f'v24/host/{name}.py' for name in (
    '__init__', 'canonical', 'descriptor', 'tool_schema', 'renderers', 'tool_results', 'tool_pages')]
APPROVED_MODIFIED = ['v25/harness/m1_b1_catalog.py']
APPROVED_NEW = ['v25/gate/b1_identity_manifest.json', 'v25/tests/test_b1_contract.py']
RETIREMENT_TESTS = [f'v25/tests/{name}.py' for name in (
    'test_b1_a4_copy_adapter', 'test_b1_a4_source_controls_equivalence',
    'test_b1_contracts', 'test_b1_diagnostic_controls', 'test_b1_discovery_controls',
    'test_b1_discovery_resolution_controls', 'test_b1_full_entry', 'test_b1_helper_identity',
    'test_b1_jobs_nested_controls', 'test_b1_joint_repair_controls',
    'test_b1_nested_owner_controls', 'test_b1_outer_controls', 'test_b1_owner_fault_controls',
    'test_b1_prior_glue_controls', 'test_b1_prior_lifetime_controls', 'test_b1_proof_controls',
    'test_b1_rebase_projection', 'test_b1_recovery_controls', 'test_b1_recovery_seams',
    'test_b1_restore_binding', 'test_b1_review_controls', 'test_b1_review_owner_controls')]
RETIREMENT_HARNESS = [f'v25/harness/{name}.py' for name in (
    'm1_b1_a4_source_controls', 'm1_b1_admit', 'm1_b1_build', 'm1_b1_closure_controls',
    'm1_b1_e11_preflight', 'm1_b1_emergency', 'm1_b1_fixture', 'm1_b1_helper_identity',
    'm1_b1_identity', 'm1_b1_ledger', 'm1_b1_mutants', 'm1_b1_outer',
    'm1_b1_owner_controls', 'm1_b1_pg', 'm1_b1_phase_facts', 'm1_b1_prior_controls',
    'm1_b1_process', 'm1_b1_regression', 'm1_b1_resolutions', 'm1_b1_resources',
    'm1_b1_specialized', 'm1_b1_suite', 'm1_b1_terminal')]
RETIREMENT_GATE = [f'v25/gate/{name}' for name in (
    'b1_helper_profile.json', 'source_manifest_b1.json')]
RETAINED_M1_P0 = [f'v25/gate/{name}' for name in (
    'commands_m1.json', 'contract_inventory_m1.json', 'scenarios_m1.json')]
APPROVED_RETIREMENT = RETIREMENT_TESTS + RETIREMENT_HARNESS + RETIREMENT_GATE
RETIREMENT_APPROVAL = 'prompt-exports/v25-b1-e4-owner-revised-approval-20261125-01/owner-revised-approval.json'
L2_SEEDS = [0, 25]
L2_EXPECTED_COUNTS = dict(corpus=6634, concrete=903, leaf=5731, typed_compared=6633,
    diagnostic=1, golden=30, overlay_rows_validated=6, corpus_bound_overlays_executed=5,
    overlay_corpus_bindings=8, resource009_H42=42, resource009_double_H9=9,
    driver_case_executions=6706, controls=5, control_negative=5, control_positive=5,
    native=22, native_named=19, normalization_unit=3, mutants=3, mutant_baselines=4,
    mutant_semantic_detections=3, mutant_equivalence_positive=1, overlays=6)
SCHEMA_REPLAY_ARTIFACT = 'prompt-exports/v25-b1-e3-final-replay-seed0-20261125-21/replay-results.json'
SCHEMA_REPLAY_SHA256 = 'd7212ef88f78f172d680f448308e523f6fbdeb7e37ad88182a1bf376fc641399'
SCHEMA_CONTROLS_ARTIFACT = 'prompt-exports/v25-b1-e3-final-controls-20261125-22/controls-results.json'
SCHEMA_CONTROLS_SHA256 = '4cdab5ede8c9faf74637c6c67ef3c2bcff7318c16bfeab55525978444a16f6e2'
SCHEMA_REPLAY_RECEIPT_SHA256 = 'd8a66a9067cb14f3ba4e245b32db6365f55891a8e4f1ed37ba21936cc6c69171'
SCHEMA_CONTROLS_RECEIPT_SHA256 = '402a7b077bd75a333ff573f7c212a034eeda9369390a9dd94b3b336f35167e1a'
SCHEMA_FAILED_L2_RECEIPT = 'prompt-exports/v25-b1-frozen-plan-l2-20261125-01/receipt.json'
SCHEMA_FAILED_L2_SHA256 = 'e18e3540dfaf14cf9f70b53d0133a8d92f6b0862084fd8b0adb4187f9b286fa2'
SCHEMA_REPLAY_RECEIPT = 'prompt-exports/v25-b1-e3-final-replay-seed0-20261125-21/receipt.json'
SCHEMA_CONTROLS_RECEIPT = 'prompt-exports/v25-b1-e3-final-controls-20261125-22/receipt.json'
GOLDEN_VECTOR = 'v24/s13/vectors/text_plain_v1.json'
GOLDEN_RENDERER_VECTORS = 'v25/vectors/v5/renderers/contracts.json'
PGNUM_CONTROL = 'B1.ASSERT.CONTROL.pgnum_as_helper'
PGNUM_OVERLAY_SHA256 = '61da4bc8074726627290068ff2cb814ac6845428aa77e7bd39db3f346cccb82f'
PGNUM_EFFECTIVE_SHA256 = '6190e93cc878b2746ce768ae593685cb507a607965bf713f4ba4416df95e3e91'
MUTANT_SITES = {
    'strictJ_global': ('tests/b1_contract_driver.rs', 'Value::parse_python(&raw, p)', 'Value::parse_j(&raw)'),
    'pgnum_as_helper': ('src/schema.rs', '.materialized_owned(true)?\n            .legacy_pg_bytes()',
        '.materialized_owned(true)?\n            .pg_from_transmission().and_then(|v| v.canonical_bytes())'),
    'schema_sort': ('src/schema.rs',
        'for (_, index) in entries {\n            check_schema(properties.child(*index), depth + 1, metrics)?;\n        }',
        'let mut sorted = entries.to_vec();\n        sorted.sort_by(|a, b| a.0.cmp(&b.0));\n        for (_, index) in &sorted {\n            check_schema(properties.child(*index), depth + 1, metrics)?;\n        }'),
}
# A test which exercises several families contributes its full duration to
# each, conservatively. This is a budget mapping, not new overlay membership.
NATIVE_FAMILY_MAP = {
    'b1_public_text_and_key_codepoint_domain': ['CANON-PY', 'CANON-J', 'DESCRIPTOR-SCHEMA'],
    'b1_subtree_rejects_foreign_arena_even_at_same_index': ['CANON-PY'],
    'b1_builder_failure_leaves_existing_values_unchanged': ['CANON-PY'],
    'b1_review_direct_python_domain_and_exact_type': ['CANON-PG', 'CANON-J', 'RESULT-RENDER-PAGE'],
    'b1_hook_move_strict_document_without_reparse': ['CANON-J'],
    'b1_hook_selected_subtree_owns_after_parent_release': ['CANON-PY', 'CANON-J'],
    'b1_hook_python_duplicate_last_value_first_position': ['CANON-PY', 'CANON-J'],
    'b1_hook_builder_order_is_separate_from_canonical_projection': ['CANON-PY', 'CANON-J'],
    'b1_hook_wide_python_integer_is_not_automatically_j': ['CANON-PG', 'CANON-J'],
    'b1_hook_surrogate_and_materialized_float_reject_only_at_j_boundary': ['CANON-PG', 'CANON-J'],
    'b1_hook_safe_int_minimum_reaches_helper_as_ordinary_data': ['CANON-PG', 'DESCRIPTOR-SCHEMA'],
    'b1_full_arena_clone_deep_and_duplicate_key_space': ['CANON-PY', 'CANON-PG', 'CANON-J'],
    'b1_input_order_is_separate_from_codec_projection': ['CANON-PY', 'CANON-PG', 'CANON-J'],
    'b1_safe_integer_minimum_is_data': ['DESCRIPTOR-SCHEMA'],
    'b1_no_default_or_failure_mutation': ['DESCRIPTOR-SCHEMA'],
    'b1_renderer_identity_and_function_error_are_separate': ['DESCRIPTOR-SCHEMA', 'RESULT-RENDER-PAGE'],
    'b1_descriptor_success_owned_after_caller_drop_and_buffer_mutation': ['DESCRIPTOR-SCHEMA'],
    'b1_compiled_schema_independent_after_buffer_mutation_no_global_cache': ['DESCRIPTOR-SCHEMA'],
    'b1_non_renderer_rejected_before_value_traversal': ['RESULT-RENDER-PAGE'],
    'renderers::b1_json_error_boundary_cases::b1_json_error_boundary_keeps_memory_error_unhandled': ['RESULT-RENDER-PAGE'],
    'tool_results::b1_json_error_boundary_cases::b1_json_error_boundary_keeps_memory_error_unhandled': ['RESULT-RENDER-PAGE'],
    'canonical::b1_materialized_arena_origin_cases::b1_materialized_handles_keep_origin_and_python_domain': ['CANON-PY'],
}
MIB = 1024 ** 2
GIB = 1024 ** 3
BUDGETS = dict(unit_policy='binary_for_all_new_contract_MB_MiB_GiB', MB_bytes=MIB,
    MiB_bytes=MIB, GiB_bytes=GIB, global_free_floor_bytes=4 * GIB,
    l0_family_seconds_exclusive=10, l0_scratch_bytes_exclusive=100 * MIB,
    l1_seconds_exclusive=600, l1_scratch_bytes_exclusive=2 * GIB,
    l2_seconds_inclusive=1800, l2_evidence_bytes_inclusive=512 * MIB,
    l3_seconds_inclusive=3600, l3_fixture_rss_bytes_inclusive=GIB,
    protocol_frame_bytes_inclusive=16 * MIB, protocol_total_bytes_inclusive=512 * MIB,
    first_error_bytes_inclusive=MIB)
PIN_LOG = {}
REF_CACHE = {}
ACTIVE_BUDGET = None


def catalog_api():
    """Bind the catalog lazily so catalog-first and gate-first imports both work."""
    global case_role, integer_profile, load_catalog
    from v25.harness import m1_b1_catalog
    case_role = m1_b1_catalog.case_role
    integer_profile = m1_b1_catalog.integer_profile
    load_catalog = m1_b1_catalog.load_catalog


def file_record(path):
    """The migrated B1 pin observer, including symlink and stat-drift refusal."""
    require(isinstance(path, (str, os.PathLike)) and not isinstance(path, (bytes, bytearray)),
        'b1_pin_path_type')
    path = Path(path)
    require(path.is_file() and not any(p.is_symlink() for p in (path, *path.parents)),
        'b1_input_symlink_or_missing')
    before = path.stat()
    raw = path.read_bytes()
    after = path.stat()
    fields = ('st_dev', 'st_ino', 'st_size', 'st_mtime_ns', 'st_ctime_ns', 'st_mode')
    require(all(getattr(before, key) == getattr(after, key) for key in fields),
        'b1_input_changed_during_read')
    return dict(path=str(path), size=len(raw), sha256=sha256(raw), device=after.st_dev,
        inode=after.st_ino, mtime_ns=after.st_mtime_ns, ctime_ns=after.st_ctime_ns,
        mode=after.st_mode & 0o7777)


def pinned(row, *, root=ROOT):
    """The only catalog pin implementation; no separate pin module exists."""
    require(type(row) is dict and row.get('accepted', True) is True, 'b1_input_not_accepted')
    relative = Path(row['path'])
    require(not relative.is_absolute() and '..' not in relative.parts, 'b1_unsafe_input_path')
    current = file_record(Path(root) / relative)
    require(current['size'] == row['size'] and current['sha256'] == row['sha256'],
        'b1_frozen_input_bytes')
    PIN_LOG.setdefault(row['path'], dict(path=row['path'], size=row['size'], sha256=row['sha256']))
    return current


from v25.harness.m1_b1_contracts import (compare_one, original_fields, read_responses,
    strict_json, typed_equal, validate_response)


class ResourceBudget(ContractError):
    pass


class IdentityDrift(ContractError):
    pass


class EvidenceFailure(ContractError):
    pass


class ParentInterrupted(ContractError):
    pass


class CommandFailure(ContractError):
    def __init__(self, reason, record):
        super().__init__(reason)
        self.record = record


def require_identity(value, reason):
    if not value:
        raise IdentityDrift(reason)


def require_unverified(value, reason):
    if not value:
        raise Unverified(reason)


def enforce_free_floor(actual, *, running):
    if actual >= BUDGETS['global_free_floor_bytes']:
        return
    if running:
        raise ResourceBudget('b1_runtime_free_floor')
    raise Unverified('b1_free_floor')


def json_value_domain(value):
    """Reject Python-only objects before the real typed JSON comparator."""
    require(value is None or type(value) in (bool, int, float, str, list, dict),
        'b1_json_value_domain')
    if type(value) is float:
        require(math.isfinite(value), 'b1_json_value_domain')
    elif type(value) is list:
        for item in value:
            json_value_domain(item)
    elif type(value) is dict:
        for key, item in value.items():
            require(type(key) is str, 'b1_json_value_domain')
            json_value_domain(item)


def json_typed_equal(left, right):
    json_value_domain(left)
    json_value_domain(right)
    typed_equal(left, right)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def bind(row, authority):
    pinned(row)
    PIN_LOG[row['path']]['binding_authority'] = authority
    return PIN_LOG[row['path']]


def bind_current(relative, authority):
    row = file_record(ROOT / relative)
    return bind(dict(path=relative, size=row['size'], sha256=row['sha256']), authority)


def load_pin(row, authority):
    bind(row, authority)
    return strict_json((ROOT / row['path']).read_bytes())


def ref_document(ref, authority='frozen_matrix_assertion'):
    row = ref['file']
    if row['path'] not in REF_CACHE:
        REF_CACHE[row['path']] = load_pin(row, authority)
    return REF_CACHE[row['path']]


def pointer(value, address):
    for key in address.strip('/').split('/') if address else []:
        key = key.replace('~1', '/').replace('~0', '~')
        value = value[int(key)] if type(value) is list else value[key]
    return value


def assertion_case_id(key, spec):
    if 'case_id' in spec:
        return spec['case_id']
    require(spec['kind'] in ('TYPED_EXPECTED_COMPARISON', 'GLOBAL_SELECTED_CASE_MANDATORY',
        'ORIGINAL_RUST_EXACT_DIFFERENTIAL'), 'b1_assertion_executor_not_case')
    if 'case_ref' in spec:
        require('request_ref' not in spec, 'b1_assertion_case_reference')
        ref = spec['case_ref']
        row = pointer(ref_document(ref), ref['pointer'])
        request = row['request']
    else:
        ref = spec['request_ref']
        row = pointer(ref_document(ref), ref['pointer'])
        request = pointer(row, ref.get('subpointer', ''))
    require(key == 'B1.ASSERT.CASE.' + request['case_id'] and
        row['case_id'] == request['case_id'] if 'case_ref' in spec else
        key == 'B1.ASSERT.CASE.' + request['case_id'], 'b1_assertion_request_binding')
    return request['case_id']


def nested(depth):
    value = 0
    for _ in range(depth):
        value = [value]
    return value


def recipe_descriptor(recipe, fixtures):
    op = recipe['operation']
    if op in ('tool_v1', 'adapter', 'deep_chain_v1') or op.endswith('_v1'):
        parameters = {'payload': nested(recipe['depth'])}
        if recipe['variant'] == 'mixed':
            parameters['mixed'] = (0.5, 2 ** 80, '固定fake')
        return {'v': 1, 'tool': {'description': 'B1 fixed fake read fixture', 'parameters': parameters}}
    result = deepcopy(fixtures['fixtures']['v24.fs.read.text']['document'])
    if recipe['variant'] == 'enum':
        result['tool']['output_schema'] = {'enum': [nested(recipe['depth'])]}
    return result


def h_input(recipe, parent, occurrence, fixtures):
    if recipe['operation'].startswith(('pin_', 'tool_match_')):
        is_v1 = recipe['operation'].endswith('v1')
        shallow = dict(operation='tool_v1' if is_v1 else 'tool_v2',
            variant='basic' if is_v1 else 'read', depth=0)
        value = recipe_descriptor(shallow, fixtures)
        if parent in ('match_pin', 'match_tool') and occurrence == 1:
            if recipe['mode'] == 'descriptor_mismatch':
                value['tool']['description'] = 'different fixed fake description'
            elif recipe['mode'] == 'deep_pin':
                if is_v1:
                    value['tool']['parameters']['payload'] = nested(1200)
                else:
                    value['tool']['output_schema'] = {'enum': [nested(1200)]}
        return value
    return recipe_descriptor(recipe, fixtures)


def direct_recipe(value):
    nodes = []
    seen = {}

    def ref(current):
        if type(current) in (dict, list, tuple):
            identity = id(current)
            if identity in seen:
                return seen[identity]
            index = len(nodes)
            seen[identity] = index
        else:
            index = len(nodes)
        nodes.append(None)
        pending.append((index, current))
        return index

    pending = []
    root = ref(value)
    while pending:
        index, current = pending.pop()
        ty = type(current)
        if ty is dict:
            require(all(type(key) is str for key in current), 'b1_caller_recipe_key_domain')
            node = dict(type='dict', exact=True,
                members=[dict(key=list(map(ord, key)), node=ref(item)) for key, item in current.items()])
        elif ty in (list, tuple):
            node = dict(type='list' if ty is list else 'tuple', items=[ref(item) for item in current])
        elif current is None:
            node = dict(type='null')
        elif ty is bool:
            node = dict(type='bool', value=current)
        elif ty is str:
            node = dict(type='text', points=list(map(ord, current)))
        elif ty is int:
            node = dict(type='number', token=str(current))
        elif ty is float:
            node = dict(type='number', token=repr(current))
        else:
            raise Unverified('b1_caller_recipe_unsupported_type')
        nodes[index] = node
    return dict(kind='direct', root=root, nodes=nodes)


def caller_observations(inputs, profile, documents):
    require(profile['recursion_limit'] == 1000 and profile['int_max_str_digits'] == 4300 and
        profile['padding_frames'] == 0 and profile['B3_qualification'] == 'NOT_GRANTED',
        'b1_caller_original_profile')
    result = {}
    for mode, profile_id in (('plain', 'CALLER.UNINSTRUMENTED.01'),
            ('events', 'CALLER.FUNCTION_EVENTS.01')):
        document = documents[mode]
        require(document['status'] == 'PYTHON_ORACLE_ONLY' and document['Rust_execution'] == 0 and
            document['business_pass'] is False and document['B3_qualification'] == 'NOT_GRANTED' and
            document['spawn_events'] == [] and document['mode'] == mode, 'b1_caller_document_role')
        require(len(document['rows']) == len(inputs) == 34, 'b1_caller_recipe_count')
        for recipe, row in zip(inputs, document['rows'], strict=True):
            typed_equal(row['recipe'], recipe)
            require(row['id'] == recipe['id'] and row['profile'] == profile_id and
                row['input_prestate_unchanged'] is True and
                row['input_prestate_before'] == row['input_prestate_after'] and
                not row['observer_errors'] and not row['spawn_events'], 'b1_caller_observation_state')
            for runtime in (row['runtime_before'], row['runtime_after']):
                require(runtime['recursion'] == 1000 and runtime['digits'] == 4300 and
                    runtime['trace'] is None and runtime['profile'] is None and
                    runtime['hashseed'] == '0', 'b1_caller_runtime_binding')
            graph = row['input_prestate_before']
            if graph['flat'] is not None:
                raw = json.dumps(graph['flat'], ensure_ascii=True, separators=(',', ':')).encode()
                require(len(raw) == graph['size'] and sha256(raw) == graph['sha256'],
                    'b1_caller_flat_identity')
        result[mode] = document['rows']
    return result


def caller_h_cases(observations, fixtures):
    cases, positions = [], []
    for row_index, row in enumerate(observations['events']):
        occurrences = {}
        for event_index, event in enumerate(row['events']):
            if (event['event'] != 'return' or event['name'] != 'pg_jsonb_text' or
                    'full_utf8_base64' not in event):
                continue
            raw = base64.b64decode(event['full_utf8_base64'], validate=True)
            require(len(raw) == event['byte_count'] and sha256(raw) == event['sha256'] and
                event['returned_type'] == 'str', 'b1_caller_H_full_bytes')
            parent = event['parent']
            occurrence = occurrences.get(parent, 0)
            occurrences[parent] = occurrence + 1
            document = h_input(row['recipe'], parent, occurrence, fixtures)
            cid = row['id'] + '.H.' + str(event_index)
            request = dict(case_id=cid, op='descriptor.helper',
                input=dict(document=direct_recipe(document)))
            expected = dict(ok=True, data=dict(helper_hex=raw.hex(), helper_size=len(raw),
                helper_sha256=sha256(raw)))
            cases.append(dict(case_id=cid, request=request, expected=expected))
            positions.append(dict(case_id=cid, caller_id=row['id'], row=row_index,
                event=event_index, parent=parent, occurrence=occurrence,
                recipe_sha256=sha256(canonical(row['recipe'])),
                request_sha256=sha256(canonical(request)), original_H_hex=raw.hex()))
    require(len(cases) == 42 and len({row['case_id'] for row in cases}) == 42,
        'b1_caller_H_exact_set')
    return cases, positions


def overlay_roles(matrix, proposal, cases):
    blocked = {row['preparation_case_id']: row for row in matrix['obligations']
        if row.get('external_blockers')}
    entries = {row['obligation_id']: row for row in proposal['entries']}
    require(len(blocked) == len(entries) == 6 and blocked.keys() == entries.keys(),
        'b1_overlay_exact_six')
    by_case = {case['case_id']: case for case in cases}
    result = []
    for cid in (row['obligation_id'] for row in proposal['entries']):
        binding, row = entries[cid], blocked[cid]
        require(sha256(canonical(row)) == binding['matrix_row_sha256'] and
            row['external_blockers'] == binding['exact_old_external_blockers'] and
            sha256(canonical(row['external_blockers'])) == binding['exact_old_blockers_sha256'],
            'b1_overlay_original_row')
        require(pointer(matrix, binding['matrix_pointer']) is row, 'b1_overlay_matrix_pointer')
        corpus = []
        for assertion_id in binding['old_required_assertion_ids']:
            if not assertion_id.startswith('B1.ASSERT.CASE.'):
                continue
            spec = matrix['assertion_registry'][assertion_id]
            case_id = assertion_case_id(assertion_id, spec)
            require(case_id in by_case, 'b1_overlay_case_outside_corpus')
            corpus.append(dict(assertion_id=assertion_id, case_id=case_id,
                role='RESOURCE_DIAGNOSTIC_ONLY' if case_id == RESOURCE004 else 'EXACT_PUBLIC_COMPARISON'))
        extra = []
        for item in row.get('bindings', []):
            case_id = item['case_id']
            require(case_id in {entry['case_id'] for entry in corpus}, 'b1_overlay_unbound_extra_case')
            request_ref = item['request_ref']
            source_row = pointer(ref_document(request_ref), request_ref['pointer'])
            request = pointer(source_row, request_ref.get('subpointer', ''))
            typed_equal(request, by_case[case_id]['request'])
            expected_ref = item['expected_ref']
            expected_row = pointer(ref_document(expected_ref), expected_ref['pointer'])
            expected = pointer(expected_row, expected_ref.get('subpointer', ''))
            typed_equal(expected, by_case[case_id]['expected'])
            extra.append(item)
        result.append(dict(obligation_id=cid, resolution_id=binding['id'],
            literal_status=binding['status'], matrix_row_sha256=binding['matrix_row_sha256'],
            exact_old_blockers_sha256=binding['exact_old_blockers_sha256'],
            old_required_assertion_ids=binding['old_required_assertion_ids'],
            required_proof_ids=binding['required_proof_ids'], corpus_bindings=corpus,
            extra_assertion_bindings=extra, closure='NOT_CLOSED'))
    require([len(row['corpus_bindings']) for row in result] == [1, 1, 3, 2, 1, 0],
        'b1_overlay_replay_binding_shape')
    return result


def original_source_rows(document, original_id):
    found = []
    def visit(value):
        if type(value) is dict:
            if value.get('id') == original_id:
                found.append(value)
            for nested_value in value.values():
                visit(nested_value)
        elif type(value) is list:
            for nested_value in value:
                visit(nested_value)
    visit(document)
    return found


def load_acceptance_controls():
    result = {}
    for role, expected_accepted in (('negative', False), ('positive', True)):
        refs = ACCEPTANCE_CONTROL[role]
        authority = load_pin(refs['authority'], 'historical accepted-control authority/' + role)
        fixture = load_pin(refs['fixture'], 'historical accepted-control fixture/' + role)
        require(fixture['accepted'] is expected_accepted and type(fixture.get('markdown')) is dict,
            'b1_acceptance_control_original_shape')
        found = []
        def visit(value):
            if type(value) is dict:
                if (value.get('sha256') == refs['fixture']['sha256'] and
                        value.get('size') == refs['fixture']['size']):
                    found.append(value)
                for item in value.values():
                    visit(item)
            elif type(value) is list:
                for item in value:
                    visit(item)
        visit(authority)
        require(found, 'b1_acceptance_control_authority_binding:' + role)
        result[role] = dict(document=fixture, pin=refs['fixture'],
            authority=refs['authority'], accepted=expected_accepted)
    return result


def discover_inputs():
    catalog_api()
    catalog, matrix, cases = load_catalog()
    roles = [case_role(case) for case in cases]
    require(roles.count('RESOURCE_DIAGNOSTIC_ONLY') == 1 and
        roles.count('EXACT_PUBLIC_COMPARISON') == 6633, 'b1_replay_role_partition')
    proposal = strict_json((ROOT / OVERLAY).read_bytes())
    # Pin the accepted caller authority through the frozen RESOURCE.009 overlay.
    resource009 = next(row for row in proposal['entries']
        if row['obligation_id'] == 'B1.RESOURCE.009')
    exact_ref = next(row for row in resource009['existing_authorities']
        if row['path'] == CALLER + 'EXACT-MANIFEST.json')
    exact = load_pin(exact_ref, 'b1_resolution_overlay/RESOURCE.009/existing_authorities')
    require(exact['file_count_excluding_self'] == 50 and exact['self_excluded'] is True,
        'b1_caller_authority_shape')
    exact_files = {row['path']: row for row in exact['files']}
    caller_rows = {}
    for suffix in ('inputs.json', 'profile.json', 'observer_02.py',
            'observed-02/plain/stdout', 'observed-02/events/stdout', 'OBSERVATION-INDEX.json'):
        path = CALLER + suffix
        require(path in exact_files, 'b1_caller_authority_missing')
        caller_rows[suffix] = exact_files[path]
    inputs = load_pin(caller_rows['inputs.json'], 'caller EXACT-MANIFEST')['cases']
    profile = load_pin(caller_rows['profile.json'], 'caller EXACT-MANIFEST')
    documents = {mode: load_pin(caller_rows[f'observed-02/{mode}/stdout'], 'caller EXACT-MANIFEST')
        for mode in ('plain', 'events')}
    bind(caller_rows['observer_02.py'], 'caller EXACT-MANIFEST; recipe source only, not executed')
    observations = caller_observations(inputs, profile, documents)
    # The descriptor fixture identity comes from the original frozen archive
    # manifest, not from hashing an arbitrary current file into legitimacy.
    package = next(row for row in catalog['archive_packages']
        if row['name'] == 'v25-m1-b1-source-draft-20261110-03')
    bind(package['receipt'], 'b1_input_catalog/source-draft-03 archive receipt')
    manifest_rows = [strict_json(line) for line in
        (ROOT / package['manifest']['path']).read_bytes().splitlines()]
    bind(package['manifest'], 'b1_input_catalog/source-draft-03 archive manifest')
    fixture_old = next(row for row in manifest_rows if row['path'].endswith(
        '/inputs/descriptor-fixtures-02.json'))
    fixture_ref = dict(path='prompt-exports/' + fixture_old['path'],
        size=fixture_old['size'], sha256=fixture_old['sha256'])
    fixtures = load_pin(fixture_ref, 'source-draft-03 archive manifest')
    h_cases, h_positions = caller_h_cases(observations, fixtures)
    index = load_pin(catalog['caller_index'], 'b1_input_catalog/caller_index')
    typed_equal(index, load_pin(caller_rows['OBSERVATION-INDEX.json'], 'caller EXACT-MANIFEST'))
    for row in (S_PATH, D_PATH, PLAN_PATH, OWNER_RECORD, A2_BUILD, A2_CACHE_COPY, A2_TOOLS,
            A2_SOURCE_INVENTORY, A2_DEPENDENCY_FILES, A2_PASS_MANIFEST, A2_PASS_RECEIPT,
            A2_COORD_MANIFEST, A2_COORD_RECEIPT, A2_TOOLS_RESOLVED, RETIREMENT_APPROVAL):
        bind_current(row, 'signed/owner/A2 authority closure')
    require(PIN_LOG[S_PATH]['sha256'] == S_SHA256 and PIN_LOG[D_PATH]['sha256'] == D_SHA256,
        'b1_signed_contract_drift')
    # Schema-regression closure: every E3/L2 artifact and receipt the L2 regression
    # consumes is a manifest-bound private input with a frozen expected sha. The
    # same-dir receipts certify the producer result documents they accompany.
    for relative, authority in (
            (SCHEMA_REPLAY_ARTIFACT,
                'E3 final replay result document; same-dir receipt result_file binding'),
            (SCHEMA_REPLAY_RECEIPT,
                'E3 final replay run receipt; sha frozen by owner WI4 recovery handoff'),
            (SCHEMA_CONTROLS_ARTIFACT,
                'E3 final controls result document; same-dir receipt result_file binding'),
            (SCHEMA_CONTROLS_RECEIPT,
                'E3 final controls run receipt; sha recorded in signed plan WI3 progress'),
            (SCHEMA_FAILED_L2_RECEIPT,
                'frozen-plan L2 failure receipt (required_proof_ids); sha frozen by owner WI4 recovery handoff')):
        bind_current(relative, authority)
    require(all(PIN_LOG[row]['sha256'] == sha for row, sha in (
            (SCHEMA_REPLAY_ARTIFACT, SCHEMA_REPLAY_SHA256),
            (SCHEMA_REPLAY_RECEIPT, SCHEMA_REPLAY_RECEIPT_SHA256),
            (SCHEMA_CONTROLS_ARTIFACT, SCHEMA_CONTROLS_SHA256),
            (SCHEMA_CONTROLS_RECEIPT, SCHEMA_CONTROLS_RECEIPT_SHA256),
            (SCHEMA_FAILED_L2_RECEIPT, SCHEMA_FAILED_L2_SHA256))),
        'b1_schema_artifact_pin_drift')
    schema_replay_pin = strict_json((ROOT / SCHEMA_REPLAY_RECEIPT).read_bytes())
    schema_controls_pin = strict_json((ROOT / SCHEMA_CONTROLS_RECEIPT).read_bytes())
    require(schema_replay_pin['result_file']['sha256'] == SCHEMA_REPLAY_SHA256 and
        Path(schema_replay_pin['result_file']['path']).name == 'replay-results.json' and
        schema_controls_pin['result_file']['sha256'] == SCHEMA_CONTROLS_SHA256 and
        Path(schema_controls_pin['result_file']['path']).name == 'controls-results.json',
        'b1_schema_receipt_certifies_artifact')
    overlays = overlay_roles(matrix, proposal, cases)
    golden = []
    by_case = {case['case_id']: case for case in cases}
    golden_sources = {path: strict_json((ROOT / path).read_bytes())
        for path in (GOLDEN_RENDERER_VECTORS, GOLDEN_VECTOR)}
    for key, spec in matrix['assertion_registry'].items():
        if not key.startswith('B1.ASSERT.CASE.B1.DRAFT.GOLDEN.'):
            continue
        case_id = assertion_case_id(key, spec)
        expected_ref = spec['expected_ref']
        row = pointer(ref_document(expected_ref), expected_ref['pointer'])
        expected = pointer(row, expected_ref.get('subpointer', ''))
        case = by_case[case_id]
        typed_equal(expected, case['expected'])
        source = case.get('source')
        require(type(source) is dict and source.get('path') in golden_sources and
            source.get('original_id') == case_id.removeprefix('B1.DRAFT.GOLDEN.'),
            'b1_golden_source_binding')
        originals = original_source_rows(golden_sources[source['path']], source['original_id'])
        require(len(originals) == 1, 'b1_golden_original_row')
        original = originals[0]
        for domain in ('args', 'value'):
            recipe = case['request']['input'][domain]
            require(recipe['kind'] == 'python_bytes', 'b1_golden_input_recipe')
            typed_equal(strict_json(bytes.fromhex(recipe['raw_hex'])), original[domain])
        typed_equal(case['expected']['data']['content_hex'],
            v24_canonical.compact_json(original['content']).hex())
        typed_equal(case['expected']['data']['meta_hex'],
            v24_canonical.compact_json(original['meta']).hex())
        golden.append(dict(assertion_id=key, case_id=case_id,
            source_path=source['path'], original_id=source['original_id']))
    require(len(golden) == 30 and len({row['case_id'] for row in golden}) == 30,
        'b1_golden_exact_thirty')
    build_profile = strict_json((ROOT / PROFILE).read_bytes())
    native = dict(targets=build_profile['native_tests'],
        normalization_unit_tests=build_profile['normalization_unit_tests'])
    native_ids = [name for names in native['targets'].values() for name in names]
    native_ids += native['normalization_unit_tests']
    require(len(native_ids) == len(set(native_ids)) == 22 and
        set(native_ids) == set(NATIVE_FAMILY_MAP) and
        sum(len(names) for names in native['targets'].values()) == 19 and
        len(native['normalization_unit_tests']) == 3 and
        all(NATIVE_FAMILY_MAP[name] for name in native_ids), 'b1_native_selector_shape')
    mutants = []
    for key, spec in matrix['assertion_registry'].items():
        if spec['kind'] != 'ISOLATED_RUST_SEMANTIC_MUTANT':
            continue
        name = key.rsplit('.', 1)[1]
        require(name in MUTANT_SITES, 'b1_mutant_live_site_name')
        path, search, replacement = MUTANT_SITES[name]
        raw = (ROOT / 'v25/rust/crates/pump' / path).read_bytes()
        require(raw.count(search.encode()) == 1, 'b1_mutant_single_rebased_site')
        mutants.append(dict(assertion_id=key, **spec,
            rebased_site=dict(path='v25/rust/crates/pump/' + path, search=search,
                replace=replacement, match_count=1,
                execution='TRANSCRIBED_E3_EXECUTION_RECEIPT_REQUIRED')))
    require(len(mutants) == 3, 'b1_mutant_exact_three')
    mutant_overlay = strict_json((ROOT / MUTANT_OVERLAY).read_bytes())
    pgnum_spec = next(row for row in mutants if row['assertion_id'] == PGNUM_CONTROL)
    pgnum_control = load_pgnum_control(pgnum_spec, cases, matrix, mutant_overlay)
    acceptance_controls = load_acceptance_controls()
    return dict(catalog=catalog, matrix=matrix, cases=cases, proposal=proposal,
        overlays=overlays, golden=golden, native=native, mutants=mutants,
        mutant_overlay=mutant_overlay, pgnum_control=pgnum_control,
        acceptance_controls=acceptance_controls, observations=observations, h_cases=h_cases,
        h_positions=h_positions, caller_index=index)


def git_run(arguments, *, decode=True):
    result = subprocess.run(['/usr/bin/git', *arguments], cwd=ROOT,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    require(result.returncode == 0, 'b1_git_read_failed:' + arguments[0])
    return result.stdout.decode().strip() if decode else result.stdout


def tracked_rows(paths, tree_path):
    tree = git_run(['rev-parse', tree_path])
    listing = git_run(['ls-tree', tree_path])
    blobs = {parts[3]: parts[2] for line in listing.splitlines()
        if len(parts := line.split()) >= 4}
    rows = []
    for path in paths:
        record = file_record(ROOT / path)
        rows.append(dict(path=path, size=record['size'], sha256=record['sha256'],
            commit=EXPECTED_HEAD, tree=tree, blob=blobs[Path(path).name]))
    return rows


def reference_binding():
    return tracked_rows(REFERENCE_PATHS, 'HEAD:v24/host')


def role_manifest(discovery):
    return dict(golden=discovery['golden'], overlays=discovery['overlays'],
        native=discovery['native'], native_family_map=NATIVE_FAMILY_MAP,
        mutants=discovery['mutants'],
        accepted_false_control={role: dict(fixture=row['pin'], authority=row['authority'],
            accepted=row['accepted']) for role, row in discovery['acceptance_controls'].items()},
        mutant_control_overlay=discovery['mutant_overlay'],
        resource009_H42_ids=[case['case_id'] for case in discovery['h_cases']],
        resource009_H42_positions=discovery['h_positions'],
        resource009_double_H9=discovery['caller_index']['fullbyte_pair_checks'])


def excluded_v25(relative, exclude_parts, exclude_names):
    return any(part in exclude_parts for part in relative.parts) or relative.name in exclude_names


def v25_files(exclude_parts, exclude_names):
    result = []
    for path in (ROOT / 'v25').rglob('*'):
        require(not path.is_symlink(), 'b1_v25_symlink')
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if not excluded_v25(relative, exclude_parts, exclude_names):
            result.append(relative.as_posix())
    return sorted(result)


def accepted_a2_cache_binding():
    source_record = file_record(ROOT / A2_SOURCE_INVENTORY)
    dependency_record = file_record(ROOT / A2_DEPENDENCY_FILES)
    tools_record = file_record(ROOT / A2_TOOLS)
    resolved_tools_record = file_record(ROOT / A2_TOOLS_RESOLVED)
    result = []
    for manifest_path, receipt_path, prefixes in (
            (A2_PASS_MANIFEST, A2_PASS_RECEIPT, ('v25-m1-a2-20261110-01/candidate-03/',)),
            (A2_COORD_MANIFEST, A2_COORD_RECEIPT,
             ('v25-m1-a2-resume-coordinator-20261110-01/independent-01/batch/',
              'v25-m1-a2-resume-coordinator-20261110-01/closeout-02/'))):
        receipt = strict_json((ROOT / receipt_path).read_bytes())
        manifest_raw = (ROOT / manifest_path).read_bytes()
        require(receipt['archive_verified_all_bytes'] is True and
            receipt['manifest_sha256'] == sha256(manifest_raw), 'b1_A2_archive_receipt_binding')
        rows = [strict_json(line) for line in manifest_raw.splitlines()]
        indexed = {row['path']: row for row in rows}
        required = {'cache/source-inventory.json': source_record,
            'dependency-archive-files.json': dependency_record, 'tools.json': tools_record,
            'tools-resolved.json': resolved_tools_record}
        for suffix, current in required.items():
            matches = [row for path, row in indexed.items() if path.startswith(prefixes) and
                path.endswith('/' + suffix)]
            require(len(matches) == 1 and matches[0]['sha256'] == current['sha256'] and
                matches[0]['size'] == current['size'], 'b1_accepted_A2_cache_identity_mismatch')
        release_ids = {'v25-m1-a2-20261110-01/candidate-03/final-build-identity.json':
                '1cc5fde9e3c307ae45bc9281d0ec611baec20641d9f5e0d589fe13d1740bf492',
            'v25-m1-a2-resume-coordinator-20261110-01/independent-01/batch/final-build-identity.json':
                'a5ea8c5c0b363c71ceb67ab96dee8676a050d27951010d660e1aae0e72f0a69c',
            'v25-m1-a2-resume-coordinator-20261110-01/closeout-02/coordinator-a2-release.json':
                '6579a84ddec129ab86414686e34bf68a589df55126a84e32df8d1dad9c69d605'}
        for path, digest in release_ids.items():
            if path.startswith(prefixes):
                require(indexed[path]['sha256'] == digest, 'b1_accepted_A2_release_identity')
        result.append(dict(manifest=manifest_path, receipt=receipt_path,
            cache_tools_bytes_match_accepted_A2=True))
    return result


def verify_python_runtime():
    profile = strict_json((ROOT / PYTHON_PROFILE).read_bytes())
    import _json
    require(Path(sys.executable).resolve() == Path(profile['provenance'][0]['path']).resolve() and
        sys.version == profile['version'] and sys.implementation.name == profile['implementation'] and
        sys.getrecursionlimit() == profile['sys_recursion_limit'] and
        sys.get_int_max_str_digits() == profile['int_max_str_digits'] and
        sys.gettrace() is None and sys.getprofile() is None and
        _json.__spec__.origin == profile['json_accelerator_origin'], 'b1_python_runtime_profile')


def generate_manifest(discovery):
    exclude_parts = ['__pycache__', '.pgdata', '.venv', 'node_modules', 'prompt-exports', 'target']
    exclude_names = []
    excludes = [dict(path='v25/README.md', reason='closeout prose; not a gate input'),
        dict(path=MANIFEST, reason='self digest is recorded only in receipts')]
    excluded_paths = {row['path'] for row in excludes}
    include = []
    retired = []
    approval = strict_json((ROOT / RETIREMENT_APPROVAL).read_bytes())
    require(approval['approved_retirement_paths'] == APPROVED_RETIREMENT and
        approval['approved_retirement_count'] == len(APPROVED_RETIREMENT),
        'b1_retirement_approval_shape')
    approved_rows = {row['path']: row for row in approval['per_path']}
    require(set(approved_rows) == set(APPROVED_RETIREMENT), 'b1_retirement_approval_paths')
    candidate_paths = sorted(set(v25_files(exclude_parts, exclude_names)) | set(APPROVED_RETIREMENT))
    for path in candidate_paths:
        if path in excluded_paths:
            continue
        if path in APPROVED_RETIREMENT:
            approved = approved_rows[path]
            if (ROOT / path).exists():
                current = file_record(ROOT / path)
                require(current['size'] == approved['size'] and
                    current['sha256'] == approved['sha256'], 'b1_retirement_approved_bytes')
            retired.append(dict(path=path, size=approved['size'], sha256=approved['sha256']))
        else:
            row = file_record(ROOT / path)
            include.append(dict(path=path, size=row['size'], sha256=row['sha256']))
    build_identity = strict_json((ROOT / A2_BUILD).read_bytes())
    require(build_identity['format'] == 'v25-a2-build-identity' and
        build_identity['status'] == 'PASS_A2_BUILD', 'b1_a2_build_authority')
    dependency = build_identity['dependency_sources']
    require(dependency['packages'] == 125 and dependency['files'] == 7997 and
        dependency['archive_manifest_sha256'] == build_identity['dependency_manifest_sha256'],
        'b1_a2_dependency_authority')
    tools = []
    approved_tools = strict_json((ROOT / A2_TOOLS).read_bytes())
    for row in approved_tools:
        if row['name'] not in ('cargo', 'rustc', 'rustdoc', 'cc', 'ld', 'xcrun'):
            continue
        current = file_record(row['resolved'])
        require(current['sha256'] == row['sha256'], 'b1_a2_tool_drift')
        tools.append(dict(name=row['name'], path=row['resolved'], size=current['size'],
            sha256=current['sha256'], authority=A2_TOOLS))
    resolved_tools = {row['name']: row for row in strict_json((ROOT / A2_TOOLS_RESOLVED).read_bytes())}
    for name in ('cc-resolved', 'linker-resolved'):
        row = resolved_tools[name]
        current = file_record(row['resolved'])
        require(current['sha256'] == row['sha256'], 'b1_A2_resolved_tool_drift')
        tools.append(dict(name=name, path=row['resolved'], size=current['size'],
            sha256=current['sha256'], authority=A2_TOOLS_RESOLVED))
    python_profile = strict_json((ROOT / PYTHON_PROFILE).read_bytes())
    verify_python_runtime()
    for row in python_profile['provenance']:
        current = file_record(row['path'])
        require(current['size'] == row['size'] and current['sha256'] == row['sha256'],
            'b1_python_provenance')
        tools.append(dict(name='python_provenance', path=row['path'], size=row['size'],
            sha256=row['sha256'], authority=PYTHON_PROFILE))
    lock_record = file_record(ROOT / 'v25/rust/Cargo.lock')
    old_lock = next(row for row in build_identity['source_after']['files']
        if row['path'] == 'v25/rust/Cargo.lock')
    require(lock_record['size'] == old_lock['size'] and
        lock_record['sha256'] == old_lock['sha256'], 'b1_lock_changed_revalidation_required')
    private = sorted(PIN_LOG.values(), key=lambda row: row['path'])
    return dict(format='v25-b1-identity-manifest', v=1, stage='B1', contract='new',
        identity_variant='manifest', b1_acceptance=False,
        source_control=dict(commit=EXPECTED_HEAD, branch=BRANCH,
            approved_modified=APPROVED_MODIFIED, approved_new=APPROVED_NEW,
            approved_retirement=APPROVED_RETIREMENT,
            retained_M1_P0_exceptions=RETAINED_M1_P0,
            retirement_approval=RETIREMENT_APPROVAL,
            retirement_required_for_l2=True,
            reference_closure=reference_binding(),
            golden_vector_closure=tracked_rows([GOLDEN_VECTOR], 'HEAD:v24/s13/vectors')),
        signature=dict(S_path=S_PATH, S_sha256=S_SHA256, D_path=D_PATH, D_sha256=D_SHA256,
            signed_at='2026-11-24T15:38:33Z', signature_commit=SIGNATURE_COMMIT,
            authorization='owner work item 2/5 E1+E2; ' + OWNER_RECORD),
        budgets=BUDGETS, include=include, exclude=excludes, retired=retired,
        l2=dict(seeds=L2_SEEDS, ordered=True, subset_allowed=False,
            independent_chunk_scheduling_only=True, response_files_shared=False,
            native_build_once=True, mutants_build_once=True,
            mutants_execute_in_each_seed=True, identity_check_count=4,
            final_receipt='receipt.json', final_evidence_bytes_inclusive=512 * MIB),
        exclude_parts=exclude_parts, exclude_names=exclude_names,
        private_inputs=private, cargo_lock=dict(path='v25/rust/Cargo.lock',
            size=lock_record['size'], sha256=lock_record['sha256'], unchanged_from_A2=True),
        cache=dict(selection='preferred_A2', root=CACHE_HOME_REL, packages=125,
            dependency_files=7997, dependency_manifest_sha256=build_identity['dependency_manifest_sha256'],
            archive_manifest_sha256=dependency['archive_manifest_sha256'],
            authorities=[A2_BUILD, A2_CACHE_COPY, A2_TOOLS, A2_TOOLS_RESOLVED],
            accepted_A2_archive_bindings=accepted_a2_cache_binding(),
            candidate_01_differential_not_used_as_acceptance=True,
            lock_unchanged_no_per_replay_rescan=True),
        toolchain=tools, roles=role_manifest(discovery),
        counts=dict(corpus=6634, concrete=903, leaf=5731, golden=30, overlays=6,
            corpus_bound_overlays=5, resource009_H42=42, resource009_double_H9=9,
            mutants=3, native_named=19, normalization_unit=3),
        notes=dict(manifest_self_digest=False,
            overlay_closure='E3 native proof only; no complete overlay is closed',
            codec_invariance='frozen bindings=[]; controls/L2 receipt must prove B1.NATIVE.ORDER without a corpus binding',
            decision_rule='no aggregate digest may substitute for a frozen overlay binding'))


def write_manifest(document):
    path = ROOT / MANIFEST
    require(not path.is_symlink() and path.parent.is_dir(), 'b1_manifest_path')
    raw = (json.dumps(document, ensure_ascii=False, sort_keys=True, indent=2,
        allow_nan=False) + '\n').encode()
    temporary = path.with_name('.b1_identity_manifest.json.tmp.' + str(os.getpid()))
    try:
        with temporary.open('xb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return sha256(raw)


def check_private_row(row):
    current = file_record(ROOT / row['path'])
    require_identity(current['size'] == row['size'] and current['sha256'] == row['sha256'],
        'b1_private_input_drift:' + row['path'])


def verify_source_control(manifest, *, for_l2=False):
    require(git_run(['rev-parse', 'HEAD']) == EXPECTED_HEAD and
        git_run(['branch', '--show-current']) == BRANCH, 'b1_head_or_branch_drift')
    cached = subprocess.run(['/usr/bin/git', 'diff', '--cached', '--exit-code'], cwd=ROOT)
    require(cached.returncode == 0, 'b1_index_not_empty')
    all_changed = set(git_run(['diff', '--name-only', 'HEAD', '--', 'v25']).splitlines())
    modified = set(git_run(['diff', '--diff-filter=M', '--name-only', 'HEAD', '--', 'v25']).splitlines())
    deleted = set(git_run(['diff', '--diff-filter=D', '--name-only', 'HEAD', '--', 'v25']).splitlines())
    new = set(git_run(['ls-files', '--others', '--exclude-standard', '--', 'v25']).splitlines())
    expected_deleted = set(APPROVED_RETIREMENT) if for_l2 else set()
    require(modified == set(APPROVED_MODIFIED) and new == set(APPROVED_NEW) and
        deleted == expected_deleted and all_changed == modified | deleted,
        'b1_retirement_set_mismatch' if for_l2 else 'b1_unapproved_v25_worktree_change')
    require(manifest['source_control'].get('approved_retirement') == APPROVED_RETIREMENT and
        manifest['source_control'].get('retained_M1_P0_exceptions') == RETAINED_M1_P0 and
        manifest['source_control'].get('retirement_approval') == RETIREMENT_APPROVAL and
        manifest['source_control'].get('retirement_required_for_l2') is True,
        'b1_retirement_manifest_binding')
    old_catalog = git_run(['cat-file', 'blob', 'HEAD:v25/harness/m1_b1_catalog.py'], decode=False)
    old_import = b'from v25.harness.m1_b1_identity import ROOT, CATALOG, pinned'
    new_import = b'from v25.tests.test_b1_contract import ROOT, CATALOG, pinned'
    require(old_catalog.count(old_import) == 1 and
        (ROOT / 'v25/harness/m1_b1_catalog.py').read_bytes() == old_catalog.replace(
            old_import, new_import), 'b1_catalog_change_not_exact_approved_import')
    require(not git_run(['diff', '--name-only', 'HEAD', '--', *REFERENCE_PATHS, GOLDEN_VECTOR]),
        'b1_reference_worktree_drift')
    for row in [*manifest['source_control']['reference_closure'],
            *manifest['source_control']['golden_vector_closure']]:
        require(git_run(['rev-parse', 'HEAD:' + row['path']]) == row['blob'],
            'b1_reference_blob_drift')
        check_private_row(row)
    for path, expected in ((S_PATH, S_SHA256), (D_PATH, D_SHA256)):
        raw = git_run(['cat-file', 'blob', SIGNATURE_COMMIT + ':' + path], decode=False)
        require(sha256(raw) == expected, 'b1_signature_commit_byte_drift')


def check_manifest_classification(manifest, actual, *, for_l2=False):
    excluded_paths = {row['path'] for row in manifest['exclude']}
    retired_paths = {row['path'] for row in manifest.get('retired', [])}
    included = [row['path'] for row in manifest['include']]
    require(included == sorted(included) and len(included) == len(set(included)),
        'b1_manifest_include_order')
    expected = set(included) | excluded_paths | (set() if for_l2 else retired_paths)
    require(expected == actual and not set(included) & excluded_paths and
        not retired_paths & set(included) and (not for_l2 or not retired_paths & actual),
        'b1_manifest_unclassified_v25_file')


def verify_manifest(manifest, discovery, *, for_l2=False):
    verify_python_runtime()
    require(manifest['format'] == 'v25-b1-identity-manifest' and manifest['v'] == 1 and
        manifest['identity_variant'] == 'manifest' and manifest['b1_acceptance'] is False,
        'b1_manifest_format')
    require(manifest['budgets'] == BUDGETS, 'b1_budget_unit_drift')
    require(manifest.get('l2') == dict(seeds=L2_SEEDS, ordered=True, subset_allowed=False,
        independent_chunk_scheduling_only=True, response_files_shared=False,
        native_build_once=True, mutants_build_once=True, mutants_execute_in_each_seed=True,
        identity_check_count=4, final_receipt='receipt.json',
        final_evidence_bytes_inclusive=512 * MIB), 'b1_l2_manifest_policy')
    actual = set(v25_files(manifest['exclude_parts'], manifest['exclude_names']))
    check_manifest_classification(manifest, actual, for_l2=for_l2)
    for row in manifest['include']:
        check_private_row(row)
    if not for_l2:
        for row in manifest.get('retired', []):
            check_private_row(row)
    require(manifest['private_inputs'] == sorted(PIN_LOG.values(), key=lambda row: row['path']),
        'b1_actual_pin_closure_drift')
    for row in manifest['private_inputs']:
        check_private_row(row)
    for row in manifest['toolchain']:
        current = file_record(row['path'])
        require(current['size'] == row['size'] and current['sha256'] == row['sha256'],
            'b1_toolchain_drift')
    check_private_row(manifest['cargo_lock'])
    json_typed_equal(manifest['roles'], role_manifest(discovery))
    verify_source_control(manifest, for_l2=for_l2)
    identities = [*manifest['include'], *manifest['private_inputs'],
        *[dict(path=row['path'], size=row['size'], sha256=row['sha256'])
          for row in manifest['toolchain']]]
    identities.sort(key=lambda row: row['path'])
    return dict(manifest_sha256=sha256((ROOT / MANIFEST).read_bytes()),
        ordered_input_identities=identities, cargo_lock_digest=manifest['cargo_lock']['sha256'])


def private_dir(path):
    path = Path(os.path.abspath(path))
    require(path.is_relative_to(ROOT / 'prompt-exports') and path.name.startswith('v25-b1-'),
        'b1_evidence_path')
    require(not path.exists() and not path.is_symlink() and path.parent.is_dir() and
        not any(item.is_symlink() for item in (path, *path.parents)), 'b1_evidence_fresh_path')
    enforce_free_floor(free_bytes(path.parent), running=False)
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)
    for name in ('home', 'xdg', 'tmp', 'scratch'):
        (path / name).mkdir(mode=0o700)
    return path


def private_write(path, raw):
    path = Path(path)
    require(not path.exists() and not any(item.is_symlink() for item in (path, *path.parents)),
        'b1_evidence_write_path')
    try:
        with path.open('xb') as stream:
            os.fchmod(stream.fileno(), 0o600)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    except OSError as error:
        raise EvidenceFailure('b1_evidence_write_failed') from error
    if ACTIVE_BUDGET is not None:
        ACTIVE_BUDGET.record_write(path, len(raw))
    return dict(path=str(path), size=len(raw), sha256=sha256(raw))


def free_bytes(path):
    state = os.statvfs(path)
    return state.f_frsize * state.f_bavail


def tree_usage(path):
    logical = allocated = files = 0
    if not Path(path).exists():
        return dict(files=0, logical_bytes=0, allocated_bytes=0)
    for item in Path(path).rglob('*'):
        if item.is_file():
            state = item.stat()
            logical += state.st_size
            allocated += state.st_blocks * 512
            files += 1
    return dict(files=files, logical_bytes=logical, allocated_bytes=allocated)


def child_env(evidence, *, seed=0, profile=None, cargo=None):
    env = dict(PATH=str(TOOLBIN) + ':/usr/bin:/bin:/usr/sbin:/sbin',
        HOME=str(evidence / 'home'), XDG_CONFIG_HOME=str(evidence / 'xdg'), TMPDIR=str(evidence / 'tmp'),
        PYTHONDONTWRITEBYTECODE='1', PYTHONHASHSEED=str(seed),
        UV_NO_ENV_FILE='1', UV_OFFLINE='1', UV_NO_SYNC='1', LC_ALL='C', LANG='C',
        RUSTUP_AUTO_INSTALL='0', RUSTUP_TOOLCHAIN='1.96.0', V24_UI_MODE='fake')
    if profile is not None:
        env['PYTHONINTMAXSTRDIGITS'] = str(profile)
    if cargo is not None:
        env.update(CARGO_HOME=str(cargo['home']), CARGO_TARGET_DIR=str(cargo['target']),
            CARGO_BUILD_JOBS='1', CARGO_NET_OFFLINE='true', CARGO_INCREMENTAL='0',
            RUSTC=str(TOOLBIN / 'rustc'), RUSTDOC=str(TOOLBIN / 'rustdoc'),
            CC='/usr/bin/cc')
    return env


def group_gone(pgid):
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except OSError:
        return False
    return False


def wait_group_gone(pgid, timeout):
    deadline = time.monotonic() + timeout
    while True:
        if group_gone(pgid):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)


def signal_owned_group(pgid, sig, signals):
    """Signal only a group created by this parent, never a recovered PID."""
    try:
        os.killpg(pgid, sig)
        signals.append(dict(pgid=pgid, signal=sig.name))
    except ProcessLookupError:
        pass


def run_command(label, argv, env, *, cwd=ROOT, timeout, sandbox=True, network_proof=None):
    guarded = (['/usr/bin/sandbox-exec', '-p', '(version 1)\n(allow default)\n(deny network*)',
        *map(str, argv)] if sandbox else list(map(str, argv)))
    started = time.monotonic()
    enforce_free_floor(free_bytes(cwd), running=True)
    process = subprocess.Popen(guarded, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    timed_out = False
    interrupted = None
    signals = []
    stdout = stderr = b''
    try:
        try:
            stdout, stderr = process.communicate(timeout=max(0.001, timeout))
        except subprocess.TimeoutExpired:
            timed_out = True
            signal_owned_group(process.pid, signal.SIGTERM, signals)
            try:
                stdout, stderr = process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                signal_owned_group(process.pid, signal.SIGKILL, signals)
                stdout, stderr = process.communicate()
        except BaseException as error:
            interrupted = error
            signal_owned_group(process.pid, signal.SIGTERM, signals)
            try:
                stdout, stderr = process.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                signal_owned_group(process.pid, signal.SIGKILL, signals)
                stdout, stderr = process.communicate()
    finally:
        # A nominally successful child may still own descendants. They are part
        # of this new session and must not leak into later control families.
        escape = not wait_group_gone(process.pid, 0)
        if escape:
            signal_owned_group(process.pid, signal.SIGTERM, signals)
            if not wait_group_gone(process.pid, 1):
                signal_owned_group(process.pid, signal.SIGKILL, signals)
        gone = wait_group_gone(process.pid, 2)
        if process.poll() is None:
            try:
                process.wait(timeout=0.1)
            except subprocess.TimeoutExpired:
                pass
    record = dict(label=label, argv=list(map(str, argv)), guarded_argv=guarded,
        cwd=str(cwd), pid=process.pid, pgid=process.pid, exit=process.returncode,
        signal=-process.returncode if process.returncode < 0 else None,
        timeout=timed_out, duration_s=time.monotonic() - started,
        stdout=dict(size=len(stdout), sha256=sha256(stdout)), stderr=dict(size=len(stderr), sha256=sha256(stderr)),
        network_denial=network_proof or 'sandbox-exec deny network*', owned_new_session=True,
        signals=signals, leader_reaped=process.poll() is not None,
        group_gone=gone, descendant_escape=escape,
        term_escalated=any(row['signal'] == 'SIGTERM' for row in signals),
        kill_escalated=any(row['signal'] == 'SIGKILL' for row in signals))
    if timed_out or process.returncode != 0 or not gone or escape:
        record['stdout_prefix'] = stdout[:4096].decode('utf-8', errors='replace')
        record['stderr_prefix'] = stderr[:4096].decode('utf-8', errors='replace')
    if interrupted is not None:
        interrupted.record = record
        raise interrupted
    if timed_out or process.returncode != 0 or not gone or escape:
        reason = ('b1_command_timeout' if timed_out else 'b1_command_group_escape' if escape or not gone
            else 'b1_command_exit:' + label)
        raise CommandFailure(reason, record)
    return record, stdout, stderr


def index_entry(name):
    if len(name) == 1:
        return '1/' + name
    if len(name) == 2:
        return '2/' + name
    if len(name) == 3:
        return '3/' + name[0] + '/' + name
    return name[:2] + '/' + name[2:4] + '/' + name


def cache_inventory(home, packages):
    require(home.is_absolute() and home.is_dir() and not home.is_symlink(), 'a1_cargo_home')
    require(not any((home / name).exists() for name in
        ('config', 'config.toml', 'credentials', 'credentials.toml')), 'a1_cargo_home_configuration')
    registry = home / 'registry'
    require(registry.is_dir() and not registry.is_symlink(), 'a1_registry_directory')
    rows, missing = [], []
    for package in packages:
        name, version = package['name'], package['version']
        archive = registry / 'cache' / REGISTRY / f'{name}-{version}.crate'
        index = registry / 'index' / REGISTRY / '.cache' / index_entry(name)
        if not archive.is_file() or not index.is_file():
            missing.append(dict(name=name, version=version, archive=archive.is_file(), index=index.is_file()))
            continue
        for path in (archive, index):
            require(not any(item.is_symlink() for item in (path, *path.parents)), 'a1_cache_symlink')
        raw = archive.read_bytes()
        require(sha256(raw) == package['checksum'], 'a1_archive_checksum')
        records = [json.loads(part) for part in index.read_bytes().split(b'\0') if part.startswith(b'{')]
        matches = [row for row in records if row.get('name') == name and row.get('vers') == version]
        require(len(matches) == 1 and matches[0]['cksum'] == package['checksum'], 'a1_index_checksum')
        observed = dict(size=len(raw), index_sha256=sha256(index.read_bytes()))
        for field, value in observed.items():
            if field in package:
                require(type(package[field]) is type(value) and package[field] == value,
                    'a1_cache_observed_field_mismatch:' + field)
        row = dict(package)
        row.update(observed)
        rows.append(row)
    return dict(packages=rows, missing=missing)


def cache_index_identity(home):
    base = home / 'registry/index' / REGISTRY
    rows = []
    for path in sorted(base.rglob('*')):
        require(not path.is_symlink(), 'a1_cache_tree_symlink')
        if path.is_file():
            raw = path.read_bytes()
            rows.append(dict(path=path.relative_to(base).as_posix(),
                sha256=sha256(raw), size=len(raw)))
    return dict(files=len(rows), index_aggregate=sha256(canonical(rows)))


def extracted_dependency_identity(home, manifests):
    """Bind Cargo's actual extracted source bytes to the accepted crate manifests."""
    source = home / 'registry/src'
    require(source.is_dir() and not source.is_symlink(), 'a1_dependency_source_root')
    entries = list(source.rglob('*'))
    require(not any(path.is_symlink() for path in entries), 'a1_dependency_source_symlink')
    require({path.name for path in source.iterdir()} == {REGISTRY}, 'a1_dependency_registry_set')
    registry = source / REGISTRY
    require({path.name for path in registry.iterdir()} == set(manifests), 'a1_dependency_package_set')
    markers = set()
    for name, manifest in manifests.items():
        base = registry / name
        require(base.is_dir(), 'a1_dependency_package_directory')
        files, directories = [], []
        for path in base.rglob('*'):
            relative = path.relative_to(base).as_posix()
            if path.is_dir():
                directories.append(relative)
                continue
            require(path.is_file(), 'a1_dependency_source_nonregular')
            raw = path.read_bytes()
            if relative == '.cargo-ok':
                require(raw == b'{"v":1}', 'a1_dependency_cargo_marker')
                markers.add(name)
            else:
                files.append(dict(path=relative, size=len(raw), sha256=sha256(raw)))
        require(sorted(files, key=lambda row: row['path']) == manifest['files'],
            'a1_dependency_source_drift:' + name)
        require(sorted(directories) == manifest['directories'],
            'a1_dependency_directory_drift:' + name)
    return dict(archive_manifest_sha256=sha256(canonical(manifests)), packages=len(manifests),
        files=sum(len(manifest['files']) for manifest in manifests.values()),
        cargo_markers=sorted(markers))


def prepare_build(evidence):
    started = time.monotonic()
    free_before = free_bytes(evidence)
    deleted = set(git_run(['diff', '--name-only', '--diff-filter=D', 'HEAD', '--', 'v25']).splitlines())
    require(not deleted or deleted == set(APPROVED_RETIREMENT), 'b1_prepare_retirement_state')
    retired_candidate = deleted == set(APPROVED_RETIREMENT)
    discovery = discover_inputs()
    write_manifest(generate_manifest(discovery))
    manifest = strict_json((ROOT / MANIFEST).read_bytes())
    identity_before = verify_manifest(manifest, discovery, for_l2=retired_candidate)
    build_identity = strict_json((ROOT / A2_BUILD).read_bytes())
    home = (ROOT / CACHE_HOME_REL).resolve()
    target = evidence / 'target'
    packages = package_rows(tomllib.loads((ROOT / 'v25/rust/Cargo.lock').read_text()))
    approved_packages = [dict((key, row[key]) for key in ('name', 'version', 'source', 'checksum'))
        for row in build_identity['cache']['packages']]
    require(packages == approved_packages, 'b1_lock_package_closure_drift')
    before_started = time.monotonic()
    before = cache_inventory(home, packages)
    index_before = cache_index_identity(home)
    dependency_manifests = strict_json((ROOT / A2_DEPENDENCY_FILES).read_bytes())
    require(sha256(canonical(dependency_manifests)) == build_identity['dependency_manifest_sha256'],
        'b1_dependency_archive_manifest_drift')
    source_before = extracted_dependency_identity(home, dependency_manifests)
    require(source_before == build_identity['dependency_sources'], 'b1_extracted_dependency_authority')
    cache_scan_s = time.monotonic() - before_started
    require(not before['missing'] and before == build_identity['cache'], 'b1_preferred_A2_cache_drift')
    copy = strict_json((ROOT / A2_CACHE_COPY).read_bytes())
    require(Path(copy['destination']) == home and
        copy['index_aggregate'] == index_before['index_aggregate'] and
        copy['original_before'] == copy['original_after'] == before, 'b1_A2_cache_copy_binding')
    bound_tool_paths = {row['name']: row['path'] for row in manifest['toolchain']}
    require(bound_tool_paths['cargo'] == str(TOOLBIN / 'cargo') and
        bound_tool_paths['rustc'] == str(TOOLBIN / 'rustc') and
        bound_tool_paths['rustdoc'] == str(TOOLBIN / 'rustdoc'), 'b1_executed_tool_path_mismatch')
    env = child_env(evidence, cargo=dict(home=home, target=target))
    argv = [TOOLBIN / 'cargo', 'test', '--manifest-path', ROOT / 'v25/rust/Cargo.toml',
        '-p', 'pg-agent-pump', '--test', 'b1_contract_driver', '--no-run',
        '--no-default-features', '--features', 'gate-fake', '--locked', '--offline']
    cargo_cwd = Path(tempfile.mkdtemp(prefix='v25-b1-cargo-cwd-', dir='/private/tmp'))
    os.chmod(cargo_cwd, 0o700)
    require(not any(cargo_cwd.iterdir()) and not any(
        (parent / '.cargo' / name).exists() for parent in cargo_cwd.parents
        for name in ('config', 'config.toml')), 'b1_cargo_ambient_config')
    try:
        command, stdout, stderr = run_command('cargo-b1-contract-driver-no-run', argv, env,
            cwd=cargo_cwd, timeout=600)
    finally:
        cargo_cwd.rmdir()
    text = (stdout + stderr).decode('utf-8', errors='replace')
    import re
    matches = re.findall(r'Executable tests/b1_contract_driver\.rs \(([^)]+)\)', text)
    require(len(matches) == 1, 'b1_driver_cargo_product_not_unique')
    driver = Path(matches[0])
    if not driver.is_absolute():
        driver = target / driver
    driver = driver.resolve()
    require(driver.is_file() and os.access(driver, os.X_OK) and
        driver.parent.name == 'deps' and driver.name.startswith('b1_contract_driver-') and
        driver.is_relative_to(target), 'b1_driver_not_real_libtest')
    driver_record = file_record(driver)
    list_command, list_stdout, _ = run_command('b1-driver-list', [driver, '--list'],
        child_env(evidence), timeout=30)
    require(list_stdout.count(b'b1_contract_stream: test') == 1, 'b1_driver_stream_selector')
    after = cache_inventory(home, packages)
    index_after = cache_index_identity(home)
    source_after = extracted_dependency_identity(home, dependency_manifests)
    require_identity(after == before and index_after == index_before and source_after == source_before,
        'b1_cache_changed_during_build')
    identity_after = verify_manifest(manifest, discovery, for_l2=retired_candidate)
    require_identity(identity_after == identity_before, 'b1_prepare_identity_drift')
    usage = tree_usage(target)
    record = dict(format='v25-b1-build-record', v=1, stage='B1', contract='new',
        outcome='pass', b1_acceptance=False, created_at=utc_now(), command=list(map(str, argv)),
        exit_code=0, duration_s=time.monotonic() - started,
        manifest_sha256=identity_before['manifest_sha256'],
        ordered_input_identities=identity_before['ordered_input_identities'],
        cargo_lock_digest=identity_before['cargo_lock_digest'],
        signature=manifest['signature'], source_control=dict(head=EXPECTED_HEAD, branch=BRANCH),
        candidate_retired=retired_candidate,
        cache=dict(selection='preferred_A2', home=str(home),
            packages=before['packages'], package_count=len(before['packages']),
            package_identity_sha256=sha256(canonical(before['packages'])),
            index=index_before, dependency_manifest_sha256=build_identity['dependency_manifest_sha256'],
            archive_manifest_sha256=build_identity['dependency_sources']['archive_manifest_sha256'],
            dependency_files=source_before['files'], dependency_sources=source_before,
            dependency_sources_after=source_after, dependency_sources_before_equals_after=True,
            scan_seconds=cache_scan_s, before_equals_after=True),
        toolchain=manifest['toolchain'],
        driver=dict(path=str(driver), size=driver_record['size'], sha256=driver_record['sha256'],
            cargo_product=matches[0], stream_selector='b1_contract_stream', skeleton_invoked=False),
        commands=[command, list_command], target=usage,
        scratch_cwd=dict(path=str(cargo_cwd), removed=not cargo_cwd.exists()),
        free_bytes_before=free_before, free_bytes_after=free_bytes(evidence),
        evidence_dir=str(evidence), identity_checks_before_after=[identity_before, identity_after],
        not_run=['replay', 'controls', 'native', 'mutants', 'L2'] +
            ([] if retired_candidate else ['retirement']))
    enforce_free_floor(record['free_bytes_after'], running=True)
    return record


def load_build_record(path):
    record_path = Path(os.path.abspath(path))
    require_unverified(record_path.is_file(), 'b1_build_record_unavailable')
    raw = record_path.read_bytes()
    record = strict_json(raw)
    require(raw.endswith(b'\n') and raw.count(b'\n') == 1 and raw == canonical(record) + b'\n',
        'b1_build_record_readback')
    require(record_path.name == 'build-record.json' and file_record(record_path)['mode'] == 0o600 and
        record_path.parent.is_relative_to(ROOT / 'prompt-exports') and
        record_path.parent.name.startswith('v25-b1-'), 'b1_build_record_private_path')
    require(record['format'] == 'v25-b1-build-record' and record['outcome'] == 'pass' and
        record['exit_code'] == 0 and record['b1_acceptance'] is False and
        record['cache']['selection'] == 'preferred_A2', 'b1_build_record')
    evidence = Path(record['evidence_dir'])
    require(evidence == record_path.parent and not any(item.is_symlink() for item in
        (evidence, *evidence.parents)), 'b1_build_record_evidence_binding')
    manifest = strict_json((ROOT / MANIFEST).read_bytes())
    require(record['manifest_sha256'] == sha256((ROOT / MANIFEST).read_bytes()) and
        record['source_control'] == dict(head=EXPECTED_HEAD, branch=BRANCH) and
        record['signature'] == manifest['signature'] and record['toolchain'] == manifest['toolchain'],
        'b1_build_manifest_mismatch')
    require(len(record['identity_checks_before_after']) == 2 and
        record['identity_checks_before_after'][0] == record['identity_checks_before_after'][1] and
        record['ordered_input_identities'] ==
            record['identity_checks_before_after'][0]['ordered_input_identities'],
        'b1_build_identity_checks')
    require(len(record['commands']) == 2 and
        [row['label'] for row in record['commands']] ==
            ['cargo-b1-contract-driver-no-run', 'b1-driver-list'] and
        all(row['exit'] == 0 and not row['timeout'] and
            row['guarded_argv'][0] == '/usr/bin/sandbox-exec' and
            '(deny network*)' in row['guarded_argv'][2] for row in record['commands']),
        'b1_build_command_proof')
    require(record['command'] == record['commands'][0]['argv'] and
        '--locked' in record['command'] and '--offline' in record['command'],
        'b1_build_offline_proof')
    cache = record['cache']
    require(Path(cache['home']) == (ROOT / CACHE_HOME_REL).resolve() and
        cache['package_count'] == len(cache['packages']) == 125 and
        cache['package_identity_sha256'] == sha256(canonical(cache['packages'])) and
        cache['index']['files'] == 1643 and cache['before_equals_after'] is True and
        cache['dependency_sources_before_equals_after'] is True and
        cache['dependency_sources'] == cache['dependency_sources_after'] and
        cache['dependency_sources']['packages'] == 125 and
        cache['dependency_sources']['files'] == cache['dependency_files'] == 7997 and
        cache['dependency_sources']['archive_manifest_sha256'] ==
            cache['archive_manifest_sha256'] == cache['dependency_manifest_sha256'],
        'b1_build_cache_proof')
    require(tree_usage(evidence / 'target') == record['target'] and
        record['scratch_cwd']['removed'] is True and not Path(record['scratch_cwd']['path']).exists(),
        'b1_build_target_or_cleanup_drift')
    driver = Path(record['driver']['path'])
    current = file_record(driver)
    require(driver.name.startswith('b1_contract_driver-') and driver.parent.name == 'deps' and
        driver.is_relative_to(evidence / 'target') and
        record['driver']['cargo_product'] == str(driver) and
        current['size'] == record['driver']['size'] and
        current['sha256'] == record['driver']['sha256'] and os.access(driver, os.X_OK),
        'b1_build_driver_drift')
    require(record['driver']['stream_selector'] == 'b1_contract_stream' and
        not record['driver']['skeleton_invoked'], 'b1_skeleton_substitution')
    return record


def read_canonical_responses(path, cases):
    """Shared raw-byte boundary for Rust/Python frames and their real consumer."""
    raw = Path(path).read_bytes()
    for line in raw.splitlines(keepends=True):
        try:
            value = strict_json(line)
        except ContractError:
            raise
        except Exception as error:
            raise ContractError('b1_response_not_canonical_lf') from error
        require(line == canonical(value) + b'\n', 'b1_response_not_canonical_lf')
    return read_responses(path, cases)


def validate_frames(path):
    total = frames = 0
    with Path(path).open('rb') as stream:
        while True:
            line = stream.readline(BUDGETS['protocol_frame_bytes_inclusive'] + 1)
            if not line:
                break
            require(len(line) <= BUDGETS['protocol_frame_bytes_inclusive'] and line.endswith(b'\n'),
                'b1_response_frame_bytes')
            total += len(line)
            frames += 1
            require(total <= BUDGETS['protocol_total_bytes_inclusive'], 'b1_response_total_bytes')
    raw = Path(path).read_bytes()
    record = file_record(path)
    return dict(path=str(Path(path).resolve()), size=len(raw), sha256=sha256(raw), frames=frames,
        device=record['device'], inode=record['inode'])


def replay_chunk(chunk, label, profile, driver, evidence, seed, deadline, keep_responses, budget):
    require(0 < len(chunk) <= 64, 'b1_chunk_budget')
    request = evidence / 'scratch' / (label + '.requests.jsonl')
    rust = evidence / 'scratch' / (label + '.rust.jsonl')
    original = evidence / 'scratch' / (label + '.original.jsonl')
    raw = b''.join(canonical(case['request']) + b'\n' for case in chunk)
    require(all(len(canonical(case['request'])) + 1 <= BUDGETS['protocol_frame_bytes_inclusive']
        for case in chunk) and len(raw) <= BUDGETS['protocol_total_bytes_inclusive'],
        'b1_request_frame_budget')
    private_write(request, raw)
    budget.measure()
    rust_env = child_env(evidence, seed=seed, profile=profile)
    rust_env.update(V25_B1_REQUEST_FILE=str(request), V25_B1_RESPONSE_FILE=str(rust))
    rust_command, rust_stdout, _ = run_command(label + '-rust', [driver, '--ignored', '--exact',
        'b1_contract_stream', '--nocapture', '--test-threads=1'], rust_env,
        timeout=max(0.001, deadline - time.monotonic()))
    require(b'test b1_contract_stream ...' in rust_stdout and b'1 passed; 0 failed;' in rust_stdout,
        'b1_stream_named_execution')
    python = next(row['path'] for row in manifest_toolchain() if row['name'] == 'python_provenance')
    python_command, python_stdout, python_stderr = run_command(label + '-original',
        [python, '-B', ROOT / 'v25/harness/m1_b1_reference.py', '--requests-file', request,
         '--responses-file', original], child_env(evidence, seed=seed, profile=profile),
        timeout=max(0.001, deadline - time.monotonic()))
    require(not python_stdout and not python_stderr, 'b1_reference_unexpected_output')
    for path in (rust, original):
        require(path.stat().st_mode & 0o7777 == 0o600 and not path.is_symlink(),
            'b1_response_private_mode')
    rust_frames = validate_frames(rust)
    original_frames = validate_frames(original)
    require(rust_frames['frames'] == original_frames['frames'] == len(chunk), 'b1_response_frame_count')
    budget.measure()
    actual = read_canonical_responses(rust, chunk)
    reference = read_responses(original, chunk)
    results = {}
    for case in chunk:
        cid = case['case_id']
        if case_role(case) == 'RESOURCE_DIAGNOSTIC_ONLY':
            original_fields(case['expected'], {key: value for key, value in reference[cid].items()
                if key != 'case_id'})
            results[cid] = dict(case_id=cid, role='RESOURCE_DIAGNOSTIC_ONLY',
                request_sha256=sha256(canonical(case['request'])),
                original_response_sha256=sha256(canonical(reference[cid])),
                rust_response_sha256=sha256(canonical(actual[cid])),
                business_acceptance=False, B3_qualification='NOT_GRANTED', chunk=label, profile=profile)
        else:
            compare = compare_one(case, reference[cid], actual[cid])
            results[cid] = dict(case_id=cid, role='EXACT_PUBLIC_COMPARISON',
                request_sha256=sha256(canonical(case['request'])),
                original_response_sha256=sha256(canonical(reference[cid])),
                rust_response_sha256=compare['public_response_sha256'],
                typed_comparator='m1_b1_contracts.compare_one/typed_equal/original_fields',
                chunk=label, profile=profile)
        if cid in keep_responses:
            results[cid]['original_response'] = reference[cid]
            results[cid]['rust_response'] = actual[cid]
    request_record = dict(path=str(request), size=len(raw), sha256=sha256(raw))
    for path in (request, rust, original):
        path.unlink()
    budget.measure()
    return results, [rust_command, python_command], dict(request=request_record,
        rust=rust_frames, original=original_frames, temporary_frames_removed=True)


def manifest_toolchain():
    return strict_json((ROOT / MANIFEST).read_bytes())['toolchain']


def run_replay_set(cases, driver, evidence, seed, deadline, keep_responses, budget, prefix='b1'):
    all_results, commands, chunks = {}, [], []
    for profile in (0, 4300):
        selected = [case for case in cases if integer_profile(case['request']) == profile]
        groups = [(start, selected[start:start + 64]) for start in range(0, len(selected), 64)]
        random.Random(seed + profile).shuffle(groups)
        for start, chunk in groups:
            label = f'{prefix}-p{profile}-{start // 64:03}'
            results, executed, frame_record = replay_chunk(chunk, label, profile, driver,
                evidence, seed, deadline, keep_responses, budget)
            require(not all_results.keys() & results.keys(), 'b1_duplicate_replay_result')
            all_results.update(results)
            commands.extend(executed)
            chunks.append(dict(label=label, profile=profile, case_ids=[case['case_id'] for case in chunk],
                frames=frame_record))
    return all_results, commands, chunks


def response_path(response, path):
    require(path.startswith('response/'), 'b1_overlay_assertion_path')
    value = response
    for part in path[len('response/'):].split('/'):
        value = value[int(part)] if type(value) is list else value[part]
    return value


def evaluate_overlays(discovery, results, h_results):
    witnesses = []
    for row in discovery['overlays']:
        cid = row['obligation_id']
        executed = []
        for binding in row['corpus_bindings']:
            case_id = binding['case_id']
            require(case_id in results, 'b1_overlay_case_not_executed')
            executed.append(dict(case_id=case_id, assertion_id=binding['assertion_id'],
                role=results[case_id]['role'],
                rust_response_sha256=results[case_id]['rust_response_sha256']))
        for binding in row['extra_assertion_bindings']:
            response = results[binding['case_id']]['rust_response']
            for assertion in binding['assertions']:
                require(assertion['operator'] == 'exact_type_and_value', 'b1_overlay_unknown_assertion')
                typed_equal(response_path(response, assertion['path']), assertion['expected'])
        common = dict(obligation_id=cid, resolution_id=row['resolution_id'],
            matrix_row_sha256=row['matrix_row_sha256'], literal_status=row['literal_status'],
            closure='NOT_CLOSED', executed_corpus_bindings=executed,
            required_proofs=[dict(proof_id=proof, status='PENDING_E3' if proof == 'B1.NATIVE.ORDER'
                else 'PENDING_NOT_CLOSED') for proof in row['required_proof_ids']])
        if cid == 'B1.RESOURCE.004':
            common.update(l1_witness='L1_CORPUS_DIAGNOSTIC_ONLY', business_acceptance=False)
        elif cid == 'B1.ORDER.CODEC_INVARIANCE':
            common.update(l1_witness=None, replay_status='L1_NO_CORPUS_BINDING',
                native_role='PENDING_E3', aggregate_corpus_digest_is_overlay_witness=False)
        else:
            common.update(l1_witness='L1_CORPUS_TYPED_COMPARE')
        if cid == 'B1.RESOURCE.009':
            positions = discovery['h_positions']
            require(set(h_results) == {case['case_id'] for case in discovery['h_cases']},
                'b1_H42_execution_set')
            pairs = []
            for pair in discovery['caller_index']['fullbyte_pair_checks']:
                left, right = [pair['case_id'] + '.H.' + str(index) for index in pair['events']]
                left_expected = next(case for case in discovery['h_cases'] if case['case_id'] == left)
                right_expected = next(case for case in discovery['h_cases'] if case['case_id'] == right)
                original_equal = (left_expected['expected']['data']['helper_hex'] ==
                    right_expected['expected']['data']['helper_hex'])
                require(original_equal == pair['fullbytes_equal'], 'b1_double_H_original_pair')
                actual_equal = (h_results[left]['rust_response']['data']['helper_hex'] ==
                    h_results[right]['rust_response']['data']['helper_hex'])
                require(actual_equal == pair['fullbytes_equal'], 'b1_double_H_actual_pair')
                pairs.append(dict(case_id=pair['case_id'], left=left, right=right,
                    fullbytes_equal=actual_equal))
            require(len(pairs) == 9, 'b1_double_H_exact_nine')
            common.update(H42_replay=dict(executed=len(h_results), case_ids=sorted(h_results),
                result_digest=semantic_digest(h_results)), double_H9=pairs,
                B3_qualification='NOT_GRANTED', proof_closure='REPLAY_EVIDENCE_ONLY_NOT_CLOSED')
        witnesses.append(common)
    return witnesses


def semantic_digest(results):
    rows = []
    for cid in sorted(results):
        row = {key: value for key, value in results[cid].items()
            if key not in ('original_response', 'rust_response', 'chunk', 'profile')}
        rows.append(row)
    return sha256(canonical(rows))


class ReplayBudget:
    def __init__(self, evidence):
        self.evidence = evidence
        self.high_water = dict(files=0, logical_bytes=0, allocated_bytes=0)
        self.current = dict(files=0, logical_bytes=0, allocated_bytes=0)

    def measure(self):
        enforce_free_floor(free_bytes(self.evidence), running=True)
        self.current = tree_usage(self.evidence)
        if self.current['allocated_bytes'] > self.high_water['allocated_bytes']:
            self.high_water = dict(self.current)
        if self.current['allocated_bytes'] >= BUDGETS['l1_scratch_bytes_exclusive']:
            raise ResourceBudget('b1_l1_scratch_budget')


def load_frozen_then_source(loader=discover_inputs, source_checker=None):
    """The actual admission order: frozen loader before main source verification."""
    discovery = loader()
    manifest = strict_json((ROOT / MANIFEST).read_bytes())
    identity = (verify_manifest(manifest, discovery) if source_checker is None
        else source_checker(manifest, discovery))
    return discovery, manifest, identity


def replay(evidence, build_record_path, seed, selected_ids):
    started = time.monotonic()
    deadline = started + 590  # reserve receipt/cleanup time inside the strict 600s limit
    build = load_build_record(build_record_path)
    discovery, manifest, identity_before = load_frozen_then_source()
    require(identity_before['manifest_sha256'] == build['manifest_sha256'] and
        identity_before['ordered_input_identities'] == build['ordered_input_identities'] and
        identity_before['cargo_lock_digest'] == build['cargo_lock_digest'], 'b1_replay_build_identity')
    budget = ReplayBudget(evidence)
    by_id = {case['case_id']: case for case in discovery['cases']}
    full = not selected_ids
    if full:
        cases = discovery['cases']
    else:
        require(len(selected_ids) == len(set(selected_ids)) and all(cid in by_id for cid in selected_ids),
            'b1_minimal_case_selection')
        selected = set(selected_ids)
        cases = [case for case in discovery['cases'] if case['case_id'] in selected]
    overlay_ids = {binding['case_id'] for row in discovery['overlays']
        for binding in row['corpus_bindings']}
    results, commands, chunks = run_replay_set(cases, build['driver']['path'], evidence,
        seed, deadline, overlay_ids if full else set(), budget)
    golden_results, golden_chunks, h_results, h_commands, h_chunks = {}, [], {}, [], []
    if full:
        golden_cases = [by_id[row['case_id']] for row in discovery['golden']]
        golden_results, golden_commands, golden_chunks = run_replay_set(golden_cases,
            build['driver']['path'], evidence, seed, deadline, set(), budget, prefix='b1-golden')
        commands.extend(golden_commands)
        keep_h = {case['case_id'] for case in discovery['h_cases']}
        h_results, h_commands, h_chunks = run_replay_set(discovery['h_cases'],
            build['driver']['path'], evidence, seed, deadline, keep_h, budget,
            prefix='b1-caller-H42')
        commands.extend(h_commands)
        require(set(results) == set(by_id) and len(results) == 6634, 'b1_full_corpus_membership')
        golden_ids = {row['case_id'] for row in discovery['golden']}
        require(golden_ids <= results.keys() and set(golden_results) == golden_ids and
            all(golden_results[cid]['role'] == 'EXACT_PUBLIC_COMPARISON' for cid in golden_ids),
            'b1_golden_execution')
        overlays = evaluate_overlays(discovery, results, h_results)
    else:
        overlays = []
    identity_after = verify_manifest(manifest, discovery)
    require_identity(identity_after == identity_before, 'b1_replay_identity_drift')
    budget.measure()
    duration = time.monotonic() - started
    require(duration < BUDGETS['l1_seconds_exclusive'], 'b1_l1_time_budget')
    free_after = min(free_bytes(evidence), free_bytes(Path(build['driver']['path']).parent))
    enforce_free_floor(free_after, running=True)
    golden_ids = sorted(golden_results) if full else sorted(row['case_id'] for row in discovery['golden']
        if row['case_id'] in results)
    semantic_results = semantic_digest(results)
    result_document = dict(format='v25-b1-l1-results', v=1, seed=seed,
        full_l1=full, results=[results[cid] for cid in sorted(results)],
        golden_results=[golden_results[cid] for cid in sorted(golden_results)],
        H42_results=[h_results[cid] for cid in sorted(h_results)], overlays=overlays,
        chunks=chunks + golden_chunks + h_chunks)
    result_ref = private_write(evidence / 'replay-results.json', canonical(result_document) + b'\n')
    counts = dict(corpus=len(results),
        concrete=sum('original_observation' not in by_id[cid] for cid in results) if full else None,
        leaf=sum('original_observation' in by_id[cid] for cid in results) if full else None,
        typed_compared=sum(row['role'] == 'EXACT_PUBLIC_COMPARISON' for row in results.values()),
        diagnostic=sum(row['role'] == 'RESOURCE_DIAGNOSTIC_ONLY' for row in results.values()),
        golden=len(golden_ids), overlay_rows_validated=len(overlays),
        corpus_bound_overlays_executed=sum(row['l1_witness'] is not None for row in overlays),
        overlay_corpus_bindings=sum(len(row['executed_corpus_bindings']) for row in overlays),
        resource009_H42=len(h_results),
        resource009_double_H9=len(next((row for row in overlays
            if row['obligation_id'] == 'B1.RESOURCE.009'), {}).get('double_H9', [])),
        driver_case_executions=len(results) + len(golden_results) + len(h_results),
        native=0, mutants=0, controls=0)
    receipt = dict(format='v25-b1-replay-receipt', v=1, layer='L1', stage='B1', contract='new',
        identity_variant='manifest', manifest_sha256=identity_before['manifest_sha256'],
        ordered_input_identities=identity_before['ordered_input_identities'],
        cargo_lock_digest=identity_before['cargo_lock_digest'], signature=manifest['signature'],
        command=sys.argv, exit_code=0, outcome='pass', b1_acceptance=False,
        replay_scope='full_L1' if full else 'minimal_real_input', l1_complete=full,
        seed=seed, counts=counts, duration_s=duration,
        budget_high_water=dict(scratch=budget.high_water, scratch_final=budget.current,
            evidence=tree_usage(evidence), free_bytes_after=free_after,
            child_max_rss_bytes=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
            parent_max_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            build_target=build['target'], limits=BUDGETS),
        first_error=None, evidence_dir=str(evidence), result_file=result_ref,
        build_record=dict(path=str(Path(build_record_path).resolve()),
            sha256=sha256(Path(build_record_path).read_bytes()), driver=build['driver'],
            cache={key: value for key, value in build['cache'].items() if key != 'packages'}),
        seed_memberships_and_digests=dict(corpus_ids=sorted(results),
            corpus_semantic_digest=semantic_results, golden_ids=golden_ids,
            golden_semantic_digest=semantic_digest(golden_results) if full else None,
            golden_execution_is_separate_from_corpus=full,
            H42_ids=sorted(h_results), H42_semantic_digest=semantic_digest(h_results) if h_results else None,
            overlay_witnesses=overlays, overlay_witness_complete=False,
            no_overlay_closed=True),
        commands=commands, identity_checks_before_after=[identity_before, identity_after],
        not_run=['controls', 'native', 'mutants', 'retirement', 'A2/A3/A4 regressions', 'L2'])
    return receipt


def load_pgnum_control(spec, cases, matrix, overlay):
    """Decode the frozen two-role correction without importing its retired owner."""
    require(overlay['assertion_id'] == PGNUM_CONTROL and
        overlay['format'] == 'B1_MUTANT_CONTROL_CORRECTION' and overlay['version'] == 1 and
        sha256(canonical(overlay)) == PGNUM_OVERLAY_SHA256, 'b1_r21_overlay_identity')
    matrix_spec = matrix['assertion_registry'][PGNUM_CONTROL]
    require(spec['kind'] == matrix_spec['kind'] and spec['spec'] == matrix_spec['spec'],
        'b1_r21_live_spec_binding')
    legacy = overlay['legacy']
    require(sha256(canonical(matrix_spec)) == legacy['assertion_spec_sha256'],
        'b1_r21_legacy_spec')
    documents = {}
    for name in ('matrix', 'target_file'):
        ref = legacy[name]
        documents[name] = load_pin(ref, 'B1 mutant control overlay/legacy/' + name)
    for name in ('recipe_base', 'recipe_patch'):
        bind(legacy[name], 'B1 mutant control overlay/legacy/' + name)
    typed_equal(documents['matrix']['assertion_registry'][PGNUM_CONTROL], matrix_spec)
    positive = pointer(documents['target_file'], legacy['target_pointer'])
    require(sha256(canonical(positive)) == legacy['target_row_sha256'], 'b1_r21_legacy_row')
    require(positive['case_id'] == positive['request']['case_id'] ==
        overlay['positive']['case_id'] == matrix_spec['spec']['target_case_id'],
        'b1_r21_positive_id')
    by_case = {case['case_id']: case for case in cases}
    typed_equal(by_case[positive['case_id']], positive)
    for field in ('request', 'expected'):
        require(sha256(canonical(positive[field])) ==
            legacy['target_' + field + '_sha256'] == overlay['positive'][field + '_sha256'],
            'b1_r21_positive_bytes')
    negative = overlay['negative']['case']
    require(negative['case_id'] not in by_case and negative['case_id'] == negative['request']['case_id'] and
        sha256(canonical(negative)) == overlay['negative']['case_projection_sha256'],
        'b1_r21_negative_case')
    for field in ('request', 'expected'):
        require(sha256(canonical(negative[field])) == overlay['negative'][field + '_sha256'],
            'b1_r21_negative_bytes')
    site = overlay['mutation']
    require((site['path'], site['search'], site['replace']) == MUTANT_SITES['pgnum_as_helper'] and
        site['match_count_required'] == 1, 'b1_r21_mutation_site')
    effective = dict(kind='B1_CONTROL_CORRECTION_V1', assertion_id=PGNUM_CONTROL,
        legacy_spec_sha256=legacy['assertion_spec_sha256'],
        overlay_canonical_sha256=PGNUM_OVERLAY_SHA256,
        correction_id=overlay['correction_id'], positive=overlay['positive'],
        negative=overlay['negative'], mutation=site)
    require(sha256(canonical(effective)) == PGNUM_EFFECTIVE_SHA256, 'b1_r21_effective_spec')
    return dict(overlay=overlay, positive=positive, negative=negative,
        effective_assertion_spec_sha256=PGNUM_EFFECTIVE_SHA256,
        binding=dict(correction_id=overlay['correction_id'],
            overlay_canonical_sha256=PGNUM_OVERLAY_SHA256,
            effective_assertion_spec_sha256=PGNUM_EFFECTIVE_SHA256,
            legacy_spec_sha256=legacy['assertion_spec_sha256']))


def target_mutation(name, raw):
    require(type(raw) is bytes and name in MUTANT_SITES, 'b1_mutant_patch_input')
    _, search, replacement = MUTANT_SITES[name]
    require(raw.count(search.encode()) == 1, 'b1_mutant_single_rebased_site')
    return raw.replace(search.encode(), replacement.encode(), 1)


def semantic_mismatch(case, reference, actual):
    try:
        compare_one(case, reference, actual)
    except Unverified:
        raise
    except ContractError as error:
        return str(error)
    raise ContractError('b1_mutant_semantics_not_detected')


def pgnum_semantic_mismatch(case, reference, actual):
    validate_response(case['request'], reference)
    validate_response(case['request'], actual)
    reason = semantic_mismatch(case, reference, actual)
    require(actual['ok'] is True, 'b1_r21_mutant_not_success_bytes')
    return reason


def run_driver_case(case, driver, evidence, label, deadline, *, seed=0):
    request = evidence / 'scratch' / (label + '.request.jsonl')
    response = evidence / 'scratch' / (label + '.response.jsonl')
    raw = canonical(case['request']) + b'\n'
    private_write(request, raw)
    env = child_env(evidence, seed=seed, profile=integer_profile(case['request']))
    env.update(V25_B1_REQUEST_FILE=str(request), V25_B1_RESPONSE_FILE=str(response))
    try:
        command, stdout, _ = run_command(label, [driver, '--ignored', '--exact',
            'b1_contract_stream', '--nocapture', '--test-threads=1'], env,
            timeout=max(0.001, deadline - time.monotonic()))
        require(any(line == b'test b1_contract_stream ... ok' for line in stdout.splitlines()) and
            b'1 passed; 0 failed;' in stdout, 'b1_stream_named_execution')
        frames = validate_frames(response)
        require(frames['frames'] == 1, 'b1_mutant_response_count')
        actual = read_canonical_responses(response, [case])[case['case_id']]
        proof = dict(case_id=case['case_id'], request=dict(path=str(request), size=len(raw),
            sha256=sha256(raw)), response=frames, command=command)
        return actual, proof
    finally:
        for path in (request, response):
            if path.exists():
                path.unlink()


def fresh_cargo_cwd(prefix):
    cwd = Path(tempfile.mkdtemp(prefix=prefix, dir='/private/tmp'))
    os.chmod(cwd, 0o700)
    require(not any(cwd.iterdir()) and not any(
        (parent / '.cargo' / name).exists() for parent in cwd.parents
        for name in ('config', 'config.toml')), 'b1_cargo_ambient_config')
    return cwd


def prepare_native_drivers(build, discovery, evidence, deadline=None):
    target = evidence / 'native-target'
    require(not target.exists(), 'b1_native_target_fresh')
    argv = [TOOLBIN / 'cargo', 'test', '--manifest-path', ROOT / 'v25/rust/Cargo.toml',
        '-p', 'pg-agent-pump', '--lib']
    for stem in discovery['native']['targets']:
        argv.extend(['--test', stem])
    argv.extend(['--no-run', '--no-default-features', '--features', 'gate-fake',
        '--locked', '--offline'])
    cwd = fresh_cargo_cwd('v25-b1-native-cargo-cwd-')
    env = child_env(evidence, cargo=dict(home=Path(build['cache']['home']), target=target))
    timeout = max(0.001, min(600, deadline - time.monotonic())) if deadline is not None else 600
    try:
        command, stdout, stderr = run_command('b1-native-build', argv, env, cwd=cwd,
            timeout=timeout)
    finally:
        cwd.rmdir()
    import re
    text = (stdout + stderr).decode('utf-8', errors='replace')
    drivers = {}
    products = {}
    for stem in discovery['native']['targets']:
        matches = re.findall(r'Executable tests/' + re.escape(stem) + r'\.rs \(([^)]+)\)', text)
        require(len(matches) == 1, 'b1_native_cargo_product_not_unique:' + stem)
        products[stem] = matches[0]
    lib_matches = re.findall(r'Executable unittests src/lib\.rs \(([^)]+)\)', text)
    require(len(lib_matches) == 1, 'b1_native_lib_product_not_unique')
    products['normalization'] = lib_matches[0]
    for stem, product in products.items():
        driver = Path(product)
        if not driver.is_absolute():
            driver = target / driver
        driver = driver.resolve()
        require(driver.is_file() and driver.is_relative_to(target) and
            driver.parent.name == 'deps' and os.access(driver, os.X_OK),
            'b1_native_not_real_libtest:' + stem)
        drivers[stem] = file_record(driver)
    return drivers, products, command


def listed_tests(driver, evidence):
    command, stdout, _ = run_command('b1-native-list:' + Path(driver['path']).name,
        [driver['path'], '--list'], child_env(evidence), timeout=30)
    names = [line[:-6].decode('utf-8') for line in stdout.splitlines() if line.endswith(b': test')]
    require(len(names) == len(set(names)), 'b1_native_list_duplicate')
    return names, command


def native_named_ok(stdout, name):
    lines = stdout.splitlines()
    prefix = ('test ' + name + ' ...').encode()
    for index, line in enumerate(lines):
        if line.startswith(prefix) and (line == prefix + b' ok' or b'ok' in lines[index + 1:]):
            return True
    return False


def run_native(build, discovery, evidence, budget=None, deadline=None, *, prepared=None):
    if prepared is None:
        drivers, products, build_command = prepare_native_drivers(build, discovery, evidence, deadline)
        commands = [build_command]
        build_target = tree_usage(evidence / 'native-target')
    else:
        drivers = prepared['drivers']
        products = prepared['products']
        commands = []
        build_target = prepared['build_target']
    if budget is not None:
        budget.measure()
    proofs = {}
    memberships = {}
    family_times = {family: 0.0 for family in
        ('CANON-PY', 'CANON-J', 'CANON-PG', 'DESCRIPTOR-SCHEMA', 'RESULT-RENDER-PAGE')}
    family_scratch = {family: dict(files=0, logical_bytes=0, allocated_bytes=0)
        for family in family_times}
    targets = [*discovery['native']['targets'].items(),
        ('normalization', discovery['native']['normalization_unit_tests'])]
    for stem, expected in targets:
        listed, list_command = listed_tests(drivers[stem], evidence)
        commands.append(list_command)
        require(set(expected) <= set(listed), 'b1_native_listed_membership:' + stem)
        memberships[stem] = dict(expected=sorted(expected), listed=sorted(listed),
            expected_is_subset=True, listed_count=len(listed))
        for index, name in enumerate(expected):
            flags = ['--ignored'] if stem == 'normalization' else ['--include-ignored']
            label = f'b1-native-{stem}-{index:02}'
            test_scratch = evidence / 'scratch' / label
            test_scratch.mkdir(mode=0o700)
            before_usage = tree_usage(evidence)
            test_env = child_env(evidence)
            test_env['TMPDIR'] = str(test_scratch)
            timeout = max(0.001, min(30, deadline - time.monotonic())) if deadline is not None else 30
            command, stdout, _ = run_command(label, [drivers[stem]['path'], *flags,
                '--exact', name, '--nocapture', '--test-threads=1'],
                test_env, timeout=timeout)
            commands.append(command)
            require(native_named_ok(stdout, name) and b'1 passed; 0 failed;' in stdout,
                'b1_native_named_execution:' + name)
            if stem == 'b1_clone_resources':
                require(stdout.count(b'B1_RESOURCE depth=') == 3 and
                    stdout.count(b'B1_RESOURCE duplicates=') == 3 and
                    stdout.count(b'B1_DIRECT domain=') == 6, 'b1_clone_observation_set')
            after_usage = tree_usage(evidence)
            delta = {key: max(0, after_usage[key] - before_usage[key])
                for key in ('files', 'logical_bytes', 'allocated_bytes')}
            usage = tree_usage(evidence / 'scratch')
            for family in NATIVE_FAMILY_MAP[name]:
                family_times[family] += command['duration_s']
                if usage['allocated_bytes'] > family_scratch[family]['allocated_bytes']:
                    family_scratch[family] = usage
            if budget is not None:
                budget.measure()
            proofs[name] = dict(test=name, target=stem, driver=drivers[stem],
                command=command, stdout_sha256=sha256(stdout), named_execution=True,
                families=NATIVE_FAMILY_MAP[name], scratch_delta=delta)
    require(set(proofs) == set(NATIVE_FAMILY_MAP) and len(proofs) == 22,
        'b1_full_native_set')
    families = {}
    for family in family_times:
        if (family_times[family] >= BUDGETS['l0_family_seconds_exclusive'] or
                family_scratch[family]['allocated_bytes'] >= BUDGETS['l0_scratch_bytes_exclusive']):
            raise ResourceBudget('b1_l0_family_budget:' + family)
        families[family] = dict(duration_s=family_times[family],
            scratch=family_scratch[family],
            seconds_exclusive=BUDGETS['l0_family_seconds_exclusive'],
            scratch_bytes_exclusive=BUDGETS['l0_scratch_bytes_exclusive'])
    codec_name = 'b1_input_order_is_separate_from_codec_projection'
    codec = dict(proof_id='B1.NATIVE.ORDER', obligation_id='B1.ORDER.CODEC_INVARIANCE',
        test=codec_name, target='b1_order_invariance', native_gap='CLOSED',
        corpus_binding='UNCHANGED_EMPTY', full_overlay='NOT_CLOSED',
        aggregate_corpus_digest_is_overlay_witness=False,
        driver=proofs[codec_name]['driver'], command=proofs[codec_name]['command'],
        stdout_sha256=proofs[codec_name]['stdout_sha256'],
        listed_membership=memberships['b1_order_invariance'])
    return dict(proofs=proofs, memberships=memberships, commands=commands,
        build_products=products, build_target=build_target,
        family_budgets=families, codec=codec)


def source_tree_identity(source):
    rows = []
    for path in sorted(source.rglob('*')):
        require(not path.is_symlink(), 'b1_mutant_workspace_symlink')
        if path.is_file():
            raw = path.read_bytes()
            rows.append(dict(path=path.relative_to(source).as_posix(), size=len(raw), sha256=sha256(raw)))
    return rows


def copy_minimal_rust_workspace(destination):
    original = ROOT / 'v25/rust'
    destination.mkdir(mode=0o700)
    for path in sorted(original.rglob('*')):
        relative = path.relative_to(original)
        require('target' not in relative.parts and not path.is_symlink(),
            'b1_mutant_workspace_source')
        target = destination / relative
        if path.is_dir():
            target.mkdir(mode=0o700)
        elif path.is_file():
            private_write(target, path.read_bytes())
    return source_tree_identity(destination)


def legacy_mutant_module():
    path = ROOT / 'v25/harness/m1_b1_mutants.py'
    if not path.is_file():
        return None
    from v25.harness import m1_b1_mutants
    require(m1_b1_mutants.SITES == MUTANT_SITES, 'b1_mutant_legacy_site_transcription')
    return m1_b1_mutants


def run_mutant_baselines(build, discovery, evidence, deadline, budget, *, seed=0):
    by_case = {case['case_id']: case for case in discovery['cases']}
    selected = {}
    for row in discovery['mutants']:
        name = row['assertion_id'].rsplit('.', 1)[1]
        if name != 'pgnum_as_helper':
            selected[name] = by_case[row['spec']['target_case_id']]
    selected['pgnum_as_helper'] = discovery['pgnum_control']['positive']
    selected['pgnum_as_helper_negative_zero'] = discovery['pgnum_control']['negative']
    baselines = {}
    commands = []
    for name, case in selected.items():
        cid = case['case_id']
        results, executed, frames = replay_chunk([case], 'b1-mutant-baseline-' + name,
            integer_profile(case['request']), build['driver']['path'], evidence, seed,
            deadline, {cid}, budget)
        commands.extend(executed)
        result = results[cid]
        require(result['role'] == 'EXACT_PUBLIC_COMPARISON', 'b1_mutant_baseline_compare:' + name)
        baselines[name] = dict(case=case, reference=result['original_response'],
            normal=result['rust_response'], proof=dict(
                result={key: value for key, value in result.items()
                    if key not in ('original_response', 'rust_response')},
                frames=frames, normal_comparator_exit=0))
    negative_reference = baselines['pgnum_as_helper_negative_zero']['reference']
    require(sha256(canonical(negative_reference)) ==
        discovery['mutant_overlay']['negative']['original_complete_response_sha256'],
        'b1_r21_original_witness_bytes')
    return baselines, commands


def build_mutant_driver(name, source, target, evidence, build, deadline):
    argv = [TOOLBIN / 'cargo', 'test', '--manifest-path', source / 'Cargo.toml',
        '-p', 'pg-agent-pump', '--test', 'b1_contract_driver', '--no-run',
        '--no-default-features', '--features', 'gate-fake', '--locked', '--offline']
    cwd = fresh_cargo_cwd('v25-b1-mutant-cargo-cwd-')
    env = child_env(evidence, cargo=dict(home=Path(build['cache']['home']), target=target))
    try:
        command, stdout, stderr = run_command('b1-mutant-build-' + name, argv, env,
            cwd=cwd, timeout=max(0.001, min(600, deadline - time.monotonic())))
    finally:
        cwd.rmdir()
    import re
    matches = re.findall(r'Executable tests/b1_contract_driver\.rs \(([^)]+)\)',
        (stdout + stderr).decode('utf-8', errors='replace'))
    require(len(matches) == 1, 'b1_mutant_binary_set')
    driver = Path(matches[0])
    if not driver.is_absolute():
        driver = target / driver
    driver = driver.resolve()
    require(driver.is_file() and driver.is_relative_to(target) and
        driver.parent.name == 'deps' and driver.name.startswith('b1_contract_driver-') and
        os.access(driver, os.X_OK), 'b1_mutant_not_real_driver')
    os.chmod(driver, 0o700)
    record = file_record(driver)
    listed, list_command = listed_tests(record, evidence)
    require(listed.count('b1_contract_stream') == 1, 'b1_mutant_stream_membership')
    return record, [command, list_command]


def run_mutants(build, discovery, evidence, deadline, budget):
    legacy = legacy_mutant_module()
    baselines, baseline_commands = run_mutant_baselines(build, discovery, evidence, deadline, budget)
    proofs = []
    for name in ('strictJ_global', 'pgnum_as_helper', 'schema_sort'):
        root = evidence / 'scratch' / ('mutant-' + name)
        require(not root.exists(), 'b1_mutant_fresh_workspace')
        root.mkdir(mode=0o700)
        source = root / 'source'
        target = root / 'target'
        before_identity = copy_minimal_rust_workspace(source)
        site = MUTANT_SITES[name]
        relative = Path('crates/pump') / site[0]
        path = source / relative
        before = path.read_bytes()
        live_before = (ROOT / 'v25/rust/crates/pump' / site[0]).read_bytes()
        require(before == live_before, 'b1_mutant_baseline_source_drift')
        after = target_mutation(name, before)
        if legacy is not None:
            require(legacy.target_mutation(name, before) == after,
                'b1_mutant_legacy_patch_equivalence:' + name)
        path.unlink()
        private_write(path, after)
        after_identity = source_tree_identity(source)
        old_rows = {row['path']: row for row in before_identity}
        new_rows = {row['path']: row for row in after_identity}
        require(old_rows.keys() == new_rows.keys() and
            [key for key in old_rows if old_rows[key] != new_rows[key]] == [relative.as_posix()],
            'b1_mutant_single_source_change')
        try:
            driver, commands = build_mutant_driver(name, source, target, evidence, build, deadline)
            baseline = baselines[name]
            if name == 'pgnum_as_helper':
                positive_actual, positive_proof = run_driver_case(baseline['case'], driver['path'],
                    evidence, 'b1-mutant-pgnum-positive', deadline)
                compare_one(baseline['case'], baseline['reference'], positive_actual)
                negative_case = baselines['pgnum_as_helper_negative_zero']['case']
                negative_reference = baselines['pgnum_as_helper_negative_zero']['reference']
                negative_actual, negative_proof = run_driver_case(negative_case, driver['path'],
                    evidence, 'b1-mutant-pgnum-negative-zero', deadline)
                reason = pgnum_semantic_mismatch(negative_case, negative_reference, negative_actual)
                if legacy is not None:
                    require(legacy.pgnum_semantic_mismatch(negative_case,
                        negative_reference, negative_actual) == reason,
                        'b1_mutant_legacy_pgnum_detection')
                commands.extend([positive_proof['command'], negative_proof['command']])
                roles = dict(positive=dict(role='EQUIVALENCE_POSITIVE_NOT_DETECTION',
                    case_id=baseline['case']['case_id'], comparator_exit=0,
                    proof={key: value for key, value in positive_proof.items() if key != 'command'}),
                    negative=dict(role='ADDITIONAL_CONTROL_ONLY_DISCRIMINATOR',
                    case_id=negative_case['case_id'], comparator_exit=1,
                    mismatch_reason=reason, mutant_ok=True,
                    baseline=baselines['pgnum_as_helper_negative_zero']['proof'],
                    proof={key: value for key, value in negative_proof.items() if key != 'command'}))
                detection = 'PGNUM_TWO_ROLE_POSITIVE_AND_NEGATIVE_ZERO'
            else:
                actual, role_proof = run_driver_case(baseline['case'], driver['path'],
                    evidence, 'b1-mutant-run-' + name, deadline)
                reason = semantic_mismatch(baseline['case'], baseline['reference'], actual)
                if legacy is not None:
                    require(legacy.mismatch(baseline['case'], baseline['reference'], actual) == reason,
                        'b1_mutant_legacy_detection:' + name)
                commands.append(role_proof['command'])
                roles = dict(detection=dict(case_id=baseline['case']['case_id'],
                    comparator_exit=1, mismatch_reason=reason,
                    proof={key: value for key, value in role_proof.items() if key != 'command'}))
                detection = 'SEMANTIC_CONTRACT_ERROR'
            require(file_record(driver['path']) == driver, 'b1_mutant_binary_drift')
            require(source_tree_identity(source) == after_identity,
                'b1_mutant_workspace_changed_during_build')
            require((ROOT / 'v25/rust/crates/pump' / site[0]).read_bytes() == before,
                'b1_mutant_live_source_modified')
            budget.measure()
            proof = dict(name=name, assertion_id=PGNUM_CONTROL if name == 'pgnum_as_helper'
                else 'B1.ASSERT.CONTROL.' + name, detection=detection,
                baseline=baseline['proof'], source_before=before_identity,
                source_after=after_identity, source_file=relative.as_posix(),
                before_sha256=sha256(before), after_sha256=sha256(after),
                replacement_count=1, driver=driver, commands=commands, roles=roles,
                legacy_cross_check=legacy is not None,
                independent_target=str(target), isolated_workspace=True)
            proofs.append(proof)
        finally:
            try:
                budget.measure()
            finally:
                shutil.rmtree(root)
                budget.measure()
    require(len(proofs) == 3 and (legacy is not None or not
        (ROOT / 'v25/harness/m1_b1_mutants.py').exists()), 'b1_mutant_legacy_precheck')
    return dict(rows=proofs, baseline_commands=baseline_commands,
        legacy_validation=dict(status='VALIDATED_AGAINST_PRESENT_LEGACY' if legacy is not None
            else 'LEGACY_NOT_PRESENT', count=len(MUTANT_SITES) if legacy is not None else 0,
            module='v25/harness/m1_b1_mutants.py',
            sha256=sha256((ROOT / 'v25/harness/m1_b1_mutants.py').read_bytes())
                if legacy is not None else None),
        mutant_count=len(proofs),
        semantic_detection_count=sum('detection' in row['roles'] or 'negative' in row['roles']
            for row in proofs),
        equivalence_positive_count=sum('positive' in row['roles'] for row in proofs),
        baseline_count=len(baselines))


def l2_usage_add(left, right):
    return {key: left[key] + right[key] for key in ('files', 'logical_bytes', 'allocated_bytes')}


def l2_usage_sub(left, right):
    return {key: left[key] - right[key] for key in ('files', 'logical_bytes', 'allocated_bytes')}


class L2Budget:
    """Separate retained evidence from reclaimable build/scratch high-water."""
    def __init__(self, evidence):
        self.evidence = Path(evidence).resolve()
        zero = dict(files=0, logical_bytes=0, allocated_bytes=0)
        self.high_water = dict(retained=zero, build_scratch=zero, total=zero)
        self.current = dict(retained=zero, build_scratch=zero, total=zero)
        self.cumulative = dict(retained_writes=0, retained_bytes=0,
            build_scratch_writes=0, build_scratch_bytes=0)

    def transient(self, path):
        relative = Path(path).resolve().relative_to(self.evidence)
        return (bool(relative.parts) and relative.parts[0] == 'build') or any(
            part in ('scratch', 'tmp', 'home', 'xdg') for part in relative.parts)

    def record_write(self, path, size):
        category = 'build_scratch' if self.transient(path) else 'retained'
        self.cumulative[category + '_writes'] += 1
        self.cumulative[category + '_bytes'] += size
        if self.cumulative['retained_bytes'] > BUDGETS['l2_evidence_bytes_inclusive']:
            raise ResourceBudget('b1_l2_cumulative_evidence_budget')

    def measure(self):
        free = free_bytes(self.evidence)
        total = tree_usage(self.evidence)
        transient = dict(files=0, logical_bytes=0, allocated_bytes=0)
        scratch_over_budget = False
        build = self.evidence / 'build'
        if build.exists():
            transient = l2_usage_add(transient, tree_usage(build))
        for seed in L2_SEEDS:
            workspace = self.evidence / f'seed-{seed}'
            for name in ('scratch', 'tmp', 'home', 'xdg'):
                path = workspace / name
                if path.exists():
                    transient = l2_usage_add(transient, tree_usage(path))
            scratch = workspace / 'scratch'
            if scratch.exists():
                usage = tree_usage(scratch)
                scratch_over_budget = scratch_over_budget or \
                    usage['allocated_bytes'] >= BUDGETS['l1_scratch_bytes_exclusive'] or \
                    usage['logical_bytes'] >= BUDGETS['l1_scratch_bytes_exclusive']
        retained = l2_usage_sub(total, transient)
        require(min(retained.values()) >= 0, 'b1_l2_budget_accounting')
        self.current = dict(retained=retained, build_scratch=transient, total=total)
        for category, usage in self.current.items():
            if usage['allocated_bytes'] > self.high_water[category]['allocated_bytes']:
                self.high_water[category] = dict(usage)
        if scratch_over_budget:
            raise ResourceBudget('b1_l1_scratch_budget')
        if retained['allocated_bytes'] > BUDGETS['l2_evidence_bytes_inclusive'] or \
                retained['logical_bytes'] > BUDGETS['l2_evidence_bytes_inclusive']:
            raise ResourceBudget('b1_l2_evidence_budget')
        enforce_free_floor(free, running=True)
        return self.current

    def snapshot(self, final_evidence):
        remaining = [self.evidence / 'build', *[self.evidence / f'seed-{seed}' / name
            for seed in L2_SEEDS for name in ('scratch', 'tmp', 'home', 'xdg')]]
        remaining = [str(path) for path in remaining if path.exists()]
        return dict(high_water=self.high_water, current=self.current,
            cumulative_private_writes=self.cumulative, final_evidence=final_evidence,
            final_evidence_measurement='pre-receipt snapshot; finalizer enforces the inclusive cap',
            build_scratch_reclaimed=not remaining, build_scratch_remaining=remaining,
            high_water_preserved_before_reclaim=True, limits=BUDGETS)


def l2_workspace(evidence, name):
    path = evidence / name
    require(not path.exists() and not path.is_symlink(), 'b1_l2_workspace_fresh')
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)
    for child in ('home', 'xdg', 'tmp', 'scratch'):
        (path / child).mkdir(mode=0o700)
    return path


def reclaim_l2_tree(path, evidence, budget, *, measure=True):
    path = Path(path)
    require(path.is_relative_to(evidence) and path != evidence and
        not any(item.is_symlink() for item in (path, *path.parents)), 'b1_l2_reclaim_path')
    if not path.exists():
        return False
    require(path.is_dir(), 'b1_l2_reclaim_path')
    if measure:
        budget.measure()
    shutil.rmtree(path)
    if measure:
        budget.measure()
    return True


def copy_l2_driver(record, destination):
    private_write(destination, Path(record['path']).read_bytes())
    os.chmod(destination, 0o700)
    copied = file_record(destination)
    require(copied['size'] == record['size'] and copied['sha256'] == record['sha256'] and
        os.access(destination, os.X_OK), 'b1_l2_driver_copy_identity')
    return copied


def prepare_l2_native(build, discovery, evidence, deadline, budget):
    drivers, products, build_command = prepare_native_drivers(build, discovery, evidence, deadline)
    native_target = tree_usage(evidence / 'native-target')
    budget.measure()
    destination = evidence / 'drivers'
    destination.mkdir(mode=0o700)
    copied = {stem: copy_l2_driver(record, destination / ('native-' + stem))
        for stem, record in drivers.items()}
    budget.measure()
    reclaim_l2_tree(evidence / 'native-target', evidence, budget)
    return dict(drivers=copied, products=products, build_target=native_target,
        build_command=build_command, build_once=True, target_reclaimed=True)


def prepare_l2_mutants(build, discovery, evidence, deadline, budget):
    legacy = legacy_mutant_module()
    destination = evidence / 'drivers'
    rows = []
    for name in ('strictJ_global', 'pgnum_as_helper', 'schema_sort'):
        root = evidence / 'scratch' / ('mutant-' + name)
        require(not root.exists(), 'b1_mutant_fresh_workspace')
        root.mkdir(mode=0o700)
        source = root / 'source'
        target = root / 'target'
        before_identity = copy_minimal_rust_workspace(source)
        site = MUTANT_SITES[name]
        relative = Path('crates/pump') / site[0]
        path = source / relative
        before = path.read_bytes()
        live_before = (ROOT / 'v25/rust/crates/pump' / site[0]).read_bytes()
        require(before == live_before, 'b1_mutant_baseline_source_drift')
        after = target_mutation(name, before)
        if legacy is not None:
            require(legacy.target_mutation(name, before) == after,
                'b1_mutant_legacy_patch_equivalence:' + name)
        path.unlink()
        private_write(path, after)
        after_identity = source_tree_identity(source)
        old_rows = {row['path']: row for row in before_identity}
        new_rows = {row['path']: row for row in after_identity}
        require(old_rows.keys() == new_rows.keys() and
            [key for key in old_rows if old_rows[key] != new_rows[key]] == [relative.as_posix()],
            'b1_mutant_single_source_change')
        try:
            built_driver, commands = build_mutant_driver(name, source, target, evidence, build, deadline)
            target_usage = tree_usage(target)
            budget.measure()
            driver = copy_l2_driver(built_driver, destination / ('mutant-' + name))
            require(file_record(driver['path']) == driver, 'b1_mutant_binary_drift')
            require(source_tree_identity(source) == after_identity,
                'b1_mutant_workspace_changed_during_build')
            require((ROOT / 'v25/rust/crates/pump' / site[0]).read_bytes() == before,
                'b1_mutant_live_source_modified')
            budget.measure()
            rows.append(dict(name=name,
                assertion_id=PGNUM_CONTROL if name == 'pgnum_as_helper'
                    else 'B1.ASSERT.CONTROL.' + name,
                source_before=before_identity, source_after=after_identity,
                source_file=relative.as_posix(), before_sha256=sha256(before),
                after_sha256=sha256(after), replacement_count=1, driver=driver,
                build_commands=commands, build_target=target_usage,
                legacy_cross_check=legacy is not None, independent_target=str(target),
                isolated_workspace=True, build_once=True))
        finally:
            reclaim_l2_tree(root, evidence, budget)
    require(len(rows) == 3 and (legacy is not None or not
        (ROOT / 'v25/harness/m1_b1_mutants.py').exists()), 'b1_mutant_legacy_precheck')
    return dict(rows=rows, build_once=True, build_targets_reclaimed=True,
        legacy_validation=dict(status='VALIDATED_AGAINST_PRESENT_LEGACY' if legacy is not None
            else 'LEGACY_NOT_PRESENT', count=len(MUTANT_SITES) if legacy is not None else 0,
            module='v25/harness/m1_b1_mutants.py'))


def complete_l2_overlays(overlays, native, frozen_rows):
    frozen = {row['obligation_id']: row for row in frozen_rows}
    require([row['obligation_id'] for row in overlays] == list(frozen) and len(overlays) == 6,
        'b1_l2_overlay_membership')
    codec = native['codec']
    native_proof = native['proofs'][codec['test']]
    native_executed = (native_proof['named_execution'] is True and
        native_proof['target'] == codec['target'] and native_proof['command']['exit'] == 0 and
        native_proof['stdout_sha256'] == codec['stdout_sha256'])
    result = deepcopy(overlays)
    for row in result:
        cid = row['obligation_id']
        source = frozen[cid]
        require(type(row.get('required_proofs')) is list and
            [proof['proof_id'] for proof in row['required_proofs']] == source['required_proof_ids'] and
            all(proof['status'].startswith('PENDING') for proof in row['required_proofs']),
            'b1_l2_overlay_proofs:' + cid)
        executed = row['executed_corpus_bindings']
        require([item['case_id'] for item in executed] ==
            [binding['case_id'] for binding in source['corpus_bindings']],
            'b1_l2_overlay_bindings:' + cid)
        if cid == 'B1.RESOURCE.004':
            evidence_ok = (len(executed) == 1 and
                executed[0]['role'] == 'RESOURCE_DIAGNOSTIC_ONLY' and
                row['business_acceptance'] is False)
        elif cid == 'B1.RESOURCE.009':
            evidence_ok = (len(executed) == 1 and
                row['H42_replay']['executed'] == len(row['H42_replay']['case_ids']) == 42 and
                len(row['H42_replay']['result_digest']) == 64 and len(row['double_H9']) == 9)
        elif cid == 'B1.ORDER.CODEC_INVARIANCE':
            evidence_ok = (not executed and codec['proof_id'] == 'B1.NATIVE.ORDER' and
                codec['native_gap'] == 'CLOSED' and native_executed)
        else:
            evidence_ok = (bool(executed) and
                all(item['role'] == 'EXACT_PUBLIC_COMPARISON' for item in executed))
        require(evidence_ok, 'b1_l2_overlay_evidence:' + cid)
        proofs = []
        for proof in source['required_proof_ids']:
            if proof == 'B1.NATIVE.ORDER':
                proofs.append(dict(proof_id=proof, status='EXECUTED_IN_THIS_SEED',
                    test=codec['test'], target=codec['target']))
            elif proof in ('B1.RESOLUTION.RESOURCE009.H42',
                    'B1.RESOLUTION.RESOURCE009.DOUBLE-H9'):
                proofs.append(dict(proof_id=proof, status='EXECUTED_IN_THIS_SEED'))
            elif proof == 'B1.RESOLUTION.RESOURCE004.ORIGINAL_DIRECT':
                proofs.append(dict(proof_id=proof, status='EXECUTED_DIAGNOSTIC_IN_THIS_SEED'))
            elif proof in ('B1.RESOLUTION.RESOURCE004.CALLER_ROLES',
                    'B1.RESOLUTION.RESOURCE009.CALLER68'):
                proofs.append(dict(proof_id=proof,
                    status='FROZEN_AUTHORITY_VALIDATED_IN_THIS_SEED'))
            elif proof == 'B1.RESOLUTION.REBASE_METHODS':
                proofs.append(dict(proof_id=proof,
                    status='COVERED_BY_NEW_CONTRACT_CORPUS_COMPARISON'))
            elif proof.startswith('B1.REGRESSION.A'):
                proofs.append(dict(proof_id=proof, status='FROZEN_ACCEPTED_REFERENCE_NOT_RERUN'))
            elif proof in ('B1.CONTROL.HR-N1', 'B1.CONTROL.HR-N3', 'B1.CONTROL.HR-N6'):
                proofs.append(dict(proof_id=proof,
                    status='SUPERSEDED_HISTORICAL_PROOF_NOT_REPLAYED'))
            else:
                raise ContractError('b1_l2_overlay_unknown_proof:' + proof)
        require(not any(proof['status'].startswith('PENDING') for proof in proofs),
            'b1_l2_overlay_pending_proof:' + cid)
        row.update(closure='CLOSED_NEW_CONTRACT', new_contract_pass=True,
            required_proofs=proofs, legacy_607_obligation_conjunction_replayed=False)
        if cid == 'B1.ORDER.CODEC_INVARIANCE':
            row.update(native_role='EXECUTED_IN_THIS_SEED', l2_witness='L2_NATIVE_ORDER',
                full_overlay='CLOSED_NEW_CONTRACT')
        elif cid == 'B1.RESOURCE.009':
            row.update(proof_closure='CLOSED_NEW_CONTRACT', l2_witness='L2_H42_AND_DOUBLE_H9')
        elif cid == 'B1.RESOURCE.004':
            row['l2_witness'] = 'L2_CORPUS_DIAGNOSTIC_ONLY'
        else:
            row['l2_witness'] = 'L2_CORPUS_TYPED_COMPARE'
    require(all(row['closure'] == 'CLOSED_NEW_CONTRACT' and row['new_contract_pass'] is True
        for row in result), 'b1_l2_overlay_closure')
    return result


def l2_replay_counts(discovery, results, golden_results, h_results, overlays):
    by_id = {case['case_id']: case for case in discovery['cases']}
    return dict(corpus=len(results),
        concrete=sum('original_observation' not in by_id[cid] for cid in results),
        leaf=sum('original_observation' in by_id[cid] for cid in results),
        typed_compared=sum(row['role'] == 'EXACT_PUBLIC_COMPARISON' for row in results.values()),
        diagnostic=sum(row['role'] == 'RESOURCE_DIAGNOSTIC_ONLY' for row in results.values()),
        golden=len(golden_results), overlay_rows_validated=len(overlays),
        corpus_bound_overlays_executed=sum(row['l1_witness'] is not None for row in overlays),
        overlay_corpus_bindings=sum(len(row['executed_corpus_bindings']) for row in overlays),
        resource009_H42=len(h_results),
        resource009_double_H9=len(next(row for row in overlays
            if row['obligation_id'] == 'B1.RESOURCE.009')['double_H9']),
        driver_case_executions=len(results) + len(golden_results) + len(h_results))


def run_l2_replay(discovery, build, evidence, seed, deadline, budget):
    started = time.monotonic()
    replay_deadline = min(deadline, started + 590)
    by_id = {case['case_id']: case for case in discovery['cases']}
    overlay_ids = {binding['case_id'] for row in discovery['overlays']
        for binding in row['corpus_bindings']}
    results, commands, chunks = run_replay_set(discovery['cases'], build['driver']['path'],
        evidence, seed, replay_deadline, overlay_ids, budget)
    golden_cases = [by_id[row['case_id']] for row in discovery['golden']]
    golden_results, golden_commands, golden_chunks = run_replay_set(golden_cases,
        build['driver']['path'], evidence, seed, replay_deadline, set(), budget, prefix='b1-golden')
    commands.extend(golden_commands)
    h_results, h_commands, h_chunks = run_replay_set(discovery['h_cases'],
        build['driver']['path'], evidence, seed, replay_deadline,
        {case['case_id'] for case in discovery['h_cases']}, budget, prefix='b1-caller-H42')
    commands.extend(h_commands)
    if time.monotonic() - started >= BUDGETS['l1_seconds_exclusive']:
        raise ResourceBudget('b1_l1_time_budget')
    require(set(results) == set(by_id) and len(results) == 6634, 'b1_full_corpus_membership')
    golden_ids = {row['case_id'] for row in discovery['golden']}
    require(golden_ids <= results.keys() and set(golden_results) == golden_ids and
        all(golden_results[cid]['role'] == 'EXACT_PUBLIC_COMPARISON' for cid in golden_ids),
        'b1_golden_execution')
    overlays = evaluate_overlays(discovery, results, h_results)
    counts = l2_replay_counts(discovery, results, golden_results, h_results, overlays)
    return dict(results=results, golden_results=golden_results, h_results=h_results,
        overlays=overlays, chunks=chunks + golden_chunks + h_chunks,
        commands=commands, counts=counts)


def execute_l2_mutants(prepared, build, discovery, evidence, seed, deadline, budget):
    baselines, baseline_commands = run_mutant_baselines(build, discovery, evidence,
        deadline, budget, seed=seed)
    rows = []
    response_files = []
    for shared in prepared['rows']:
        name = shared['name']
        baseline = baselines[name]
        driver = shared['driver']
        commands = []
        if name == 'pgnum_as_helper':
            positive_actual, positive_proof = run_driver_case(baseline['case'], driver['path'],
                evidence, 'b1-mutant-pgnum-positive', deadline, seed=seed)
            compare_one(baseline['case'], baseline['reference'], positive_actual)
            negative_case = baselines['pgnum_as_helper_negative_zero']['case']
            negative_reference = baselines['pgnum_as_helper_negative_zero']['reference']
            negative_actual, negative_proof = run_driver_case(negative_case, driver['path'],
                evidence, 'b1-mutant-pgnum-negative-zero', deadline, seed=seed)
            reason = pgnum_semantic_mismatch(negative_case, negative_reference, negative_actual)
            commands.extend([positive_proof['command'], negative_proof['command']])
            roles = dict(positive=dict(role='EQUIVALENCE_POSITIVE_NOT_DETECTION',
                case_id=baseline['case']['case_id'], comparator_exit=0, proof=positive_proof),
                negative=dict(role='ADDITIONAL_CONTROL_ONLY_DISCRIMINATOR',
                case_id=negative_case['case_id'], comparator_exit=1,
                mismatch_reason=reason, mutant_ok=True,
                baseline=baselines['pgnum_as_helper_negative_zero']['proof'], proof=negative_proof))
            detection = 'PGNUM_TWO_ROLE_POSITIVE_AND_NEGATIVE_ZERO'
        else:
            actual, role_proof = run_driver_case(baseline['case'], driver['path'],
                evidence, 'b1-mutant-run-' + name, deadline, seed=seed)
            reason = semantic_mismatch(baseline['case'], baseline['reference'], actual)
            commands.append(role_proof['command'])
            roles = dict(detection=dict(case_id=baseline['case']['case_id'],
                comparator_exit=1, mismatch_reason=reason, proof=role_proof))
            detection = 'SEMANTIC_CONTRACT_ERROR'
        require(file_record(driver['path']) == driver, 'b1_mutant_binary_drift')
        row = dict(name=name, assertion_id=shared['assertion_id'], detection=detection,
            baseline=baseline['proof'], source_file=shared['source_file'],
            before_sha256=shared['before_sha256'], after_sha256=shared['after_sha256'],
            replacement_count=1, driver=driver, commands=commands, roles=roles,
            build_once=shared['build_once'], executed_in_seed=seed)
        rows.append(row)
        response_files.extend([baseline['proof']['frames']['rust'],
            baseline['proof']['frames']['original']])
        for role in roles.values():
            if 'proof' in role:
                response_files.append(role['proof']['response'])
            if 'baseline' in role:
                response_files.extend([role['baseline']['frames']['rust'],
                    role['baseline']['frames']['original']])
    return dict(rows=rows, baseline_commands=baseline_commands,
        response_files=response_files, mutant_count=len(rows),
        semantic_detection_count=sum('detection' in row['roles'] or 'negative' in row['roles']
            for row in rows),
        equivalence_positive_count=sum('positive' in row['roles'] for row in rows),
        baseline_count=len(baselines))


def run_l2_seed(discovery, build, native_prepared, mutant_prepared, evidence,
        seed, deadline, budget):
    replayed = run_l2_replay(discovery, build, evidence, seed, deadline, budget)
    historical = run_historical_controls(discovery, evidence)
    native = run_native(build, discovery, evidence, budget, deadline, prepared=native_prepared)
    mutants = execute_l2_mutants(mutant_prepared, build, discovery, evidence,
        seed, deadline, budget)
    return assemble_l2_seed(discovery, seed, replayed, historical, native, mutants)


def assemble_l2_seed(discovery, seed, replayed, historical, native, mutants):
    overlays = complete_l2_overlays(replayed['overlays'], native, discovery['overlays'])
    native = deepcopy(native)
    native['codec']['full_overlay'] = 'CLOSED_NEW_CONTRACT'
    response_files = []
    for chunk in replayed['chunks']:
        response_files.extend([chunk['frames']['rust'], chunk['frames']['original']])
    response_files.extend(mutants['response_files'])
    counts = dict(replayed['counts'], controls=historical['negative_count'],
        control_negative=historical['negative_count'], control_positive=historical['positive_count'],
        native=len(native['proofs']),
        native_named=sum(len(names) for names in discovery['native']['targets'].values()),
        normalization_unit=len(discovery['native']['normalization_unit_tests']),
        mutants=mutants['mutant_count'], mutant_baselines=mutants['baseline_count'],
        mutant_semantic_detections=mutants['semantic_detection_count'],
        mutant_equivalence_positive=mutants['equivalence_positive_count'], overlays=len(overlays))
    commands = [*replayed['commands'], *native['commands'], *mutants['baseline_commands']]
    for row in mutants['rows']:
        commands.extend(row['commands'])
    command_counts = dict(total=len(commands), replay=2 * len(replayed['chunks']),
        native=len(native['commands']), mutant=len(mutants['baseline_commands']) +
            sum(len(row['commands']) for row in mutants['rows']))
    require(command_counts['total'] == command_counts['replay'] + command_counts['native'] +
        command_counts['mutant'], 'b1_l2_seed_command_count')
    return dict(format='v25-b1-l2-seed-results', v=1, seed=seed, seed_started=True,
        results=[replayed['results'][cid] for cid in sorted(replayed['results'])],
        golden_results=[replayed['golden_results'][cid] for cid in sorted(replayed['golden_results'])],
        H42_results=[replayed['h_results'][cid] for cid in sorted(replayed['h_results'])],
        overlays=overlays, historical_controls=historical, native=native, mutants=mutants,
        replay_chunks=replayed['chunks'], response_files=response_files,
        counts=counts, commands=commands, command_counts=command_counts)


def expected_l2_membership(discovery):
    native_ids = [name for names in discovery['native']['targets'].values() for name in names]
    native_ids += discovery['native']['normalization_unit_tests']
    return dict(corpus_ids={case['case_id'] for case in discovery['cases']},
        golden_ids={row['case_id'] for row in discovery['golden']},
        H42_ids={case['case_id'] for case in discovery['h_cases']},
        native_ids=set(native_ids), mutant_names=set(MUTANT_SITES),
        control_ids={'pretty_json_to_canonical_lf_reader', 'pin_dict_to_path_interface',
            'bytes_to_JSON_same', 'accepted_false_self_lock', 'loader_precedes_main_source_check'},
        overlay_ids={row['obligation_id'] for row in discovery['overlays']},
        counts=dict(L2_EXPECTED_COUNTS))


def validate_l2_seed_document(document, expected):
    seed = document.get('seed')
    require(seed in L2_SEEDS and document.get('seed_started') is True,
        'b1_seed_not_executed:' + str(seed))
    require({row['case_id'] for row in document['results']} == expected['corpus_ids'],
        'b1_full_corpus_membership')
    require({row['case_id'] for row in document['golden_results']} == expected['golden_ids'],
        'b1_golden_execution')
    require({row['case_id'] for row in document['H42_results']} == expected['H42_ids'],
        'b1_H42_execution_set')
    require(set(document['native']['proofs']) == expected['native_ids'], 'b1_full_native_set')
    require({row['name'] for row in document['mutants']['rows']} == expected['mutant_names'],
        'b1_mutant_exact_three')
    require({row['id'] for row in document['historical_controls']['rows']} == expected['control_ids'],
        'b1_historical_control_membership')
    require({row['obligation_id'] for row in document['overlays']} == expected['overlay_ids'] and
        all(row['closure'] == 'CLOSED_NEW_CONTRACT' and row['new_contract_pass'] is True
            for row in document['overlays']), 'b1_l2_overlay_closure')
    require(document['counts'] == expected['counts'], 'b1_l2_seed_counts:' + str(seed))
    command_counts = dict(total=len(document['commands']), replay=2 * len(document['replay_chunks']),
        native=len(document['native']['commands']),
        mutant=len(document['mutants']['baseline_commands']) +
            sum(len(row['commands']) for row in document['mutants']['rows']))
    require(document['command_counts'] == command_counts and
        command_counts['total'] == command_counts['replay'] + command_counts['native'] +
            command_counts['mutant'], 'b1_l2_seed_command_count')
    require(document['mutants']['rows'] and all(row['executed_in_seed'] == seed and
        row['build_once'] is True for row in document['mutants']['rows']),
        'b1_l2_mutant_seed_execution')
    require(document['response_files'], 'b1_seed_response_missing:' + str(seed))


def audit_l2_response_files(documents):
    seeds = [document.get('seed') for document in documents]
    require_unverified(seeds == L2_SEEDS, 'b1_seed_not_executed:' +
        str(next((seed for seed in L2_SEEDS if seed not in seeds), 'unknown')))
    paths = {}
    count = 0
    for document in documents:
        seed = document['seed']
        rows = document.get('response_files') or []
        require(rows, 'b1_seed_response_missing:' + str(seed))
        for row in rows:
            path = row.get('path')
            require(type(path) is str and Path(path).is_absolute(), 'b1_seed_response_missing:' + str(seed))
            require(f'/seed-{seed}/' in path, 'b1_seed_response_reused:' + str(path))
            identity = (row.get('device'), row.get('inode'))
            require(type(identity[0]) is int and type(identity[1]) is int,
                'b1_seed_response_missing:' + str(path))
            require(path not in paths, 'b1_seed_response_reused:' + str(path))
            require(not Path(path).exists(), 'b1_l2_raw_response_retained:' + str(path))
            paths[path] = seed
            count += 1
    return dict(distinct=True, response_file_count=count, seed_paths={str(seed): sum(
        value == seed for value in paths.values()) for seed in L2_SEEDS},
        raw_response_files_retained=False)


def stable_l2_mutant(row):
    roles = {}
    for name, role in row['roles'].items():
        roles[name] = {key: value for key, value in role.items()
            if key in ('role', 'case_id', 'comparator_exit', 'mismatch_reason', 'mutant_ok')}
        if 'proof' in role:
            roles[name]['response_sha256'] = role['proof']['response']['sha256']
            roles[name]['request_sha256'] = role['proof']['request']['sha256']
        if 'baseline' in role:
            roles[name]['baseline_result'] = {key: value for key, value in
                role['baseline']['result'].items() if key not in ('chunk', 'profile')}
    baseline = {key: value for key, value in row['baseline']['result'].items()
        if key not in ('chunk', 'profile')}
    return dict(name=row['name'], assertion_id=row['assertion_id'], detection=row['detection'],
        baseline_result=baseline, source_file=row['source_file'],
        before_sha256=row['before_sha256'], after_sha256=row['after_sha256'],
        replacement_count=row['replacement_count'], roles=roles)


def stable_l2_document(document):
    strip = lambda row: {key: value for key, value in row.items() if key not in ('chunk', 'profile')}
    native = [dict(test=name, target=row['target'], families=row['families'],
        named_execution=row['named_execution']) for name, row in sorted(document['native']['proofs'].items())]
    return dict(results=[strip(row) for row in document['results']],
        golden_results=[strip(row) for row in document['golden_results']],
        H42_results=[strip(row) for row in document['H42_results']], overlays=document['overlays'],
        historical_controls=document['historical_controls']['rows'], native=native,
        mutants=[stable_l2_mutant(row) for row in document['mutants']['rows']])


def first_json_difference(left, right, path='$'):
    if type(left) is not type(right):
        return path + ':type'
    if type(left) is dict:
        if left.keys() != right.keys():
            return path + ':keys'
        for key in left:
            difference = first_json_difference(left[key], right[key], path + '.' + key)
            if difference:
                return difference
        return None
    if type(left) is list:
        if len(left) != len(right):
            return path + ':length'
        for index, (left_item, right_item) in enumerate(zip(left, right, strict=True)):
            difference = first_json_difference(left_item, right_item, path + f'[{index}]')
            if difference:
                return difference
        return None
    return None if left == right else path + ':value'


def compare_l2_seed_documents(documents, expected):
    seeds = [document.get('seed') for document in documents]
    require_unverified(seeds == L2_SEEDS, 'b1_seed_not_executed:' +
        str(next((seed for seed in L2_SEEDS if seed not in seeds), 'unknown')))
    for document in documents:
        validate_l2_seed_document(document, expected)
    response_audit = audit_l2_response_files(documents)
    left, right = [stable_l2_document(document) for document in documents]
    difference = first_json_difference(left, right)
    require(difference is None, 'b1_dual_seed_divergence:' + str(difference))
    return dict(equal=True, comparison='stable_per_ID_typed_JSON',
        first_difference=None, semantic_digest=sha256(canonical([left, right])),
        response_files=response_audit)


def verify_l2_cache_dependencies(build):
    home = Path(build['cache']['home'])
    inventory = cache_inventory(home, build['cache']['packages'])
    require_identity(not inventory['missing'] and inventory['packages'] == build['cache']['packages'] and
        sha256(canonical(inventory['packages'])) == build['cache']['package_identity_sha256'],
        'b1_l2_cache_archive_drift')
    manifests = strict_json((ROOT / A2_DEPENDENCY_FILES).read_bytes())
    sources = extracted_dependency_identity(home, manifests)
    require_identity(sources == build['cache']['dependency_sources'], 'b1_l2_extracted_dependency_drift')
    index = cache_index_identity(home)
    require_identity(index == build['cache']['index'], 'b1_l2_cache_index_drift')
    return dict(package_count=len(inventory['packages']),
        package_identity_sha256=sha256(canonical(inventory['packages'])),
        dependency_sources=sources, index=index)


def l2_identity(manifest, discovery, build, native=None, mutants=None, dependency=None):
    identity = verify_manifest(manifest, discovery, for_l2=True)
    head = git_run(['rev-parse', 'HEAD'])
    head_tree = git_run(['rev-parse', 'HEAD^{tree}'])
    index_raw = git_run(['ls-files', '--stage'])
    driver = file_record(build['driver']['path'])
    cache_index = cache_index_identity(Path(build['cache']['home']))
    require_identity(cache_index == build['cache']['index'], 'b1_l2_cache_index_drift')
    require_identity(driver['size'] == build['driver']['size'] and
        driver['sha256'] == build['driver']['sha256'], 'b1_l2_baseline_driver_drift')
    execution_drivers = []
    prepared = ([] if native is None else list(native['drivers'].items())) + \
        ([] if mutants is None else [(row['name'], row['driver']) for row in mutants['rows']])
    for name, record in sorted(prepared):
        current = file_record(record['path'])
        require_identity(current['size'] == record['size'] and
            current['sha256'] == record['sha256'], 'b1_l2_execution_driver_drift:' + name)
        execution_drivers.append(dict(name=name, path=record['path'],
            size=current['size'], sha256=current['sha256']))
    identity.update(head=head, head_tree=head_tree,
        index=dict(sha256=sha256(index_raw.encode()), staged_diff_empty=True),
        actual_consumed_bytes=dict(
            ordered_input_count=len(identity['ordered_input_identities']),
            ordered_input_sha256=sha256(canonical(identity['ordered_input_identities'])),
            ordered_input_logical_bytes=sum(row['size'] for row in identity['ordered_input_identities']),
            baseline_driver=dict(path=build['driver']['path'], size=driver['size'],
                sha256=driver['sha256']), cache_index=cache_index,
            build_record_sha256=sha256(Path(build['record_path']).read_bytes()),
            execution_drivers=execution_drivers, dependency=dependency))
    return identity


def enforce_l2_deadline(deadline):
    if time.monotonic() >= deadline:
        raise ResourceBudget('b1_l2_time_budget')


def l2_seed_summary(document, result_ref):
    corpus = {row['case_id']: row for row in document['results']}
    golden = {row['case_id']: row for row in document['golden_results']}
    h42 = {row['case_id']: row for row in document['H42_results']}
    stable = stable_l2_document(document)
    return dict(seed=document['seed'], counts=document['counts'], result_file=result_ref,
        corpus_ids=sorted(corpus), corpus_semantic_digest=semantic_digest(corpus),
        golden_ids=sorted(golden), golden_semantic_digest=semantic_digest(golden),
        H42_ids=sorted(h42), H42_semantic_digest=semantic_digest(h42),
        overlay_ids=[row['obligation_id'] for row in document['overlays']],
        overlay_closures=[dict(obligation_id=row['obligation_id'], closure=row['closure'],
            new_contract_pass=row['new_contract_pass'], l2_witness=row['l2_witness'],
            proofs=[dict(proof_id=proof['proof_id'], status=proof['status'])
                for proof in row['required_proofs']]) for row in document['overlays']],
        overlay_semantic_digest=sha256(canonical(stable['overlays'])),
        native_ids=sorted(document['native']['proofs']),
        native_semantic_digest=sha256(canonical(stable['native'])),
        mutant_names=[row['name'] for row in document['mutants']['rows']],
        mutant_semantic_digest=sha256(canonical(stable['mutants'])),
        control_ids=[row['id'] for row in document['historical_controls']['rows']],
        stable_result_digest=sha256(canonical(stable)), command_count=len(document['commands']),
        command_counts=document['command_counts'])


def validate_l2_receipt(record):
    required = {'format', 'v', 'layer', 'stage', 'contract', 'identity_variant',
        'manifest_sha256', 'ordered_input_identities', 'cargo_lock_digest', 'signature',
        'command', 'commands', 'exit_code', 'outcome', 'b1_acceptance', 'counts',
        'duration_s', 'budget_high_water', 'first_error', 'evidence_dir',
        'seed_memberships_and_digests', 'identity_checks_before_after', 'dual_seed_comparison',
        'build_record', 'native_build', 'mutant_builds', 'retirement', 'source_control',
        'cache_dependency_checks_before_after', 'overlay_witness_complete',
        'no_complete_overlay_closed', 'result_files'}
    require(required <= record.keys(), 'b1_l2_receipt_fields')
    require(record['format'] == 'v25-b1-l2-receipt' and record['v'] == 1 and
        record['layer'] == 'L2' and record['stage'] == 'B1' and record['contract'] == 'new' and
        record['identity_variant'] == 'manifest' and record['outcome'] == 'pass' and
        record['exit_code'] == 0 and record['b1_acceptance'] is True and
        record['first_error'] is None, 'b1_l2_pass_predicate')
    require(record['counts']['seeds'] == 2 and
        all(record['counts'][key] == value for key, value in L2_EXPECTED_COUNTS.items()),
        'b1_l2_receipt_counts')
    if record['duration_s'] > BUDGETS['l2_seconds_inclusive']:
        raise ResourceBudget('b1_l2_time_budget')
    checks = record['identity_checks_before_after']
    require(len(checks) == 4 and all(check == checks[0] for check in checks),
        'b1_l2_four_identity_checks')
    require(all(check['head'] == EXPECTED_HEAD and check['index']['staged_diff_empty'] is True
        for check in checks), 'b1_l2_head_index_identity')
    comparison = record['dual_seed_comparison']
    require(comparison['equal'] is True and comparison['first_difference'] is None and
        comparison['response_files']['distinct'] is True and
        comparison['response_files']['raw_response_files_retained'] is False,
        'b1_l2_dual_seed_receipt')
    require(list(record['seed_memberships_and_digests']) == ['0', '25'],
        'b1_l2_receipt_seed_order')
    require(record['overlay_witness_complete'] is True and
        record['no_complete_overlay_closed'] is False, 'b1_l2_overlay_receipt_flag')
    manifest_raw = (ROOT / MANIFEST).read_bytes()
    require(record['manifest_sha256'] == sha256(manifest_raw), 'b1_l2_receipt_manifest_binding')
    frozen_overlays = strict_json(manifest_raw)['roles']['overlays']
    frozen_ids = [row['obligation_id'] for row in frozen_overlays]
    summaries = [record['seed_memberships_and_digests'][str(seed)] for seed in L2_SEEDS]
    documents = []
    for summary in summaries:
        seed = summary['seed']
        require(summary['counts'] == L2_EXPECTED_COUNTS and summary['overlay_ids'] == frozen_ids,
            'b1_l2_receipt_seed_counts:' + str(seed))
        for closure, source in zip(summary['overlay_closures'], frozen_overlays, strict=True):
            require(closure['obligation_id'] == source['obligation_id'] and
                closure['closure'] == 'CLOSED_NEW_CONTRACT' and
                closure['new_contract_pass'] is True and closure['l2_witness'] and
                [proof['proof_id'] for proof in closure['proofs']] == source['required_proof_ids'] and
                not any(proof['status'].startswith('PENDING') for proof in closure['proofs']),
                'b1_l2_receipt_overlay:' + source['obligation_id'])
        reference = summary['result_file']
        raw = Path(reference['path']).read_bytes()
        require(len(raw) == reference['size'] and sha256(raw) == reference['sha256'],
            'b1_l2_receipt_seed_file:' + str(seed))
        document = strict_json(raw)
        require(raw == canonical(document) + b'\n' and document['seed'] == seed and
            l2_seed_summary(document, reference) == summary,
            'b1_l2_receipt_seed_summary:' + str(seed))
        documents.append(document)
    for key in ('corpus_semantic_digest', 'golden_semantic_digest', 'H42_semantic_digest',
            'overlay_semantic_digest', 'native_semantic_digest', 'mutant_semantic_digest',
            'stable_result_digest'):
        require(summaries[0][key] == summaries[1][key], 'b1_l2_receipt_seed_digest:' + key)
    stable = [stable_l2_document(document) for document in documents]
    require(first_json_difference(stable[0], stable[1]) is None and
        comparison['semantic_digest'] == sha256(canonical(stable)) and
        comparison['response_files'] == audit_l2_response_files(documents),
        'b1_l2_receipt_semantic_equality')
    build_commands = 1 + sum(len(row['build_commands']) for row in record['mutant_builds']['rows'])
    seed_commands = sum(summary['command_counts']['total'] for summary in summaries)
    require(record['counts']['build_commands'] == build_commands and
        record['counts']['seed_commands'] == seed_commands and
        record['counts']['commands'] == len(record['commands']) == build_commands + seed_commands,
        'b1_l2_receipt_command_count')
    require(record['counts']['harness_self_tests'] == record['harness_self_tests']['count'] ==
        len(record['harness_self_tests']['rows']), 'b1_l2_receipt_selftest_count')
    regression = record.get('l2_schema_regression')
    require(type(regression) is dict and regression.get('status') == 'PASS' and
        regression.get('acceptance_claim') is False and regression.get('seed_count') == 2,
        'b1_l2_schema_regression_receipt')
    require(record['retirement']['paths'] == APPROVED_RETIREMENT and
        record['retirement']['retained_M1_P0_exceptions'] == RETAINED_M1_P0 and
        record['retirement']['approval_path'] == RETIREMENT_APPROVAL and
        record['retirement']['approval_sha256'] == sha256((ROOT / RETIREMENT_APPROVAL).read_bytes()) and
        record['retirement']['verified_exact_unstaged_deletions'] is True and
        record['retirement']['performed_by_l2'] is False, 'b1_l2_retirement_receipt')
    require(record['native_build']['build_once'] is True and
        record['mutant_builds']['build_once'] is True and
        record['mutant_builds']['build_targets_reclaimed'] is True,
        'b1_l2_build_once_receipt')
    dependencies = record['cache_dependency_checks_before_after']
    require(len(dependencies) == 2 and dependencies[0] == dependencies[1] and
        dependencies[0]['package_count'] == 125 and
        dependencies[0]['dependency_sources']['files'] == 7997,
        'b1_l2_dependency_receipt')
    require(record['commands'] and all(row['exit'] == 0 and not row['timeout'] and
        row['leader_reaped'] and row['group_gone'] for row in record['commands']),
        'b1_l2_command_receipt')
    final = record['budget_high_water']['final_evidence']
    if final['logical_bytes'] > BUDGETS['l2_evidence_bytes_inclusive'] or \
            final['allocated_bytes'] > BUDGETS['l2_evidence_bytes_inclusive']:
        raise ResourceBudget('b1_l2_evidence_budget')
    require(record['budget_high_water']['build_scratch_reclaimed'] is True and
        record['budget_high_water']['high_water_preserved_before_reclaim'] is True,
        'b1_l2_reclaim_receipt')


def load_schema_artifact(relative, expected_sha):
    """Schema artifacts load only through their manifest pin; no unbound path."""
    require(relative in PIN_LOG, 'b1_schema_artifact_not_manifest_bound:' + relative)
    require(PIN_LOG[relative]['sha256'] == expected_sha,
        'b1_schema_artifact_pin_drift:' + relative)
    pinned(PIN_LOG[relative])
    return strict_json((ROOT / relative).read_bytes())


def run_l2_artifact_schema_regression(discovery, evidence):
    """Non-L2 integration over retained real producer artifacts; never an acceptance run."""
    replay = load_schema_artifact(SCHEMA_REPLAY_ARTIFACT, SCHEMA_REPLAY_SHA256)
    controls = load_schema_artifact(SCHEMA_CONTROLS_ARTIFACT, SCHEMA_CONTROLS_SHA256)
    replay_receipt = load_schema_artifact(SCHEMA_REPLAY_RECEIPT, SCHEMA_REPLAY_RECEIPT_SHA256)
    controls_receipt = load_schema_artifact(SCHEMA_CONTROLS_RECEIPT, SCHEMA_CONTROLS_RECEIPT_SHA256)
    # The loaded receipts must be the producer runs of the loaded artifacts.
    require(replay_receipt['result_file']['sha256'] == SCHEMA_REPLAY_SHA256 and
        Path(replay_receipt['result_file']['path']).name == 'replay-results.json' and
        controls_receipt['result_file']['sha256'] == SCHEMA_CONTROLS_SHA256 and
        Path(controls_receipt['result_file']['path']).name == 'controls-results.json',
        'b1_schema_receipt_artifact_binding')
    failed = load_schema_artifact(SCHEMA_FAILED_L2_RECEIPT, SCHEMA_FAILED_L2_SHA256)
    # The pinned failure receipt is the named required_proof_ids KeyError run; this
    # regression exists so that class of spelling mismatch cannot reach a real seed.
    require(failed['outcome'] == 'fail' and failed['exit_code'] == 1 and
        failed['b1_acceptance'] is False and
        failed['first_error']['label'] == str(KeyError('required_proof_ids')),
        'b1_schema_failed_receipt_provenance')
    expected = expected_l2_membership(discovery)
    documents = []
    summaries = []
    for seed in L2_SEEDS:
        response_index = 0
        def project(row):
            nonlocal response_index
            projected = dict(row)
            projected.update(path=str(evidence / f'seed-{seed}' / 'scratch' /
                f'projected-{response_index:04}.jsonl'), device=1,
                inode=seed * 100000 + response_index + 1)
            response_index += 1
            return projected

        chunks = deepcopy(replay['chunks'])
        for chunk in chunks:
            for role in ('rust', 'original'):
                chunk['frames'][role] = project(chunk['frames'][role])
        results = {row['case_id']: deepcopy(row) for row in replay['results']}
        golden = {row['case_id']: deepcopy(row) for row in replay['golden_results']}
        h42 = {row['case_id']: deepcopy(row) for row in replay['H42_results']}
        replayed = dict(results=results, golden_results=golden, h_results=h42,
            overlays=deepcopy(replay['overlays']), chunks=chunks,
            commands=deepcopy(replay_receipt['commands']))
        replayed['counts'] = l2_replay_counts(discovery, results, golden, h42, replayed['overlays'])
        require(len(replayed['commands']) == 2 * len(chunks), 'b1_schema_replay_commands')
        historical = deepcopy(controls['historical_controls'])
        native = deepcopy(controls['native'])
        native['commands'] = native['commands'][1:]  # E3 includes the one native build; L2 seeds do not.
        mutants = deepcopy(controls['mutants'])
        mutant_build_commands = {row['name']: len(row['build_commands'])
            for row in failed['mutant_builds']['rows']}
        response_rows = []
        for row in mutants['rows']:
            row['commands'] = row['commands'][mutant_build_commands[row['name']]:]
            row['build_once'] = True
            row['executed_in_seed'] = seed
            response_rows.extend([row['baseline']['frames']['rust'],
                row['baseline']['frames']['original']])
            for role in row['roles'].values():
                if 'proof' in role:
                    response_rows.append(role['proof']['response'])
                if 'baseline' in role:
                    response_rows.extend([role['baseline']['frames']['rust'],
                        role['baseline']['frames']['original']])
        mutants['response_files'] = [project(row) for row in response_rows]
        document = assemble_l2_seed(discovery, seed, replayed, historical, native, mutants)
        validate_l2_seed_document(document, expected)
        result_ref = private_write(evidence / f'schema-seed-{seed}-results.json',
            canonical(document) + b'\n')
        documents.append(document)
        summaries.append(l2_seed_summary(document, result_ref))
    comparison = compare_l2_seed_documents(documents, expected)
    manifest = strict_json((ROOT / MANIFEST).read_bytes())
    identity = verify_manifest(manifest, discovery, for_l2=True)
    identity.update(head=git_run(['rev-parse', 'HEAD']),
        index=dict(sha256=sha256(git_run(['ls-files', '--stage']).encode()),
            staged_diff_empty=True))
    checks = [deepcopy(identity) for _ in range(4)]
    seed_commands = sum(summary['command_counts']['total'] for summary in summaries)
    build_commands = 1 + sum(len(row['build_commands']) for row in failed['mutant_builds']['rows'])
    commands = [*failed['commands'], *documents[0]['commands'], *documents[1]['commands']]
    self_tests = controls['harness_self_tests']
    counts = dict(documents[0]['counts'], seeds=2, harness_self_tests=self_tests['count'],
        native_builds=1, mutant_builds=len(failed['mutant_builds']['rows']),
        mutant_executions=sum(len(document['mutants']['rows']) for document in documents),
        native_executions=sum(len(document['native']['proofs']) for document in documents),
        control_negative_executions=sum(document['historical_controls']['negative_count']
            for document in documents),
        control_positive_executions=sum(document['historical_controls']['positive_count']
            for document in documents), commands=len(commands),
        build_commands=build_commands, seed_commands=seed_commands)
    budget = L2Budget(evidence)
    budget.measure()
    receipt = dict(format='v25-b1-l2-receipt', v=1, layer='L2', stage='B1', contract='new',
        identity_variant='manifest', manifest_sha256=identity['manifest_sha256'],
        ordered_input_identities=identity['ordered_input_identities'],
        cargo_lock_digest=identity['cargo_lock_digest'], signature=manifest['signature'],
        source_control=manifest['source_control'], command=['schema-regression-only'],
        commands=commands, exit_code=0, outcome='pass', b1_acceptance=True,
        counts=counts, duration_s=0.0,
        budget_high_water=budget.snapshot(tree_usage(evidence)), first_error=None,
        evidence_dir=str(evidence), result_files=[row['result_file'] for row in summaries],
        build_record=failed['build_record'], native_build=failed['native_build'],
        mutant_builds=failed['mutant_builds'], harness_self_tests=self_tests,
        cache_dependency_checks_before_after=failed['cache_dependency_checks_before_after'],
        seed_memberships_and_digests={str(row['seed']): row for row in summaries},
        identity_checks_before_after=checks, dual_seed_comparison=comparison,
        retirement=dict(paths=APPROVED_RETIREMENT, verified_exact_unstaged_deletions=True,
            retained_M1_P0_exceptions=RETAINED_M1_P0, approval_path=RETIREMENT_APPROVAL,
            approval_sha256=sha256((ROOT / RETIREMENT_APPROVAL).read_bytes()),
            performed_by_l2=False), overlay_witness_complete=True,
        no_complete_overlay_closed=False, frozen_references_not_rerun=['A2', 'A3', 'A4'],
        l2_schema_regression=dict(mode='schema_self_summary', status='PASS',
            acceptance_claim=False, seed_count=len(documents)),
        not_run=['real L2'], receipt_policy=dict(unique=True, single_line=True,
            readback_required=True, pass_summary_only_after_final_readback=True))
    validate_l2_receipt(receipt)
    receipt_path = evidence / 'schema-receipt.json'
    reference = finalize(receipt_path, receipt)
    try:
        raw_readback = receipt_path.read_bytes()
        readback = strict_json(raw_readback)
        validate_l2_receipt(readback)
        require(sha256(raw_readback) == reference['sha256'], 'b1_schema_receipt_readback')
    finally:
        # A PASS-shaped test receipt never survives readback, even on a failed check.
        if receipt_path.exists():
            receipt_path.unlink()
    require(not receipt_path.exists(), 'b1_schema_receipt_removed_after_readback')
    negatives = []

    def negative(name, reason, mutate):
        candidate = deepcopy(receipt)
        mutate(candidate)
        rejection = expected_rejection(lambda: validate_l2_receipt(candidate), reason)
        negatives.append(dict(name=name, reason=reason, rejection=rejection))

    negative('summary_count', 'b1_l2_receipt_seed_counts:0',
        lambda candidate: candidate['seed_memberships_and_digests']['0']['counts'].update(corpus=6635))
    negative('command_count', 'b1_l2_receipt_command_count',
        lambda candidate: candidate['commands'].pop())
    negative('overlay_closure', 'b1_l2_receipt_overlay:B1.RESOURCE.004',
        lambda candidate: candidate['seed_memberships_and_digests']['0']['overlay_closures'][0].update(
            closure='NOT_CLOSED'))
    negative('seed_summary_digest_mismatch', 'b1_l2_receipt_seed_summary:25',
        lambda candidate: candidate['seed_memberships_and_digests']['25'].update(
            stable_result_digest='0' * 64))
    return dict(status='PASS', acceptance_claim=False, ephemeral_receipt_removed=True,
        receipt_sha256=reference['sha256'], seed_count=len(documents),
        per_seed_counts=[document['counts'] for document in documents],
        overlay_closures=[len(document['overlays']) for document in documents],
        semantic_digest=comparison['semantic_digest'],
        response_file_count=comparison['response_files']['response_file_count'],
        command_count=len(commands), identity_check_count=len(checks),
        negative_controls=negatives, artifact_sha256=dict(replay=SCHEMA_REPLAY_SHA256,
            controls=SCHEMA_CONTROLS_SHA256, failed_l2=SCHEMA_FAILED_L2_SHA256))


def l2_gate(evidence, build_record_path, seeds, started):
    global ACTIVE_BUDGET
    deadline = started + BUDGETS['l2_seconds_inclusive']
    budget = L2Budget(evidence)
    previous_budget = ACTIVE_BUDGET
    ACTIVE_BUDGET = budget
    context = dict(build=None, discovery=None, manifest=None, native=None, mutants=None,
        self_tests=None, schema_regression=None, documents=[], summaries=[], commands=[],
        identity_checks=[])
    try:
        require_unverified(seeds == L2_SEEDS, 'b1_l2_seed_contract')
        build = load_build_record(build_record_path)
        build['record_path'] = str(Path(build_record_path).resolve())
        context['build'] = build
        discovery, manifest, admission_identity = load_frozen_then_source(
            source_checker=lambda current, found: verify_manifest(current, found, for_l2=True))
        context.update(discovery=discovery, manifest=manifest)
        require(admission_identity['manifest_sha256'] == build['manifest_sha256'] and
            admission_identity['ordered_input_identities'] == build['ordered_input_identities'] and
            admission_identity['cargo_lock_digest'] == build['cargo_lock_digest'],
            'b1_l2_build_identity')
        enforce_l2_deadline(deadline)
        build_workspace = l2_workspace(evidence, 'build')
        self_tests = run_harness_self_tests(discovery, build_workspace)
        context['self_tests'] = self_tests
        # Real E3 producer artifacts are driven through the L2 closure chain before any
        # expensive build or seed runs, so a producer/consumer key mismatch fails here.
        schema_regression = run_l2_artifact_schema_regression(discovery, build_workspace)
        require(schema_regression['status'] == 'PASS' and
            schema_regression['acceptance_claim'] is False and
            schema_regression['ephemeral_receipt_removed'] is True and
            schema_regression['seed_count'] == 2, 'b1_l2_schema_regression')
        context['schema_regression'] = schema_regression
        dependency_before = verify_l2_cache_dependencies(build)
        native = prepare_l2_native(build, discovery, build_workspace, deadline, budget)
        context['native'] = native
        context['commands'].append(native['build_command'])
        mutants = prepare_l2_mutants(build, discovery, build_workspace, deadline, budget)
        context['mutants'] = mutants
        for row in mutants['rows']:
            context['commands'].extend(row['build_commands'])
        dependency_after = verify_l2_cache_dependencies(build)
        require_identity(dependency_after == dependency_before, 'b1_l2_build_dependency_drift')
        context['cache_dependency_checks'] = [dependency_before, dependency_after]
        checks = context['identity_checks']
        checks.append(l2_identity(manifest, discovery, build, native, mutants, dependency_before))
        require_identity({key: checks[0][key] for key in admission_identity} == admission_identity,
            'b1_l2_build_window_identity_drift')
        expected = expected_l2_membership(discovery)
        for seed in L2_SEEDS:
            enforce_l2_deadline(deadline)
            if seed == 25:
                checks.append(l2_identity(manifest, discovery, build, native, mutants, dependency_before))
            workspace = l2_workspace(evidence, f'seed-{seed}')
            document = run_l2_seed(discovery, build, native, mutants, workspace,
                seed, deadline, budget)
            validate_l2_seed_document(document, expected)
            result_ref = private_write(workspace / 'seed-results.json', canonical(document) + b'\n')
            context['documents'].append(document)
            context['summaries'].append(l2_seed_summary(document, result_ref))
            context['commands'].extend(document['commands'])
            budget.measure()
            for name in ('scratch', 'tmp', 'home', 'xdg'):
                reclaim_l2_tree(workspace / name, evidence, budget)
            checks.append(l2_identity(manifest, discovery, build, native, mutants, dependency_before))
        comparison = compare_l2_seed_documents(context['documents'], expected)
        reclaim_l2_tree(build_workspace, evidence, budget)
        enforce_l2_deadline(deadline)
        require_identity(len(checks) == 4 and all(check == checks[0] for check in checks),
            'b1_l2_four_identity_checks')
        budget.measure()
        final_evidence = tree_usage(evidence)
        if final_evidence['logical_bytes'] > BUDGETS['l2_evidence_bytes_inclusive'] or \
                final_evidence['allocated_bytes'] > BUDGETS['l2_evidence_bytes_inclusive']:
            raise ResourceBudget('b1_l2_evidence_budget')
        duration = time.monotonic() - started
        if duration > BUDGETS['l2_seconds_inclusive']:
            raise ResourceBudget('b1_l2_time_budget')
        counts = dict(context['documents'][0]['counts'], seeds=len(context['documents']),
            harness_self_tests=self_tests['count'], native_builds=1,
            mutant_builds=len(mutants['rows']),
            mutant_executions=sum(len(document['mutants']['rows']) for document in context['documents']),
            native_executions=sum(len(document['native']['proofs']) for document in context['documents']),
            control_negative_executions=sum(document['historical_controls']['negative_count']
                for document in context['documents']),
            control_positive_executions=sum(document['historical_controls']['positive_count']
                for document in context['documents']),
            commands=len(context['commands']),
            build_commands=1 + sum(len(row['build_commands']) for row in mutants['rows']),
            seed_commands=sum(row['command_counts']['total'] for row in context['summaries']))
        receipt = dict(format='v25-b1-l2-receipt', v=1, layer='L2', stage='B1', contract='new',
            identity_variant='manifest', manifest_sha256=checks[0]['manifest_sha256'],
            ordered_input_identities=checks[0]['ordered_input_identities'],
            cargo_lock_digest=checks[0]['cargo_lock_digest'], signature=manifest['signature'],
            source_control=manifest['source_control'], command=sys.argv,
            commands=context['commands'], exit_code=0, outcome='pass', b1_acceptance=True,
            counts=counts, duration_s=duration,
            budget_high_water=dict(budget.snapshot(final_evidence),
                child_max_rss_bytes=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
                parent_max_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                sealed_build_target=build['target'], native_build_target=native['build_target'],
                mutant_build_targets=[row['build_target'] for row in mutants['rows']]),
            first_error=None, evidence_dir=str(evidence),
            result_files=[row['result_file'] for row in context['summaries']],
            build_record=dict(path=build['record_path'],
                sha256=sha256(Path(build['record_path']).read_bytes()), driver=build['driver'],
                cache={key: value for key, value in build['cache'].items() if key != 'packages'}),
            native_build=native, mutant_builds=mutants, harness_self_tests=self_tests,
            l2_schema_regression=schema_regression,
            cache_dependency_checks_before_after=context['cache_dependency_checks'],
            seed_memberships_and_digests={str(row['seed']): row for row in context['summaries']},
            identity_checks_before_after=checks, dual_seed_comparison=comparison,
            retirement=dict(paths=APPROVED_RETIREMENT, verified_exact_unstaged_deletions=True,
                retained_M1_P0_exceptions=RETAINED_M1_P0,
                approval_path=RETIREMENT_APPROVAL,
                approval_sha256=sha256((ROOT / RETIREMENT_APPROVAL).read_bytes()),
                performed_by_l2=False), overlay_witness_complete=True,
            no_complete_overlay_closed=False,
            frozen_references_not_rerun=['A2', 'A3', 'A4'],
            not_run=['PG', 'L3', 'provider'],
            receipt_policy=dict(unique=True, single_line=True, readback_required=True,
                pass_summary_only_after_final_readback=True))
        validate_l2_receipt(receipt)
        return receipt
    except (Exception, KeyboardInterrupt) as error:
        exit_code, outcome = classify_error(error)
        cleanup_errors = []
        for path in [evidence / 'build', *[evidence / f'seed-{seed}' / name
                for seed in L2_SEEDS for name in ('scratch', 'tmp', 'home', 'xdg')]]:
            try:
                if path.exists():
                    reclaim_l2_tree(path, evidence, budget, measure=False)
            except Exception as cleanup_error:
                cleanup_errors.append(dict(path=str(path), type=type(cleanup_error).__name__,
                    reason=str(cleanup_error)[:1000]))
        try:
            budget.measure()
            final_evidence = tree_usage(evidence)
            high_water = budget.snapshot(final_evidence)
        except Exception as cleanup_error:
            final_evidence = tree_usage(evidence)
            high_water = dict(final_evidence=final_evidence,
                accounting_error=str(cleanup_error)[:1000])
        manifest = context['manifest']
        identity_checks = context['identity_checks']
        fallback_identity = identity_checks[-1] if identity_checks else {}
        build = context['build']
        build_path = Path(build_record_path).resolve()
        signature = manifest['signature'] if manifest is not None else dict(
            S_path=S_PATH, S_sha256=S_SHA256, D_path=D_PATH, D_sha256=D_SHA256,
            signed_at='2026-11-24T15:38:33Z', signature_commit=SIGNATURE_COMMIT,
            authorization='owner work item 4/5; signed S/D')
        completed = {str(row['seed']): row for row in context['summaries']}
        missing = [str(seed) for seed in L2_SEEDS if str(seed) not in completed]
        first_error = error_record(error, 'L2')
        if cleanup_errors:
            first_error['cleanup_errors'] = cleanup_errors
        return dict(format='v25-b1-l2-receipt', v=1, layer='L2', stage='B1', contract='new',
            identity_variant='manifest',
            manifest_sha256=fallback_identity.get('manifest_sha256',
                sha256((ROOT / MANIFEST).read_bytes()) if (ROOT / MANIFEST).is_file() else None),
            ordered_input_identities=fallback_identity.get('ordered_input_identities', []),
            cargo_lock_digest=fallback_identity.get('cargo_lock_digest'), signature=signature,
            source_control=manifest['source_control'] if manifest is not None else None,
            command=sys.argv, commands=context['commands'], exit_code=exit_code,
            outcome=outcome, b1_acceptance=False,
            counts=dict(seeds_completed=len(completed), missing_seeds=missing),
            duration_s=time.monotonic() - started, budget_high_water=high_water,
            first_error=first_error, evidence_dir=str(evidence),
            result_files=[row['result_file'] for row in context['summaries']],
            build_record=dict(path=str(build_path),
                sha256=sha256(build_path.read_bytes()) if build_path.is_file() else None,
                driver=build['driver'] if build is not None else None),
            native_build=context['native'], mutant_builds=context['mutants'],
            l2_schema_regression=context['schema_regression'],
            cache_dependency_checks_before_after=context.get('cache_dependency_checks'),
            harness_self_tests=context['self_tests'], seed_memberships_and_digests=completed,
            identity_checks_before_after=identity_checks, dual_seed_comparison=None,
            retirement=dict(paths=APPROVED_RETIREMENT,
                verified_exact_unstaged_deletions=manifest is not None,
                retained_M1_P0_exceptions=RETAINED_M1_P0,
                approval_path=RETIREMENT_APPROVAL,
                approval_sha256=sha256((ROOT / RETIREMENT_APPROVAL).read_bytes()),
                performed_by_l2=False),
            not_run=['missing_seed:' + seed for seed in missing] + ['PG', 'L3', 'provider'])
    finally:
        ACTIVE_BUDGET = previous_budget


def classify_error(error):
    if isinstance(error, Unverified):
        return 2, 'unverified'
    if isinstance(error, (ResourceBudget, IdentityDrift, EvidenceFailure, ParentInterrupted,
            TimeoutError, KeyboardInterrupt)) or (isinstance(error, CommandFailure) and
            error.record.get('timeout')):
        return 1, 'incomplete'
    return 1, 'fail'


def orphan_recovery_action(record):
    """Uncatchable parent death is a manual-INCOMPLETE recovery contract."""
    known = (record.get('owned_new_session') is True and
        type(record.get('start_identity')) is dict and
        record.get('current_identity') == record.get('start_identity'))
    if not known:
        return dict(outcome='incomplete', exit_code=1, action='MANUAL_INCOMPLETE',
            signals=[], unknown_or_reused_pid_signalled=False)
    return dict(outcome='incomplete', exit_code=1, action='BOUNDED_OWNED_GROUP_CHECK_REQUIRED',
        signals=[], automatic_signal=False)


def run_harness_self_tests(discovery, evidence):
    from unittest import mock
    started = time.monotonic()
    root = evidence / 'scratch' / 'harness-self-tests'
    root.mkdir(mode=0o700)
    case = discovery['pgnum_control']['negative']
    response = dict(case_id=case['case_id'], **case['expected'])
    missing = root / 'missing.jsonl'
    duplicate = root / 'duplicate.jsonl'
    private_write(missing, b'')
    private_write(duplicate, (canonical(response) + b'\n') * 2)
    python = next(row['path'] for row in manifest_toolchain() if row['name'] == 'python_provenance')
    ignoring = "import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(60)"
    timeout_code = ("import signal,subprocess,sys,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);"
        "subprocess.Popen([sys.executable,'-c'," + repr(ignoring) + "]);time.sleep(60)")
    orphan_code = ("import subprocess,sys;subprocess.Popen([sys.executable,'-c'," + repr(ignoring) +
        "],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)")
    env = child_env(evidence)

    def timeout_child():
        return run_command('fake-child-timeout', [python, '-B', '-c', timeout_code], env,
            timeout=0.15)

    def orphan_child():
        return run_command('fake-child-orphan', [python, '-B', '-c', orphan_code], env,
            timeout=5)

    def crashing_child():
        return run_command('fake-child-crash', [python, '-B', '-c',
            'import os,signal;os.kill(os.getpid(),signal.SIGKILL)'], env, timeout=5)

    def nonzero_child():
        return run_command('fake-child-nonzero', [python, '-B', '-c',
            'raise SystemExit(7)'], env, timeout=5)

    def evidence_write():
        with mock.patch.object(Path, 'open', side_effect=OSError('injected evidence failure')):
            private_write(root / 'evidence-failure.json', b'{}')

    def receipt_readback():
        with mock.patch.object(Path, 'read_bytes', return_value=b'{}\n'):
            finalize(root / 'receipt.json', dict(format='fake-receipt', b1_acceptance=False))

    def real_cache_drift():
        base = root / 'fake-cargo-home/registry/index' / REGISTRY
        base.mkdir(parents=True, mode=0o700)
        path = base / 'entry'
        private_write(path, b'one')
        before = cache_index_identity(root / 'fake-cargo-home')
        path.write_bytes(b'two')
        after = cache_index_identity(root / 'fake-cargo-home')
        require_identity(before == after, 'b1_cache_changed_during_build')

    def enriched_cache_package():
        build_identity = strict_json((ROOT / A2_BUILD).read_bytes())
        package = deepcopy(build_identity['cache']['packages'][0])
        require('size' in package and 'index_sha256' in package,
            'b1_selftest_enriched_package_fixture')
        return package

    def real_cache_inventory_enriched_package():
        package = enriched_cache_package()
        before = deepcopy(package)
        inventory = cache_inventory((ROOT / CACHE_HOME_REL).resolve(), [package])
        require(not inventory['missing'] and inventory['packages'] == [before] and package == before,
            'b1_selftest_enriched_package_identity')
        return dict(status='PASS', name=package['name'], version=package['version'],
            preserved_fields=sorted(package), exact_frozen_row_preserved=True,
            input_not_mutated=True, package_sha256=sha256(canonical(package)))

    def real_cache_enriched_mismatch(field):
        package = enriched_cache_package()
        package[field] = package[field] + 1 if field == 'size' else '0' * 64
        return cache_inventory((ROOT / CACHE_HOME_REL).resolve(), [package])

    def real_scratch_budget():
        usage = dict(files=1, logical_bytes=2 * GIB, allocated_bytes=2 * GIB)
        with mock.patch.object(sys.modules[__name__], 'tree_usage', return_value=usage):
            ReplayBudget(root).measure()

    def interrupt_child():
        import threading
        def interrupted(signum, _frame):
            raise ParentInterrupted('b1_parent_signal:SIGTERM')
        previous = signal.signal(signal.SIGTERM, interrupted)
        timer = threading.Timer(0.1, os.kill, args=(os.getpid(), signal.SIGTERM))
        timer.start()
        try:
            return run_command('fake-child-parent-interrupt', [python, '-B', '-c',
                'import time;time.sleep(60)'], env, timeout=5)
        finally:
            timer.cancel()
            timer.join()
            signal.signal(signal.SIGTERM, previous)

    def interrupt_proof(error):
        require(error.record['term_escalated'] and error.record['leader_reaped'] and
            error.record['group_gone'], 'b1_selftest_interrupt_reap_proof')

    def timeout_proof(error):
        require(error.record['timeout'] and error.record['term_escalated'] and
            error.record['kill_escalated'] and error.record['leader_reaped'] and
            error.record['group_gone'], 'b1_selftest_timeout_reap_proof')

    def orphan_proof(error):
        require(error.record['descendant_escape'] and error.record['term_escalated'] and
            error.record['leader_reaped'] and error.record['group_gone'],
            'b1_selftest_orphan_reap_proof')

    def crash_proof(error):
        require(error.record['exit'] != 0 and not error.record['timeout'] and
            error.record['group_gone'], 'b1_selftest_crash_proof')

    def manual_orphan():
        with mock.patch.object(os, 'killpg', side_effect=AssertionError('unknown PID signalled')):
            action = orphan_recovery_action(dict(pid=990001, pgid=990001))
        require(action['action'] == 'MANUAL_INCOMPLETE' and not action['signals'] and
            not action['unknown_or_reused_pid_signalled'], 'b1_selftest_manual_orphan')
        raise ParentInterrupted('b1_manual_incomplete_recovery')

    fake_expected = dict(corpus_ids={'c'}, golden_ids={'c'}, H42_ids=set(),
        native_ids={'n'}, mutant_names={'m'}, control_ids={'k'}, overlay_ids={'o'},
        counts=dict(corpus=1, golden=1))
    def fake_l2_document(seed):
        return dict(format='v25-b1-l2-seed-results', v=1, seed=seed, seed_started=True,
            results=[dict(case_id='c', rust_response_sha256='r')],
            golden_results=[dict(case_id='c', rust_response_sha256='r')], H42_results=[],
            overlays=[dict(obligation_id='o', closure='CLOSED_NEW_CONTRACT', new_contract_pass=True)],
            historical_controls=dict(rows=[dict(id='k')], negative_count=1, positive_count=1),
            native=dict(proofs=dict(n=dict(target='t', families=['CANON-PY'], named_execution=True)),
                commands=[]),
            mutants=dict(baseline_commands=[], rows=[dict(name='m', assertion_id='a', detection='SEMANTIC_CONTRACT_ERROR',
                baseline=dict(result=dict(case_id='c', rust_response_sha256='r')),
                source_file='s', before_sha256='b', after_sha256='a', replacement_count=1,
                roles=dict(detection=dict(case_id='c', comparator_exit=1, mismatch_reason='x')),
                build_once=True, executed_in_seed=seed, commands=[])]),
            replay_chunks=[], commands=[], command_counts=dict(total=0, replay=0, native=0, mutant=0),
            response_files=[dict(path=str(root / f'seed-{seed}' / 'scratch' / 'response.jsonl'),
                device=1, inode=seed + 1)], counts=dict(corpus=1, golden=1))
    fake0 = fake_l2_document(0)
    fake25 = fake_l2_document(25)
    compare_l2_seed_documents([fake0, fake25], fake_expected)

    def fake_pair():
        return fake_l2_document(0), fake_l2_document(25)

    def divergent_seeds():
        left, right = fake_pair()
        right['results'][0]['rust_response_sha256'] = 'different'
        return compare_l2_seed_documents([left, right], fake_expected)

    def missing_response_seed():
        left, right = fake_pair()
        right['response_files'] = []
        return compare_l2_seed_documents([left, right], fake_expected)

    def reused_response_seed():
        left, right = fake_pair()
        right['response_files'] = deepcopy(left['response_files'])
        return compare_l2_seed_documents([left, right], fake_expected)

    def duplicate_response_same_seed():
        left, right = fake_pair()
        left['response_files'].append(deepcopy(left['response_files'][0]))
        return compare_l2_seed_documents([left, right], fake_expected)

    def mutant_missing_seed_execution():
        left, right = fake_pair()
        right['mutants']['rows'][0]['executed_in_seed'] = 0
        return compare_l2_seed_documents([left, right], fake_expected)

    def pass_readback_failure():
        record = dict(format='v25-b1-l2-receipt', b1_acceptance=True)
        raw = canonical(record) + b'\n'
        path = root / 'pass-readback.json'
        with mock.patch.object(sys.modules[__name__], 'validate_l2_receipt'), \
                mock.patch.object(sys.modules[__name__], 'evidence_read',
                    side_effect=[raw, b'{}\n']):
            finalize(path, record)

    def pass_readback_proof(_error):
        require(not (root / 'pass-readback.json').exists(), 'b1_selftest_pass_removed_after_readback')

    def l2_evidence_budget():
        usage = dict(files=1, logical_bytes=512 * MIB + 1, allocated_bytes=512 * MIB + 1)
        with mock.patch.object(sys.modules[__name__], 'tree_usage', return_value=usage):
            L2Budget(root).measure()

    def retired_manifest_classification():
        document = dict(include=[dict(path='a')], exclude=[dict(path='b')],
            retired=[dict(path='c')])
        check_manifest_classification(document, {'a', 'b', 'c'})
        check_manifest_classification(document, {'a', 'b'}, for_l2=True)
        return check_manifest_classification(document, {'a', 'b', 'c'}, for_l2=True)

    def over_budget_reclaim():
        target = root / 'reclaim-me'
        target.mkdir(mode=0o700)
        private_write(target / 'payload', b'x')
        budget = L2Budget(root)
        usage = dict(files=1, logical_bytes=512 * MIB + 1, allocated_bytes=512 * MIB + 1)
        with mock.patch.object(sys.modules[__name__], 'tree_usage', return_value=usage):
            try:
                reclaim_l2_tree(target, root, budget)
            except ResourceBudget as error:
                require(str(error) == 'b1_l2_evidence_budget' and
                    budget.high_water['retained']['allocated_bytes'] == 512 * MIB + 1,
                    'b1_selftest_highwater_preserved')
            else:
                raise ContractError('b1_selftest_over_budget_cleanup_not_reached')
            reclaim_l2_tree(target, root, budget, measure=False)
        require(not target.exists(), 'b1_selftest_over_budget_cleanup')
        raise ResourceBudget('b1_l2_evidence_budget')

    cache_enriched_proof = real_cache_inventory_enriched_package()

    def producer_overlay_witnesses():
        by_case = {case['case_id']: case for case in discovery['cases']}
        ids = {binding['case_id'] for row in discovery['overlays']
            for binding in row['corpus_bindings']}
        ids.update(item['case_id'] for row in discovery['overlays']
            for item in row['extra_assertion_bindings'])
        def result(case):
            cid = case['case_id']
            response = dict(case_id=cid, **case['expected'])
            return dict(case_id=cid, role=case_role(case),
                request_sha256=sha256(canonical(case['request'])),
                original_response_sha256=sha256(canonical(response)),
                rust_response_sha256=sha256(canonical(response)), rust_response=response)
        results = {cid: result(by_case[cid]) for cid in ids}
        h_results = {case['case_id']: result(case) for case in discovery['h_cases']}
        return evaluate_overlays(discovery, results, h_results)

    def producer_native():
        name = 'b1_input_order_is_separate_from_codec_projection'
        stdout_sha256 = sha256(b'schema-native-proof')
        proof = dict(test=name, target='b1_order_invariance',
            families=NATIVE_FAMILY_MAP[name], named_execution=True,
            command=dict(exit=0), stdout_sha256=stdout_sha256)
        codec = dict(proof_id='B1.NATIVE.ORDER', native_gap='CLOSED', test=name,
            target='b1_order_invariance', stdout_sha256=stdout_sha256)
        return dict(codec=codec, proofs={name: proof})

    schema_witnesses = producer_overlay_witnesses()
    schema_native = producer_native()
    schema_completed = complete_l2_overlays(schema_witnesses, schema_native, discovery['overlays'])
    require(len(schema_completed) == 6 and all(row['closure'] == 'CLOSED_NEW_CONTRACT'
        for row in schema_completed), 'b1_selftest_real_overlay_completion')
    schema_overlay_proof = dict(status='PASS', closures=len(schema_completed),
        codec=next(row for row in schema_completed
            if row['obligation_id'] == 'B1.ORDER.CODEC_INVARIANCE')['full_overlay'],
        proof_ids=[[proof['proof_id'] for proof in row['required_proofs']]
            for row in schema_completed])

    def overlay_schema_negative(kind):
        witnesses = deepcopy(schema_witnesses)
        native = deepcopy(schema_native)
        if kind == 'missing_proofs':
            del witnesses[0]['required_proofs']
        elif kind == 'preclosed_proof':
            witnesses[0]['required_proofs'][0]['status'] = 'EXECUTED_IN_THIS_SEED'
        elif kind == 'binding_loss':
            witnesses[2]['executed_corpus_bindings'].pop()
        elif kind == 'native_not_executed':
            native['proofs'][native['codec']['test']]['named_execution'] = False
        return complete_l2_overlays(witnesses, native, discovery['overlays'])

    table = [
        dict(name='manifest_unclassified_entry', expected='b1_manifest_unclassified_v25_file',
            outcome='fail', call=lambda: check_manifest_classification(
                dict(include=[dict(path='a')], exclude=[]), {'a', 'unclassified'})),
        dict(name='seed_response_missing', expected='b1_missing_response', outcome='fail',
            call=lambda: read_canonical_responses(missing, [case])),
        dict(name='seed_response_duplicate', expected='b1_unknown_or_duplicate_response', outcome='fail',
            call=lambda: read_canonical_responses(duplicate, [case])),
        dict(name='evidence_write_failure', expected='b1_evidence_write_failed', outcome='incomplete',
            call=evidence_write),
        dict(name='receipt_readback_failure', expected='b1_receipt_writeback', outcome='incomplete',
            call=receipt_readback),
        dict(name='timeout_escalation', expected='b1_command_timeout', outcome='incomplete',
            call=timeout_child, check=timeout_proof),
        dict(name='process_group_reap', expected='b1_command_group_escape', outcome='fail',
            call=orphan_child, check=orphan_proof),
        dict(name='child_crash', expected='b1_command_exit:fake-child-crash', outcome='fail',
            call=crashing_child, check=crash_proof),
        dict(name='child_nonzero_exit', expected='b1_command_exit:fake-child-nonzero', outcome='fail',
            call=nonzero_child, check=crash_proof),
        dict(name='cache_drift', expected='b1_cache_changed_during_build', outcome='incomplete',
            call=real_cache_drift),
        dict(name='cache_enriched_size_mismatch', expected='a1_cache_observed_field_mismatch:size',
            outcome='fail', call=lambda: real_cache_enriched_mismatch('size')),
        dict(name='cache_enriched_index_sha256_mismatch',
            expected='a1_cache_observed_field_mismatch:index_sha256',
            outcome='fail', call=lambda: real_cache_enriched_mismatch('index_sha256')),
        dict(name='source_identity_drift', expected='b1_source_identity_drift', outcome='incomplete',
            call=lambda: require_identity(False, 'b1_source_identity_drift')),
        dict(name='build_identity_drift', expected='b1_build_identity_drift', outcome='incomplete',
            call=lambda: require_identity(False, 'b1_build_identity_drift')),
        dict(name='prestart_free_floor', expected='b1_free_floor', outcome='unverified',
            call=lambda: enforce_free_floor(0, running=False)),
        dict(name='runtime_free_floor', expected='b1_runtime_free_floor', outcome='incomplete',
            call=lambda: enforce_free_floor(0, running=True)),
        dict(name='missing_toolchain_or_offline_proof', expected='b1_toolchain_unverified', outcome='unverified',
            call=lambda: require_unverified(False, 'b1_toolchain_unverified')),
        dict(name='corpus_membership_failure', expected='b1_full_corpus_membership', outcome='fail',
            call=lambda: require(False, 'b1_full_corpus_membership')),
        dict(name='mutant_not_detected', expected='b1_mutant_semantics_not_detected', outcome='fail',
            call=lambda: semantic_mismatch(case, response, response)),
        dict(name='negative_control_escape', expected='b1_control_negative_escaped:b1_expected',
            outcome='fail', call=lambda: expected_rejection(lambda: None, 'b1_expected')),
        dict(name='overlay_missing_required_proofs', expected='b1_l2_overlay_proofs:B1.RESOURCE.004',
            outcome='fail', call=lambda: overlay_schema_negative('missing_proofs')),
        dict(name='overlay_preclosed_proof_rejected', expected='b1_l2_overlay_proofs:B1.RESOURCE.004',
            outcome='fail', call=lambda: overlay_schema_negative('preclosed_proof')),
        dict(name='overlay_binding_loss',
            expected='b1_l2_overlay_bindings:B1.ORDER.DUPLICATE_FIRST_POSITION_LAST_VALUE',
            outcome='fail', call=lambda: overlay_schema_negative('binding_loss')),
        dict(name='overlay_codec_not_executed', expected='b1_l2_overlay_evidence:B1.ORDER.CODEC_INVARIANCE',
            outcome='fail', call=lambda: overlay_schema_negative('native_not_executed')),
        dict(name='schema_artifact_unbound_path',
            expected='b1_schema_artifact_not_manifest_bound:'
                'prompt-exports/v25-b1-unbound-schema-artifact-20261125-01/receipt.json',
            outcome='fail', call=lambda: load_schema_artifact(
                'prompt-exports/v25-b1-unbound-schema-artifact-20261125-01/receipt.json', '0' * 64)),
        dict(name='schema_artifact_pin_drift',
            expected='b1_schema_artifact_pin_drift:' + SCHEMA_FAILED_L2_RECEIPT,
            outcome='fail', call=lambda: load_schema_artifact(SCHEMA_FAILED_L2_RECEIPT, '0' * 64)),
        dict(name='dual_seed_divergence',
            expected='b1_dual_seed_divergence:$.results[0].rust_response_sha256:value',
            outcome='fail', call=divergent_seeds),
        dict(name='missing_seed', expected='b1_seed_not_executed:25', outcome='unverified',
            call=lambda: compare_l2_seed_documents([fake_l2_document(0)], fake_expected)),
        dict(name='seed_response_missing_l2', expected='b1_seed_response_missing:25', outcome='fail',
            call=missing_response_seed),
        dict(name='seed_response_reused_path',
            expected='b1_seed_response_reused:' + fake0['response_files'][0]['path'],
            outcome='fail', call=reused_response_seed),
        dict(name='seed_response_duplicate_same_seed',
            expected='b1_seed_response_reused:' + fake0['response_files'][0]['path'],
            outcome='fail', call=duplicate_response_same_seed),
        dict(name='mutant_missing_second_seed_execution', expected='b1_l2_mutant_seed_execution',
            outcome='fail', call=mutant_missing_seed_execution),
        dict(name='l2_subset_forbidden', expected='b1_l2_seed_contract', outcome='unverified',
            call=lambda: parse_l2_seeds('0')),
        dict(name='l2_seed_order_fixed', expected='b1_l2_seed_contract', outcome='unverified',
            call=lambda: parse_l2_seeds('25,0')),
        dict(name='l2_evidence_budget', expected='b1_l2_evidence_budget', outcome='incomplete',
            call=l2_evidence_budget),
        dict(name='retired_manifest_pre_post_modes', expected='b1_manifest_unclassified_v25_file',
            outcome='fail', call=retired_manifest_classification),
        dict(name='over_budget_reclaim_and_highwater', expected='b1_l2_evidence_budget',
            outcome='incomplete', call=over_budget_reclaim),
        dict(name='l2_pass_readback_failure', expected='b1_receipt_final_readback',
            outcome='incomplete', call=pass_readback_failure, check=pass_readback_proof),
        dict(name='scratch_budget', expected='b1_l1_scratch_budget', outcome='incomplete',
            call=real_scratch_budget),
        dict(name='parent_interrupt', expected='b1_parent_signal:SIGTERM', outcome='incomplete',
            call=interrupt_child, check=interrupt_proof),
        dict(name='uncatchable_parent_orphan', expected='b1_manual_incomplete_recovery',
            outcome='incomplete', call=manual_orphan),
    ]
    results = []
    try:
        for row in table:
            attempts = 0
            case_started = time.monotonic()
            try:
                attempts += 1
                row['call']()
            except Exception as error:
                if (isinstance(error, (ParentInterrupted, KeyboardInterrupt)) and
                        row['name'] not in ('parent_interrupt', 'uncatchable_parent_orphan')):
                    raise
                require(str(error) == row['expected'],
                    'b1_selftest_reason:' + row['name'] + ':' + str(error))
                exit_code, outcome = classify_error(error)
                require(outcome == row['outcome'] and exit_code == (2 if outcome == 'unverified' else 1),
                    'b1_selftest_outcome:' + row['name'])
                if 'check' in row:
                    row['check'](error)
                classification_only = {
                    'source_identity_drift', 'build_identity_drift',
                    'missing_toolchain_or_offline_proof', 'corpus_membership_failure'}
                kind = ('contract_only' if row['name'] == 'uncatchable_parent_orphan'
                    else 'classification_only' if row['name'] in classification_only else 'behavior')
                result = dict(name=row['name'], expected=row['expected'], actual=str(error),
                    type=type(error).__name__, outcome=outcome, exit_code=exit_code,
                    kind=kind, attempts=attempts, duration_s=time.monotonic() - case_started)
                if hasattr(error, 'record'):
                    result['command'] = error.record
                results.append(result)
            else:
                raise ContractError('b1_selftest_unexpected_acceptance:' + row['name'])
    finally:
        shutil.rmtree(root)
    duration = time.monotonic() - started
    if duration >= BUDGETS['l0_family_seconds_exclusive']:
        raise ResourceBudget('b1_harness_selftest_time_budget')
    require(len(results) == len(table) and all(row['attempts'] == 1 for row in results),
        'b1_harness_selftest_retry_or_membership')
    return dict(rows=results, count=len(results), duration_s=duration,
        cache_inventory_enriched_package=cache_enriched_proof,
        real_producer_overlay_schema=schema_overlay_proof,
        automatic_retry=False, fake_child=True, PG=False, provider=False)


def expected_rejection(call, reason):
    try:
        call()
    except ContractError as error:
        require(str(error) == reason, 'b1_control_wrong_rejection:' + str(error))
        return dict(type=type(error).__name__, reason=str(error))
    raise ContractError('b1_control_negative_escaped:' + reason)


def run_historical_controls(discovery, evidence):
    started = time.monotonic()
    case = discovery['pgnum_control']['negative']
    response = dict(case_id=case['case_id'], **case['expected'])
    canonical_path = evidence / 'scratch' / 'control-canonical.jsonl'
    pretty_path = evidence / 'scratch' / 'control-pretty.jsonl'
    spaced_path = evidence / 'scratch' / 'control-spaced.jsonl'
    private_write(canonical_path, canonical(response) + b'\n')
    pretty = (json.dumps(response, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()
    spaced = (json.dumps(response, ensure_ascii=False, separators=(', ', ': '),
        allow_nan=False) + '\n').encode()
    require(b'\n' not in spaced[:-1] and strict_json(spaced) == response and
        spaced != canonical(response) + b'\n', 'b1_pretty_control_parseable_single_line')
    private_write(pretty_path, pretty)
    private_write(spaced_path, spaced)
    try:
        positive = read_canonical_responses(canonical_path, [case])
        json_typed_equal(positive[case['case_id']], response)
        pretty_rejection = expected_rejection(
            lambda: read_canonical_responses(pretty_path, [case]), 'b1_response_not_canonical_lf')
        spaced_rejection = expected_rejection(
            lambda: read_canonical_responses(spaced_path, [case]), 'b1_response_not_canonical_lf')
    finally:
        canonical_path.unlink()
        pretty_path.unlink()
        spaced_path.unlink()
    controls = [dict(id='pretty_json_to_canonical_lf_reader',
        consumer='test_b1_contract.read_canonical_responses -> m1_b1_contracts.read_responses',
        negative=dict(input_sha256=sha256(pretty), spaced_single_line_input_sha256=sha256(spaced),
            rejection=pretty_rejection, spaced_single_line_rejection=spaced_rejection,
            spaced_single_line_parsed_before_byte_rejection=True,
            rejected_before_typed_comparison=True),
        positive=dict(input_sha256=sha256(canonical(response) + b'\n'),
            same_object=True, accepted=True))]

    pin = PIN_LOG[S_PATH]
    row = dict(path=pin['path'], size=pin['size'], sha256=pin['sha256'])
    from unittest import mock
    with mock.patch.object(Path, 'stat', side_effect=AssertionError('stat crossed path-type edge')):
        pin_rejection = expected_rejection(lambda: file_record(dict(row)), 'b1_pin_path_type')
    positive_pin = pinned(dict(row))
    require(positive_pin['size'] == row['size'] and positive_pin['sha256'] == row['sha256'],
        'b1_pin_path_positive')
    controls.append(dict(id='pin_dict_to_path_interface',
        consumer='test_b1_contract.file_record/pinned',
        negative=dict(input=row, rejection=pin_rejection, stat_called=False),
        positive=dict(path=row['path'], sha256=positive_pin['sha256'], accepted=True)))

    raw = b'{"a":1}'
    bytes_rejection = expected_rejection(lambda: json_typed_equal(raw, raw), 'b1_json_value_domain')
    parsed = strict_json(raw)
    json_typed_equal(parsed, parsed)
    type_rejection = expected_rejection(lambda: json_typed_equal(1, True), 'b1_response_type')
    controls.append(dict(id='bytes_to_JSON_same',
        consumer='test_b1_contract.json_typed_equal -> m1_b1_contracts.typed_equal',
        negative=dict(input_sha256=sha256(raw), rejection=bytes_rejection,
            equal_python_bytes_do_not_count_as_JSON=True),
        positive=dict(parsed_json_value=True, same_comparator=True,
            distinct_json_types_rejection=type_rejection)))

    accepted_rows = {role: dict(item['document'], **item['pin'])
        for role, item in discovery['acceptance_controls'].items()}
    with mock.patch.object(subprocess, 'Popen', side_effect=AssertionError('child crossed accepted edge')), \
            mock.patch.object(Path, 'stat', side_effect=AssertionError('stat crossed accepted edge')):
        accepted_rejection = expected_rejection(lambda: pinned(accepted_rows['negative']),
            'b1_input_not_accepted')
    accepted = pinned(accepted_rows['positive'])
    require(accepted['sha256'] == ACCEPTANCE_CONTROL['positive']['fixture']['sha256'],
        'b1_accepted_pin_positive')
    controls.append(dict(id='accepted_false_self_lock', consumer='test_b1_contract.pinned',
        compatibility='signed plan §3.4 frozen-input qualification only; original PRODUCTION-CONSUMER.load_acceptance/acceptance_pin, no per-run adoption restored',
        negative=dict(input_id=ACCEPTANCE_CONTROL['negative']['fixture']['path'],
            input_sha256=ACCEPTANCE_CONTROL['negative']['fixture']['sha256'],
            authority=ACCEPTANCE_CONTROL['negative']['authority'], accepted=False,
            proposal_only=True, rejection=accepted_rejection, child_started=False,
            stat_called=False, pass_issued=False),
        positive=dict(input_id=ACCEPTANCE_CONTROL['positive']['fixture']['path'],
            input_sha256=accepted['sha256'], authority=ACCEPTANCE_CONTROL['positive']['authority'],
            accepted=True, byte_legal_approved_positive=True)))

    events = []
    def ordered(loader_reason, source_reason):
        def loader():
            events.append('loader')
            if loader_reason:
                raise ContractError(loader_reason)
            return dict(synthetic='loader-ok')
        def source(_manifest, seen):
            require(seen['synthetic'] == 'loader-ok', 'b1_control_loader_result')
            events.append('source')
            if source_reason:
                raise ContractError(source_reason)
            return dict(source='ok')
        return load_frozen_then_source(loader, source)

    both_rejection = expected_rejection(
        lambda: ordered('b1_control_loader_first', 'b1_control_source_must_not_run'),
        'b1_control_loader_first')
    require(events == ['loader'], 'b1_loader_precedence')
    events.clear()
    source_rejection = expected_rejection(
        lambda: ordered(None, 'b1_control_source_checked'), 'b1_control_source_checked')
    require(events == ['loader', 'source'], 'b1_loader_then_source_positive')
    events.clear()
    _, _, source_ok = ordered(None, None)
    require(events == ['loader', 'source'] and source_ok == {'source': 'ok'},
        'b1_loader_source_both_positive')
    controls.append(dict(id='loader_precedes_main_source_check',
        consumer='test_b1_contract.load_frozen_then_source (used by replay)',
        negative=dict(rejection=both_rejection, observed_order=['loader'],
            main_source_called=False),
        positive=dict(corrupt_source_rejection=source_rejection,
            both_valid=source_ok, observed_order=['loader', 'source'])))
    duration = time.monotonic() - started
    if (duration >= BUDGETS['l0_family_seconds_exclusive'] or
            tree_usage(evidence / 'scratch')['allocated_bytes'] >= BUDGETS['l0_scratch_bytes_exclusive']):
        raise ResourceBudget('b1_historical_controls_budget')
    return dict(rows=controls, duration_s=duration,
        negative_count=len(controls), positive_count=len(controls))


def observe_oq2_helper(evidence, deadline=None):
    """Independent OQ2 observation; its outcome never changes the B1 verdict."""
    script = ROOT / 'v25/tests/test_b1_helper_identity.py'
    output = evidence / 'oq2-helper-observation'
    if not script.is_file():
        return dict(observation_only=True, used_as_b1_gate=False,
            script='v25/tests/test_b1_helper_identity.py', evidence_dir=str(output),
            status='NOT_PRESENT', cases=None, PG=False, provider=False)
    record = dict(observation_only=True, used_as_b1_gate=False,
        script='v25/tests/test_b1_helper_identity.py', script_sha256=sha256(script.read_bytes()),
        evidence_dir=str(output), PG=False, provider=False)
    interpreter = Path('/Users/wxl/Projects/pg-agent/.venv/bin/python')
    resolved_interpreter = interpreter.resolve()
    record['interpreter'] = dict(requested_path=str(interpreter),
        resolved_path=str(resolved_interpreter), **file_record(resolved_interpreter))
    wrapper = ("import runpy,sys\n"
        "def guard(event,args):\n"
        "    if event.startswith('socket.'):\n"
        "        raise RuntimeError('oq2_network_forbidden:'+event)\n"
        "sys.addaudithook(guard)\n"
        "script=sys.argv[1]; output=sys.argv[2]\n"
        "sys.argv=[script,'--evidence-dir',output]\n"
        "runpy.run_path(script,run_name='__main__')\n")
    argv = [interpreter, '-B', '-c', wrapper, script, output]
    network_proof = 'parent sys.addaudithook socket.*; inner sandbox-exec deny network*'
    timeout = max(0.001, min(180, deadline - time.monotonic())) if deadline is not None else 180
    try:
        command, stdout, stderr = run_command('oq2-helper-independent-observation', argv,
            child_env(evidence), timeout=timeout, sandbox=False, network_proof=network_proof)
        document = strict_json(stdout)
        result_path = output / 'RESULT.json'
        result = strict_json(result_path.read_bytes())
        require(result['PG_started'] is False and len(result['cases']) == document['cases'],
            'b1_oq2_observation_shape')
        record.update(status='OBSERVED_PASS', cases=document['cases'],
            result_sha256=sha256(result_path.read_bytes()), command=command,
            stdout_sha256=sha256(stdout), stderr_sha256=sha256(stderr),
            helper_started=result['actual_helper'], actual_helper=result['actual_helper'])
    except (ParentInterrupted, KeyboardInterrupt, ResourceBudget, IdentityDrift, EvidenceFailure):
        raise
    except Exception as error:
        record.update(status='OBSERVED_FAIL', cases=None,
            error=error_record(error, 'oq2-independent-observation'),
            controls_verdict_affected=False)
    return record


def controls(evidence, build_record_path):
    started = time.monotonic()
    deadline = started + 1500
    build = load_build_record(build_record_path)
    discovery, manifest, identity_before = load_frozen_then_source()
    require(identity_before['manifest_sha256'] == build['manifest_sha256'] and
        identity_before['ordered_input_identities'] == build['ordered_input_identities'] and
        identity_before['cargo_lock_digest'] == build['cargo_lock_digest'], 'b1_controls_build_identity')
    cache_index_before = cache_index_identity(Path(build['cache']['home']))
    require_identity(cache_index_before == build['cache']['index'], 'b1_controls_cache_index_before')
    budget = ReplayBudget(evidence)
    historical = run_historical_controls(discovery, evidence)
    native = run_native(build, discovery, evidence, budget, deadline)
    self_tests = run_harness_self_tests(discovery, evidence)
    mutants = run_mutants(build, discovery, evidence, deadline, budget)
    helper = observe_oq2_helper(evidence, deadline)
    identity_after = verify_manifest(manifest, discovery)
    require_identity(identity_after == identity_before, 'b1_controls_identity_drift')
    cache_index_after = cache_index_identity(Path(build['cache']['home']))
    require_identity(cache_index_after == cache_index_before, 'b1_controls_cache_index_after')
    driver_after = file_record(build['driver']['path'])
    require_identity(driver_after['size'] == build['driver']['size'] and
        driver_after['sha256'] == build['driver']['sha256'], 'b1_controls_driver_drift')
    budget.measure()
    duration = time.monotonic() - started
    if duration > BUDGETS['l2_seconds_inclusive']:
        raise ResourceBudget('b1_controls_time_budget')
    free_after = min(free_bytes(evidence), free_bytes(Path(build['driver']['path']).parent))
    enforce_free_floor(free_after, running=True)
    result_document = dict(format='v25-b1-e3-controls-results', v=1,
        historical_controls=historical, native=native, mutants=mutants,
        harness_self_tests=self_tests, oq2_helper_observation=helper)
    result_ref = private_write(evidence / 'controls-results.json', canonical(result_document) + b'\n')
    counts = dict(controls=historical['negative_count'],
        control_negative=historical['negative_count'], control_positive=historical['positive_count'],
        native=len(native['proofs']),
        native_named=sum(len(names) for names in discovery['native']['targets'].values()),
        normalization_unit=len(discovery['native']['normalization_unit_tests']),
        native_contract_families=len(native['family_budgets']),
        mutants=mutants['mutant_count'], mutant_baselines=mutants['baseline_count'],
        mutant_semantic_detections=mutants['semantic_detection_count'],
        mutant_equivalence_positive=mutants['equivalence_positive_count'],
        mutant_legacy_validations=mutants['legacy_validation']['count'],
        harness_self_tests=self_tests['count'], helper_observation_cases=helper.get('cases'),
        corpus=0, golden=0)
    commands = [*native['commands'], *mutants['baseline_commands']]
    for row in mutants['rows']:
        commands.extend(row['commands'])
    commands.extend(row['command'] for row in self_tests['rows'] if 'command' in row)
    if 'command' in helper:
        commands.append(helper['command'])
    codec = native['codec']
    receipt = dict(format='v25-b1-controls-receipt', v=1, layer='E3', stage='B1', contract='new',
        identity_variant='manifest', manifest_sha256=identity_before['manifest_sha256'],
        ordered_input_identities=identity_before['ordered_input_identities'],
        cargo_lock_digest=identity_before['cargo_lock_digest'], signature=manifest['signature'],
        command=sys.argv, exit_code=0, outcome='pass', b1_acceptance=False,
        seed=0, counts=counts, duration_s=duration,
        budget_high_water=dict(scratch=budget.high_water, scratch_final=budget.current,
            evidence=tree_usage(evidence), free_bytes_after=free_after,
            native_family_budgets=native['family_budgets'],
            historical_controls_duration_s=historical['duration_s'],
            harness_self_tests_duration_s=self_tests['duration_s'],
            child_max_rss_bytes=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
            parent_max_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            sealed_build_target=build['target'], native_build_target=native['build_target'],
            limits=BUDGETS),
        first_error=None, evidence_dir=str(evidence), result_file=result_ref,
        build_record=dict(path=str(Path(build_record_path).resolve()),
            sha256=sha256(Path(build_record_path).read_bytes()), driver=build['driver'],
            cache={key: value for key, value in build['cache'].items() if key != 'packages'}),
        historical_controls=historical, native_memberships=native['memberships'],
        native_family_budgets=native['family_budgets'], codec_invariance=codec,
        mutant_results=mutants, harness_self_tests=self_tests,
        oq2_helper_observation=helper,
        seed_memberships_and_digests=dict(control_ids=[row['id'] for row in historical['rows']],
            native_ids=sorted(native['proofs']), mutant_names=[row['name'] for row in mutants['rows']],
            self_test_ids=[row['name'] for row in self_tests['rows']],
            native_result_digest=sha256(canonical({name: row['stdout_sha256']
                for name, row in native['proofs'].items()})),
            mutant_result_digest=sha256(canonical([dict(name=row['name'],
                before=row['before_sha256'], after=row['after_sha256'],
                detection=row['detection']) for row in mutants['rows']]))),
        commands=commands, identity_checks_before_after=[identity_before, identity_after],
        cache_index_checks_before_after=[cache_index_before, cache_index_after],
        overlay_witness_complete=False, no_complete_overlay_closed=True,
        not_run=['retirement', 'L2', 'seed25', 'A2/A3/A4 regressions'])
    return receipt


def error_record(error, phase):
    record = dict(label=str(error)[:2000], boundary=phase, type=type(error).__name__,
        module=type(error).__module__, traceback=traceback.format_exc()[-8000:],
        cause=repr(error.__cause__)[:2000] if error.__cause__ else None,
        context=repr(error.__context__)[:2000] if error.__context__ else None)
    if isinstance(error, CommandFailure):
        record['command'] = error.record
    elif hasattr(error, 'record'):
        record['command'] = error.record
    raw = canonical(record)
    require(len(raw) <= BUDGETS['first_error_bytes_inclusive'], 'b1_first_error_budget')
    return record


def evidence_read(path, reason):
    try:
        return Path(path).read_bytes()
    except OSError as error:
        raise EvidenceFailure(reason) from error


def finalize(path, record):
    raw = canonical(record) + b'\n'
    # Validate before any PASS file becomes visible at its final path.
    require(raw.endswith(b'\n') and raw.count(b'\n') == 1, 'b1_receipt_single_line')
    json_typed_equal(strict_json(raw), record)
    if record['b1_acceptance'] is True:
        require(record.get('format') == 'v25-b1-l2-receipt', 'b1_non_l2_acceptance_forbidden')
        validate_l2_receipt(record)
        usage = tree_usage(path.parent)
        allocated = ((len(raw) + 4095) // 4096) * 4096
        if usage['logical_bytes'] + 2 * len(raw) > BUDGETS['l2_evidence_bytes_inclusive'] or \
                usage['allocated_bytes'] + 2 * allocated > BUDGETS['l2_evidence_bytes_inclusive']:
            raise ResourceBudget('b1_l2_evidence_budget')
    else:
        require(record.get('format') != 'v25-b1-l2-receipt' or record.get('outcome') != 'pass',
            'b1_l2_pass_without_acceptance')
    temporary = path.with_name('.' + path.name + '.tmp.' + str(os.getpid()))
    reference = None
    try:
        reference = private_write(temporary, raw)
        readback = evidence_read(temporary, 'b1_receipt_writeback')
        if readback != raw or path.exists():
            raise EvidenceFailure('b1_receipt_writeback')
        if record['b1_acceptance'] is True:
            validate_l2_receipt(strict_json(readback))
        try:
            os.link(temporary, path, follow_symlinks=False)
            temporary.unlink()
        except OSError as error:
            raise EvidenceFailure('b1_receipt_rename_failed') from error
    finally:
        if temporary.exists():
            temporary.unlink()
    try:
        readback = evidence_read(path, 'b1_receipt_final_readback')
        if readback != raw:
            raise EvidenceFailure('b1_receipt_final_readback')
        if record['b1_acceptance'] is True:
            validate_l2_receipt(strict_json(readback))
            usage = tree_usage(path.parent)
            if usage['logical_bytes'] > BUDGETS['l2_evidence_bytes_inclusive'] or \
                    usage['allocated_bytes'] > BUDGETS['l2_evidence_bytes_inclusive']:
                raise ResourceBudget('b1_l2_evidence_budget')
    except Exception:
        if path.exists():
            path.unlink()
        raise
    return dict(path=str(path), size=reference['size'], sha256=reference['sha256'])


def parse_l2_seeds(value):
    require_unverified(value == '0,25', 'b1_l2_seed_contract')
    return list(L2_SEEDS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', required=True, choices=('prepare', 'replay', 'controls', 'l2'))
    parser.add_argument('--seed', type=int, choices=L2_SEEDS)
    parser.add_argument('--seeds', help='L2 only; exactly the ordered pair 0,25')
    parser.add_argument('--build-record', type=Path)
    parser.add_argument('--evidence-dir', required=True, type=Path)
    parser.add_argument('--case-id', action='append', default=[],
        help='minimal real-input replay only; omit for the full L1 membership')
    args = parser.parse_args(argv)
    started = time.monotonic()
    evidence = None
    phase = args.phase
    def parent_signal(signum, _frame):
        raise ParentInterrupted('b1_parent_signal:' + signal.Signals(signum).name)
    signal.signal(signal.SIGINT, parent_signal)
    signal.signal(signal.SIGTERM, parent_signal)
    try:
        require(not args.case_id or phase == 'replay', 'b1_case_selection_phase')
        require(phase in ('replay', 'controls', 'l2') or args.build_record is None,
            'b1_build_record_argument')
        require(phase not in ('replay', 'controls', 'l2') or args.build_record is not None,
            'b1_build_record_required')
        require(phase != 'prepare' or args.build_record is None, 'b1_prepare_build_record_argument')
        require(phase == 'l2' or args.seeds is None, 'b1_seeds_phase')
        require(phase == 'l2' or args.seed is None or phase == 'replay', 'b1_seed_phase')
        require(phase != 'l2' or args.seed is None, 'b1_l2_single_seed_forbidden')
        l2_seeds = parse_l2_seeds(args.seeds) if phase == 'l2' else None
        evidence = private_dir(args.evidence_dir)
        if phase == 'prepare':
            record = prepare_build(evidence)
        elif phase == 'replay':
            record = replay(evidence, args.build_record,
                0 if args.seed is None else args.seed, args.case_id)
        elif phase == 'controls':
            record = controls(evidence, args.build_record)
        else:
            record = l2_gate(evidence, args.build_record, l2_seeds, started)
        filename = 'build-record.json' if phase == 'prepare' else 'receipt.json'
        reference = finalize(evidence / filename, record)
        summary = dict(outcome=record['outcome'], phase=phase, exit=record['exit_code'],
            b1_acceptance=record['b1_acceptance'],
            seconds=time.monotonic() - started, receipt=str(evidence / filename),
            receipt_sha256=reference['sha256'])
        if phase == 'replay':
            summary.update(counts=record['counts'], duration_s=record['duration_s'],
                scratch_high_water=record['budget_high_water']['scratch'],
                overlay_witness_complete=False)
        elif phase == 'controls':
            summary.update(counts=record['counts'], duration_s=record['duration_s'],
                scratch_high_water=record['budget_high_water']['scratch'],
                native_family_budgets=record['native_family_budgets'],
                codec_native_gap=record['codec_invariance']['native_gap'],
                codec_full_overlay=record['codec_invariance']['full_overlay'],
                helper_observation=record['oq2_helper_observation']['status'],
                overlay_witness_complete=False)
        elif phase == 'l2':
            summary.update(counts=record['counts'], duration_s=record['duration_s'],
                budget_high_water=record['budget_high_water'],
                dual_seed_comparison=record.get('dual_seed_comparison'),
                overlay_witness_complete=record.get('overlay_witness_complete', False))
        print(json.dumps(summary, sort_keys=True))
        return record['exit_code']
    except (Exception, KeyboardInterrupt) as error:
        exit_code, outcome = classify_error(error)
        if evidence is not None:
            filename = 'build-record.json' if phase == 'prepare' else 'receipt.json'
            path = evidence / filename
            if not path.exists():
                failure = dict(format='v25-b1-build-record' if phase == 'prepare' else
                    'v25-b1-l2-receipt' if phase == 'l2' else
                    'v25-b1-controls-receipt' if phase == 'controls' else 'v25-b1-replay-receipt',
                    v=1, layer='L2' if phase == 'l2' else 'E3' if phase == 'controls' else 'L1' if phase == 'replay' else 'prepare', stage='B1', contract='new',
                    identity_variant='manifest', outcome=outcome, exit_code=exit_code,
                    b1_acceptance=False, duration_s=time.monotonic() - started,
                    evidence_dir=str(evidence), first_error=error_record(error, phase),
                    not_run=['controls', 'native', 'mutants', 'retirement', 'L2'])
                try:
                    finalize(path, failure)
                except Exception:
                    pass
        print(json.dumps(dict(outcome=outcome, phase=phase, exit=exit_code,
            b1_acceptance=False, error=type(error).__name__, reason=str(error)[:1000],
            evidence_dir=str(evidence) if evidence else None), sort_keys=True), file=sys.stderr)
        return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
