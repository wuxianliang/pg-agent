#!/usr/bin/env python3
"""G9-1 W01–W04: real resolver and disposable PostgreSQL admission, never execution.

No offline-only success mode. G9_E_BUNDLE selects the *test fixtures*, not a
resolver or trust root. All inputs are checked against the independent G9-0 pin.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import ExitStack, closing
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from v29 import migrations as db  # noqa: E402
from v29.wasm.pgagent_wasm import admission as old  # noqa: E402

W = ROOT / 'v29/wasm/pgagent_wasm'
SCRATCH = ROOT / 'v29/.scratch'
BUNDLE = '5190d5616b69814582d0fba50ffef3397ac1e1ef81ec513fe748aaf95a24d47f'
WIT = '2d19b45e9cd2b5c573d8d0875fafec8605b5a0bf6bff1562de2d321493884246'
ASYNC = 'pgagent:fiber-async@1.0.0#fiber'
PROFILE = 'v29-wasm-async-admission-profile-v1'
OLD_PINS = {
    'runtime_manifest.json': '5cb197c2f40ca1968bd4b9bef4bd9a52d0a111734c282fe7fdc46180a73c01ba',
    'host_runtime_manifest.json': '47af2626445c7c383b8b54cf50f040bbd041774d770a7ee5be7fc1a6755a1871',
    'resolver_manifest.json': '5a5a709ab2cafb46441f27ad6eec136bb99bf6491aadf6369766cef52798170a',
    'pgagent_wasm.control': 'c54dd46414f43c40d24650aa80eb522ae4fb29967e16f9dc7128abd723dc35eb',
    'contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit': '03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90',
    'contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit': '8729f53b0fe657cfc93f653d069d34b52d88bdb77ea05e0c37c30ab1b6ef7775',
}
OLD_FIXTURES = {
    'core': ('g6-2-rust', '2e476d4332f2ccdc0c298ec744710e67b247aad487c23b87ea712d639ff8cbf3'),
    'host': ('g71-c17-host', 'd7237a07cee348932d3478422abda715dfd4caaf85b7f330d77c44213946d1a0'),
}


# These are independent pins for raw, undeclared outputs of the two language
# probes. The published admission pin is over the complete declared bytes.
LANGUAGE_FIXTURES = {
    'c17': ('c17/review-v3-query/c17-20261231T154950-8fa99db8ea8a/component.wasm',
            '30143ba94a3857e13fa6a22bd0ea1d9c5fce814790bc7633aaa148c9d4fc85d0'),
    'moonbit': ('moonbit/moonbit-37b6b330d13e4261a7c39c5be0e2240a/compact.component.wasm',
                'bdbdd2cb6de8f753c896bb95ace905cdd86fd42e6076a54bda3039728a5538fb'),
}
DECLARED = {
    'a': '3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973',
    'b': '715efa46c51e469d321332d3a4bfb2d71498faa2e37663e91871b8fc8ac3e9bd',
    'c17': 'bf893856554e3de46e81f2dab41c2ba7f3b5ff91e2dec3057a1a3596a299d9ad',
    'moonbit': '581e9de061d79bdf49349b553754ba3593a9caf9bfb922f82c340f7086598d4d',
}


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()


def require(ok: bool, label: str) -> None:
    if not ok:
        raise AssertionError(label)


def pinned(path: Path, expected: str) -> bytes:
    require(path.is_absolute() and path.resolve(strict=True) == path and path.is_file(), 'input_path')
    raw = path.read_bytes()
    require(sha(raw) == expected, 'input_digest')
    return raw


def fixtures() -> dict[str, bytes]:
    default = SCRATCH / 'g9-0-followup/engine/engine-20261231T234814-f641e250/bundle.json'
    path = Path(os.environ.get('G9_E_BUNDLE', str(default)))
    lock = json.loads(pinned(path, BUNDLE))
    require(lock['schema'] == 'g9-0e-lock-v3' and lock['files']['probe.wit'] == WIT, 'fixture_world')
    require(not path.stat().st_mode & 0o222, 'mutable_fixture_bundle')
    require(lock['resolver_digest'] == json.loads((W / 'runtime_manifest.json').read_bytes())['resolver_digest'],
            'historical_resolver_mismatch')
    data = {}
    for key in ('a', 'b', 'sync', 'wrong-type', 'wrong-world', 'bytes', 'stackful'):
        file = path.parent / (key + '.wasm')
        data[key] = pinned(file, lock['files'][file.name])
        require(not file.stat().st_mode & 0o222, 'mutable_fixture')
    for key, (name, pin) in LANGUAGE_FIXTURES.items():
        data[key] = pinned(SCRATCH / 'g9-0-followup' / name, pin)
    for key, (dirname, pin) in OLD_FIXTURES.items():
        data[key] = pinned(SCRATCH / dirname / 'build/declared.wasm', pin)
    require(len({sha(v) for v in data.values()}) == len(data), 'fixture_alias')
    return data


def frozen() -> None:
    for filename, expected in OLD_PINS.items():
        pinned(W / filename, expected)
    require(db.g5_executor_source_digest() == '1fda4ff155b74d3c3abde06a495f33b10d4544cef75d57c1db2f72b43d44a97c',
            'synchronous_build_inputs_changed')
    require(not db.g5_shared_prefix_extensions(), 'shared_prefix_modified')


def sql_one(conn, statement: str, params=()):
    with conn.cursor() as cur:
        cur.execute(statement, params)
        row = cur.fetchone()
        require(row is not None and len(row) == 1 and cur.fetchone() is None, 'sql_cardinality')
        return row[0]


def sql_bytes(conn, statement: str, arg: bytes) -> dict:
    result = bytes(sql_one(conn, statement, (arg,)))
    doc = json.loads(result)
    require(isinstance(doc, dict), 'sql_response_type')
    return doc


def old_contract(kind: str) -> dict:
    name = {'core': 'pgagent-fiber-core-1.0.0-fiber', 'host': 'pgagent-fiber-host-1.1.0-fiber'}[kind]
    raw = (W / 'contracts' / name / 'contract.json').read_bytes()
    doc = json.loads(raw)
    return {**{k: doc[k] for k in ('contract_id', 'package', 'version', 'world', 'expected_wit_source_digest',
                                    'expected_surface_digest', 'parser_coordinate', 'surface_model_version')},
            'contract_document_digest': sha(raw), 'v': 1}


def old_envelope(kind: str, artifact: bytes) -> bytes:
    if kind == 'core':
        return old.build_envelope(artifact, surface_digest=old_contract(kind)['expected_surface_digest'],
                                  resolver_digest='b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507')
    return old.build_host_envelope(artifact, surface_digest=old_contract(kind)['expected_surface_digest'],
                                   resolver_digest='223f43658652b372a9e584701659704eb6bbd2aaa3da29ae6a5c33154c05aecb')


class Evidence:
    """Append one bounded document per observation, including failing cases."""

    def __init__(self) -> None:
        self.run = 'admission-' + uuid.uuid4().hex
        self.phase = os.environ.get('G9_ROUND', 'preflight')
        require(self.phase in ('preflight', 'r1', 'r2'), 'round')
        self.head = self.git('rev-parse', 'HEAD').decode().strip()
        self.dirty = sha(self.git('diff', '--binary', 'HEAD'))
        self.out = ROOT / 'prompt-exports/g9' / self.head / self.phase / self.run
        require(self.out.resolve() == self.out, 'evidence_path')
        self.out.mkdir(mode=0o700, parents=True, exist_ok=False)
        self.cases: dict[str, str] = {}
        self.database = None
        self.cleanup = None
        self.versions = []
        self.stage = 'inputs'
        self.started = time.monotonic_ns()

    @staticmethod
    def git(*args: str) -> bytes:
        return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True).stdout

    def write(self, name: str, obj: dict) -> str:
        raw = canonical(obj) + b'\n'
        path = self.out / name
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW
        with os.fdopen(os.open(path, flags, 0o600), 'wb') as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        require(path.stat().st_mode & 0o777 == 0o600 and self.out.stat().st_mode & 0o777 == 0o700,
                'evidence_permissions')
        return sha(raw)

    def observe(self, vector: str, name: str, positive: bool, ok: bool, **metrics) -> None:
        key = f'{vector}:{name}'
        require(key not in self.cases, 'duplicate_case')
        n = len(self.cases) + 1
        self.cases[key] = self.write(f'{n:03d}.json', {
            'case_id': key, 'vector_id': vector, 'positive': positive, 'stage': self.stage,
            'candidate_sha': self.head, 'batch_index': n, 'db_run_id': self.database,
            'time': datetime.now(timezone.utc).isoformat(), 'metrics': metrics,
            'verdict': 'PASS' if ok else 'FAIL',
        })
        require(ok, key)


def connect_roles(stack: ExitStack, cluster, admin) -> dict:
    roles = {'loader': 'v29_loader_admin', 'migration': 'v29_migration_admin',
             'witness': 'v29_migration_admin', 'racer': 'v29_loader_admin',
             'dual': 'v29_migration_admin', 'cordis': 'v29_cordis_executor',
             'reader': 'v29_readonly', 'runtime': 'v29_runtime', 'executor': 'v29_wasm_executor',
             'service': 'v29_obligation_service', 'plain': None}
    result = {}
    for label, role in roles.items():
        login = 'g9t_' + uuid.uuid4().hex
        with admin.cursor() as cur:
            cur.execute(f'CREATE ROLE {login} LOGIN INHERIT NOSUPERUSER NOCREATEDB '
                        'NOCREATEROLE NOREPLICATION NOBYPASSRLS')
            if role:
                cur.execute(f'GRANT {role} TO {login}')
            if label == 'dual':
                cur.execute(f'GRANT v29_loader_admin TO {login}')
            if label == 'reader':
                cur.execute(f'ALTER ROLE {login} SET default_transaction_read_only = on')
        admin.commit()
        conn = stack.enter_context(closing(cluster.connect(login=login)))
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute("SET statement_timeout = '8s'")
        require(sql_one(conn, 'SELECT current_user=session_user AND session_user=%s', (login,)), 'login')
        result[label] = conn
    require(len({c.get_backend_pid() for c in result.values()}) == len(result), 'shared_connection')
    require(sql_one(result['reader'], 'SHOW transaction_read_only') == 'on', 'writable_observer')
    return result


def denied(conn, stmt: str, args=()) -> bool:
    """No autocommit side effect even if the probe unexpectedly succeeds."""
    with conn.cursor() as cur:
        cur.execute('BEGIN')
        try:
            cur.execute(stmt, args)
        except db.psycopg2.Error as exc:
            return exc.pgcode == '42501'
        finally:
            cur.execute('ROLLBACK')
    return False


def positive_old(ev: Evidence, conns: dict, data: dict[str, bytes]) -> dict[str, str]:
    result = {}
    for key in ('core', 'host'):
        doc = old_contract(key)
        response = sql_bytes(conns['migration'], 'SELECT pgagent_wasm.expected_contract_register(%s)',
                             canonical(doc))
        require(response['disposition'] in ('committed', 'replay') and response['contract_id'] == doc['contract_id'],
                'old_contract')
        payload = old_envelope(key, data[key])
        answer = sql_bytes(conns['loader'], 'SELECT pgagent_wasm.artifact_admit(%s)', payload)
        result[key] = answer.get('admission_id')
        count = sql_one(conns['reader'], 'SELECT count(*) FROM pgagent_wasm.artifact_admissions '
                        'WHERE admission_id=%s::uuid AND artifact_digest=%s AND profile_id=%s',
                        (result[key], sha(data[key]), json.loads(payload)['profile_id']))
        ev.observe('W02', f'{key}-admission', True, answer['disposition'] == 'committed' and count == 1,
                   artifact_digest=sha(data[key]), rows=count)
    return result


CONTRACT = W / 'async_native/contracts/pgagent-fiber-async-1.0.0-fiber'
DECLARATION = {
    'capabilities': ['invoke', 'query'],
    'component': {'package': 'pgagent:fiber-async', 'version': '1.0.0', 'world': 'fiber'},
    'exports': ['bounce', 'consume-future', 'consume-stream', 'relay', 'step'],
    'imports': ['invoke', 'query'], 'profile': PROFILE, 'schema': old.SCHEMA_ID, 'schema_version': 1,
}


def declare(raw: bytes, doc: dict | None = None) -> bytes:
    return old.append_custom_section(raw, 'pgagent:component', canonical(DECLARATION if doc is None else doc))


def extra_import(name: str) -> bytes:
    # A valid component with a deliberately unsupported external surface. No
    # WASI implementation is linked. Validate syntax independently of admission.
    samples = {
        'wasi': '(component (import "wasi:io/streams@0.3.0" (instance)))',
        'extra': '(component (import "extra" (func)))',
        'shared': '(component (core module (memory 1 2 shared)))',
        'string': '(component (import "invoke" (func (param "input" string))))',
        'memory64': '(component (core module (memory i64 1)))',
        'multi-memory': '(component (core module (memory 1) (memory 1)))',
        'gc': '(component (core module (type (struct (field i32)))))',
        'exceptions': '(component (core module (tag (param i32))))',
        'stack-switch': '(component (core module (type $f (func)) (type (cont $f))))',
        'relaxed-simd': '(component (core module (func (param v128 v128) (result v128) '
                        'local.get 0 local.get 1 i8x16.relaxed_swizzle)))',
    }
    env = {'PATH': os.environ['PATH'], 'LC_ALL': 'C', 'TZ': 'UTC'}
    tool = Path('/opt/homebrew/bin/wasm-tools').resolve(strict=True)
    pinned(tool, '57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518')
    module = subprocess.run([tool, 'parse', '-'], env=env, input=samples[name].encode(),
                            capture_output=True, timeout=10, check=True).stdout
    subprocess.run([tool, 'validate', '--features', 'all', '-'], env=env, input=module, capture_output=True, timeout=10, check=True)
    return module


def independent_context() -> str:
    def text(value: str) -> bytes:
        raw = value.encode()
        return len(raw).to_bytes(8, 'big') + raw
    one = (1).to_bytes(4, 'big')
    return sha((PROFILE + '/admission-context').encode() + b'\x00' + text(PROFILE) +
               text(old.SCHEMA_ID) + one + text(old.PARSER) + one)


def negative_components(data: dict[str, bytes]):
    for field, value in (('package', 'other:fiber-async'), ('version', '1.0.1'), ('world', 'other')):
        doc = {**DECLARATION, 'component': {**DECLARATION['component'], field: value}}
        yield 'W01', 'mismatched-' + field, declare(data['a'], doc)
    for kind in ('wasi', 'extra', 'shared', 'string', 'memory64', 'multi-memory', 'gc',
                 'exceptions', 'stack-switch', 'relaxed-simd'):
        yield 'W01', 'forbidden-' + kind, declare(extra_import(kind))
    for kind in ('wrong-world', 'wrong-type', 'bytes', 'stackful'):
        yield 'W01', kind, declare(data[kind])
    yield 'W01', 'missing-declaration', data['a']
    yield 'W01', 'duplicate-declaration', declare(declare(data['a']))
    yield 'W01', 'truncated-component', declare(data['a'])[:-1]
    yield 'W01', 'oversize', old.append_custom_section(declare(data['a']), 'padding', b'x' * 8192)
    yield 'W01', 'duplicated-key', old.append_custom_section(
        data['a'], 'pgagent:component', b'{"schema_version":1,' + canonical(DECLARATION)[1:])
    yield 'W03', 'same-names-sync', declare(data['sync'])
    for kind in ('core', 'host'):
        yield 'W02', kind + '-as-async', data[kind]
        syn = old.inspect if kind == 'core' else old.inspect_host
        yield 'W03', 'async-as-' + kind, declare(data['a'], syn(data[kind])['declaration'])


def old_cross(ev: Evidence, loader, observer, data: dict[str, bytes]) -> None:
    """Keep target profile, resolver, contract and surface valid; change the guest only."""
    for source, target in (('core', 'host'), ('host', 'core'), ('async', 'core'), ('async', 'host')):
        raw = data[source]
        statement = 'SELECT count(*) FROM pgagent_wasm.artifact_admissions WHERE artifact_digest=%s'
        before = sql_one(observer, statement, (sha(raw),))
        reply = sql_bytes(loader, 'SELECT pgagent_wasm.artifact_admit(%s)', old_envelope(target, raw))
        after = sql_one(observer, statement, (sha(raw),))
        ev.observe('W02', source + '-under-' + target, False,
                   'admission_id' not in reply and bool(reply.get('reason_code')) and after == before,
                   before=before, after=after, artifact_digest=sha(raw), result_digest=sha(canonical(reply)))


def legacy_execution_absent(ev: Evidence, reader) -> None:
    installed = sql_one(reader, "SELECT extversion FROM pg_extension WHERE extname='pgagent_wasm'")
    # Admission-only has no business entry and no diagnostics ABI. Make no
    # inference about transient guest entry from the absence of a receipt.
    count = sql_one(reader, """SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON p.pronamespace=n.oid
                  WHERE n.nspname='pgagent_wasm' AND p.proname IN
                  ('_execute_async_step_native','execute_async_step')""")
    ev.observe('P7', 'execution-not-installed', False, installed == '1.1.0' and count == 0,
               extension=installed, executable_symbols=count, native_entered=None)


def static_checks(ev: Evidence, data: dict[str, bytes]) -> tuple[dict, dict[str, bytes]]:
    from v29.wasm.pgagent_wasm import async_admission as aa
    ev.stage = 'resolver'
    expected = json.loads((CONTRACT / 'contract.json').read_bytes())
    wit = pinned(CONTRACT / 'expected.wit', WIT)
    surface = expected['expected_surface_digest']
    require(expected['contract_id'] == ASYNC and expected['profile_id'] == PROFILE and
            expected['parser_coordinate'] == old.PARSER and expected['surface_model_version'] == 1,
            'contract_identity')
    require(expected['expected_wit_source_digest'] == sha((PROFILE + '/expected-wit').encode() + b'\0' + wit),
            'wit_domain')
    require(aa.admission_context_digest() == independent_context() and
            independent_context() not in (old.admission_context_digest(), old.host_admission_context_digest()),
            'context_domain')
    require(surface not in {old_contract(k)['expected_surface_digest'] for k in OLD_FIXTURES}, 'surface_domain')
    envelopes = {}
    for key, pin in DECLARED.items():
        guest = declare(data[key])
        require(sha(guest) == pin and len(guest) <= 65536, 'declared_component_drift')
        check = aa.resolve_async(guest)
        ev.observe('W01', 'exact-' + key, True,
                   check['artifact_digest'] == sha(guest) and check['profile_id'] == PROFILE and
                   check['contract_id'] == ASYNC and check['declaration_sha256'] == sha(canonical(DECLARATION)) and
                   check['surface_digest'] == check['expected_contract_surface_digest'] == surface,
                   artifact_digest=sha(guest), surface_digest=check['surface_digest'], size=len(guest))
        encoded = aa.build_async_envelope(guest)
        body = json.loads(encoded)
        require(canonical(body) == encoded and sorted(body) == list(old.ENVELOPE_KEYS), 'envelope_fields')
        require(body['profile_id'] == PROFILE and body['expected_contract_id'] == ASYNC and
                body['artifact_digest'] == sha(guest) and body['artifact_b64'] == base64.b64encode(guest).decode() and
                body['surface_digest'] == surface and body['resolver_coordinate'] == body['parser_coordinate'] == old.PARSER,
                'envelope_facts')
        ev.observe('W03', 'async-signature-' + key, True,
                   check['canonical_payload_len'] > 0 and check['node_count'] > 0 and
                   check['async_function_count'] == 7 and check['future_type_count'] == 3 and
                   check['stream_type_count'] == 3 and
                   check['binding']['world'] == 'fiber' and check['binding']['package'] == 'pgagent:fiber-async' and
                   check['binding']['package_version'] == '1.0.0',
                   payload_digest=check['canonical_payload_sha256'], resolver_digest=body['resolver_digest'])
        envelopes[key] = encoded
    data['async'] = declare(data['a'])
    require(sha(data['async']) != sha(declare(data['b'])), 'same_artifact')
    reasons = {
        'mismatched-package': 'binding_conflict', 'mismatched-version': 'binding_conflict',
        'mismatched-world': 'binding_conflict', 'forbidden-wasi': 'wasi_import_forbidden',
        'forbidden-extra': 'import_not_allowed', 'forbidden-shared': 'component_validation_failed',
        **{'forbidden-' + kind: 'component_validation_failed' for kind in
           ('memory64', 'multi-memory', 'gc', 'exceptions', 'relaxed-simd')},
        'forbidden-stack-switch': 'stack_switching_forbidden',
        'forbidden-string': 'string_forbidden', 'wrong-world': 'import_not_allowed',
        'wrong-type': 'expected_contract_mismatch', 'bytes': 'expected_contract_mismatch',
        'stackful': 'stackful_abi_forbidden', 'missing-declaration': 'missing_component_declaration',
        'duplicate-declaration': 'duplicate_component_declaration', 'truncated-component': 'malformed_component',
        'oversize': 'binary_size_limit', 'duplicated-key': 'duplicate_key', 'same-names-sync': 'async_required',
        'core-as-async': 'unsupported_profile', 'host-as-async': 'unsupported_profile',
        'async-as-core': 'unsupported_profile', 'async-as-host': 'unsupported_profile',
    }
    for vector, name, bad in negative_components(data):
        rejected = False
        reason = ''
        try:
            aa.build_async_envelope(bad)
        except aa.AdmissionReject as exc:
            reason = exc.reason
            rejected = reason == reasons.pop(name) and reason in aa.REJECTION_REASONS
        ev.observe(vector, name, False, rejected, artifact_digest=sha(bad), refusal=reason)
    require(not reasons, 'negative_denominator')
    # A genuine same-surface component outside the frozen build set must parse,
    # but must not obtain the loader's admission envelope.
    other = old.append_custom_section(data['async'], 'test-only', b'other')
    require(aa.resolve_async(other)['surface_digest'] == surface, 'same_surface_control')
    try:
        aa.build_async_envelope(other)
    except aa.AdmissionReject as exc:
        ev.observe('W01', 'unqualified-same-surface', False, exc.reason == 'artifact_not_qualified',
                   artifact_digest=sha(other), refusal=exc.reason)
    else:
        raise AssertionError('unqualified_source_accepted')
    return expected, envelopes


def gate(conn, admission_id: str) -> dict:
    return sql_one(conn, 'SELECT pgagent_wasm.async_admission_gate(%s::uuid)', (admission_id,))


def admission_count(conn) -> int:
    return sql_one(conn, 'SELECT count(*) FROM pgagent_wasm.artifact_admissions WHERE profile_id=%s', (PROFILE,))


def refuse_admit(ev, conns, name, payload, vector='W01'):
    before = admission_count(conns['reader'])
    answer = sql_bytes(conns['loader'], 'SELECT pgagent_wasm.artifact_admit(%s)', payload)
    after = admission_count(conns['reader'])
    ev.observe(vector, name, False, before == after and 'admission_id' not in answer and
               bool(answer.get('reason_code')) and answer['disposition'] in ('refused', 'committed', 'replay'),
               before=before, after=after, response_digest=sha(canonical(answer)), input_digest=sha(payload))


# Independent of step 34's manifest. Pin all predecessor helpers, including
# those reached transitively from old CHECKs and trigger bodies.
G7_CATALOG = {
    'functions': (318, '8d5a78f1052db274d2cf7de4ace1e58c6c2c5cb2a8b50841f6c3552faf7da59c'),
    'triggers': (66, '1edc844897b7471c474581492b88feaa4a91db0fa4955e3e71c38d7e244fb9b2'),
    'checks': (237, 'a43e983ca30e65d85daad650f1e285890f0d7dfa3174e6e896913703250e34a5'),
}
REPLACED = {
    'pgagent_wasm': {'classify_declaration', 'record_rejection', 'artifact_admit', 'admission_binding'},
    'v29_cordis': {'wasm_artifact_approve', 'wasm_artifact_approval_require',
                   'wasm_artifact_approve_for_execution', 'wasm_execution_share_lock',
                   'wasm_artifact_approval_supersede'},
}
CREATED = {
    'async_admission_context_digest', 'async_section_digest', 'async_policy_id', 'async_candidate_digest',
    'async_provisioning_digest', 'async_qualification_identity', 'async_expected_contract_register',
    'async_admission_policy_decision', 'async_admission_policy_publish', 'async_admission_policy_revoke',
    'async_approval_binding_guard', 'async_admission_binding', 'async_admission_approve',
    'async_approval_facts', 'async_admission_attest', 'async_admission_exists', 'async_admission_facts',
    'async_admission_gate',
}


def catalog_snapshot(conn) -> dict:
    # Keep only digests of bodies. OIDs are compared within a run, never across PGs.
    with conn.cursor() as cur:
        cur.execute('SET LOCAL search_path=pg_catalog,pg_temp')
        cur.execute("""SELECT n.nspname,p.proname,oidvectortypes(p.proargtypes),pg_get_userbyid(p.proowner),
                       p.proacl::text,encode(sha256(convert_to(pg_get_functiondef(p.oid),'UTF8')),'hex'),p.oid
                       FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
                       WHERE n.nspname IN ('public','pgagent_wasm','v29_cordis')""")
        functions = sorted(cur.fetchall())
        cur.execute("""SELECT n.nspname,c.relname,t.tgname,pg_get_triggerdef(t.oid),t.tgenabled,t.tgfoid
                       FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
                       JOIN pg_namespace n ON n.oid=c.relnamespace WHERE NOT t.tgisinternal
                       AND n.nspname IN ('pgagent_wasm','v29_cordis')""")
        triggers = sorted(cur.fetchall())
        cur.execute("""SELECT n.nspname,c.relname,t.conname,pg_get_constraintdef(t.oid),t.convalidated,t.oid
                       FROM pg_constraint t JOIN pg_class c ON c.oid=t.conrelid
                       JOIN pg_namespace n ON n.oid=c.relnamespace WHERE t.contype='c'
                       AND n.nspname IN ('pgagent_wasm','v29_cordis')""")
        checks = sorted(cur.fetchall())
        cur.execute("""SELECT count(*) FROM pg_operator o JOIN pg_namespace n ON n.oid=o.oprnamespace
                       WHERE n.nspname IN ('public','pgagent_wasm','v29_cordis')""")
        require(cur.fetchone() == (0,), 'unexpected_business_operators')
    conn.rollback()
    return {'functions': functions, 'triggers': triggers, 'checks': checks}


def check_predecessor(ev, previous, current):
    for kind, (count, pin) in G7_CATALOG.items():
        rows = previous[kind]
        actual = sha(canonical([row[:-1] for row in rows]))
        ev.observe('P7', 'predecessor-' + kind, True, len(rows) == count and actual == pin,
                   count=len(rows), digest=actual)
    before = {r[:3]: r[3:] for r in previous['functions']}
    after = {r[:3]: r[3:] for r in current['functions']}
    changed = {k for k, v in before.items() if after.get(k) != v}
    allowed = {(ns, name) for ns, names in REPLACED.items() for name in names}
    same_identity = all(k in after and before[k][:2] == after[k][:2] and
                        before[k][-1] == after[k][-1] for k in changed)
    ev.observe('P7', 'legacy-owner-acl-identity', True, same_identity and len(changed) == 9 and
               {k[:2] for k in changed} == allowed, changed=len(changed), unchanged=len(before)-len(changed))
    added = after.keys() - before.keys()
    ev.observe('P7', 'new-function-closure', True, len(added) == 19 and
               {k[:2] for k in added} == {('pgagent_wasm', n) for n in CREATED | {'_execute_host_step_native'}},
               new_functions=len(added))
    old_triggers, new_triggers = set(previous['triggers']), set(current['triggers'])
    ev.observe('P7', 'legacy-trigger-bindings', True,
               old_triggers < new_triggers and len(new_triggers - old_triggers) == 10,
               retained=len(old_triggers), added=len(new_triggers - old_triggers))
    prior_checks, next_checks = set(previous['checks']), set(current['checks'])
    replaced = {(schema, table, table + '_' + suffix) for schema, table in (
        ('pgagent_wasm', 'artifact_admissions'), ('pgagent_wasm', 'artifact_admission_rejections'),
        ('v29_cordis', 'wasm_artifact_approvals')) for suffix in ('context', 'profile')}
    ev.observe('P7', 'legacy-check-bindings', True,
               {r[:3] for r in prior_checks - next_checks} == replaced and
               replaced <= {r[:3] for r in next_checks} and all(r[4] for r in next_checks - prior_checks),
               retained=len(prior_checks & next_checks), replaced=len(replaced))


def check_ddl_roles(ev, conns):
    # Migration logins are controlled DDL principals in this newly provisioned
    # local cluster. Witness independence is checked separately from DDL trust.
    conn = conns['reader']
    names = {label: sql_one(c, 'SELECT session_user') for label, c in conns.items()}
    migration = 'v29_migration_admin'
    ddl = {migration, names['migration'], names['witness'], names['dual']}
    cordis = {'v29_cordis_executor', names['cordis']}
    extension = {'v29_wasm_extension_owner'}
    trusted = {'pg_catalog': set(), 'public': {'pg_database_owner'},
               'pgagent_wasm': ddl | extension, 'v29_cordis': ddl | cordis}
    with conn.cursor() as cur:
        cur.execute("SELECT rolname FROM pg_roles WHERE rolsuper OR rolcreaterole OR rolcreatedb")
        require(cur.fetchall() == [(db.BOOTSTRAP_USER,)], 'bootstrap_domain')
        for ns, expected in trusted.items():
            cur.execute("""SELECT r.rolname FROM pg_roles r WHERE has_schema_privilege(r.oid,%s,'CREATE')
                           OR EXISTS (SELECT 1 FROM pg_roles w WHERE has_schema_privilege(w.oid,%s,'CREATE')
                                      AND pg_has_role(r.oid,w.oid,'SET'))""", (ns, ns))
            writers = {r[0] for r in cur.fetchall()}
            ev.observe('P7', 'trusted-create-' + ns, True, writers == expected | {db.BOOTSTRAP_USER},
                       writers=len(writers))
        cur.execute("""SELECT m.rolname,g.admin_option,g.inherit_option,g.set_option
                       FROM pg_auth_members g JOIN pg_roles m ON m.oid=g.member
                       WHERE g.roleid='v29_migration_admin'::regrole""")
        grants = set(cur.fetchall())
    ev.observe('P7', 'controlled-ddl-logins', True,
               grants == {(login, False, True, True) for login in ddl - {migration}}, members=len(grants))


def login_checks(ev: Evidence, conns: dict, policy: dict) -> None:
    ev.stage = 'acl'
    for label in ('plain', 'runtime', 'service', 'executor', 'migration', 'cordis'):
        conn = conns[label]
        for fn in ('async_admission_policy_publish', 'async_admission_policy_revoke',
                   'async_admission_approve', 'async_admission_attest', 'artifact_admit'):
            if label == 'cordis' and fn == 'async_admission_approve':
                continue  # owner of the original approval authority, not a new attestor
            if label == 'migration' and fn == 'async_admission_attest':
                continue  # the independent witness is the only authorized role
            ev.observe('P7', f'{label}-{fn}', False,
                       denied(conn, f'SELECT pgagent_wasm.{fn}(%s::bytea)', (canonical(policy),)),
                       backend_pid=conn.get_backend_pid())
    for label in ('plain', 'loader', 'runtime', 'service', 'executor', 'migration', 'cordis'):
        conn = conns[label]
        for table in ('artifact_admissions', 'async_admission_attestations', 'async_admission_policy', 'async_provisioning_identity'):
            for action, verb in [('insert', 'INSERT INTO {} DEFAULT VALUES'), ('delete', 'DELETE FROM {} WHERE false')]:
                ev.observe('P7', f'{label}-{action}-{table}', False,
                           denied(conn, verb.format('pgagent_wasm.' + table)), backend_pid=conn.get_backend_pid())
    # Every new and replaced function, not just public entry points. The old
    # functions must retain their G7 owner and ACL (checked by catalog diff).
    wanted = {(ns, name) for ns, names in REPLACED.items() for name in names}
    wanted.update(('pgagent_wasm', name) for name in CREATED)
    with conns['reader'].cursor() as cur:
        cur.execute("""SELECT n.nspname,p.proname,p.prosecdef,p.proconfig,pg_get_userbyid(p.proowner),
                       EXISTS (SELECT 1 FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) a
                               WHERE a.grantee=0 AND a.privilege_type='EXECUTE')
                       FROM pg_proc p JOIN pg_namespace n ON p.pronamespace=n.oid
                       WHERE n.nspname IN ('pgagent_wasm','v29_cordis') AND p.proname=ANY(%s)
                       ORDER BY n.nspname, p.proname""", (sorted(name for _, name in wanted),))
        rows = cur.fetchall()
    require(len(rows) == len(wanted) == 27 and {row[:2] for row in rows} == wanted, 'acl_denominator')
    for ns, name, definer, config, owner, public in rows:
        cordis = ns == 'v29_cordis' or name in {'async_approval_binding_guard', 'async_admission_approve',
                                               'async_approval_facts', 'async_admission_gate'}
        expected = 'v29_cordis_executor' if cordis else 'v29_wasm_extension_owner'
        ev.observe('P7', 'fixed-path-' + name, True, definer and not public and owner == expected
                   and config == ['search_path=pg_catalog, pg_temp'], owner=owner, public=public)


def policy_for(artifact: str, now: datetime) -> dict:
    from datetime import timedelta
    return {
        'artifact_digest': artifact, 'build_id': str(uuid.uuid4()), 'environment': 'qualification',
        'not_after': (now + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'not_before': (now - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'profile_id': PROFILE, 'target': 'pg18-aarch64-apple-darwin', 'v': 1,
        'work_order_id': str(uuid.uuid4()),
    }


def old_approval_controls(ev: Evidence, conns: dict, data: dict, ids: dict) -> dict:
    approved = {}
    for key, admission in ids.items():
        request = canonical({'admission_id': admission, 'artifact_b64': base64.b64encode(data[key]).decode(),
                             'surface_digest': old_contract(key)['expected_surface_digest'], 'v': 1})
        query = 'SELECT v29_cordis.wasm_artifact_approve(%s)'
        first = sql_bytes(conns['loader'], query, request)
        second = sql_bytes(conns['loader'], query, request)
        ev.observe('W04', f'old-{key}-control', True, first.get('disposition') == 'committed' and
                   second.get('disposition') == 'replay' and second.get('approval_id') == first['approval_id'] and
                   gate(conns['reader'], admission)['status'] == 'denied',
                   approved_digest=sha(canonical(first)), replay_digest=sha(canonical(second)))
        approved[key] = first['approval_id']
    return approved


def verify_members(ev: Evidence, conns: dict) -> None:
    with conns['reader'].cursor() as cur:
        cur.execute("""SELECT p.proname,p.pronargs,p.prosrc,p.probin,p.prosecdef,pg_get_userbyid(p.proowner),
                        has_function_privilege('v29_runtime',p.oid,'EXECUTE'),
                        EXISTS(SELECT 1 FROM aclexplode(coalesce(p.proacl,acldefault('f',p.proowner))) x
                               WHERE x.grantee=0 AND x.privilege_type='EXECUTE')
                        FROM pg_depend d JOIN pg_extension e ON d.refobjid=e.oid
                        JOIN pg_proc p ON p.oid=d.objid JOIN pg_namespace n ON n.oid=p.pronamespace
                        WHERE d.refclassid='pg_extension'::regclass AND d.classid='pg_proc'::regclass
                        AND d.deptype='e' AND e.extname='pgagent_wasm' AND n.nspname='pgagent_wasm'
                        ORDER BY p.proname""")
        members = cur.fetchall()
    names = ['_execute_host_step_native', '_execute_step_native', 'pgagent_wasm_smoke']
    require([r[0] for r in members] == names, 'members')
    for name, argc, symbol, lib, secdef, owner, runtime, public in members:
        private = name.startswith('_execute_')
        require(symbol == name + '_wrapper' and lib == '$libdir/pgagent_wasm' and not secdef and
                argc == int(private) and not public and not runtime, 'sync_member_drift')
        if private:
            require(owner == 'v29_wasm_extension_owner', 'member_owner')
            for role in ('plain', 'loader', 'executor', 'runtime', 'service'):
                ev.observe('P7', role + '-' + name, False,
                           denied(conns[role], f'SELECT pgagent_wasm.{name}(%s::bytea)', (b'',)))


def forged_sources(ev, conns, body, policy):
    # Keep the declaration, authority coordinates and claimed type digest fixed.
    # Neither an empty world nor a different producer of an identical surface
    # is one of the reviewed, content-addressed qualification builds.
    real = base64.b64decode(body['artifact_b64'], validate=True)
    for label, forged in [('empty-world', declare(bytes.fromhex('0061736d0d000100'))),
                          ('different-build', old.append_custom_section(real, 'test-only', b'other'))]:
        clone = {**policy, 'artifact_digest': sha(forged)}
        reply = sql_bytes(conns['loader'], 'SELECT pgagent_wasm.async_admission_policy_publish(%s)', canonical(clone))
        rows = sql_one(conns['reader'], 'SELECT count(*) FROM pgagent_wasm.async_admission_policy')
        ev.observe('W01', 'no-qualification-' + label, False,
                   reply.get('disposition') == 'refused' and rows == 0, policy_rows=rows)
        swapped = {**body, 'artifact_b64': base64.b64encode(forged).decode()}
        refuse_admit(ev, conns, 'claimed-pin-' + label, canonical(swapped))
        refuse_admit(ev, conns, 'unregistered-' + label, canonical({**swapped, 'artifact_digest': sha(forged)}))


def execution_counts(admin):
    # Bootstrap may read execution tables unavailable to any login; it never
    # inserts build, approval, policy, execution or receipt data.
    with admin.cursor() as cur:
        cur.execute("""SELECT (SELECT count(*) FROM pgagent_wasm.artifact_build),
                              (SELECT count(*) FROM pgagent_wasm.artifact_build_attestation),
                              (SELECT count(*) FROM v29_cordis.wasm_build_bindings),
                              (SELECT count(*) FROM pgagent_wasm.step_receipts)""")
        counts = cur.fetchone()
    admin.rollback()
    return counts


def reject_old_approve(ev, conns, approval, body, phase):
    request = {'v': 1, 'admission_id': approval['admission_id'], 'artifact_b64': approval['artifact_b64'],
               'surface_digest': body['surface_digest']}
    binding = {**request, 'logical_artifact_id': str(uuid.uuid4()), 'approved_builder_identity': 'builder.v1',
               'build_policy_digest': sha(b'g9-negative'), 'build_policy_version': 'v1'}
    for suffix, doc in [('', request), ('_for_execution', binding)]:
        result = sql_bytes(conns['loader'], f'SELECT v29_cordis.wasm_artifact_approve{suffix}(%s)', canonical(doc))
        ev.observe('W04', f'legacy{suffix}-{phase}', False, result.get('disposition') == 'refused' and
                   result.get('reason_code') not in (None, 'malformed_envelope') and 'approval_id' not in result,
                   response_digest=sha(canonical(result)))


def isolate_approval(ev, conns, approval, admission, historical):
    reader = conns['reader']
    expected_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f'v29-wasm-approval:{admission}:1'))
    active = 'SELECT count(*) FROM v29_cordis.wasm_artifact_approvals WHERE state=\'active\''
    require(approval == expected_id and sql_one(reader, active) == 3, 'same_approval_authority')
    for name, prior in historical.items():
        for side, pair in [('source', (approval, prior)), ('destination', (prior, approval))]:
            payload = canonical({'approval_id': pair[0], 'superseded_by': pair[1], 'v': 1})
            reply = sql_bytes(conns['loader'], 'SELECT v29_cordis.wasm_artifact_approval_supersede(%s)', payload)
            ev.observe('W04', f'supersede-{name}-{side}', False,
                       reply['disposition'] == 'refused' and reply.get('reason_code') not in (None, 'malformed_envelope')
                       and sql_one(reader, active) == 3, response_digest=sha(canonical(reply)))
    request = sql_one(reader, """SELECT jsonb_build_object('v',1,'admission_id',admission_id,
        'abi_coordinate',abi_coordinate,'admission_context_digest',admission_context_digest,
        'artifact_digest',artifact_digest,'expected_contract_id',expected_contract_id,
        'expected_wit_source_digest',expected_wit_source_digest,'section_digests',section_digests,
        'surface_digest',surface_digest) FROM pgagent_wasm.artifact_admissions WHERE admission_id=%s""", (admission,))
    denied_result = sql_bytes(conns['executor'], 'SELECT v29_cordis.wasm_artifact_approval_require(%s)', canonical(request))
    ev.observe('W04', 'sync-require-denied', False, denied_result['verdict'] == 'denied' and
               denied_result.get('reason_code') not in (None, 'malformed_envelope'))


def revoke_race(ev, conns, admission, approval, attest):
    # Block issuance *inside* its critical section with a real concurrent
    # revoke. The reader must still see the old active approval before commit.
    revoke = conns['racer']
    witness = conns['witness']
    observer = conns['reader']
    statement = 'SELECT v29_cordis.wasm_artifact_approval_revoke(%s)'
    arg = canonical({'approval_id': approval, 'v': 1})
    state = 'SELECT state FROM v29_cordis.wasm_artifact_approvals WHERE approval_id=%s::uuid'
    worker_pid = witness.get_backend_pid()
    blocker_pid = revoke.get_backend_pid()
    with ThreadPoolExecutor(max_workers=1) as pool, revoke.cursor() as cur:
        cur.execute('BEGIN')
        try:
            require(sql_bytes(revoke, statement, arg)['disposition'] == 'committed', 'revoke_writer')
            require(sql_one(observer, state, (approval,)) == 'active', 'premature_revoke')
            pending = pool.submit(sql_bytes, witness, 'SELECT pgagent_wasm.async_admission_attest(%s)', canonical(attest))
            deadline = time.monotonic() + 3
            while not pending.done() and time.monotonic() < deadline:
                blockers = sql_one(observer, 'SELECT pg_blocking_pids(%s)', (worker_pid,))
                if blockers == [blocker_pid]:
                    break
            else:
                raise AssertionError('revoke_blocker_not_observed')
            cur.execute('COMMIT')
        except BaseException:
            cur.execute('ROLLBACK')
            raise
        refusal = pending.result(timeout=5)
    remaining = sql_one(observer, 'SELECT count(*) FROM pgagent_wasm.async_admission_attestations '
                        'WHERE approval_id=%s::uuid', (approval,))
    ev.observe('W04', 'revoke-before-attest', False,
               refusal['disposition'] == 'refused' and sql_one(observer, state, (approval,)) == 'revoked' and
               remaining == 0 and gate(observer, admission)['status'] == 'denied' and
               sql_bytes(revoke, statement, arg)['disposition'] == 'replay',
               waiter=worker_pid, blockers=blockers, attestation_rows=remaining)


def policy_revoke_race(ev, conns, policy_id, revoke, envelope, approval, attest):
    # Each request sees a previously admitted, approved and witnessed binding.
    # Hold the only authorized version transition open; no synthetic DML. The
    # queued readers must all reject version 1 after version 2 commits.
    reader, revoker = conns['reader'], conns['racer']
    lookup = 'SELECT pgagent_wasm.async_admission_policy_decision(%s::uuid)'
    operations = {
        'admit': (conns['dual'], 'artifact_admit', envelope),
        'approve': (conns['loader'], 'async_admission_approve', canonical(approval)),
        'attest': (conns['witness'], 'async_admission_attest', canonical(attest)),
    }
    pids = {key: c.get_backend_pid() for key, (c, _, _) in operations.items()}
    blocker = revoker.get_backend_pid()
    with ThreadPoolExecutor(max_workers=len(operations)) as pool, revoker.cursor() as tx:
        tx.execute('BEGIN')
        try:
            revoked = sql_bytes(revoker, 'SELECT pgagent_wasm.async_admission_policy_revoke(%s)', revoke)
            require(revoked.get('disposition') == 'committed' and revoked.get('policy_version') == 2,
                    'revocation_not_written')
            pending = {key: pool.submit(sql_bytes, c, f'SELECT pgagent_wasm.{fn}(%s)', raw)
                       for key, (c, fn, raw) in operations.items()}
            deadline = time.monotonic() + 4
            while True:
                blocks = {key: sql_one(reader, 'SELECT pg_blocking_pids(%s)', (pid,)) for key, pid in pids.items()}
                if all(blocker in group for group in blocks.values()):
                    break
                require(time.monotonic() < deadline and not any(f.done() for f in pending.values()),
                        'revocation_wait_missing')
                wait(pending.values(), timeout=0.005)
            before_commit = (sql_one(reader, 'SELECT count(*) FROM pgagent_wasm.async_admission_policy'),
                             sql_one(reader, 'SELECT count(*) FROM pgagent_wasm.artifact_admissions'),
                             sql_one(reader, 'SELECT count(*) FROM v29_cordis.wasm_artifact_approvals'),
                             sql_one(reader, 'SELECT count(*) FROM pgagent_wasm.async_admission_attestations'))
            visible = sql_one(reader, lookup, (policy_id,))
            require(visible['state'] == 'enabled' and visible['policy_version'] == 1 and
                    visible['revocation_generation'] == 0, 'uncommitted_revocation_visible')
            tx.execute('COMMIT')
        except BaseException:
            tx.execute('ROLLBACK')
            raise
        replies = {key: future.result(timeout=5) for key, future in pending.items()}
    latest = sql_one(reader, lookup, (policy_id,))
    require(latest['state'] == 'revoked' and latest['policy_version'] == 2 and
            latest['revocation_generation'] == 1 and latest['candidate_digest'] == visible['candidate_digest'],
            'revocation_lineage')
    after_commit = (sql_one(reader, 'SELECT count(*) FROM pgagent_wasm.async_admission_policy'),
                    sql_one(reader, 'SELECT count(*) FROM pgagent_wasm.artifact_admissions'),
                    sql_one(reader, 'SELECT count(*) FROM v29_cordis.wasm_artifact_approvals'),
                    sql_one(reader, 'SELECT count(*) FROM pgagent_wasm.async_admission_attestations'))
    for key, reply in replies.items():
        expired = (reply.get('reason_code') == 'async_admission_revoked' if key == 'admit' else
                   reply.get('policy_state') == 'revoked')
        ev.observe('P7', 'policy-revoke-before-' + key, False,
                   reply.get('disposition') == 'refused' and expired and
                   after_commit == (before_commit[0] + 1, *before_commit[1:]),
                   waiter=pids[key], blockers=blocks[key], response_digest=sha(canonical(reply)),
                   refusal=reply.get('reason_code') or reply.get('policy_state'),
                   before=before_commit, after=after_commit,
                   previous=visible['policy_version'], current=latest['policy_version'],
                   generation=latest['revocation_generation'])
    return revoked


def held_past_expiry(pending, reader, writer_pid, blocker, cutoff):
    # The worker thread exclusively owns its connection until the SQL returns.
    # Even connection metadata must be captured before scheduling the call.
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not pending.done():
        held = sql_one(reader, 'SELECT pg_blocking_pids(%s)', (writer_pid,))
        if held == [blocker.get_backend_pid()]:
            break
        wait([pending], timeout=0.005)
    else:
        if pending.done():
            reply = pending.result()
            raise AssertionError('policy_early_' + sha(canonical(reply))[:16])
        raise AssertionError('policy_wait_not_observed')
    observed = sql_one(reader, 'SELECT clock_timestamp()')
    require(observed < cutoff, 'publication_already_expired')
    while observed < cutoff:
        require(time.monotonic() < deadline and not pending.done(), 'policy_deadline')
        require(not wait([pending], timeout=0.02).done, 'premature_publication')
        observed = sql_one(reader, 'SELECT clock_timestamp()')
    return held, observed


def expired_attestation(ev, conns, admission, attest, cutoff):
    # An exact replay is not an exception to freshness: admission was live
    # before the wait, but the final approval lock is released after expiry.
    reader, blocker, writer = (conns[k] for k in ('reader', 'racer', 'witness'))
    query = 'SELECT count(*) FROM pgagent_wasm.async_admission_attestations WHERE approval_id=%s::uuid'
    writer_pid = writer.get_backend_pid()
    args = (attest['approval_id'],)
    require(sql_one(reader, query, args) == 1, 'attestation_control')
    with ThreadPoolExecutor(max_workers=1) as pool, blocker.cursor() as cur:
        cur.execute('BEGIN')
        try:
            cur.execute('SELECT pg_advisory_xact_lock(829051014, hashtext(%s))', ('apk:' + args[0],))
            pending = pool.submit(sql_bytes, writer, 'SELECT pgagent_wasm.async_admission_attest(%s)',
                                  canonical(attest))
            held, observed = held_past_expiry(pending, reader, writer_pid, blocker, cutoff)
        finally:
            cur.execute('ROLLBACK')
        reply = pending.result(timeout=5)
    ev.observe('P7', 'post-lock-expiration-attest', False,
               reply.get('disposition') == 'refused' and reply.get('policy_state') == 'expired'
               and gate(reader, admission)['status'] == 'denied' and sql_one(reader, query, args) == 1,
               blockers=held, waiter=writer_pid, response_digest=sha(canonical(reply)),
               elapsed_past_us=int((observed-cutoff).total_seconds()*1e6))


def extra_builds(ev, conns, envelopes, now):
    loader = conns['loader']
    reader = conns['reader']
    for key in ('b', 'c17', 'moonbit'):
        envelope = envelopes[key]
        body = json.loads(envelope)
        policy = policy_for(body['artifact_digest'], now)
        if key == 'moonbit':
            from datetime import timedelta
            cutoff = sql_one(reader, 'SELECT clock_timestamp()').astimezone(timezone.utc) + timedelta(seconds=2)
            policy['not_after'] = cutoff.strftime('%Y-%m-%dT%H:%M:%S.%fZ')
        transaction = sql_bytes(loader, 'SELECT pgagent_wasm.async_admission_policy_publish(%s)', canonical(policy))
        require(transaction['disposition'] == 'committed', 'extra_policy')
        result = sql_bytes(loader, 'SELECT pgagent_wasm.artifact_admit(%s)', envelope)
        require(result['disposition'] == 'committed', 'extra_admission')
        admission = result['admission_id']
        doc = {'v': 1, 'admission_id': admission, 'artifact_b64': body['artifact_b64'],
               **{k: policy[k] for k in ('build_id', 'environment', 'target')}}
        approver = conns['dual'] if key == 'moonbit' else loader
        reply = sql_bytes(approver, 'SELECT pgagent_wasm.async_admission_approve(%s)', canonical(doc))
        require(reply['disposition'] == 'committed', 'extra_approve')
        attestation = {'approval_id': reply['approval_id'], 'build_id': policy['build_id'],
                       'evidence_digest': sha(envelope), 'v': 1}
        if key == 'moonbit':
            reply = sql_bytes(approver, 'SELECT pgagent_wasm.async_admission_attest(%s)', canonical(attestation))
            ev.observe('W04', 'dual-role-self-certification', False,
                       reply['disposition'] == 'refused' and gate(reader, admission)['status'] == 'denied')
        if key == 'b':
            revoke_race(ev, conns, admission, reply['approval_id'], attestation)
        else:
            answer = sql_bytes(conns['witness'], 'SELECT pgagent_wasm.async_admission_attest(%s)', canonical(attestation))
            facts = gate(reader, admission)
            ev.observe('W04', 'approved-' + key, True,
                       answer['disposition'] == 'committed' and facts['status'] == 'admitted' and
                       facts['attestation_id'] == answer['attestation_id'] and facts['execution'] == 'unavailable' and
                       facts['artifact_digest'] == DECLARED[key], artifact_digest=DECLARED[key])
            if key == 'moonbit':
                expired_attestation(ev, conns, admission, attestation, cutoff)
            if key == 'c17':
                active = (policy, transaction['policy_id'], admission, doc, attestation)
    ev.observe('W01', 'all-reviewed-builds', True, admission_count(reader) == len(DECLARED),
               rows=admission_count(reader))
    return active


def expiry_controls(ev, conns, policy, body, admission, envelope):
    """Force expiry behind each final lock. Roll back the entire test grant."""
    from datetime import timedelta
    reader, blocker, writer = (conns[k] for k in ('reader', 'racer', 'loader'))
    identity = ':'.join(('v29-wasm-async-policy', PROFILE, body['artifact_digest'],
                         body['surface_digest'], old.PARSER, ASYNC, 'qualification'))
    policy_key = 'async_policy:' + str(uuid.uuid5(uuid.NAMESPACE_URL, identity))
    writer_pid = writer.get_backend_pid()
    publish = 'SELECT pgagent_wasm.async_admission_policy_publish(%s)'
    admit = 'SELECT pgagent_wasm.artifact_admit(%s)'
    approval = canonical({'v': 1, 'admission_id': admission, 'artifact_b64': body['artifact_b64'],
                          **{k: policy[k] for k in ('build_id', 'environment', 'target')}})
    for label, domain, key in [('publish', 829051034, policy_key), ('admit', 829051014, 'adm:' + admission),
                               ('approve', 829051014, 'apr:' + admission)]:
        with ThreadPoolExecutor(max_workers=1) as pool, blocker.cursor() as cur, writer.cursor() as tx:
            tx.execute('BEGIN')
            try:
                cur.execute('BEGIN')
                try:
                    cur.execute('SELECT pg_advisory_xact_lock(%s, hashtext(%s))', (domain, key))
                    clock = 'SELECT clock_timestamp()'
                    cutoff = sql_one(reader, clock).astimezone(timezone.utc) + timedelta(
                        seconds=3 if label == 'approve' else 1)
                    short = canonical({**policy, 'not_after': cutoff.strftime('%Y-%m-%dT%H:%M:%S.%fZ')})
                    if label != 'publish':
                        require(sql_bytes(writer, publish, short)['disposition'] == 'committed', 'expiry_publish_control')
                        if label == 'approve':
                            require(sql_bytes(writer, admit, envelope).get('admission_id') == admission,
                                    'expiry_admission_control')
                            pending = pool.submit(sql_bytes, writer, 'SELECT pgagent_wasm.async_admission_approve(%s)',
                                                  approval)
                        else:
                            pending = pool.submit(sql_bytes, writer, admit, envelope)
                    else:
                        pending = pool.submit(sql_bytes, writer, publish, short)
                    held, observed = held_past_expiry(pending, reader, writer_pid, blocker, cutoff)
                finally:
                    cur.execute('ROLLBACK')
                reply = pending.result(timeout=5)
                # Check the writer's own transaction before rollback; a clean
                # observer alone cannot distinguish uncommitted writes.
                own = sql_one(writer, 'SELECT pgagent_wasm.async_admission_gate(%s::uuid)', (admission,))
                if label == 'approve':
                    require(own.get('reason_code') == 'async_admission_disabled' and
                            own.get('policy_state') == 'expired', 'unexpected_active_policy')
                else:
                    require(own.get('reason_code') == 'admission_absent', 'unexpected_uncommitted_admission')
            finally:
                tx.execute('ROLLBACK')
        rows = sql_one(reader, 'SELECT count(*) FROM pgagent_wasm.async_admission_policy')
        refused = (reply.get('reason_code') == 'policy_expired' if label == 'publish' else
                   reply.get('reason_code') == 'async_admission_disabled' and reply.get('policy_state') == 'expired')
        ev.observe('P7', 'post-lock-expiration-' + label, False,
                   reply.get('disposition') == 'refused' and refused and rows == 0 and admission_count(reader) == 0,
                   blockers=held, waiter=writer_pid, policy_rows=rows, response_digest=sha(canonical(reply)),
                   elapsed_past_us=int((observed-cutoff).total_seconds()*1e6))


def check_execution_isolation(ev, admin, reader):
    stmt = 'SELECT v29_cordis.wasm_execution_share_lock(%s::uuid,%s::uuid)'
    with reader.cursor() as cur:
        cur.execute('SELECT profile_id,admission_id::text,approval_id::text FROM v29_cordis.wasm_artifact_approvals '
                    'WHERE state=\'active\' ORDER BY profile_id,admission_id')
        active = cur.fetchall()
    old_admission, old_approval = next(r[1:] for r in active if r[0] == old.PROFILE_ID)
    admission, approval = next(r[1:] for r in active if r[0] == PROFILE)
    # Exercise the actual private handoff as its intended invoker role. No
    # direct access to the approval table is granted to the ordinary users.
    for case, args in [('baseline', (old_admission, old_approval)), ('both', (admission, approval)),
                       ('admission', (admission, old_approval)), ('approval', (old_admission, approval))]:
        try:
            with admin.cursor() as cur:
                cur.execute('SET LOCAL ROLE v29_wasm_extension_owner')
                cur.execute(stmt, args)
                decision = json.loads(bytes(cur.fetchone()[0]))
        finally:
            admin.rollback()
        ok = (decision.get('rows') == 1 and decision.get('binding_rows') == 0 and
              decision.get('active_approval_id') == old_approval) if case == 'baseline' else (
            decision.get('reason_code') == 'async_execution_not_installed' and
            decision.get('rows') != 1 and not decision.get('active_approval_id'))
        ev.observe('W04', 'share-lock-' + case, case == 'baseline', ok, response_digest=sha(canonical(decision)))


def live_checks(ev: Evidence, conns: dict, data: dict, envelopes: dict, registration: bytes) -> tuple:
    from v29.wasm.pgagent_wasm import async_admission as aa
    reader = conns['reader']
    loader = conns['loader']
    actor = conns['migration']
    ev.stage = 'live'
    legacy_execution_absent(ev, reader)
    verify_members(ev, conns)
    old_ids = positive_old(ev, conns, data)
    old_approvals = old_approval_controls(ev, conns, data, old_ids)
    pin_sql = 'SELECT pgagent_wasm.async_expected_contract_register(%s)'
    publish_sql = 'SELECT pgagent_wasm.async_admission_policy_publish(%s)'
    approve_sql = 'SELECT pgagent_wasm.async_admission_approve(%s)'
    attest_sql = 'SELECT pgagent_wasm.async_admission_attest(%s)'
    revoke_sql = 'SELECT pgagent_wasm.async_admission_policy_revoke(%s)'
    admit_sql = 'SELECT pgagent_wasm.artifact_admit(%s)'
    require(denied(loader, pin_sql, (registration,)), 'loader_cannot_register')
    for field in ('expected_surface_digest', 'expected_wit_source_digest', 'resolver_digest', 'contract_document_digest'):
        altered = canonical({**json.loads(registration), field: '0' * 64})
        response = sql_bytes(actor, pin_sql, altered)
        ev.observe('W01', 'first-registration-' + field, False,
                   response.get('disposition') == 'refused' and response.get('reason_code') == 'expected_contract_mismatch')
    reg = sql_bytes(actor, pin_sql, registration)
    require(reg['disposition'] == 'committed' and reg['contract_id'] == ASYNC, 'register')
    require(sql_bytes(actor, pin_sql, registration)['disposition'] == 'replay', 'register_replay')
    for k in ('expected_surface_digest', 'expected_wit_source_digest', 'resolver_digest', 'contract_document_digest'):
        wrong = {**json.loads(registration), k: '0' * 64}
        refused = sql_bytes(actor, pin_sql, canonical(wrong))
        ev.observe('W01', 'pin-drift-' + k, False, refused['disposition'] in ('conflict', 'refused'),
                   response_digest=sha(canonical(refused)))
    body = json.loads(envelopes['a'])
    artifact = body['artifact_digest']
    ctx = independent_context()
    admission = str(uuid.uuid5(uuid.NAMESPACE_URL, f'v29-wasm-admission:{ctx}:{artifact}:{ASYNC}'))
    require(admission_count(reader) == 0, 'unexpected_admission')
    refuse_admit(ev, conns, 'no-policy', envelopes['a'], 'P7')
    old_cross(ev, loader, reader, data)
    for kind in ('core', 'host'):
        wrong = {**body, 'artifact_digest': sha(data[kind]), 'artifact_b64': base64.b64encode(data[kind]).decode()}
        refuse_admit(ev, conns, kind + '-under-async', canonical(wrong), 'W02')
    now = sql_one(reader, 'SELECT clock_timestamp()').astimezone(timezone.utc)
    policy = policy_for(artifact, now)
    login_checks(ev, conns, policy)
    ev.stage = 'live'
    forged_sources(ev, conns, body, policy)
    from datetime import timedelta
    future = (now + timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ')
    for code, changes in [
            ('production_activation_unavailable', {'environment': 'production'}),
            ('policy_expired', {'not_before': '2000-01-01T00:00:00Z', 'not_after': '2000-01-02T00:00:00Z'}),
            # Two independent time-window branches: a still-future window and a
            # window wider than the frozen seven-day maximum.
            ('policy_not_yet_valid', {'not_before': future, 'not_after':
                                      (now + timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M:%SZ')}),
            ('policy_window_too_long', {'not_before': (now - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                                        'not_after': (now + timedelta(days=8)).strftime('%Y-%m-%dT%H:%M:%SZ')}),
            ('malformed_envelope', {'target': 'other-arch'})]:
        response = sql_bytes(loader, publish_sql, canonical({**policy, **changes}))
        remaining = sql_one(reader, 'SELECT count(*) FROM pgagent_wasm.async_admission_policy')
        ev.observe('P7', code, False, response.get('disposition') == 'refused' and
                   response.get('reason_code') == code and remaining == 0,
                   refusal=response.get('reason_code'), policy_rows=remaining)
    expiry_controls(ev, conns, policy, body, admission, envelopes['a'])
    transaction = sql_bytes(loader, publish_sql, canonical(policy))
    require(transaction['disposition'] == 'committed' and transaction['revocation_generation'] == 0, 'policy_commit')
    policy_id = transaction['policy_id']
    require(sql_bytes(loader, publish_sql, canonical(policy))['disposition'] == 'replay', 'policy_replay')
    drift = sql_bytes(loader, publish_sql, canonical({**policy, 'build_id': str(uuid.uuid4())}))
    ev.observe('W04', 'policy-build-conflict', False, drift['disposition'] == 'conflict')
    refuse_admit(ev, conns, 'other-valid-artifact-no-grant', envelopes['b'], 'P7')
    for k, v in [('artifact_digest', '0' * 64), ('surface_digest', '0' * 64),
                 ('resolver_digest', json.loads((W / 'runtime_manifest.json').read_bytes())['resolver_digest']),
                 ('parser_coordinate', 'not-a-parser'), ('expected_contract_id', old.HOST_CONTRACT_ID)]:
        refuse_admit(ev, conns, 'tamper-' + k, canonical({**body, k: v}))
    require(admission_count(reader) == 0, 'negative_wrote_admission')
    accepted = sql_bytes(loader, admit_sql, envelopes['a'])
    ev.observe('W02', 'async-admission', True,
               accepted.get('disposition') == 'committed' and accepted.get('admission_id') == admission and
               admission_count(reader) == 1, observed_digest=sha(canonical(accepted)), expected_id=admission)
    replay = sql_bytes(loader, admit_sql, envelopes['a'])
    require(replay.get('disposition') == 'replay' and replay.get('admission_id') == admission, 'admission_replay')
    with reader.cursor() as cur:
        cur.execute('''SELECT admission_context_digest, artifact_digest, profile_id, resolver_digest,
                        surface_digest, section_digests, abi_coordinate FROM pgagent_wasm.artifact_admissions
                        WHERE admission_id=%s::uuid''', (admission,))
        rows = cur.fetchall()
    ev.observe('W03', 'sql-sections', True, rows == [(ctx, artifact, PROFILE, body['resolver_digest'],
               body['surface_digest'], aa.inspect(data['async'])['section_digests'], ASYNC)],
               actual_digest=sha(canonical(rows)))
    require(gate(reader, admission)['status'] == 'denied', 'approval_required')
    approval = {'v': 1, 'admission_id': admission, 'artifact_b64': body['artifact_b64'],
                **{key: policy[key] for key in ('build_id', 'environment', 'target')}}
    for k, patch in [('wrong-build', {'build_id': str(uuid.uuid4())}), ('production', {'environment': 'production'}),
                     ('other-bytes', {'artifact_b64': json.loads(envelopes['b'])['artifact_b64']}),
                     ('borrow-core', {'admission_id': old_ids['core']}), ('borrow-host', {'admission_id': old_ids['host']})]:
        reply = sql_bytes(loader, approve_sql, canonical({**approval, **patch}))
        ev.observe('W04', k, False, reply['disposition'] == 'refused' and gate(reader, admission)['status'] == 'denied',
                   response_digest=sha(canonical(reply)))
    reject_old_approve(ev, conns, approval, body, 'fresh')
    approved = sql_bytes(loader, approve_sql, canonical(approval))
    require(approved['disposition'] == 'committed', 'approval_commit')
    require(sql_bytes(loader, approve_sql, canonical(approval))['disposition'] == 'replay', 'approval_replay')
    require(gate(reader, admission)['status'] == 'denied', 'attestation_required')
    reject_old_approve(ev, conns, approval, body, 'replay')
    isolate_approval(ev, conns, approved['approval_id'], admission, old_approvals)
    attest = {'approval_id': approved['approval_id'], 'build_id': policy['build_id'],
              'evidence_digest': sha(envelopes['a']), 'v': 1}
    ev.observe('W04', 'loader-cannot-attest', False, denied(loader, attest_sql, (canonical(attest),)))
    for key in ('approval_id', 'build_id'):
        reply = sql_bytes(conns['witness'], attest_sql, canonical({**attest, key: str(uuid.uuid4())}))
        ev.observe('W04', 'invalid-attestation-' + key, False,
                   reply['disposition'] == 'refused' and gate(reader, admission)['status'] == 'denied')
    for kind, approval_id in old_approvals.items():
        reply = sql_bytes(conns['witness'], attest_sql, canonical({**attest, 'approval_id': approval_id}))
        ev.observe('W04', 'reuse-' + kind + '-approval', False,
                   reply['disposition'] == 'refused' and gate(reader, admission)['status'] == 'denied')
    attested = sql_bytes(conns['witness'], attest_sql, canonical(attest))
    require(attested['disposition'] == 'committed', 'attestation_commit')
    require(sql_bytes(conns['witness'], attest_sql, canonical(attest))['disposition'] == 'replay', 'attestation_replay')
    facts = gate(reader, admission)
    expected = dict(status='admitted', admission_id=admission, approval_id=approved['approval_id'],
                    attestation_id=attested['attestation_id'], profile_id=PROFILE, abi_coordinate=ASYNC,
                    artifact_digest=artifact, surface_digest=body['surface_digest'], build_id=policy['build_id'],
                    environment='qualification', target=policy['target'], execution='unavailable')
    with conns['racer'].cursor() as tx:
        tx.execute('BEGIN ISOLATION LEVEL REPEATABLE READ')
        try:
            snapshot = gate(conns['racer'], admission)
        finally:
            tx.execute('ROLLBACK')
    ev.observe('P7', 'stale-snapshot-closed', False, snapshot['status'] == 'denied',
               response_digest=sha(canonical(snapshot)))
    ev.observe('W04', 'exact-binding', True, all(facts.get(k) == v for k, v in expected.items()),
               binding_digest=sha(canonical(facts)), expected_digest=sha(canonical(expected)))
    conflict = sql_bytes(conns['witness'], attest_sql, canonical({**attest, 'evidence_digest': '0' * 64}))
    ev.observe('W04', 'evidence-conflict', False, conflict['disposition'] in ('conflict', 'refused') and
               gate(reader, admission) == facts)
    revoke = canonical({'environment': 'qualification', 'policy_id': policy_id,
                        'reason_digest': sha(b'qualification-complete'), 'v': 1})
    deleted = policy_revoke_race(ev, conns, policy_id, revoke, envelopes['a'], approval, attest)
    state = sql_one(reader, 'SELECT pgagent_wasm.async_admission_policy_decision(%s::uuid)', (policy_id,))
    ev.observe('P7', 'revoked', False, deleted['disposition'] == 'committed' and state['state'] == 'revoked' and
               state['revocation_generation'] == 1 and gate(reader, admission)['status'] == 'denied',
               generation=state['revocation_generation'])
    require(sql_bytes(loader, revoke_sql, revoke)['disposition'] == 'replay', 'revoke_replay')

    def relation_counts():
        return tuple(sql_one(reader, f'SELECT count(*) FROM {table}') for table in (
            'pgagent_wasm.async_admission_policy', 'pgagent_wasm.artifact_admissions',
            'v29_cordis.wasm_artifact_approvals', 'pgagent_wasm.async_admission_attestations'))

    for key, sql, doc in [('republish', publish_sql, policy), ('reapprove', approve_sql, approval),
                          ('reattest', attest_sql, attest)]:
        caller = conns['witness'] if key == 'reattest' else loader
        before = relation_counts()
        reply = sql_bytes(caller, sql, canonical(doc))
        after = relation_counts()
        ev.observe('P7', key, False, reply['disposition'] == 'refused' and
                   gate(reader, admission)['status'] == 'denied' and before == after,
                   before=before, after=after, response_digest=sha(canonical(reply)))
    refuse_admit(ev, conns, 'revoked-readmit', envelopes['a'], 'P7')
    return extra_builds(ev, conns, envelopes, now)


def check_legacy_resolvers(ev: Evidence, data: dict, work: Path) -> None:
    # Only historical test tools can resolve to a read-only sibling worktree.
    # Execute a private copy of the pinned bytes, never a caller-selected binary.
    for kind, location, resolver_pin, profile, version, parse in (
        ('core', 'g5-resolver-pin/gate-build/target/release/v29-dig-surface-resolver',
         'b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507', old.PROFILE_ID, '1.0.0', old.inspect),
        ('host', 'g7-1/host-resolver/pgagent_wasm_resolver',
         '223f43658652b372a9e584701659704eb6bbd2aaa3da29ae6a5c33154c05aecb', old.HOST_PROFILE_ID, '1.1.0', old.inspect_host),
    ):
        binary = work / ('resolver-' + kind)
        with binary.open('xb') as f:
            f.write(pinned((SCRATCH / location).resolve(strict=True), resolver_pin))
        binary.chmod(0o500)
        wit = W / 'contracts' / f'pgagent-fiber-{kind}-{version}-fiber' / 'expected.wit'
        for case, payload, reason in (
            ('positive', data[kind], None),
            ('async-typed', declare(data['a'], parse(data[kind])['declaration']), 'unsupported_type_kind'),
            ('async-profile', data['async'], 'unsupported_profile'),
        ):
            component = work / f'{kind}-{case}.wasm'
            with component.open('xb') as f:
                f.write(payload)
            cmd = [str(binary), 'resolve', '--mode', 'admit-' + kind, '--input', str(component),
                   '--expected-wit', str(wit), '--profile', profile]
            result = subprocess.run(cmd, capture_output=True, timeout=20, env={'LC_ALL': 'C', 'TZ': 'UTC'})
            facts = json.loads(result.stdout)
            expected = None if reason else old_contract(kind)['expected_surface_digest']
            ev.observe('W03', f'{kind}-{case}', not reason,
                       result.returncode == (2 if reason else 0) and facts.get('reason_code') == reason and
                       facts['status'] == ('rejected' if reason else 'ok') and facts.get('surface_digest') == expected,
                       resolver_digest=resolver_pin, artifact_digest=sha(payload), argv=cmd,
                       exit_code=result.returncode, output_digest=sha(result.stdout), reason=reason)


def resolver_controls(ev: Evidence, data: dict, work: Path) -> None:
    from v29.wasm.pgagent_wasm import async_admission as aa
    identity = aa.verify_pins()
    binary = aa.resolver_binary()
    pinned(binary, identity['resolver_digest'])
    wit = CONTRACT / 'expected.wit'
    source = pinned(wit, WIT)
    env = {'LC_ALL': 'C', 'TZ': 'UTC', 'PATH': os.environ['PATH']}

    with patch.object(aa, 'BUILD_CACHE', work / 'no-resolver'), patch.object(aa.subprocess, 'run') as untrusted:
        try:
            aa.build_async_envelope(data['async'])
        except aa.AdmissionReject as exc:
            ev.observe('W01', 'resolver-absent-no-build', False,
                       exc.reason == 'resolver_binary_missing' and not untrusted.called,
                       subprocess_calls=untrusted.call_count)
        else:
            raise AssertionError('unverified_resolver_selected')

    def invoke(name, args, reason=None):
        cmd = [str(binary), *map(str, args)]
        r = subprocess.run(cmd, capture_output=True, timeout=20, env=env)
        body = json.loads(r.stdout)
        ok = (r.returncode == 2 and body['status'] == 'rejected' and body['reason_code'] == reason
              and body.get('surface_digest') is None) if reason else r.returncode == 0
        ev.observe('W01', 'cli-' + name, not reason, ok, argv=cmd, exit_code=r.returncode,
                   reason=body.get('reason_code'), output_digest=sha(r.stdout), resolver_digest=identity['resolver_digest'])
        return body

    version = invoke('version', ['version'])
    facts = dict(profile_version=PROFILE, package='pgagent:fiber-async', version='1.0.0', world='fiber',
                 parser_coordinate=old.PARSER, cargo_lock_sha256=sha((W / 'async_resolver/Cargo.lock').read_bytes()),
                 contract_id=ASYNC, resolver_version='0.1.0', surface_model_version=1,
                 imports=DECLARATION['imports'], exports=DECLARATION['exports'], capabilities=DECLARATION['capabilities'])
    require(all(version.get(k) == v for k, v in facts.items()), 'resolver_version')
    expect = ['resolve', '--mode', 'expected', '--expected-wit', wit, '--world', 'fiber']
    output = work / 'expected.bin'
    parsed = invoke('expected', [*expect, '--out-canonical', output])
    require(parsed['status'] == 'ok' and parsed['binding_sufficient_for_admission'] is False and
            parsed['expected_wit_source_sha256'] == WIT and
            parsed['expected_wit_source_digest'] == identity['expected_wit_source_digest'] and
            parsed['surface_digest'] == identity['expected_surface_digest'], 'expected_independent')
    model = pinned(output, parsed['canonical_payload_sha256'])
    require(len(model) == parsed['canonical_payload_len'] == 582, 'canonical_size')
    artifacts = identity['manifest']['qualified_artifacts']['artifacts']
    require(len(artifacts) == len(DECLARED), 'qualified_inventory')
    for role in DECLARED:
        record, = (entry for entry in artifacts if entry['role'] == role)
        require(record['declared_sha256'] == DECLARED[role] and record['raw_sha256'] == sha(data[role]) and
                record['raw_size_bytes'] == len(data[role]) and record['declared_size_bytes'] == len(declare(data[role]))
                and record['canonical_payload_sha256'] == sha(model) and record['canonical_payload_len'] == len(model)
                and record['declaration_sha256'] == sha(canonical(DECLARATION)), 'qualified_binding')
        actual = work / (role + '.wasm')
        actual.write_bytes(declare(data[role]))
        out = work / (role + '.bin')
        result = invoke('payload-' + role, ['resolve', '--mode', 'admit-async', '--expected-wit', wit,
                                          '--input', actual, '--out-canonical', out])
        ev.observe('W03', 'payload-match-' + role, True, result['coordinates_agree'] is True and
                   result['binding_sufficient_for_admission'] is True and result['expected_contract']['surface_match'] is True
                   and result['surface_digest'] == parsed['surface_digest'] and out.read_bytes() == model,
                   expected_digest=sha(model), actual_digest=sha(out.read_bytes()))
    for flag, arg, reason in [('profile', 'bogus', 'unsupported_profile'),
                              ('parser-coordinate', 'bogus', 'unsupported_parser_coordinate'),
                              ('model-version', '2', 'unsupported_surface_model_version'),
                              ('max-input-bytes', '65537', 'input_cap_exceeds_contract'),
                              ('require-abi', 'wrong', 'abi_not_admitted'),
                              ('require-world', 'wrong', 'abi_not_admitted')]:
        invoke('wrong-' + flag, [*expect, '--' + flag, arg], reason)
    recursive = work / 'recursive.wit'
    recursive.write_bytes(source.replace(b'world fiber {', b'world fiber {\n type recursive = list<recursive>;'))
    for mode in ('expected', 'admit-async'):
        args = ['resolve', '--mode', mode, '--world', 'fiber']
        if mode == 'admit-async':
            args += ['--input', work / 'a.wasm']
        invoke(mode + '-recursive-source', [*args, '--expected-wit', recursive], 'expected_contract_invalid')
        invoke(mode + '-depth-over', [*args, '--expected-wit', wit, '--max-depth', '1'], 'depth_cap_exceeded')
        at_limit = invoke(mode + '-depth-at', [*args, '--expected-wit', wit, '--max-depth', '2'])
        require(at_limit['surface_digest'] == parsed['surface_digest'], 'depth_boundary')
    for key, value in [('canonical_payload_sha256', '0' * 64), ('canonical_payload_len', len(model) + 1)]:
        changed = json.loads(canonical(identity['manifest']))
        for candidate in changed['qualified_artifacts']['artifacts']:
            candidate[key] = value
        # Change *all four* together in a private test double. Agreement with
        # each other must not substitute for the independent resolver result.
        block = changed['qualified_artifacts']
        for stage, refusal in [('set', 'g9_0_pin_mismatch'), ('fact', 'resolver_output_unexpected')]:
            if stage == 'fact':
                # Recompute the set checksum so only comparison against actual
                # canonical bytes can reject the common drift.
                block['set_sha256'] = sha(canonical({k: block[k] for k in (
                    'artifacts', 'declaration', 'resolver_binding', 'trusted_source')}))
            with patch.object(aa, 'load_manifest', return_value=changed):
                try:
                    aa.build_async_envelope(data['async'])
                except aa.AdmissionReject as exc:
                    ev.observe('W03', f'common-drift-{stage}-{key}', False,
                               exc.reason == refusal, refusal=exc.reason)
                else:
                    raise AssertionError('common_canonical_drift_accepted')
    limit = work / 'large.wit'
    limit.write_bytes(source.ljust(65537))
    invoke('wit-cap', ['resolve', '--mode', 'expected', '--expected-wit', limit], 'expected_contract_too_large')
    for key, replacement in [('list', b'list<future<u8>>'), ('nested', b'future<future<u32>>'),
                             ('stream', b'stream<stream<u8>>'), ('option', b'option<future<u32>>'),
                             ('tuple', b'tuple<u8, stream<u8>>'), ('record', b'container')]:
        content = source.replace(b'value: future<u32>', b'value: ' + replacement, 1)
        if key == 'record':
            content = content.replace(b'world fiber {', b'world fiber {\n record container { f: future<u32> }')
        other = work / (key + '.wit')
        other.write_bytes(content)
        # A world-level record also declares a named type. That forbidden
        # external is rejected before the async type walker, on both paths.
        invoke(key + '-expected', ['resolve', '--mode', 'expected', '--expected-wit', other],
               'imports_mismatch' if key == 'record' else 'nested_async_type_forbidden')
        core = work / (key + '.core.wasm')
        tool = Path('/opt/homebrew/bin/wasm-tools').resolve(strict=True)
        pinned(tool, '57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518')
        subprocess.run([tool, 'component', 'embed', other, '--dummy-names', 'legacy', '--async-callback', '-o', core],
                       capture_output=True, check=True, timeout=20, env=env)
        guest = subprocess.run([tool, 'component', 'new', core], capture_output=True, check=True,
                               timeout=20, env=env).stdout
        bad = work / (key + '-nested.wasm')
        bad.write_bytes(declare(guest))
        invoke(key + '-guest', ['resolve', '--mode', 'admit-async', '--input', bad, '--expected-wit', wit],
               'external_kind_not_allowed' if key == 'record' else 'nested_async_type_forbidden')
    for name, malformed, reason in [
        ('duplicate-root', b'{"schema_version":1,' + canonical(DECLARATION)[1:], 'duplicate_key'),
        ('duplicate-nested', canonical(DECLARATION).replace(b'"world":', b'"world":"fiber","world":'), 'duplicate_key'),
        ('control-del', canonical({**DECLARATION, 'imports': ['invoke', 'query' + chr(127)]}), 'invalid_string'),
        ('control-c1', canonical({**DECLARATION, 'imports': ['invoke', 'query' + chr(133)]}), 'invalid_string'),
    ]:
        try:
            aa.parse_declaration(malformed)
        except aa.AdmissionReject as exc:
            ev.observe('W01', name, False, exc.reason == reason, refusal=exc.reason, digest=sha(malformed))
        else:
            raise AssertionError('malformed_declaration_accepted')
    underlying = subprocess.run
    for verb in ('version', 'resolve'):
        for key, error, reason in [
            ('timeout', subprocess.TimeoutExpired('resolver', 1), 'resolver_timeout'),
            ('bad-encoding', UnicodeDecodeError('utf8', bytes([255]), 0, 1, 'test'), 'resolver_result_invalid'),
        ]:
            def fail_at(cmd, **kwargs):
                require(set(kwargs['env']) == {'LC_ALL', 'LANG', 'PATH'}, 'unexpected_child_environment')
                if cmd[1] == verb:
                    raise error
                return underlying(cmd, **kwargs)

            with patch.object(aa.subprocess, 'run', side_effect=fail_at) as transport:
                try:
                    aa.resolve_async(data['async'])
                except aa.AdmissionReject as exc:
                    ev.observe('W01', f'transport-{verb}-{key}', False,
                               exc.reason == reason and transport.call_count == (1 if verb == 'version' else 2),
                               refusal=exc.reason, calls=transport.call_count)
                else:
                    raise AssertionError('transport_failure_accepted')


def restart_checks(ev, cluster, logins, initial, active, envelope):
    """Non-production negative: same PG data, new postmaster, no re-enrollment."""
    ev.stage = 'database-copy'
    policy, policy_id, admission, approval, attestation = active
    ctl = str(cluster.install_dir / 'bin/pg_ctl')
    common = [ctl, '-D', str(cluster.data_dir)]
    # Deliberately repeat even the original nonsecret startup label. The
    # immutable postmaster lifetime must still fail independently.
    label = initial['cluster_name']
    require(label.startswith('g9q_') and len(label) == 36 and all(x in '0123456789abcdef' for x in label[4:]),
            'unsafe_cluster_label')
    # Copy the actual committed database, including identity and policy. The
    # postmaster and all role memberships stay unchanged. No direct DML is used.
    new_db = 'g9_copy_' + uuid.uuid4().hex
    db._run_copied_binary([str(cluster.install_dir / 'bin/createdb'), '-h', str(cluster.socket_dir),
                           '-p', str(cluster.port), '-U', db.BOOTSTRAP_USER, '-T', cluster.database, new_db])
    peer = replace(cluster, database=new_db)
    with closing(peer.connect(login=logins['reader'])) as reader:
        reader.autocommit = True
        require(sql_one(reader, 'SELECT pg_postmaster_start_time()=%s::timestamptz',
                        (initial['postmaster_start_time'],)), 'unexpected_postmaster')
        require(sql_one(reader, 'SELECT oid::text FROM pg_database WHERE datname=current_database()')
                != str(initial['database_oid']), 'copy_same_oid')
        copied = sql_one(reader, 'SELECT pgagent_wasm.async_qualification_identity()')
        require(sql_one(reader, 'SELECT identity_digest FROM pgagent_wasm.async_provisioning_identity')
                == initial['identity_digest'], 'copy_not_complete')
        ev.observe('P7', 'physical-database-copy', False,
                   copied.get('status') == 'refused' and copied.get('reason_code') == 'qualification_identity_drift'
                   and admission_count(reader) == 4 and gate(reader, admission)['status'] == 'denied',
                   environment_digest=initial['identity_digest'], backend_pid=reader.get_backend_pid())
    ev.stage = 'postmaster-restart'
    db._run_copied_binary([*common, '-m', 'fast', '-w', 'stop'], timeout=30)
    flags = f"-k {cluster.socket_dir} -c listen_addresses='' -p {cluster.port} -c cluster_name={label}"
    db._run_copied_binary([*common, '-l', str(cluster.root / 'postgres.log'), '-o', flags, '-w', 'start'], timeout=90)
    with ExitStack() as stack:
        conns = {}
        for role in ('reader', 'loader', 'witness', 'migration'):
            conn = stack.enter_context(closing(cluster.connect(login=logins[role])))
            conn.autocommit = True
            conns[role] = conn
        reader, loader = conns['reader'], conns['loader']
        require(sql_one(reader, "SELECT current_setting('cluster_name')") == label, 'label_not_replayed')
        require(sql_one(reader, 'SELECT pg_postmaster_start_time() <> %s::timestamptz',
                        (initial['postmaster_start_time'],)), 'same_postmaster')
        require(sql_one(reader, 'SELECT pgagent_wasm.async_qualification_identity()')['status'] == 'refused',
                'unexpected_rebind')
        require(sql_one(reader, 'SELECT count(*) FROM pgagent_wasm.async_admission_attestations '
                        'WHERE approval_id=%s', (attestation['approval_id'],)) == 1, 'lost_grant')
        require(admission_count(reader) == 4, 'lost_admissions')
        for name, subject, fn, arg in [
            ('publish', 'loader', 'async_admission_policy_publish', canonical(policy)),
            ('admit', 'loader', 'artifact_admit', envelope),
            ('approve', 'loader', 'async_admission_approve', canonical(approval)),
            ('attest', 'witness', 'async_admission_attest', canonical(attestation)),
        ]:
            answer = sql_bytes(conns[subject], f'SELECT pgagent_wasm.{fn}(%s)', arg)
            ev.observe('P7', 'restart-' + name, False, answer.get('disposition') == 'refused' and
                       answer.get('reason_code') not in (None, 'malformed_envelope'),
                       response_digest=sha(canonical(answer)))
        decision = gate(reader, admission)
        ev.observe('P7', 'restart-gate', False, decision['status'] == 'denied',
                   response_digest=sha(canonical(decision)))
        revoke = canonical({'environment': 'qualification', 'policy_id': policy_id,
                            'reason_digest': sha(b'restarted'), 'v': 1})
        reply = sql_bytes(loader, 'SELECT pgagent_wasm.async_admission_policy_revoke(%s)', revoke)
        ev.observe('P7', 'restart-still-revocable', True, reply['disposition'] == 'committed' and
                   reply['revocation_generation'] == 1 and gate(reader, admission)['status'] == 'denied')


def run_live(ev: Evidence, data: dict, envelopes: dict, registration: bytes, work: Path) -> None:
    label = 'async-admission'
    db.SCRATCH_ROOT = work
    expected = work / 'pg' / db._scratch_root_name(ev.run, label)
    socket = db._scratch_socket_dir(ev.run, label)
    require(not expected.exists() and not socket.exists(), 'cluster_collision')
    cluster = db.ScratchCluster.create(ev.run, label, g9_qualification=True)
    ev.database = cluster.database
    try:
        require(cluster.root.resolve() == expected and cluster.socket_dir == socket, 'cluster_path')
        db._assert_async_staging_bytes()
        db._stage_g5_executor_extension(cluster.install_dir)
        db._assert_async_staged_target(cluster.install_dir)
        with ExitStack() as stack:
            admin = stack.enter_context(closing(cluster.connect()))
            require(db._check_server_version(admin)[1] == 180004, 'pg_version')
            admin.rollback()
            registry = db._load_step_registry(profile='g9')
            admission_registry = replace(
                registry,
                steps={version: step for version, step in registry.steps.items() if version not in {35, 36}},
                declarations={version: declaration for version, declaration in registry.declarations.items() if version not in {35, 36}},
            )
            ev.versions = db._apply_registered_steps(admin, db._load_step_registry(profile='g7'))
            require(ev.versions == [1, 2, 3, 4, 5, *range(7, 29)], 'predecessor_versions')
            previous = catalog_snapshot(admin)
            ev.versions.extend(db._apply_registered_steps(admin, admission_registry))
            require(ev.versions == [1, 2, 3, 4, 5, *range(7, 29), 34], 'admission_versions')
            require(db._apply_registered_steps(admin, admission_registry) == [], 'empty_replay')
            ev.stage = 'predecessor-and-ddl-trust'
            current = catalog_snapshot(admin)
            check_predecessor(ev, previous, current)
            conns = connect_roles(stack, cluster, admin)
            check_ddl_roles(ev, conns)
            before = execution_counts(admin)
            initial = sql_one(conns['reader'], 'SELECT pgagent_wasm.async_qualification_identity()')
            require(initial['status'] == 'qualified', 'instance_binding')
            logins = {key: sql_one(conn, 'SELECT session_user') for key, conn in conns.items()}
            with conns['loader'].cursor() as cursor:
                for table in ('async_admission_policy', 'async_provisioning_identity',
                              'async_admission_attestations', 'wasm_artifact_approvals', 'artifact_admissions',
                              'artifact_admission_rejections', 'expected_wit_contracts'):
                    cursor.execute(f'CREATE TEMP TABLE {table} (marker integer)')
                cursor.execute('SET search_path=pg_temp,public,pg_catalog')
            require(sql_one(conns['loader'], "SELECT to_regclass('artifact_admissions')="
                            "to_regclass('pg_temp.artifact_admissions')"), 'shadow_control_not_active')
            active = live_checks(ev, conns, data, envelopes, registration)
            ev.observe('P7', 'temp-shadow-isolation', False,
                       sql_one(conns['loader'], 'SELECT count(*) FROM artifact_admissions') == 0
                       and admission_count(conns['reader']) == len(DECLARED))
            require(catalog_snapshot(admin) == current, 'post_admission_catalog_drift')
            check_execution_isolation(ev, admin, conns['reader'])
            after = execution_counts(admin)
            ev.observe('P7', 'no-execution-facts', False, before == after, before=before, after=after)
        restart_checks(ev, cluster, logins, initial, active, envelopes['c17'])
    finally:
        require(cluster.root.resolve() == expected and cluster.socket_dir == socket and
                not cluster.root.is_symlink() and not socket.is_symlink(), 'cluster_ownership')
        ev.cleanup = cluster.cleanup_proof
        cluster.close()
        require(cluster.destroy() and db._cleanup_proof_ok(ev.cleanup), 'cluster_cleanup')


def source_digest() -> str:
    paths = (
        Path(__file__).resolve(), ROOT / 'v29/migrations.py', W / 'migrations.py', W / 'async_admission.py',
        W / 'async_expected_contract_manifest.json', W / 'async_ddl_manifest.json', W / 'sql/schema_v8_async.sql',
        W / 'async_resolver/src/main.rs', W / 'async_resolver/Cargo.toml', W / 'async_resolver/Cargo.lock',
        W / 'async_resolver/build.py', W / 'async_resolver/rust-toolchain.toml', CONTRACT / 'contract.json',
        CONTRACT / 'expected.wit', CONTRACT / 'provenance.md', ROOT / 'v29/tests/test_g9_registry.py',
    )
    return sha(canonical({str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in paths}))


def main() -> int:
    if sys.argv[1:] or not __debug__:
        return 2
    os.umask(0o077)
    for key in list(os.environ):
        if key not in ('PATH', 'HOME', 'TMPDIR', 'G9_E_BUNDLE', 'G9_ROUND', 'VIRTUAL_ENV', 'PGRX_PG_CONFIG_PATH'):
            del os.environ[key]
    os.environ.update(CARGO_NET_OFFLINE='true', CLANG_NO_DEFAULT_CONFIG='1', UV_OFFLINE='1', LC_ALL='C', TZ='UTC')
    ev = Evidence()
    code = 1
    vector_counts = {}
    info = {'candidate_sha': ev.head, 'dirty_tree_digest': ev.dirty, 'profile': 'g9', 'lane': 'admission-only',
            'argv': ['uv', 'run', '--frozen', 'python', 'v29/tests/test_g9_async_static.py'],
            'run': ev.run, 'round': ev.phase, 'upstream_bundle': BUNDLE, 'native_entered': None}
    try:
        from v29.wasm.pgagent_wasm import async_admission as aa
        frozen()
        data = fixtures()
        identity = aa.verify_pins()
        manifest = aa.load_manifest()
        info.update(source_tree_digest=source_digest(), resolver_digest=identity['resolver_digest'],
                    component_digest={k: sha(v) for k, v in data.items()},
                    toolchain=manifest['resolver']['toolchain'], vendor_digest=manifest['resolver']['vendor']['inventory_sha256'],
                    engine_fingerprint=manifest['target_configuration']['engine']['engine_fingerprint'],
                    lock_digest=sha((W / 'async_resolver/Cargo.lock').read_bytes()), probe_version=max(db.MIGRATION_CATALOG)+1)
        # Resolve and hash every artifact before creating any database connection.
        _, envelopes = static_checks(ev, data)
        registration = aa.registration_bytes()
        with tempfile.TemporaryDirectory(prefix='g9-admission-') as tmp:
            work = Path(tmp).resolve()
            check_legacy_resolvers(ev, data, work)
            resolver_controls(ev, data, work)
            ev.stage = 'registry'
            run_live(ev, data, envelopes, registration, work)
        frozen()
        require(ev.git('rev-parse', 'HEAD').decode().strip() == ev.head and sha(ev.git('diff', '--binary', 'HEAD')) == ev.dirty,
                'candidate_drift')
        require(source_digest() == info['source_tree_digest'], 'source_drift')
        for i, (key, digest) in enumerate(ev.cases.items(), 1):
            case = json.loads(pinned(ev.out / f'{i:03d}.json', digest))
            require(case['case_id'] == key and case['batch_index'] == i, 'evidence_binding')
        for vector in ('W01', 'W02', 'W03', 'W04', 'P7'):
            cases = [json.loads((ev.out / f'{i:03d}.json').read_bytes()) for i, name in enumerate(ev.cases, 1)
                     if name.startswith(vector + ':')]
            require({row['positive'] for row in cases} == {True, False} and
                    all(row['verdict'] == 'PASS' for row in cases), 'missing_controls')
            vector_counts[vector] = len(cases)
        require(sum(vector_counts.values()) == len(ev.cases), 'case_count')
        code = 0
    except Exception as exc:
        frames = traceback.extract_tb(exc.__traceback__)
        tb = frames[-1]
        info['failure'] = {'type': type(exc).__name__, 'source': Path(tb.filename).name, 'line': tb.lineno,
                           'frames': [(Path(t.filename).name, t.lineno) for t in frames[-5:]],
                           'sqlstate': getattr(exc, 'pgcode', None), 'error_digest': sha(str(exc).encode())}
        if isinstance(exc, AssertionError) and tb.filename == __file__:
            info['failure']['check'] = str(exc)[:80]
        if isinstance(exc, FileNotFoundError):
            code = 2
    status = {0: 'PASS', 1: 'FAIL', 2: 'BLOCKED'}[code]
    info.update(exit_code=code, cases=len(ev.cases), vectors=vector_counts, records=ev.cases,
                elapsed_ns=time.monotonic_ns() - ev.started, stage=ev.stage, db_run_id=ev.database,
                applied_versions=ev.versions, cleanup_proof=ev.cleanup, judgement={'status': status})
    checksum = ev.write('result.json', info)
    print(json.dumps({'run': ev.run, 'digest': checksum, 'cases': len(ev.cases), 'vectors': vector_counts,
                      'status': status, 'failure': info.get('failure'), 'cleanup': ev.cleanup}, sort_keys=True))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
