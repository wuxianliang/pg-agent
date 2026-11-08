"""W7 original-LOGIN reader, transaction and database-clock probe."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import EvidenceStore, Result, cancellation_scope
from v25.harness.fixture import PrivateFixture

SETTINGS = {
    'default_transaction_isolation': 'read committed',
    'statement_timeout': '30s',
    'lock_timeout': '5s',
    'idle_in_transaction_session_timeout': '5s',
    'TimeZone': 'UTC',
}
READERS = {
    'host_scopes': ('SELECT v24.host_scopes(%s,%s,%s)', lambda ids: (None, None, 64)),
    'host_runs': ('SELECT v24.host_runs(%s,%s,%s,%s)', lambda ids: (ids['scope'], None, None, 64)),
    'host_effects': ('SELECT v24.host_effects(%s,%s,%s,%s)', lambda ids: (ids['scope'], None, None, 64)),
    'host_run_effects': ('SELECT v24.host_run_effects(%s,%s,%s,%s)', lambda ids: (ids['run'], None, None, 64)),
    'host_effect': ('SELECT v24.host_effect(%s)', lambda ids: (ids['effect'],)),
    'host_scope_installs': ('SELECT v24.host_scope_installs(%s,%s,%s)', lambda ids: (ids['scope'], None, 64)),
    'host_install_fibers': ('SELECT v24.host_install_fibers(%s,%s,%s)', lambda ids: (ids['scope'], None, 64)),
    'host_run_pins': ('SELECT v24.host_run_pins(%s,%s,%s)', lambda ids: (ids['run'], None, 64)),
    'host_request': ('SELECT v24.host_request(%s)', lambda ids: (ids['request_key'],)),
}


def connect(dsn):
    import psycopg2
    connection = psycopg2.connect(dsn)
    connection.autocommit = False
    with connection.cursor() as cursor:
        cursor.execute('SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL READ COMMITTED')
        for name, value in SETTINGS.items():
            cursor.execute(f'SET {name} = %s', (value,))
    connection.commit()
    return connection


def identity(connection):
    with connection.cursor() as cursor:
        cursor.execute('SELECT session_user')
        user = cursor.fetchone()[0]
        settings = {}
        for name in SETTINGS:
            cursor.execute(f'SHOW {name}')
            settings[name] = cursor.fetchone()[0]
    connection.commit()
    return user, settings


def timed_execute(connection, statement, params=()):
    started = time.monotonic_ns()
    try:
        with connection.cursor() as cursor:
            cursor.execute(statement, params)
            value, sampled = cursor.fetchone()
            value_type = type(value).__name__
            clock_type = type(sampled).__name__
        fetched = time.monotonic_ns()
        connection.commit()
        committed = time.monotonic_ns()
        idle = connection.get_transaction_status() == 0
        return dict(status='executed', value=value, value_type=value_type,
                    clock_type=clock_type, sampled_at=sampled.isoformat(),
                    elapsed_ns=time.monotonic_ns() - started, fetch_ns=fetched - started,
                    commit_ns=committed - fetched, idle_after_commit=idle, error=None)
    except Exception as exc:
        connection.rollback()
        return dict(status='error', value=None, value_type=None, clock_type=None,
                    sampled_at=None, elapsed_ns=time.monotonic_ns() - started,
                    fetch_ns=None, commit_ns=None,
                    idle_after_commit=connection.get_transaction_status() == 0,
                    error=dict(type=type(exc).__name__, sqlstate=getattr(exc, 'pgcode', None)))


def one(connection, statement, params=()):
    with connection.cursor() as cursor:
        cursor.execute(statement, params)
        return cursor.fetchone()[0]


def dispatch_admitted(sample):
    return (sample['well_formed'] and sample['token_current'] and sample['not_restarted']
            and sample['idle_boundary'] and sample['remaining_ms'] > sample['required_ms'])


def probe(store: EvidenceStore) -> tuple[Result, dict]:
    import psycopg2.extras
    result = Result()
    rows = []
    with PrivateFixture() as fixture:
        nonce = uuid4().hex
        contexts = {}
        for label in ('A', 'B'):
            with closing(connect(fixture.db.admin_dsn)) as owner:
                response = one(owner, "SELECT v24.scope_control('create_root',NULL,%s,%s,%s)",
                               (psycopg2.extras.Json({}), 'default', f'v25-clock-{label}-{nonce}'))
                owner.commit()
                scope = response['emitted'][0]
                started = one(owner, 'SELECT v24.start(%s,NULL,%s,%s,%s)',
                              (scope, psycopg2.extras.Json({'messages': [{'role': 'user', 'content': label}], 'max_output_tokens': 1}),
                               psycopg2.extras.Json({'steps': 2, 'tool_calls': 0, 'tokens': 10, 'wall_ms': 1000}),
                               f'v25-clock-start-{label}-{nonce}'))
                owner.commit()
                run_id, effect_id = started['emitted']
                contexts[label] = dict(scope=scope, run=run_id, effect=effect_id,
                                       request_key=f'v25-clock-start-{label}-{nonce}')
        for role in ('admin', 'scope-owner', 'service'):
            dsn = fixture.db.admin_dsn if role == 'scope-owner' else fixture.db.role_dsn(role)
            with closing(connect(dsn)) as connection:
                user, settings = identity(connection)
                for name, (template, arguments) in READERS.items():
                    statement = template + ', pg_catalog.clock_timestamp()'
                    observation = timed_execute(connection, statement, arguments(contexts['A']))
                    row = dict(role=role, session_user=user, settings=settings,
                               reader=name, statement=statement, **observation)
                    if observation['status'] != 'executed':
                        result.fail('reader_driver_error:' + role + ':' + name)
                        row['acl_evaluation'] = 'driver_error'
                    elif role == 'service':
                        if name == 'host_scopes':
                            valid = observation['value'].get('items') == []
                            row['acl_evaluation'] = 'empty_filtered' if valid else 'scope_leak'
                        else:
                            code = (observation['value'].get('error') or {}).get('code')
                            valid = code == 'not_found_or_denied'
                            row['acl_evaluation'] = 'not_found_or_denied' if valid else 'unexpected_envelope'
                        if not valid:
                            result.fail('service_reader_authorization:' + name)
                    else:
                        code = (observation['value'].get('error') or {}).get('code')
                        if name == 'host_install_fibers':
                            valid = code == 'not_found_or_denied'
                        elif name == 'host_scopes':
                            valid = any(str(item.get('scope_id')) == contexts['A']['scope']
                                        for item in observation['value'].get('items', []))
                        elif name == 'host_run_effects':
                            valid = any(str(item.get('effect_id')) == contexts['A']['effect']
                                        for item in observation['value'].get('items', []))
                        elif name == 'host_effect':
                            valid = str((observation['value'].get('effect') or {}).get('effect_id')) == contexts['A']['effect']
                        elif name == 'host_request' and role == 'admin':
                            valid = code == 'not_found_or_denied'
                        elif name == 'host_request':
                            valid = (observation['value'].get('request') or {}).get('request_key') == contexts['A']['request_key']
                        else:
                            valid = code is None
                        row['acl_evaluation'] = 'allowed' if valid else 'unexpected_envelope'
                        if not valid:
                            result.fail('authorized_reader_failed:' + role + ':' + name)
                    if observation['status'] == 'executed' and not observation['idle_after_commit']:
                        result.fail('reader_not_idle:' + role + ':' + name)
                    rows.append(row)
                if role == 'service':
                    for name, (template, arguments) in READERS.items():
                        statement = template + ', pg_catalog.clock_timestamp()'
                        observation = timed_execute(connection, statement, arguments(contexts['B']))
                        valid = (observation['status'] == 'executed'
                                 and (name == 'host_scopes' and observation['value'].get('items') == []
                                      or name != 'host_scopes'
                                      and (observation['value'].get('error') or {}).get('code') == 'not_found_or_denied'))
                        rows.append(dict(role=role, session_user=user, settings=settings,
                                         reader=name, foreign_scope='B', statement=statement, **observation))
                        if not valid:
                            result.fail('foreign_scope_authorization:' + name)
                        if contexts['B']['scope'] in json.dumps(observation['value']):
                            result.fail('foreign_scope_leak:' + name)
                    for name, (template, arguments) in READERS.items():
                        statement = template + ', pg_catalog.clock_timestamp()'
                        malformed_args = ('',) if name == 'host_request' else ('not-a-uuid',)
                        observation = timed_execute(connection, statement, malformed_args)
                        valid = (observation['status'] == 'error'
                                 or (observation['value'].get('error') or {}).get('code') == 'invalid_args')
                        rows.append(dict(role=role, session_user=user, settings=settings,
                                         reader=name, malformed=True, statement=statement, **observation))
                        if not valid or not observation['idle_after_commit']:
                            result.fail('malformed_not_closed:' + name)
                    claim_outcome = {'v': 1, 'class': 'claim', 'claim': None, 'body': {'lease_ms': 1000}}
                    claim = timed_execute(connection, 'SELECT v24.advance(%s,%s), pg_catalog.clock_timestamp()',
                                          (contexts['A']['effect'], psycopg2.extras.Json(claim_outcome)))
                    rows.append(dict(role=role, session_user=user, settings=settings,
                                     reader='advance_claim', statement='SELECT v24.advance(%s,%s), pg_catalog.clock_timestamp()',
                                     **claim))
                    if claim['status'] != 'executed' or claim['value'].get('disposition') != 'committed':
                        result.fail('service_claim_failed')
                        token = None
                    else:
                        token = claim['value']['claim']
                    if token:
                        settle_outcome = {'v': 1, 'class': 'unknown', 'claim': token,
                                          'body': {'kind': 'model_call', 'result': {}}}
                        settle = timed_execute(connection, 'SELECT v24.advance(%s,%s), pg_catalog.clock_timestamp()',
                                               (contexts['A']['effect'], psycopg2.extras.Json(settle_outcome)))
                        rows.append(dict(role=role, session_user=user, settings=settings,
                                         reader='advance_settle', statement='SELECT v24.advance(%s,%s), pg_catalog.clock_timestamp()',
                                         **settle))
                        if settle['status'] != 'executed' or settle['value'].get('disposition') != 'committed':
                            result.fail('service_settle_failed')
        admission_inputs = [
            dict(well_formed=True, token_current=True, not_restarted=True, idle_boundary=True, remaining_ms=100, required_ms=100),
            dict(well_formed=False, token_current=True, not_restarted=True, idle_boundary=True, remaining_ms=101, required_ms=100),
            dict(well_formed=True, token_current=False, not_restarted=True, idle_boundary=True, remaining_ms=101, required_ms=100),
            dict(well_formed=True, token_current=True, not_restarted=False, idle_boundary=True, remaining_ms=101, required_ms=100),
            dict(well_formed=True, token_current=True, not_restarted=True, idle_boundary=False, remaining_ms=101, required_ms=100),
            dict(well_formed=True, token_current=True, not_restarted=True, idle_boundary=True, remaining_ms=-1, required_ms=100),
            dict(well_formed=True, token_current=True, not_restarted=True, idle_boundary=True, remaining_ms=101, required_ms=100),
        ]
        admissions = [dict(input=row, dispatch=dispatch_admitted(row)) for row in admission_inputs]
        if any(row['dispatch'] for row in admissions[:-1]) or not admissions[-1]['dispatch']:
            result.fail('clock_admission_negative_control')
    report = dict(format='v25-w7-clock-probe', v=2, status=result.status.name,
                  reader_count=len(READERS), observations=rows,
                  admission_cases=admissions,
                  time_source='pg_catalog.clock_timestamp',
                  host_wall_clock_fallback=False,
                  contract_revision='R15', static_conflict='DEV-M0-9',
                  service_execute_allowed=True,
                  foreign_scope_authorization='demonstrated_service_not_found_or_denied',
                  production_route='HostDB readers=control; advance=service',
                  result=result.as_dict())
    store.write('clock-probe.json', report)
    return result, report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    try:
        result, _ = probe(store)
    except Exception as exc:
        print('[failed] clock probe: ' + type(exc).__name__, flush=True)
        return 1
    print(json.dumps(result.as_dict()), flush=True)
    return int(result.status)


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
