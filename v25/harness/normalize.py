"""W3 raw-capture integrity, identity bijection, digest recomputation and comparison."""
from __future__ import annotations

import base64
from copy import deepcopy
from datetime import datetime
import json
import math
from pathlib import Path
import re

from v25.harness.common import ROOT, ContractError, canonical, sha256

UUID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
ROLE_RE = re.compile(r'^v24_s1_[0-9]+_[0-9a-f]+_(service|admin|operator)$')
HEX64_RE = re.compile(r'^[0-9a-f]{64}$')
TIME_FIELDS = {'created_at', 'updated_at', 'lease_until', 'ended_at', 'settled_at',
               'resource_quiesced_at', 'close_requested_at', 'closed_at', 'opened_at',
               'started_at', 'stopped_at', 'installed_at', 'disposed_at', '$datetime',
               'p_after_created_at', '$timestamp_string', 'released_at'}
ID_FIELDS = {'scope_id', 'run_id', 'effect_id', 'install_id', 'fiber_id', 'episode_id',
             'slot_id', 'pin_id', 'parent_id', 'root_id', 'created_by_effect', 'entity_id',
             'principal_id', 'owner_principal', 'parent_effect_id', 'owner_fiber_id',
             'owner_episode_id', '$UUID', 'scope', 'run', 'effect', 'requester_id',
             'activation_effect', 'released_by_effect', 'p_after_effect_id', 'p_effect'}
OPAQUE_FIELDS = {'content', 'text', 'reasoning_content', 'reasoning', 'arguments_text'}
DELTAS = {'D-LEASE', 'D-RECOVER', 'D-TOKEN', 'D-NOIO', 'D-ERROR', 'D-TOOLLEASE'}


def _decode_bytes(value):
    if isinstance(value, dict) and set(value) == {'$bytes', 'length'}:
        return base64.b64decode(value['$bytes'])
    return None


def _encode_bytes(raw):
    return {'$bytes': base64.b64encode(raw).decode('ascii'), 'length': len(raw)}


def _journal_codecs():
    from v24.host.journal import canonical_json, request_digest
    from v24.host.canonical import pg_jsonb_text
    return canonical_json, request_digest, pg_jsonb_text


def verify_raw_capture(capture):
    if capture.get('format') != 'v25-raw-capture' or capture.get('v') != 1:
        raise ContractError('capture_format')
    if (capture.get('vector_version') != 'v5'
            or capture.get('scenario_manifest_sha256') != sha256((ROOT / 'v25/gate/scenarios.json').read_bytes())
            or capture.get('delta_rules_sha256') != sha256((ROOT / 'v25/gate/delta_rules.json').read_bytes())):
        raise ContractError('capture_manifest_identity')
    events = capture.get('events')
    if not isinstance(events, list) or not events:
        raise ContractError('capture_events')
    by_seq = {}
    previous_mono = 0
    for expected, event in enumerate(events, 1):
        if event.get('seq') != expected or event['kind'] not in ('call', 'return', 'raise', 'observation'):
            raise ContractError('capture_sequence')
        sample = event.get('mono_ms')
        if (not isinstance(sample, (int, float)) or not math.isfinite(sample)
                or sample < previous_mono):
            raise ContractError('capture_monotonic_order')
        previous_mono = sample
        by_seq[event['seq']] = event
    calls = {}
    for event in events:
        parent = event.get('parent_seq')
        if parent is not None and parent not in by_seq:
            raise ContractError('capture_parent')
        if event['kind'] == 'call':
            calls[event['seq']] = (event['port'], event['operation'])
        else:
            if parent is None:
                if event['kind'] != 'observation':
                    raise ContractError('capture_return_without_call')
                continue
            if calls.pop(parent, None) is None:
                raise ContractError('capture_pairing')
    if calls or not any(event['port'] == 'db' for event in events):
        raise ContractError('capture_required_ports')
    canonical_json, journal_digest, _ = _journal_codecs()
    final_effects = {row['effect_id']: row for row in capture['final']['final']['effects']}
    required = {('db', 'initial_snapshot'), ('db', 'final_snapshot'), ('journal', 'initial_bytes'),
                ('journal', 'final_bytes'), ('worker', 'run_once')}
    if capture['scenario_id'] == 'fair-three':
        required.remove(('worker', 'run_once'))
        required |= {('worker', 'visit'), ('fair', 'pick'), ('fair', 'claim')}
    if capture['scenario_id'] != 'no-io':
        required.add(('provider', 'adapter_build'))
    present = {(e['port'], e['operation']) for e in events}
    if not required <= present or not any(e['port'] == 'db' and e['operation'].startswith('sql:') for e in events):
        raise ContractError('capture_required_operations')
    for event in events:
        if event['port'] == 'process' and event['kind'] == 'return':
            call = by_seq[event['parent_seq']]['arguments']
            spec = call['spec']['value']
            result = event['result']['value']
            if (result['wall_ms'] < 0 or
                    (not result['timed_out'] and result['wall_ms'] > spec['timeout_ms'])):
                raise ContractError('process_deadline_evidence')
    journal_seq = 0
    journal_raw = bytearray()
    for event in events:
        if event['port'] != 'journal' or event['kind'] != 'return':
            continue
        raw = _decode_bytes(event.get('raw_bytes_ref'))
        if raw is None:
            raise ContractError('journal_raw_missing')
        record = json.loads(raw)
        journal_seq += 1
        if record.get('seq') != journal_seq or raw != (canonical_json(record) + '\n').encode():
            raise ContractError('journal_bytes')
        call = by_seq[event['parent_seq']]['arguments']
        effect = final_effects.get(record['effect_id'])
        if (record != event['result'] or effect is None
                or record['request_digest'] != journal_digest(effect['request'])
                or any(record.get(key) != call.get(key) for key in
                       ('event_type', 'effect_id', 'request_digest', 'payload', 'run_id', 'claim'))):
            raise ContractError('journal_record')
        journal_raw.extend(raw)
    initial = next(e for e in events if e['operation'] == 'initial_bytes' and e['port'] == 'journal')
    final_journal = next(e for e in events if e['operation'] == 'final_bytes' and e['port'] == 'journal')
    if _decode_bytes(initial['arguments']) + journal_raw != _decode_bytes(final_journal['arguments']):
        raise ContractError('journal_capture_completeness')
    final = capture['final']['final']
    _, _, pg_jsonb_text = _journal_codecs()
    command_digests = {row['effect_id']: row['request_digest'] for row in final['requests']}
    for effect in final['effects']:
        expected = command_digests.get(effect['effect_id'],
            '\\x' + sha256(pg_jsonb_text(effect['request']).encode()))
        if effect['request_digest'] != expected:
            raise ContractError('effect_request_digest')
    for request in final['requests']:
        raw = bytes.fromhex(request['request_bytes'][2:])
        if request['request_digest'] != '\\x' + sha256(raw):
            raise ContractError('request_bytes_digest')
        json.loads(raw)
    for event in final['events']:
        expected = '\\x' + sha256(pg_jsonb_text(event['payload']).encode())
        if event['payload_digest'] != expected:
            raise ContractError('event_payload_digest')
    return dict(status='PASS', events=len(events), journal_records=journal_seq)


class IdentityMap:
    def __init__(self):
        self.ids = {}
        self.times = {}
        self.roles = {}
        self.pids = {}
        self.paths = {}
        self.runtime_root = None

    def _map(self, value, prefix, table):
        if value not in table:
            table[value] = f'{prefix}:{len(table):06d}'
        return table[value]

    def prime(self, capture):
        self.runtime_root = next(e['arguments']['runtime_root'] for e in capture['events']
                                 if e['operation'] == 'configuration')
        def collect(value, key=None):
            if isinstance(value, dict):
                for name, nested in value.items():
                    collect(nested, name)
            elif isinstance(value, list):
                for nested in value:
                    collect(nested, key)
            elif isinstance(value, str) and key in TIME_FIELDS:
                try:
                    stamp = datetime.fromisoformat(value)
                except ValueError:
                    raise ContractError('invalid_schema_time') from None
                if stamp.tzinfo is None:
                    raise ContractError('naive_schema_time')
                self.times[value] = stamp
        collect(capture)
        ranks = {value: index for index, value in enumerate(sorted(set(self.times.values())))}
        if capture['scenario_id'] == 'fair-three':
            final = capture['final']['final']
            scope_by_effect = {r['created_by_effect']: r['scope_id'] for r in final['scopes']}
            scope_by_effect.update({r['effect_id']: r['scope_id'] for r in final['effects'] if r.get('scope_id')})
            scoped = {}
            def row_times(value, output, key=None):
                if isinstance(value, dict):
                    for name, nested in value.items():
                        row_times(nested, output, name)
                elif isinstance(value, list):
                    for nested in value:
                        row_times(nested, output, key)
                elif isinstance(value, str) and key in TIME_FIELDS:
                    output.add(datetime.fromisoformat(value))
            for rows in final.values():
                for row in rows:
                    scope = row.get('scope_id') or scope_by_effect.get(row.get('effect_id'))
                    if scope:
                        row_times(row, scoped.setdefault(scope, set()))
            # Independent fixture scopes have local causal clocks; dispatch/journal order stays exact.
            for stamps in scoped.values():
                ranks.update({stamp: index for index, stamp in enumerate(sorted(stamps))})
        self.times = {text: ranks[stamp] for text, stamp in self.times.items()}
        def rank(row):
            key = row['request_key']
            if 'root' in key:
                return 0
            if 'start' in key:
                return 1
            return 2
        requests = capture['final']['final']['requests']
        if capture['scenario_id'] == 'fair-three':
            for row in sorted(capture['final']['final']['scopes'], key=lambda item: item['scope_id']):
                self._map(row['scope_id'], 'id', self.ids)
            def scope_rank(row):
                payload = json.loads(bytes.fromhex(row['request_bytes'][2:]))
                return self.ids[payload['scope_id']]
            ordered = (sorted((row for row in requests if rank(row) == 0),
                              key=lambda row: self.ids[row['response']['emitted'][0]])
                       + sorted((row for row in requests if rank(row) == 1), key=scope_rank)
                       + sorted((row for row in requests if rank(row) == 2), key=lambda row: row['request_key']))
        final = capture['final']['final']
        for row in sorted(final['installs'], key=lambda item: (item['identity'], item['install_id'])):
            self._map(row['install_id'], 'id', self.ids)
        for row in sorted(final['fibers'], key=lambda item: (
                self.ids.get(item['install_id'], item['install_id']), item['fiber_id'])):
            self._map(row['fiber_id'], 'id', self.ids)
        for row in sorted(final['episodes'], key=lambda item: (
                self.ids.get(item['fiber_id'], item['fiber_id']), item['episode_id'])):
            self._map(row['episode_id'], 'id', self.ids)
        for row in sorted(final['slots'], key=lambda item: (
                self.ids.get(item['episode_id'], item['episode_id']), canonical(item.get('descriptor')), item['slot_id'])):
            self._map(row['slot_id'], 'id', self.ids)
        for row in sorted(final['pins'], key=lambda item: (
                self.ids.get(item['slot_id'], item['slot_id']), item.get('key', ''), item['pin_id'])):
            self._map(row['pin_id'], 'id', self.ids)
        if capture['scenario_id'] != 'fair-three':
            ordered = sorted(requests, key=lambda item: (rank(item), item['request_key']))
        for row in ordered:
            response = row['response']
            if UUID_RE.fullmatch(response.get('effect_id', '')):
                self._map(response['effect_id'], 'id', self.ids)
            for emitted in response.get('emitted', []):
                if UUID_RE.fullmatch(emitted):
                    self._map(emitted, 'id', self.ids)

    def walk(self, value, key=None):
        # Provider/tool text is opaque, even when it resembles an identity/date/path.
        if key in OPAQUE_FIELDS:
            return value
        if isinstance(value, dict):
            return {name: self.walk(nested, name) for name, nested in value.items()}
        if isinstance(value, list):
            items = [self.walk(item, key) for item in value]
            return sorted(items, key=canonical) if key in ('$set', 'manual_debt_ids') else items
        if isinstance(value, str):
            if key in TIME_FIELDS:
                if value not in self.times:
                    raise ContractError('undeclared_schema_time')
                return {'$db_time_rank': self.times[value]}
            if UUID_RE.fullmatch(value) and (value in self.ids or key in ID_FIELDS):
                return self._map(value, 'id', self.ids)
            if ROLE_RE.fullmatch(value):
                return self._map(value, 'role', self.roles)
            if self.runtime_root and (value == self.runtime_root or value.startswith(self.runtime_root + '/')):
                return '<runtime>' + value[len(self.runtime_root):]
        return value


def _normalize_special(value, event=None):
    if isinstance(value, dict):
        result = {}
        for key, nested in value.items():
            if key in ('remaining_wall_ms', 'remaining_lease_ms') and isinstance(nested, int):
                if nested < 0:
                    raise ContractError('invalid_time_budget')
                result[key] = {'$bounded_remaining': True}
            elif key in ('pid', 'backend_pid', 'os_pid') and isinstance(nested, int):
                result[key] = {'$pid': nested >= 0}
            elif key == 'wall_ms' and event and event.get('port') == 'process':
                if nested == {'$bounded_process_time': True}:
                    result[key] = nested
                elif not isinstance(nested, int) or nested < 0:
                    raise ContractError('invalid_process_wall_ms')
                else:
                    result[key] = {'$bounded_process_time': True}
            else:
                result[key] = _normalize_special(nested, event)
        return result
    if isinstance(value, list):
        return [_normalize_special(item, event) for item in value]
    return value


def _recompute_embedded(value, identities):
    canonical_json, _, pg_jsonb_text = _journal_codecs()
    if isinstance(value, dict):
        if set(value) == {'$bytes', 'length'}:
            raw = _decode_bytes(value)
            try:
                payload = json.loads(raw)
            except (ValueError, UnicodeError):
                return value
            normalized = identities.walk(payload)
            encoded = canonical_json(normalized).encode() + (b'\n' if raw.endswith(b'\n') else b'')
            return _encode_bytes(encoded)
        result = {key: _recompute_embedded(nested, identities)
                  for key, nested in value.items()}
        if 'request_bytes' in result:
            raw = bytes.fromhex(result['request_bytes'][2:])
            payload = identities.walk(json.loads(raw))
            encoded = pg_jsonb_text(payload).encode()
            result['request_bytes'] = '\\x' + encoded.hex()
            result['request_digest'] = '\\x' + sha256(encoded)
        if 'canonical_bytes' in result:
            payload = identities.walk(json.loads(base64.b64decode(result['canonical_bytes'])))
            result['canonical_bytes'] = base64.b64encode(pg_jsonb_text(payload).encode()).decode()
        if 'payload_digest' in result and 'payload' in result:
            result['payload_digest'] = '\\x' + sha256(pg_jsonb_text(result['payload']).encode())
        return result
    if isinstance(value, list):
        return [_recompute_embedded(item, identities) for item in value]
    return value


def _process_shapes(value, process_effects):
    if isinstance(value, dict):
        if value.get('effect_id') in process_effects and value.get('kind') in (
                'tool_call', 'host_prepare', 'host_release', 'inspect_resource'):
            return _normalize_special(value, {'port': 'process'})
        return {key: _process_shapes(nested, process_effects) for key, nested in value.items()}
    if isinstance(value, list):
        return [_process_shapes(item, process_effects) for item in value]
    return value


def _snapshot_key(item):
    if not isinstance(item, dict):
        return ('', canonical(item))
    identity = next((item[key] for key in ('identity', 'key', 'kind')
                     if isinstance(item.get(key), str)), '')
    identifier = next((item[key] for key in ('effect_id', 'install_id', 'fiber_id',
                       'run_id', 'scope_id', 'pin_id') if item.get(key) is not None), '')
    return (identity, str(identifier), canonical(item))


def _normalize_snapshots(value):
    if isinstance(value, dict):
        result = {key: _normalize_snapshots(nested) for key, nested in value.items()}
        if set(('scopes', 'runs', 'effects', 'pins', 'episodes', 'fibers', 'slots',
                'installs', 'events', 'requests')) <= set(result):
            for table, rows in result.items():
                result[table] = sorted(rows, key=_snapshot_key)
            result['events'] = sorted(result['events'],
                key=lambda row: (row['entity_type'], row['entity_id'], row['seq'],
                                 row['effect_id'], row['event_kind']))
            for event_id, row in enumerate(result['events'], 1):
                row['event_id'] = event_id
        return result
    if isinstance(value, list):
        return [_normalize_snapshots(item) for item in value]
    return value


def normalize_capture(capture, scenario_rules=None):
    verify_raw_capture(capture)
    normalized = deepcopy(capture)
    normalized['capture_id'] = 'normalized'
    normalized['format'] = 'v25-normalized-capture'
    for event in normalized['events']:
        event['mono_ms'] = {'$monotonic_order': event['seq']}
    identities = IdentityMap()
    identities.prime(capture)
    for event in normalized['events']:
        if event['port'] == 'journal' and event['operation'] in ('initial_bytes', 'final_bytes'):
            event['arguments'] = [json.loads(line) for line in _decode_bytes(event['arguments']).splitlines()]
    normalized = identities.walk(normalized)
    if normalized['scenario_id'] == 'fair-three':
        for event in normalized['events']:
            arguments = event.get('arguments')
            if isinstance(arguments, dict) and isinstance(arguments.get('scope_ids'), list):
                arguments['scope_ids'] = sorted(arguments['scope_ids'])
        key_map = {}
        for row in capture['final']['final']['requests']:
            key = row['request_key']
            if 'root' in key:
                rank = int(identities.ids[row['response']['emitted'][0]].split(':')[1])
                key_map[key] = f'capture-root-{rank:032d}'
            elif 'start' in key:
                payload = json.loads(bytes.fromhex(row['request_bytes'][2:]))
                rank = int(identities.ids[payload['scope_id']].split(':')[1])
                key_map[key] = 'capture-start' + ('' if rank == 0 else f'-{rank}')
        def remap_keys(value):
            if isinstance(value, dict):
                return {key: key_map.get(nested, nested) if key == 'request_key' else remap_keys(nested)
                        for key, nested in value.items()}
            if isinstance(value, list):
                return [remap_keys(item) for item in value]
            return value
        normalized = remap_keys(normalized)
        # UI setup statements are independent per-scope fixture construction, not pump visits.
        # Keep every call/return in per-scope lanes; preserve execution/journal order unchanged.
        roots = {identities.ids[row['created_by_effect']]: identities.ids[row['scope_id']]
                 for row in capture['final']['final']['scopes']}
        run_scopes = {identities.ids[row['run_id']]: identities.ids[row['scope_id']]
                      for row in capture['final']['final']['runs']}
        returns = {e['parent_seq']: e for e in normalized['events'] if e['kind'] == 'return'}
        removed = set()
        lanes = {}
        for event in normalized['events']:
            if event['operation'] != 'sql:ui' or event['kind'] != 'call':
                continue
            reply = returns[event['seq']]
            value = reply['result']
            scope = roots.get(value['effect_id']) or run_scopes[value['emitted'][0]]
            params = event['arguments']['params']['$tuple']
            params[-1] = key_map.get(params[-1], params[-1])
            pair = deepcopy([event, reply])
            for local_index, item in enumerate(pair):
                item['seq'] = len(lanes.get(scope, [])) + local_index + 1
                item['parent_seq'] = None if local_index == 0 else item['seq'] - 1
            lanes.setdefault(scope, []).extend(pair)
            removed.update((event['seq'], reply['seq']))
        normalized['setup_lanes'] = dict(sorted(lanes.items()))
        kept = [e for e in normalized['events'] if e['seq'] not in removed]
        remap_seq = {e['seq']: index for index, e in enumerate(kept, 1)}
        for event in kept:
            event['seq'] = remap_seq[event['seq']]
            if event['parent_seq'] is not None:
                event['parent_seq'] = remap_seq[event['parent_seq']]
        normalized['events'] = kept
        for lane in normalized['setup_lanes'].values():
            for event in lane:
                event['mono_ms'] = {'$monotonic_order': event['seq']}
        for event in kept:
            event['mono_ms'] = {'$monotonic_order': event['seq']}
    normalized = _recompute_embedded(normalized, identities)
    normalized = _normalize_special(normalized)
    canonical_json, request_digest, pg_jsonb_text = _journal_codecs()
    db_digests = {row['effect_id']: row['request_digest']
                  for row in normalized['final']['final']['requests']}
    effect_digests = {}
    for row in normalized['final']['final']['effects']:
        row['request_digest'] = db_digests.get(row['effect_id'],
            '\\x' + sha256(pg_jsonb_text(row['request']).encode()))
        effect_digests[row['effect_id']] = '\\x' + request_digest(row['request'])
    def update(value, event=None):
        if isinstance(value, dict):
            result = {}
            for key, nested in value.items():
                if key == 'request_digest' and isinstance(nested, str):
                    effect_id = value.get('effect_id')
                    result[key] = effect_digests.get(effect_id, nested)
                elif key == 'wall_ms' and event and event.get('port') == 'process':
                    result[key] = {'$bounded_process_time': True}
                else:
                    result[key] = update(nested, event)
            return result
        if isinstance(value, list):
            return [update(item, event) for item in value]
        return value
    normalized['events'] = update(normalized['events'])
    for event in normalized['events']:
        if event['port'] == 'journal' and event['kind'] == 'return':
            record = event['result']
            event['raw_bytes_ref'] = _encode_bytes((canonical_json(record) + '\n').encode())
    normalized['events'] = [_normalize_special(event, event) for event in normalized['events']]
    process_effects = {row['effect_id'] for row in normalized['final']['final']['effects']
                       if row['kind'] in ('tool_call', 'host_prepare', 'host_release', 'inspect_resource')}
    for index, event in enumerate(normalized['events']):
        arguments = event.get('arguments')
        result_value = event.get('result')
        effect_id = (arguments.get('effect_id', arguments.get('p_effect')) if isinstance(arguments, dict)
                     else result_value.get('effect_id', result_value.get('effect', {}).get('effect_id'))
                     if isinstance(result_value, dict) else None)
        if event['port'] in ('journal', 'worker', 'db') and effect_id in process_effects:
            normalized['events'][index] = _normalize_special(event, dict(event, port='process'))
    for row in normalized['final']['final']['effects']:
        if row['kind'] in ('tool_call', 'host_prepare', 'host_release', 'inspect_resource'):
            row.update(_normalize_special(row, {'port': 'process'}))
    normalized = _process_shapes(normalized, process_effects)
    ordered_events = sorted(normalized['final']['final']['events'],
        key=lambda row: (row['entity_type'], row['entity_id'], row['seq'], row['effect_id'], row['event_kind']))
    for event_id, row in enumerate(ordered_events, 1):
        row['event_id'] = event_id
    normalized['final']['final']['events'] = ordered_events
    for event in normalized['events']:
        if event['port'] == 'journal' and event['operation'] in ('initial_bytes', 'final_bytes'):
            event['arguments'] = [_normalize_special(record, {'port': 'process'})
                                  if record['effect_id'] in process_effects else record
                                  for record in event['arguments']]
        if event['operation'] == 'lease_sample' and event['kind'] == 'return':
            if not isinstance(event['result'], int):
                raise ContractError('invalid_lease_sample')
            event['result'] = {'$bounded_lease_sample': True}
        if event['port'] == 'journal' and event['kind'] == 'return':
            event['raw_bytes_ref'] = _encode_bytes((canonical_json(event['result']) + '\n').encode())
    def item_key(item):
        if not isinstance(item, dict):
            return ('', canonical(item))
        identity = next((item[key] for key in ('identity', 'key', 'kind')
                         if isinstance(item.get(key), str)), '')
        identifier = next((item[key] for key in ('effect_id', 'install_id', 'fiber_id',
                           'run_id', 'scope_id', 'pin_id') if item.get(key) is not None), '')
        return (identity, str(identifier), canonical(item))
    for event in normalized['events']:
        result = event.get('result')
        if (event['operation'].startswith(('rpc:host_', 'sql:v24.host_')) and isinstance(result, dict)
                and isinstance(result.get('items'), list)):
            result['items'] = sorted(result['items'], key=item_key)
        elif event['operation'] in ('rpc:to_jsonb', 'sql:to_jsonb') and isinstance(result, list):
            if result and all(isinstance(row, dict) and 'entity_type' in row for row in result):
                result = sorted(result, key=lambda row: (row['entity_type'], row['entity_id'],
                                                         row['seq'], row['effect_id'], row['event_kind']))
                for event_id, row in enumerate(result, 1):
                    row['event_id'] = event_id
            event['result'] = sorted(result, key=item_key)
    for table, rows in normalized['final']['final'].items():
        normalized['final']['final'][table] = sorted(rows, key=item_key)
    return _normalize_snapshots(normalized)


def apply_deltas(normalized, delta_rules):
    if delta_rules:
        raise ContractError('python_repeat_delta_forbidden')
    return normalized


def _first_difference(left, right, path=''):
    if type(left) is not type(right):
        return path or '/'
    if isinstance(left, dict):
        if left.keys() != right.keys():
            return path or '/'
        for key in left:
            if left[key] != right[key]:
                return _first_difference(left[key], right[key], path + '/' + str(key))
        return None
    if isinstance(left, list):
        if len(left) != len(right):
            return path or '/'
        for index, (a, b) in enumerate(zip(left, right)):
            if a != b:
                return _first_difference(a, b, path + '/' + str(index))
        return None
    return None if left == right else path or '/'


def compare_captures(left, right, *, ignore=None):
    if ignore:
        raise ContractError('broad_ignore_forbidden')
    if left.get('format') != 'v25-normalized-capture' or right.get('format') != 'v25-normalized-capture':
        raise ContractError('normalized_capture_required')
    difference = _first_difference(left, right)
    return dict(status='PASS' if difference is None else 'FAIL', equal=difference is None,
                first_difference=difference,
                left_sha256=sha256(canonical(left)), right_sha256=sha256(canonical(right)))
