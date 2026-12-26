"""A2-only Rust differential replay. No PostgreSQL fixture or product runtime.

Expectations come from frozen byte vectors and the unchanged Python oracle;
all actual codec/type results come from pump's gate-only integration test.
Registry admission, SQL lifecycle and wire execution remain their owning stages.
"""
from collections import Counter
from dataclasses import asdict, fields
import json
import math
from pathlib import Path
import random
import struct
import sys

from v24.host.canonical import CanonicalError, compact_json, strict_loads, pg_jsonb_text
from v24.host.journal import canonical_json
from v24.host.worker import RoundStats
from v25.harness.common import ContractError, Unverified, canonical, sha256, private_file_excl
from v25.harness.m1_a1_identity import require
from v25.vectors.generate_m1 import numeric_document, seed_profile, semantic_view
from v25.harness.m1_pgnum_reference import exact_text, parse_source
from v25.harness.m1_a2_identity import python_input_identity

ROOT = Path(__file__).resolve().parents[2]
V5 = ROOT / 'v25/vectors/v5'
V6 = ROOT / 'v25/vectors/v6'
REGISTRY_IDS = tuple(f'APPROVAL-{i:02}-{origin}-{approval}' for i in range(8) for origin in ('O','R') for approval in ('H','P'))
REGISTRY_SHA256 = '295130bf56fb47e6ae4437560ceb6bce652510ee1f3970f7eaea4037c18126bc'


def registry_document(document):
    ids = [row['id'] for row in document['cases']]
    require(len(ids) == len(set(ids)), 'a2_registry_duplicate')
    require(set(ids) == set(REGISTRY_IDS), 'a2_registry_ids')
    require(sha256(canonical(document) + b'\n') == REGISTRY_SHA256, 'a2_registry_bytes')
    return document['cases']


def registry_codec_cases(cases, document):
    for row in registry_document(document):
        raw = bytes.fromhex(row['A_hex'])
        for codec, target in (('helper','H_hex'),('pg-python','N_hex')):
            cases.add(row['id']+':'+codec,codec,raw,expected=bytes.fromhex(row[target]),family='APPROVAL-CODEC-BYTES')
        cases.add(row['id']+':PIN','pg',bytes.fromhex(row['P_hex']),expected=bytes.fromhex(row['P_hex']),family='APPROVAL-CODEC-BYTES')
    registry_projections(cases)


def registry_projections(cases):
    actual = [r['id'] for r in cases.coverage if r['family'] == 'APPROVAL-CODEC-BYTES']
    expected = {case_id + ':' + projection for case_id in REGISTRY_IDS for projection in ('helper','pg-python','PIN')}
    require(len(actual) == len(set(actual)) and set(actual) == expected, 'a2_registry_projection_set')


def pg_rejection(raw):
    try:
        exact_text(raw)
    except UnicodeDecodeError:
        return 'invalid_utf8'
    except ContractError as error:
        return {'pgnum_exponent_bound':'numeric_out_of_range', 'pgnum_expansion_bound':'numeric_out_of_range',
            'pgnum_pg_nul':'pg_nul', 'pgnum_pg_unicode':'lone_surrogate'}.get(str(error), 'invalid_json')
    except (ValueError, IndexError):
        return 'invalid_json'
    raise ContractError('a2_pg_expected_rejection')


def snapshot_expectation(wire, span):
    raw = wire[span[0]:span[1]]
    parsed = parse_source(raw)
    text = raw.decode('utf-8')
    numbers = []
    for node, local in zip(parsed.nodes, parsed.spans):
        if node[0] == 'number':
            start, end = (len(text[:pos].encode()) for pos in local)
            numbers.append(dict(token_hex=node[1].encode().hex(), local_span=[start,end], wire_span=[span[0]+start,span[0]+end]))
    return dict(source_hex=raw.hex(), slice_hex=raw.hex(), wire_hex=wire.hex(), numbers=numbers)


def restore(value):
    """Restore the original generator's explicit non-JSON scalar markers."""
    if isinstance(value, dict):
        if set(value) == {'$nonfinite'}:
            return {'nan': float('nan'), '+inf': float('inf'), '-inf': -float('inf')}[value['$nonfinite']]
        if set(value) == {'$codepoints'}:
            return ''.join(chr(c) for c in value['$codepoints'])
        return {key: restore(item) for key, item in value.items()}
    if isinstance(value, list):
        return [restore(item) for item in value]
    return value


def source(value):
    # ASCII escapes preserve intentionally lone surrogate oracle inputs.
    return json.dumps(restore(value), ensure_ascii=True, separators=(',', ':')).encode()


class HelperResourceFailure(Unverified):
    """No stable H bytes or data rejection exists for this observation."""


class OracleFailure(Exception):
    def __init__(self, reason, failure=None):
        super().__init__(reason)
        self.reason = reason
        self.failure = failure


def python_failure_reason(phase, error):
    reasons = {
        ('python_decode', 'ValueError'): 'python_integer_limit',
        ('python_decode', 'UnicodeDecodeError'): 'invalid_utf8',
        ('python_decode', 'JSONDecodeError'): 'invalid_json',
        ('python_decode', 'RecursionError'): 'python_recursion_limit',
        ('python_canonical_encode', 'ValueError'): 'non_finite_number',
        ('python_canonical_encode', 'UnicodeEncodeError'): 'lone_surrogate',
        ('python_canonical_encode', 'RecursionError'): 'python_recursion_limit',
    }
    require((phase, error) in reasons, 'a2_python_failure_class')
    return reasons[phase, error]


def oracle(raw, codec, *, int_limit=4300):
    previous = sys.get_int_max_str_digits()
    try:
        sys.set_int_max_str_digits(int_limit)
        strict = codec == 'j' or codec.startswith('strict-')
        try:
            value = strict_loads(raw) if strict else json.loads(raw.decode('utf-8') if codec == 'py-utf8' else raw)
        except CanonicalError as error:
            raise OracleFailure(error.reason) from None
        except (RecursionError, MemoryError) as error:
            if codec.removeprefix('strict-') == 'helper':
                raise HelperResourceFailure('a2_helper_resource_failure:python_decode:' + type(error).__name__) from error
            if isinstance(error, MemoryError):
                raise Unverified('a2_python_memory_failure') from error
            raise OracleFailure('python_recursion_limit', dict(failure_phase='python_decode', error=type(error).__name__)) from None
        except (ValueError, UnicodeError) as error:
            phase = 'python_decode'
            name = type(error).__name__
            reason = python_failure_reason(phase, name)
            raise OracleFailure(reason, None if strict else dict(failure_phase=phase, error=name)) from None
        if codec.startswith('strict-'):
            codec = codec[7:]
        try:
            if codec == 'j':
                encoded = compact_json(value)
            elif codec == 'helper':
                encoded = pg_jsonb_text(value).encode('utf-8')
            else:
                encoded = canonical_json(value).encode('utf-8')
        except CanonicalError as error:
            raise OracleFailure(error.reason) from None
        except (RecursionError, MemoryError) as error:
            if codec == 'helper':
                raise HelperResourceFailure('a2_helper_resource_failure:helper_utf8_encode:' + type(error).__name__) from error
            if isinstance(error, MemoryError):
                raise Unverified('a2_python_memory_failure') from error
            raise OracleFailure('python_recursion_limit', dict(failure_phase='python_canonical_encode', error=type(error).__name__)) from None
        except (ValueError, UnicodeError) as error:
            phase = 'python_canonical_encode'
            name = type(error).__name__
            raise OracleFailure(python_failure_reason(phase, name), dict(failure_phase=phase, error=name)) from None
        return encoded
    finally:
        sys.set_int_max_str_digits(previous)


class Cases:
    def __init__(self):
        self.requests = []
        self.expected = {}
        self.coverage = []

    def add(self, case_id, codec, raw=None, *, expected=None, reason=None, error=False,
            sqlstate=None, family=None, negative=False, negative_actual=None, expected_span=None, failure=None, snapshot=None, **arguments):
        require(case_id not in self.expected, 'a2_duplicate_case')
        if codec == 'stats' and 'left' in arguments:
            arguments['left_hex'] = canonical_json(arguments.pop('left')).encode().hex()
            arguments['right_hex'] = canonical_json(arguments.pop('right')).encode().hex()
        request = dict(id=case_id, codec=codec, **arguments)
        if raw is not None:
            request['hex'] = raw.hex()
        target = dict(negative=negative)
        if negative:
            require(isinstance(negative_actual, bytes), 'a2_negative_actual_required')
            target['negative_actual_hex'] = negative_actual.hex()
        if failure is not None:
            target['python_failure'] = failure
        if snapshot is not None:
            target.update(snapshot)
        if expected_span is not None:
            target['span'] = expected_span
        if expected is not None:
            target['hex'] = expected.hex()
        if reason is not None:
            target['reason'] = reason
        if sqlstate is not None:
            target['sqlstate'] = sqlstate
        require(not error, 'a2_unclassified_failure')
        require(any(k in target for k in ('hex', 'reason', 'sqlstate', 'error')) or 'expected_value' in arguments,
                'a2_missing_expectation')
        if 'expected_value' in arguments:
            value = request.pop('expected_value')
            if codec == 'stats': target['hex'] = canonical_json(value).encode().hex()
            else: target['value'] = value
        self.requests.append(request)
        self.expected[case_id] = target
        self.coverage.append(dict(id=case_id, family=family or codec, codec=codec,
            source_sha256=sha256(raw) if raw is not None else sha256(canonical(request)),
            expectation_sha256=sha256(canonical(target))))

    def differential(self, case_id, codec, raw, *, family=None, **options):
        if codec in ('helper', 'strict-helper'):
            # Bind generated H expectations in the frozen standalone primary
            # context, never in this caller's variable Python stack.
            self.add(case_id, codec, raw, expected=b'', family=family, **options)
            self.expected[case_id] = dict(negative=False, helper_pending=True)
            self.coverage[-1]['expectation_sha256'] = sha256(canonical(self.expected[case_id]))
            return
        try:
            expected = oracle(raw, codec, int_limit=options.get('int_limit', 4300))
        except OracleFailure as error:
            self.add(case_id, codec, raw, reason=error.reason, failure=error.failure, family=family, **options)
        else:
            self.add(case_id, codec, raw, expected=expected, family=family, **options)


def v5_cases(cases):
    index_raw = (V5 / 'index.json').read_bytes()
    require(len(index_raw) == 3718 and sha256(index_raw) == 'ec8c1588797a7e998ee3ff3eaf0bf9eb27cd772764262b6fd71b32bcacd8942f', 'a2_v5_index')
    index = json.loads(index_raw)
    expected_paths = {row['path'] for row in index['files']}
    require(len(expected_paths) == 30 and {p.relative_to(V5).as_posix() for p in V5.rglob('*') if p.is_file()} == expected_paths | {'index.json'}, 'a2_v5_paths')
    audit = []
    for row in index['files']:
        raw = (V5 / row['path']).read_bytes()
        require(len(raw) == row['size'] and sha256(raw) == row['sha256'], 'a2_v5_payload_integrity')
        document = None if row['path'].endswith('.jsonl') else json.loads(raw)
        applicable = []
        # Every frozen expected byte input whose operation is this stage's
        # serializer is checked against the original expected bytes. Render,
        # provider projection and wire framing operations stay in B/C.
        if row['path'] == 'canonical/corpus.json':
            mapping = {c['original_case_id']: c for c in next(e for e in json.loads((V6 / 'v5-applicability.json').read_bytes())['entries'] if e['path'] == row['path'])['cases']}
            for c in document['cases']:
                raw_input = c['input'].encode() if c['source'] == 'raw_literal' else source(c['input'])
                codec = ('j' if c['id'].startswith('j.') else 'pg' if c['id'].startswith(('pg.', 'pg_jsonb.')) else 'py')
                if c['source'] == 'raw_literal':
                    codec = 'j' if codec == 'j' else 'strict-' + codec
                expected = c['expected']
                for replacement in mapping[c['id']]['replacements']:
                    require(replacement['pointer'].endswith('/expected'), 'a2_v5_replacement_pointer')
                    expected = json.loads(bytes.fromhex(replacement['target_value_hex']))
                case_id = 'V5:' + c['id']
                if 'hex' in expected:
                    cases.add(case_id, codec, raw_input, expected=bytes.fromhex(expected['hex']), family='V5-CANON')
                else:
                    if codec == 'pg':
                        cases.add(case_id, codec, raw_input, reason=pg_rejection(raw_input), family='V5-CANON')
                    else:
                        try: oracle(raw_input, codec)
                        except OracleFailure as failure:
                            cases.add(case_id, codec, raw_input, reason=failure.reason, failure=failure.failure, family='V5-CANON')
                        else: raise ContractError('a2_v5_expected_rejection')
                applicable.append(case_id)
            for c in document['legacy']:
                if c['kind'] == 'byte':
                    cases.add('V5:' + c['id'], 'pg', source(c['input']), expected=bytes.fromhex(c['expected_hex']), family='V5-CANON')
                    applicable.append('V5:' + c['id'])
                else:
                    require('expected_hex' not in c, 'a2_unclassified_byte_case')
        elif row['path'] == 'canonical/pg_jsonb_pairs.json':
            for c in document['cases']:
                cases.add('V5:' + c['id'], 'pg', source(c['input']), expected=bytes.fromhex(c['expected']['hex']), family='V5-PG')
                cases.add('V5:helper:' + c['id'], 'helper', source(c['input']), expected=c['expected']['helper_text'].encode(), family='V5-HELPER')
                applicable.extend(['V5:' + c['id'], 'V5:helper:' + c['id']])
        elif row['path'] in ('registry/manifest_adapter.json', 'renderers/contracts.json'):
            todo = [document]
            while todo:
                node = todo.pop()
                if isinstance(node, dict):
                    if 'expected_hex' in node and node.get('domain') in ('manifest_bytes', 'adapter_declaration', 'renderer_manifest'):
                        cases.add('V5:' + node['id'], 'j', source(node['input']), expected=bytes.fromhex(node['expected_hex']), family='V5-BYTE')
                        applicable.append('V5:' + node['id'])
                    todo.extend(node.values())
                elif isinstance(node, list):
                    todo.extend(node)
        elif row['path'] == 'journal/records.json':
            for c in document['cases']:
                if isinstance(c['input'], dict) and 'hex' in c['expected']:
                    cases.add('V5:bytes:' + c['id'], 'py', source(c['input']), expected=bytes.fromhex(c['expected']['hex']).removesuffix(b'\n'), family='V5-JOURNAL-BYTES')
                    applicable.append('V5:bytes:' + c['id'])
        elif row['path'] == 'stats/fair.json':
            single = json.loads((V5 / 'stats/single.json').read_bytes())
            fair = document['expected']
            merged = dict(single['expected']['merged'], pending_work=fair['pending_work'], stop_reason=fair['stop_reason'])
            cases.add('V5:STATS-FAIR', 'stats', expected_value=dict(merged=merged, progress=str(fair['progress'])), **single['input'], family='STATS-20')
            applicable.append('V5:STATS-FAIR')
        elif row['path'] == 'stats/single.json':
            c = document
            cases.add('V5:STATS-20', 'stats', expected_value=dict(merged=c['expected']['merged'], progress=str(c['expected']['progress'])), **c['input'], family='STATS-20')
            applicable.append('V5:STATS-20')
        audit.append(dict(**row, a2_case_ids=applicable,
            responsibility='Rust byte/type differential' if applicable else 'integrity bound; business behavior belongs to A3/A4/B/C/G'))
    return dict(index=dict(size=len(index_raw), sha256=sha256(index_raw)), payloads=audit)


def numeric_cases(cases):
    document = json.loads((V6 / 'canonical/pg_numeric.json').read_bytes())
    # Validates source/artifact/schema/exact case set, all patterns and both
    # frozen oracles. This is input validation, never the product verdict.
    numeric_document(document)
    require(len(document['cases']) == 24672, 'a2_pgnum_count')
    profiles = [seed_profile(seed) for seed in (0, 1, 25)]
    require(document['seed_profiles'] == profiles, 'a2_seed_patterns')
    for c in document['cases']:
        raw = bytes.fromhex(c['source']['hex'])
        pg = c['pg']
        # Source domains are independently applicable even when PG rejects.
        cases.differential(c['id'] + ':PY-SOURCE', 'py', raw, family='CODEC-ISOLATION')
        if c['id'].startswith('SOURCE-depth-'):
            # strict_loads' recursive visit is not a J contract depth bound.
            cases.add(c['id'] + ':J', 'j', raw, expected=raw, family='CODEC-ISOLATION')
        else:
            cases.differential(c['id'] + ':J', 'j', raw, family='CODEC-ISOLATION')
        if pg['status'] == 'rejected':
            cases.add(c['id'] + ':PG', 'pg', raw, reason=pg_rejection(raw), sqlstate=pg['sqlstate'], family='PGNUM-EXACT')
            continue
        expected = bytes.fromhex(pg['text_hex'])
        cases.add(c['id'] + ':PG', 'pg', raw, expected=expected, family='PGNUM-EXACT')
        cases.add(c['id'] + ':SNAPSHOT', 'snapshot', bytes.fromhex(pg['wrapped_wire_hex']), expected=expected,
            expected_span=pg['descriptor_span'], snapshot=snapshot_expectation(bytes.fromhex(pg['wrapped_wire_hex']), pg['descriptor_span']), family='SOURCE-CHAIN')
        view = c['python_view']
        if view['status'] == 'accepted':
            cases.add(c['id'] + ':VIEW', 'view', expected, expected=bytes.fromhex(view['canonical_hex']), family='PYTHON-READER-VIEW')
        else:
            reason = python_failure_reason(view['failure_phase'], view['error'])
            cases.add(c['id'] + ':VIEW', 'view', expected, reason=reason,
                failure=dict(failure_phase=view['failure_phase'], error=view['error']), family='PYTHON-READER-VIEW')
    for profile in profiles:
        for i, bits in enumerate(profile['patterns']):
            value = struct.unpack('>d', bytes.fromhex(bits))[0]
            cases.add(f'FLOAT-{profile["seed"]}-{i:04}', 'float', bits=bits,
                expected=repr(value).encode(), family='BINARY64-REPR')
    registry = json.loads((V6 / 'registry/pg_numeric_identity.json').read_bytes())
    registry_codec_cases(cases, registry)
    return dict(pgnum_ids=[c['id'] for c in document['cases']], seed_profiles=profiles,
        registry_codec_ids=[c['id'] for c in registry['cases']], registry_admission='B3, not A2',
        sql_lifecycle='A4, not A2', reader_depth_policy='a2_python_profile.json, product default for every Python path')


def python_profile(cases):
    import _json
    python_input_identity()
    profile = json.loads((ROOT / 'v25/gate/a2_python_profile.json').read_bytes())
    require(profile['version'] == sys.version and profile['implementation'] == sys.implementation.name,
            'a2_python_interpreter_profile')
    require(profile['sys_recursion_limit'] == sys.getrecursionlimit() and
            profile['int_max_str_digits'] == sys.get_int_max_str_digits() and
            profile['json_accelerator_origin'] == _json.__spec__.origin, 'a2_python_runtime_profile')
    observation_raw = (ROOT / profile['observations']).read_bytes()
    require(len(observation_raw) == profile['observations_size'] and sha256(observation_raw) == profile['observations_sha256'], 'a2_python_depth_evidence')
    for row in profile['provenance']:
        raw = Path(row['path']).read_bytes()
        require(len(raw) == row['size'] and sha256(raw) == row['sha256'], 'a2_python_provenance')
    budget = profile['scanner_budget']
    require({key:budget[key] for key in ('available_container_units','container_entry','value_failure','integer_limit_failure','json_decode_error_construction')} ==
        dict(available_container_units=9997,container_entry=1,value_failure=1,integer_limit_failure=1,json_decode_error_construction=4), 'a2_python_scanner_budget')
    for name in ('observations','disassembly'):
        raw = (ROOT/budget[name]).read_bytes()
        require(len(raw)==budget[name+'_size'] and sha256(raw)==budget[name+'_sha256'], 'a2_python_scanner_evidence')
    limit = profile['max_container_depth']
    require(limit == 9997 and profile['c_recursion_limit'] == 10000, 'a2_python_depth_profile')
    cases.add('PYTHON-DEFAULT-POLICY', 'policy', expected_value=dict(int_limit=4300, depth_limit=limit), family='PYTHON-READER-PROFILE')
    observations = []
    for shape in profile['boundary_shapes']:
        for depth in range(limit - 2, limit + 4):
            raw = b'[' * depth + b'1' + b']' * depth if shape == 'array' else b'{"a":' * depth + b'1' + b'}' * depth
            view = semantic_view(raw)
            accepted = view['status'] == 'accepted'
            require(accepted == (depth <= limit), 'a2_python_depth_observation')
            if not accepted:
                require(view['failure_phase'] == 'python_decode' and view['error'] == 'RecursionError', 'a2_python_depth_phase')
            observations.append(dict(shape=shape, depth=depth, status=view['status'], phase=view['failure_phase'], error=view['error']))
            for codec in ('py', 'view'):
                kwargs = {'expected': bytes.fromhex(view['canonical_hex'])} if accepted else {'reason': 'python_recursion_limit', 'failure': dict(failure_phase=view['failure_phase'], error=view['error'])}
                cases.add(f'PY-DEPTH-{shape}-{depth}-{codec}', codec, raw, family='PYTHON-READER-PROFILE', **kwargs)
    return dict(profile=profile, boundary_observations=observations)


def boundaries(cases):
    mixed = [
        ('1.0', 'non_integer_number'), ('NaN', 'non_json_constant'), ('-0', 'negative_zero'),
        ('9007199254740992', 'unsafe_integer'), ('"\\ud800"', 'duplicate_key'), ('{"b":1.0}', 'non_integer_number'),
    ]
    for i, (value, reason) in enumerate(mixed):
        raw = ('{"a":0,"a":' + value + '}').encode()
        try:
            strict_loads(raw)
        except Exception as error:
            require(getattr(error, 'reason', None) == reason, 'a2_j_oracle_order')
        else:
            raise ContractError('a2_j_oracle_must_reject')
        cases.add(f'J-MIXED-{i}', 'j', raw, reason=reason, family='J-ERROR-ORDER')
    for raw in [b'NaN', b'Infinity', b'-Infinity', b'1.0', b'1e0', b'-0', b'9007199254740992', b'-9007199254740992',
                b'{"a":1,"a":2}', b'"\\ud800"', b'"\\udc00"', b'{"\\ud800":1}', b'"\xff"', b'01', b'[1,]', b'{"a":1,}']:
        cases.differential('J-NEG-' + raw.hex(), 'j', raw, family='CANON-J')
    for i, raw in enumerate([b'{"a":0,"a":1.0}', b'{"a":NaN,"a":1}', b'"\\u0000"', b'"\\ud800\\udc00"',
                              b'1e-5', b'1e16', b'-0.0', b'1e9999', b'1e-9999']):
        cases.differential(f'PY-LEGACY-{i}', 'py', raw, family='CANON-PY')
    for depth in (0, 1, 16, 17, 127, 128, 129, 512, 1000, 10000, 50000):
        raw = b'[' * depth + b'1' + b']' * depth
        cases.add(f'J-DEPTH-{depth}', 'j', raw, expected=raw, family='DEPTH-ALL-PATHS')
        cases.add(f'PG-DEPTH-{depth}', 'pg', raw, expected=raw, family='DEPTH-ALL-PATHS')
        object_raw = b'{"a":' * depth + b'1' + b'}' * depth
        cases.add(f'J-OBJECT-DEPTH-{depth}', 'j', object_raw, expected=object_raw, family='DEPTH-ALL-PATHS')
    for limit in (0, 640, 4300, 5000):
        for digits in sorted({639, 640, 641, 4299, 4300, 4301, 4999, 5000, 5001}):
            for sign in (b'', b'-'):
                raw = sign + b'7' * digits
                cases.differential(f'PY-INT-{limit}-{digits}-{len(sign)}', 'py', raw, int_limit=limit, family='PYTHON-INTEGER-PROFILE')
                cases.add(f'PG-INT-{limit}-{digits}-{len(sign)}', 'pg', raw, expected=raw, family='CODEC-ISOLATION')
    envelope = b'{"items":[{"descriptor":1}]}'
    for i, (wire, reason) in enumerate([
        (b'', 'jsonb_wire_version'), (b'\x00'+envelope, 'jsonb_wire_version'), (b'\x02'+envelope, 'jsonb_wire_version'),
        (b'\x01', 'invalid_json'), (b'\x01'+envelope[:-1], 'invalid_json'),
        (b'\x01{"items":[]}', 'source_path_missing'), (b'\x01{"items":[{}]}', 'source_path_missing'),
        (b'\x01{"items":0}', 'source_path_type')]):
        cases.add(f'SNAPSHOT-NEG-{i}', 'snapshot', wire, reason=reason, family='SOURCE-NEGATIVE')
    # Misdirected domain calls actually run Rust, then must be caught by the
    # same byte comparator as a product regression (not a reference PASS).
    for name, codec, raw, expected, negative_actual in [
        ('scale', 'py', b'1.2300', b'1.2300', b'1.23'),
        ('precision', 'py', b'0.123456789012345678901', b'0.123456789012345678901', b'0.12345678901234568'),
        ('category', 'pg', b'1e16', b'1e+16', b'10000000000000000'),
        ('negative-zero', 'helper', b'-0.0', b'0.0', b'-0.0'),
    ]:
        cases.add('DETECTOR-' + name, codec, raw, expected=expected, negative=True,
            negative_actual=negative_actual, family='DETECTOR-NEGATIVE')
    require([f.name for f in fields(RoundStats)] == list(asdict(RoundStats())), 'a2_stats_oracle_fields')
    rng = random.Random(25)
    for i in range(64):
        pair = []
        for side in range(2):
            value = asdict(RoundStats())
            for key, item in value.items():
                if type(item) is int:
                    value[key] = rng.randrange(-10**80, 10**80)
            value.update(idle=bool(side), recovery_has_more=bool(side), pending_work=bool(side),
                manual_debt_ids=({'雪', 'a', 'é', '\U00010000', '\ue000'} if i % 2 == 0 and side == 0 else {'right'} if side else {'left'}),
                last_reply={'value': -0.0 if side else 1.0} if i % 3 != side else None,
                stop_reason='left' if side == 0 else 'right')
            pair.append(RoundStats(**value))
        left, right = pair
        request_pair = [dict(asdict(s), manual_debt_ids=sorted(s.manual_debt_ids)) for s in pair]
        left.merge(right)
        expected = dict(asdict(left), manual_debt_ids=sorted(left.manual_debt_ids))
        cases.add(f'STATS-{i:02}', 'stats', left=request_pair[0], right=request_pair[1],
            expected_value=dict(merged=expected, progress=str(left.progress)), family='STATS-20')
    for i, (left, right) in enumerate([
        ({'attempt': 10**100, 'fence': 10**99, 'owner': '原owner'}, {'attempt': 10**100, 'fence': 10**99, 'owner': '原owner'}),
        ({'attempt': 2, 'fence': 1, 'owner': 'a'}, {'attempt': 2, 'fence': 2, 'owner': 'a'}),
        ({'attempt': 2, 'fence': 1, 'owner': 'a'}, {'attempt': 2, 'fence': 1, 'owner': 'b'}),
    ]):
        cases.add(f'TOKEN-{i}', 'token', left=left, right=right, expected_value=dict(equal=left == right, token=left), family='CLAIM-TOKEN')
    for i, token in enumerate([{'attempt': True, 'fence': 1, 'owner': 'a'}, {'attempt': 1.0, 'fence': 1, 'owner': 'a'},
        {'attempt': 1, 'fence': 2, 'owner': 'a'}, {'attempt': 0, 'fence': 0, 'owner': 'a'}, {'attempt': 1, 'fence': 1, 'owner': ''}]):
        cases.add(f'TOKEN-NEG-{i}', 'token', left=token, right=token, reason='invalid_claim_token', family='CLAIM-TOKEN')


def review_boundaries(cases, *, all_powers=True):
    # The full family always consumes every finite power of two, both adjacent
    # ULPs and both signs; the small source/probe entry explicitly names its
    # bounded subset and never claims the complete family verdict.
    patterns = set()
    exponents = range(-1074, 1024) if all_powers else (-1074, -1022, -25, -24, 0, 50, 1023)
    for exponent in exponents:
        bits = int.from_bytes(struct.pack('>d', math.ldexp(1.0, exponent)), 'big')
        for adjacent in (bits-1,bits,bits+1):
            for sign in (0,1 << 63): patterns.add(adjacent | sign)
    patterns.update((0x3e70000000000000,0x3e60000000000000,0x4310000000000001,0xbe70000000000000,0xbe60000000000000,0xc310000000000001))
    for bits in sorted(patterns):
        value = struct.unpack('>d', bits.to_bytes(8,'big'))[0]
        require(math.isfinite(value), 'a2_power_finite')
        cases.add(f'POWER-{bits:016x}', 'float', bits=f'{bits:016x}', expected=repr(value).encode(), family='BINARY64-POWERS')
        for shape, raw in (('scalar',repr(value).encode()),('nested',b'{"n":['+repr(value).encode()+b']}')):
            for codec in ('py','helper'):
                cases.differential(f'POWER-{bits:016x}-{shape}-{codec}',codec,raw,family='BINARY64-POWERS')
            transmitted = oracle(raw,'py')
            cases.add(f'POWER-{bits:016x}-{shape}-transmission','pg-python',raw,expected=exact_text(transmitted),family='BINARY64-POWERS')
    integer = b'7' * 4301
    priority = [b'['+integer+b',]', integer+b'e', integer+b'.', b'['+integer+b'e,0]',
        b'['*9998, b'['*9998+integer+b']'*9998,
        b'['+integer+b','+b'['*9998+b'0'+b']'*9998+b']']
    for i,raw in enumerate(priority): cases.differential(f'PY-FIRST-{i}','py',raw,family='PYTHON-FIRST-ERROR')
    for raw in (b'9007199254740992e',b'9007199254740992.',b'1.0e',b'1.0E+',b'01',b'1 2',b'true false',b'{} []',b'[]x'):
        for codec in ('py','j'): cases.differential('PREFIX-'+codec+'-'+raw.hex(),codec,raw,family='TOKEN-PREFIX')
    surrogate = bytes.fromhex('eda080')
    samples = [b'"'+surrogate+b'"',b'{"'+surrogate+b'":1}',b'"\\'+surrogate+b'"',b'"\\\\'+surrogate+b'"',
        b'"\\u00'+surrogate+b'"',surrogate,b'['+integer+b',"'+surrogate+b'"]',
        b'['+integer+b',"\\'+surrogate+b'"]',b'"'+surrogate+bytes.fromhex('edb080')+b'"']
    for value in ('1','{"x":"雪"}'):
        for encoding in ('utf-8-sig','utf-16','utf-16-le','utf-16-be','utf-32','utf-32-le','utf-32-be'):
            samples.append(value.encode(encoding))
    samples.extend([b'"\xff"',b'\xff\xfe0',b'\x00\x00\xfe\xff\x00\x11\x00\x00'])
    for i,raw in enumerate(samples):
        for codec in ('py','py-utf8','j'): cases.differential(f'BYTES-{i}-{codec}',codec,raw,family='PYTHON-BYTES-DOMAINS')
    for i,raw in enumerate([b'["\\ud800",Infinity]',b'[Infinity,"\\ud800"]', b'{"\\ud800":1,"\\uffff":Infinity}',
            b'{"a":"\\ud800","b":Infinity}', b'{"a":Infinity,"\\ud800":1}']):
        for codec in ('py','helper'): cases.differential(f'ENCODE-ORDER-{i}-{codec}',codec,raw,family='PYTHON-ENCODE-ORDER')
    wire = b'\x01' + '{"items":[{"descriptor": { "n":1.00e2,"s":"雪","m":-0.00 }}]}'.encode()
    # The wire is intentionally noncanonical: source/token proof must survive
    # even though exact.canonical_bytes normalizes its numeric representation.
    start = wire.index(b'{ "n"')
    end = wire.index(b' }', start)+2
    span = [start,end]
    cases.add('SNAPSHOT-LEXICAL','snapshot',wire,expected=exact_text(wire[start:end]),expected_span=span,
        snapshot=snapshot_expectation(wire,span),family='SOURCE-LEXICAL')
    defaults = dict(asdict(RoundStats()), manual_debt_ids=[])
    right = canonical_json(defaults).encode()
    for depth in (127,128,129,130,9994,9995,9996,9997):
        reply = b'{"x":'+b'['*depth+b'0'+b']'*depth+b'}'
        left = right.replace(b'"last_reply":null', b'"last_reply":'+reply)
        if depth <= 9996:
            expected = b'{"merged":'+left+b',"progress":"0"}'
            cases.add(f'STATS-DEPTH-{depth}','stats',left_hex=left.hex(),right_hex=right.hex(),expected=expected,family='STATS-DEEP-BYTES')
        else:
            cases.add(f'STATS-DEPTH-{depth}','stats',left_hex=left.hex(),right_hex=right.hex(),reason='stats_reply',family='STATS-DEEP-BYTES')
    for i,limit in enumerate((True,False,'4300',4300.0,None,-1,1,639,2**100)):
        cases.add(f'POLICY-INVALID-{i}','policy-check',int_limit=limit,reason='invalid_python_integer_policy',family='POLICY-FAIL-CLOSED')
    return dict(power_patterns=len(patterns),all_powers=all_powers)


def reader_budget_specs():
    """Independent operational boundary matrix, not outcome-selected caps."""
    for shape in ('array','object','mixed'):
        for depth in range(9988,10000):
            prefix = b'[' if shape=='array' else b'{"a":' if shape=='object' else b'[{"a":'
            count = depth if shape!='mixed' else depth//2
            extra = b'['*(depth%2) if shape=='mixed' else b''
            suffix = b']'*depth if shape=='array' else b'}'*depth if shape=='object' else b']'*(depth%2)+b'}]'*(depth//2)
            tails = [('eof',b''),('whitespace',b' '),('invalid-value',b'x'),('literal-prefix',b't'),
                ('delimiter',b'1'),('number-prefix',b'1e'),('string',b'"'),('escape',b'"\\q"'),
                ('unicode-escape',b'"\\u00x0"'),('integer-limit',b'7'*4301),('comma',b'1,'),
                ('next-container',b'['),('valid',b'1'+suffix),('trailing',b'1'+suffix+b'x')]
            for name,tail in tails:
                yield dict(id=f'READER-BUDGET-{shape}-{depth}-{name}',codec='py',
                    prefix_hex=prefix.hex(),repeat=count,tail_hex=(extra+tail).hex())


def reader_budget_cases(cases):
    for specification in reader_budget_specs():
        raw = bytes.fromhex(specification['prefix_hex'])*specification['repeat']+bytes.fromhex(specification['tail_hex'])
        cases.differential(specification['id'],'py',raw,family='PYTHON-SCANNER-BUDGET')


def matches(target, output, request):
    if 'value' in target:
        return canonical_json(output) == canonical_json(target['value'])
    if 'hex' in target:
        return 'reason' not in output and all(output.get(key) == target[key] for key in ('hex','span','source_hex','slice_hex','wire_hex','numbers') if key in target)
    if 'reason' in target:
        return (output.get('reason') == target['reason'] and output.get('class') == 'data' and 'hex' not in output
            and all(output.get(key) == value for key, value in target.get('python_failure', {}).items())
            and ('sqlstate' not in target or (output.get('sqlstate') == target['sqlstate'] and output.get('class') == 'data')))
    return False


def compare(cases, response):
    expected = cases.expected
    requests = {r['id']: r for r in cases.requests}
    seen = set()
    mismatches = []
    with response.open() as stream:
        for line in stream:
            row = json.loads(line)
            case_id = row['id']
            require(case_id in expected, 'a2_response_unknown')
            require(case_id not in seen, 'a2_response_duplicate')
            seen.add(case_id)
            passed = matches(expected[case_id], row['output'], requests[case_id])
            target = expected[case_id]
            valid = (not passed and row['output'].get('hex') == target['negative_actual_hex'] and 'reason' not in row['output']) if target['negative'] else passed
            if not valid:
                mismatches.append(dict(id=case_id, actual=row['output'], expected=target))
    require(seen == set(expected), 'a2_response_missing')
    return mismatches


def prepare(store):
    cases = Cases()
    v5 = v5_cases(cases)
    numeric = numeric_cases(cases)
    profile = python_profile(cases)
    boundaries(cases)
    review_boundaries(cases)
    reader_budget_cases(cases)
    from v25.harness.m1_a2_helper import bind_required
    helper = bind_required(cases, store)
    require(not any(t.get('helper_pending') for t in cases.expected.values()), 'a2_helper_unbound')
    request = store.path / 'requests.jsonl'
    private_file_excl(request, b''.join(canonical(row) + b'\n' for row in cases.requests))
    store.write('case-set.json', dict(cases=cases.coverage, count=len(cases.coverage),
        family_counts=dict(Counter(r['family'] for r in cases.coverage)), v5=v5, numeric=numeric, python_profile=profile, helper_profile=helper))
    store.write('expectation-identity.json', dict(count=len(cases.expected), sha256=sha256(canonical(cases.expected)),
        reconstruction='m1_a2_contracts.prepare: frozen byte vectors plus unchanged Python oracle'))
    return cases, request
