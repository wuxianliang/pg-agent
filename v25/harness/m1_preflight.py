"""P0 PG-text reachability probe; deliberately not an M1 acceptance runner.

Only synthetic descriptors are inspected. The guarded child receives the
fixture DSN on stdin, never argv/environment/evidence. No backend is spawned.
An additional PG-text difference blocks P0 with exit 1; missing capability is
UNVERIFIED/2. Neither outcome permits Rust admission or a milestone commit.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import copy
from dataclasses import asdict
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import (  # noqa: E402
    Cancelled, ContractError, EvidenceStore, Result, Unverified,
    cancellation_scope, canonical, clean_env, sha256, source_identity,
)
from v25.harness.fixture import PrivateFixture  # noqa: E402
from v25.harness.network_guard import guarded_command, probe_guard  # noqa: E402
from v24.host.canonical import descriptor_digest, pg_jsonb_text  # noqa: E402
from v24.host.descriptor import DescriptorError, parse_descriptor, validate_descriptor  # noqa: E402
from v24.host.registry import (  # noqa: E402
    ApprovedAdapter, ApprovedAdapterRegistry, ApprovedTool, RegistryError,
)
from v24.host.renderers import RENDERERS  # noqa: E402

CASES = (
    ('integer', '1'), ('integer_zero', '0'), ('float_integer', '1.0'),
    ('float_zero', '0.0'), ('negative_zero', '-0.0'), ('fraction', '1.25'),
    ('small_exponent', '1e-5'), ('negative_exponent', '-1e-5'),
    ('large_exponent', '1e16'), ('negative_large_exponent', '-1e16'),
    ('safe_integer', '9007199254740991'), ('wide_integer', '9007199254740993'),
)


def _v2_descriptor():
    renderer = RENDERERS.by_id('v24.text.plain', 1)
    if renderer is None:
        raise ContractError('p0_renderer_missing')
    return {'v': 2, 'tool': {
        'key': 'p0.probe', 'description': 'Synthetic P0 probe',
        'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
        'output_schema': {'type': 'string'}, 'render': asdict(renderer.ref),
        'limits': {'timeout_ms': 5000, 'max_args_bytes': 4096,
                   'max_value_bytes': 4096, 'max_content_bytes': 4096, 'max_meta_bytes': 1024},
        'concurrency': 'parallel', 'replay_class': 'read_only',
        'annotations': {'read_only': True, 'destructive': False,
                        'idempotent': True, 'open_world': False},
    }}


def _rejected(call):
    try:
        call()
    except DescriptorError as exc:
        if exc.reason != 'invalid_descriptor':
            raise ContractError('p0_unexpected_descriptor_reason') from None
        return True
    return False


def _legacy_descriptor(value):
    return {'v': 1, 'tool': {'description': 'Synthetic P0 probe', 'parameters': {
        'type': 'object', 'properties': {
            'x': {'type': 'number', 'default': value, 'enum': [value]},
        },
    }}}


def _adapter(descriptor, directory, digest):
    return ApprovedAdapter(
        adapter_id='p0-synthetic', language='node', identity='p0.synthetic', version='1',
        manifest_digest='1' * 64, artifact_digest='2' * 64, adapter_digest='3' * 64,
        descriptor_digest=digest, argv=('/p0-not-executed/node', '/p0-not-executed/probe.mjs'),
        cwd=str(directory), environment_allowlist=(), tool_key='p0.probe',
        description=descriptor['tool']['description'], parameters=descriptor['tool']['parameters'],
    )


def approval_reachability(value, directory, *, pg_digest=None):
    """Exercise actual Python constructors and install/pin lookup, without IO."""
    descriptor = _legacy_descriptor(value)
    digest = descriptor_digest(descriptor)
    stages = {}
    reasons = {}

    def observe(name, call):
        try:
            result = call()
        except RegistryError:
            stages[name] = False
            reasons[name] = 'registry_rejected'
            return None
        stages[name] = True
        reasons[name] = 'accepted'
        return result

    observe('legacy_tool', lambda: ApprovedTool(
        key='p0.probe', descriptor=descriptor, descriptor_digest=digest,
        timeout_ms=5000, render=None, output_schema=None))
    entry = observe('legacy_adapter', lambda: _adapter(descriptor, directory, digest))
    if entry is not None:
        install = dict(zip(('identity', 'version', 'manifest_digest', 'artifact_digest',
                            'adapter_digest'), entry.canonical_key()))
        pin = {'key': 'p0.probe', 'descriptor': descriptor, 'descriptor_digest': digest}
        registry = ApprovedAdapterRegistry((entry,))
        observe('legacy_pin', lambda: registry.match_pin(install, pin))
        observe('legacy_binding', lambda: registry.match_tool(install, pin, 'p0.probe'))
    else:
        for name in ('legacy_pin', 'legacy_binding'):
            stages[name] = False
            reasons[name] = 'upstream_rejected'
    if pg_digest is not None:
        observe('pg_digest_original_input', lambda: _adapter(descriptor, directory, pg_digest))

    # Positive control: a completely valid v2 descriptor passes before mutation.
    base = _v2_descriptor()
    validate_descriptor(base)
    parse_descriptor(json.dumps(base))
    checks = {}
    for field in ('default', 'enum'):
        changed = copy.deepcopy(base)
        changed['tool']['parameters']['properties']['x'] = {
            'type': 'integer', field: [value] if field == 'enum' else value,
        }
        checks[field] = _rejected(lambda: validate_descriptor(changed))
    # Add the numeric value at a known leaf; parser rejection is independent
    # of descriptor shape and is not used as proof of constructor rejection.
    checks['strict_parser'] = _rejected(lambda: parse_descriptor('{"x":' + json.dumps(value) + '}'))
    return descriptor, dict(stages, reasons=reasons, v2_rejected=checks)


def _normalize_negative_zero(value):
    if isinstance(value, dict):
        return {key: _normalize_negative_zero(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalize_negative_zero(item) for item in value]
    if type(value) is float and value == 0 and math.copysign(1, value) < 0:
        return 0.0
    return value


def classify_pair(document, actual):
    helper = pg_jsonb_text(document)
    if helper == actual:
        return 'equal'
    revised = pg_jsonb_text(_normalize_negative_zero(document))
    if helper != revised and revised == actual:
        return 'DEV-M1-1'
    return 'additional_pg_text_difference'


def probe_pairs(connection, directory):
    rows = []
    for name, lexical in CASES:
        value = json.loads(lexical)
        descriptor = _legacy_descriptor(value)
        for shape, document in (('scalar', {'x': value}), ('legacy_descriptor', descriptor)):
            raw = json.dumps(document, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
            with connection.cursor() as cursor:
                cursor.execute('SELECT %s::jsonb::text', (raw,))
                actual = cursor.fetchone()[0]
            connection.commit()
            helper = pg_jsonb_text(document)
            _, reachability = approval_reachability(
                value, directory, pg_digest=sha256(actual.encode()) if shape == 'legacy_descriptor' else None)
            rows.append(dict(id=f'P0-PG-{name}-{shape}', input=raw,
                             helper_text=helper, postgres_text=actual,
                             helper_sha256=sha256(helper.encode()),
                             postgres_sha256=sha256(actual.encode()),
                             classification=classify_pair(document, actual),
                             reachability=reachability))
    return rows


def _pg_child():
    import psycopg2
    # Private, single-use probe configuration. Never echo exceptions or DSN.
    config = json.load(sys.stdin)
    with tempfile.TemporaryDirectory(prefix='v25-m1-p0-approval-') as directory:
        with closing(psycopg2.connect(config['dsn'])) as connection:
            rows = probe_pairs(connection, Path(directory))
    print(json.dumps({'rows': rows}, ensure_ascii=False, allow_nan=False))
    return 0


def evaluate(rows):
    try:
        return _evaluate(rows)
    except (KeyError, TypeError, ValueError, AttributeError):
        raise ContractError('p0_rows_malformed') from None


def _evaluate(rows):
    expected_ids = {f'P0-PG-{name}-{shape}' for name, _ in CASES
                    for shape in ('scalar', 'legacy_descriptor')}
    if len(rows) != len(expected_ids) or {row['id'] for row in rows} != expected_ids:
        raise ContractError('p0_case_set_mismatch')
    result = Result()
    expected_inputs = {}
    for name, lexical in CASES:
        value = json.loads(lexical)
        expected_inputs[f'P0-PG-{name}-scalar'] = {'x': value}
        expected_inputs[f'P0-PG-{name}-legacy_descriptor'] = _legacy_descriptor(value)
    for row in rows:
        document = json.loads(row['input'])
        if canonical(document) != canonical(expected_inputs[row['id']]):
            raise ContractError('p0_input_binding')
        reachability = row['reachability']
        stages = ['legacy_adapter', 'legacy_tool', 'legacy_pin', 'legacy_binding']
        if row['id'].endswith('-legacy_descriptor'):
            stages.append('pg_digest_original_input')
        for key in stages:
            accepted = reachability.get(key)
            reason = reachability['reasons'].get(key)
            if (type(accepted) is not bool
                    or reason not in ('accepted', 'registry_rejected', 'upstream_rejected')
                    or accepted != (reason == 'accepted')):
                raise ContractError('p0_legacy_reachability')
        value = (document['x'] if 'x' in document
                 else document['tool']['parameters']['properties']['x']['default'])
        reject_number = type(value) is float or abs(value) > 2**53 - 1
        if reachability['v2_rejected'] != dict(
                default=True, enum=reject_number, strict_parser=reject_number):
            raise ContractError('p0_v2_reachability')
        helper = pg_jsonb_text(document)
        if (row['helper_text'] != helper
                or row['helper_sha256'] != sha256(helper.encode())
                or row['postgres_sha256'] != sha256(row['postgres_text'].encode())
                or row['classification'] != classify_pair(document, row['postgres_text'])):
            raise ContractError('p0_pair_integrity')
        if row['classification'] == 'additional_pg_text_difference':
            result.fail('P0_PG_TEXT_REVISION_REQUIRED:' + row['id'])
    return result


_CHILD_MISSING = frozenset(('ImportError', 'ModuleNotFoundError', 'FileNotFoundError',
                            'OperationalError', 'InterfaceError', 'PermissionError'))
_CHILD_ERRORS = _CHILD_MISSING | {'ContractError', 'ValueError', 'TypeError', 'KeyError', 'probe_error'}


def _child_rows(child, report):
    if child.returncode or child.stderr:
        allowed = {'p0_pg_child_error:' + name for name in _CHILD_ERRORS}
        code = child.stderr.decode('ascii', errors='replace').strip()
        report['child_error'] = code if code in allowed else 'p0_child_failure'
        if child.returncode == 2 and code in {'p0_pg_child_error:' + name for name in _CHILD_MISSING}:
            raise Unverified('p0_child_prerequisite_unavailable')
        raise ContractError('p0_guarded_pg_child_failed')
    return json.loads(child.stdout)['rows']


def run(store):
    manifest = json.loads((ROOT / 'v25/gate/source_manifest.json').read_text())
    before = source_identity(manifest)
    plan = ROOT / 'docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md'
    plan_sha = sha256(plan.read_bytes())
    report = dict(format='v25-m1-p0-pg-text', v=1, milestone='M1', complete=False,
                  milestone_acceptance=False, scope='P0 only; no Rust readiness or runtime acceptance',
                  plan_sha256=plan_sha, source_before=before)
    try:
        report['guard'] = probe_guard()
        from psycopg2.extensions import parse_dsn
        with PrivateFixture() as fixture:
            params = parse_dsn(fixture.db.admin_dsn)
            socket_path = Path(params['host']) / ('.s.PGSQL.' + params.get('port', '5432'))
            environment = clean_env()
            # This child uses an existing private DB; it must not inherit the
            # fixture's setup-only sitecustomize/server bootstrap.
            environment['PYTHONPATH'] = str(ROOT)
            guarded = guarded_command(
                [sys.executable, str(Path(__file__).resolve()), '--pg-child'],
                environment, [socket_path],
            )
            child = subprocess.run(guarded.argv, env=guarded.environment,
                                   input=json.dumps({'dsn': fixture.db.admin_dsn}).encode(),
                                   capture_output=True, timeout=60)
            report['rows'] = _child_rows(child, report)
            report['pg_guard_profile_sha256'] = guarded.profile_sha256
            report['server_version_num'] = fixture.server_version_num
        result = evaluate(report['rows'])
    except Cancelled:
        raise
    except (ImportError, FileNotFoundError, Unverified):
        result = Result()
        result.missing('p0_prerequisite_unavailable')
    except ContractError as exc:
        result = Result()
        reason = str(exc)
        if reason in ('fixture_disk_floor', 'fixture_requires_pg18'):
            result.missing(reason)
        else:
            # A canary that actually permits forbidden IO or a fixture that
            # selects TCP violates policy; it is not merely absent capability.
            result.fail(reason)
    except (subprocess.TimeoutExpired, ValueError, OSError, KeyError, TypeError):
        result = Result()
        result.fail('p0_probe_failed')
    after = source_identity(manifest)
    if before != after or sha256(plan.read_bytes()) != plan_sha:
        result.fail('p0_source_drift')
    report.update(result=result.as_dict(), source_after=after,
                  external_execution='not_part_of_this_probe')
    if any(reason.startswith('P0_PG_TEXT_REVISION_REQUIRED:') for reason in result.errors):
        report['next_step'] = 'named PG-text revision and identity migration review before P0 freeze'
    store.write('p0-pg-text.json', report)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path)
    parser.add_argument('--pg-child', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.pg_child:
        try:
            return _pg_child()
        except Cancelled:
            raise
        except Exception as exc:
            # psycopg2 errors may contain connection secrets; no traceback.
            name = type(exc).__name__
            code = name if name in _CHILD_ERRORS else 'probe_error'
            sys.stderr.write('p0_pg_child_error:' + code + '\n')
            return 2 if name in _CHILD_MISSING else 1
    if args.evidence_dir is None:
        parser.error('--evidence-dir is required')
    result = run(EvidenceStore(args.evidence_dir))
    print(json.dumps(result.as_dict(), sort_keys=True))
    return int(result.status)


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
