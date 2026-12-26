"""Bounded P0 investigation: real SQL pin provenance and lexical numeric loss.

Not a gate, codec implementation, installed business-data scan or M1 receipt.
Only disposable PrivateFixture data and fixed SQL; never executes a backend.
"""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import (Cancelled, ContractError, EvidenceStore, cancellation_scope,
                                clean_env, sha256, source_identity)
from v25.harness.fixture import PrivateFixture
from v25.harness.network_guard import guarded_command, probe_guard
from v25.harness.m1_preflight import _adapter, _legacy_descriptor
from v24.host.canonical import descriptor_digest, pg_jsonb_text
from v24.host.registry import ApprovedAdapterRegistry, RegistryError

LEXICAL = ('1', '1.0', '-0.0', '-0', '1e-5', '-1e-5', '1e16', '-1e16',
           '1.2300', '1.00e2', '1.00e-2', '0e-3', '0.000', '1e-4', '1e15',
           '5e-324', '1.7976931348623157e308',
           '0.123456789012345678901234567890', '9007199254740993')
LIFECYCLE = ('1', '1.0', '-0.0', '1e-5', '1e16', '1.25')


def lexical_pairs(conn):
    rows = []
    for token in LEXICAL:
        raw = '{"x":' + token + '}'
        with conn.cursor() as cur:
            cur.execute("SELECT j::text, j, encode(sha256(convert_to(v24.canonical_json(j),'UTF8')),'hex') "
                        'FROM (SELECT %s::jsonb AS j) s', (raw,))
            text, decoded, digest = cur.fetchone()
        conn.commit()
        assert sha256(text.encode()) == digest
        source = json.loads(raw)
        rows.append(dict(input=raw, pg_text=text, pg_sha256=digest,
                         python_source=pg_jsonb_text(source),
                         python_decoded=pg_jsonb_text(decoded),
                         source_type=type(source['x']).__name__,
                         decoded_type=type(decoded['x']).__name__,
                         decoded_reencoded=json.dumps(decoded, separators=(',', ':'))))
    return rows


def lifecycle(config, directory):
    # Reuse the frozen test's public setup/activation sequence. No test main or
    # network/provider/backend execution is invoked.
    from v24.b0.test_multi_provides import _new_root, _activate, _start
    from v24.host.db import HostDB, error_code
    rows = []
    with closing(__import__('psycopg2').connect(config['admin'])) as admin, \
            closing(__import__('psycopg2').connect(config['owner'])) as owner, \
            HostDB(config['admin'], config['service']) as host:
        for token in LIFECYCLE:
            value = json.loads(token)
            descriptor = _legacy_descriptor(value)
            realm = 'p0-investigation-' + uuid4().hex
            scope = _new_root(admin, realm, 'p0-root-' + uuid4().hex)
            manifest = json.dumps(dict(identity='p0.synthetic', version='1', requires=[],
                                      provides=[dict(realm=realm, key='p0.probe', descriptor=descriptor)],
                                      adapter_digest='\\x' + '3' * 64),
                                  sort_keys=True, separators=(',', ':')).encode()
            with admin.cursor() as cur:
                cur.execute('SELECT v24.install(%s,NULL,%s,%s,%s)',
                            (scope, manifest, bytes.fromhex('2' * 64), 'p0-install-' + uuid4().hex))
                installed = cur.fetchone()[0]
            admin.commit()
            assert error_code(installed) is None and installed['disposition'] == 'committed'
            install_id = installed['emitted'][0]
            fiber, _ = _activate(admin, owner, host, install_id)
            started = _start(admin, scope, fiber, 'p0-start-' + uuid4().hex, ('p0.probe',))
            assert error_code(started) is None and started['disposition'] == 'committed'
            run = started['emitted'][0]
            response = host.host_run_pins(run)
            assert error_code(response) is None and len(response['items']) == 1
            pin = response['items'][0]
            with owner.cursor() as cur:
                cur.execute('SELECT descriptor::text, '
                            "encode(descriptor_digest,'hex'), "
                            "encode(sha256(convert_to(v24.canonical_json(descriptor),'UTF8')),'hex') "
                            'FROM v24.slots WHERE slot_id=%s', (pin['slot_id'],))
                text, slot_digest, computed = cur.fetchone()
            owner.rollback()
            assert slot_digest == computed == pin['descriptor_digest'] == sha256(text.encode())
            original_helper = descriptor_digest(descriptor)
            readback_helper = descriptor_digest(pin['descriptor'])
            install = dict(identity='p0.synthetic', version='1', manifest_digest=sha256(manifest),
                           artifact_digest='2' * 64, adapter_digest='3' * 64)
            attempts = {}
            for label, document, digest in (
                ('original_helper', descriptor, original_helper),
                ('original_pg', descriptor, slot_digest),
                ('readback_helper', pin['descriptor'], readback_helper),
                ('readback_pg', pin['descriptor'], slot_digest),
            ):
                stage = 'construct'
                try:
                    entry = replace(_adapter(document, directory, digest),
                                    manifest_digest=sha256(manifest))
                    stage = 'match_pin'
                    ApprovedAdapterRegistry((entry,)).match_pin(install, pin)
                    attempts[label] = 'accepted'
                except RegistryError:
                    attempts[label] = 'rejected_at_' + stage
            rows.append(dict(input_token=token, pg_descriptor_text=text,
                             slot_sha256=slot_digest, pin_sha256=pin['descriptor_digest'],
                             original_helper_sha256=original_helper,
                             readback_helper_sha256=readback_helper,
                             original_type=type(value).__name__,
                             readback_type=type(pin['descriptor']['tool']['parameters']['properties']['x']['default']).__name__,
                             approvals=attempts,
                             lifecycle='install/host_prepare/activate/start/host_run_pins'))
        host.assert_all_idle()
    return rows


def child():
    import psycopg2
    config = json.load(sys.stdin)
    with closing(psycopg2.connect(config['admin'])) as conn:
        pairs = lexical_pairs(conn)
    with tempfile.TemporaryDirectory(prefix='v25-p0-identity-') as directory:
        chain = lifecycle(config, Path(directory))
    print(json.dumps(dict(lexical_pairs=pairs, lifecycle=chain), allow_nan=False))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path)
    parser.add_argument('--child', action='store_true')
    args = parser.parse_args()
    if args.child:
        try:
            return child()
        except Cancelled:
            raise
        except Exception as exc:
            # Stable classes only, never SQL/DSN/error detail.
            safe = type(exc).__name__
            if safe not in ('AssertionError', 'OperationalError', 'InterfaceError',
                            'ModuleNotFoundError', 'PermissionError', 'KeyError', 'TypeError'):
                safe = 'probe_error'
            sys.stderr.write('identity_child_' + safe + '\n')
            return 1
    if args.evidence_dir is None:
        parser.error('--evidence-dir is required')
    store = EvidenceStore(args.evidence_dir)
    manifest = json.loads((ROOT / 'v25/gate/source_manifest.json').read_bytes())
    before = source_identity(manifest)
    guard = probe_guard()
    from psycopg2.extensions import parse_dsn
    with PrivateFixture() as fixture:
        params = parse_dsn(fixture.db.admin_dsn)
        socket = Path(params['host']) / ('.s.PGSQL.' + params.get('port', '5432'))
        environment = clean_env()
        environment['PYTHONPATH'] = str(ROOT)
        command = guarded_command([sys.executable, str(Path(__file__).resolve()), '--child'],
                                  environment, [socket])
        config = {role: fixture.db.role_dsn(role) for role in ('admin', 'owner', 'service')}
        result = subprocess.run(command.argv, env=command.environment,
                                input=json.dumps(config).encode(), capture_output=True, timeout=90)
        if result.returncode or result.stderr:
            raise ContractError('identity_child_failed')
        observations = json.loads(result.stdout)
        version = fixture.server_version_num
    after = source_identity(manifest)
    assert before == after
    assert len(observations['lexical_pairs']) == len(LEXICAL)
    assert len(observations['lifecycle']) == len(LIFECYCLE)
    report = dict(format='v25-m1-p0-identity-investigation', v=1,
                  scope='synthetic private fixture investigation only', complete=False,
                  milestone_acceptance=False, server_version_num=version,
                  guard=guard, pg_profile_sha256=command.profile_sha256,
                  source_before=before, source_after=after, **observations)
    artifact = store.write('identity-investigation.json', report)
    print(json.dumps(dict(observations='collected', lexical_pairs=len(LEXICAL),
                          lifecycle=len(LIFECYCLE), artifact=artifact)))
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
