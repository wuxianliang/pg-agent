"""K1.8 A-segment oracle: independent expectations for the 64-cell policy matrix.

This module is deliberately implementation-blind. It reads only:

  * v30/contracts/manifest.toml        (which vectors exist, and their digests)
  * v30/contracts/golden/decision/expected.json
  * v30/contracts/golden/decision/decision-NN.json

It never imports, loads, links or inspects a Blood or Rust policy artifact, and it
never derives an expectation from an observed policy result. The runnable gate
(`test_cross_language.py`) feeds observations in; `compare()` decides.

Comparison is by operation identity, not by numeric offer id: offer ids are
local to a decision point and are remapped between vectors (see core.md 4.2),
so `offer_id == 41` is not a property of "publish".
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from pathlib import Path

SCHEMA = 'v30-k1-8-oracle-v1'

# The four artifacts the A segment must cover. Two shipped Blood components and
# two Rust components built from v30/plugins/policies/rust/guest_policy.rs.
ARTIFACTS = (
    ('blood', 'direct'),
    ('blood', 'review'),
    ('rust', 'direct'),
    ('rust', 'review'),
)

MODES = ('direct', 'review')
VECTOR_COUNT = 16


class OracleError(ValueError):
    pass


def need(ok, code):
    if not ok:
        raise OracleError(code)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def load_contract(root):
    """Load and pin the authoritative expectation source.

    Returns a dict with the digests actually used, so the caller can re-check
    them after the run and refuse a mid-run contract swap.
    """
    root = Path(root)
    golden = root / 'v30/contracts/golden/decision'
    manifest = root / 'v30/contracts/manifest.toml'
    expected_path = golden / 'expected.json'
    need(manifest.is_file(), 'MANIFEST_MISSING')
    need(expected_path.is_file(), 'EXPECTED_MISSING')
    man = tomllib.loads(manifest.read_text(encoding='utf-8'))
    man_expected = man.get('expected') or {}
    need(sha(expected_path) == man_expected.get('sha256'), 'MANIFEST_EXPECTED_SHA_DRIFT')
    man_vecs = man.get('vectors') or []
    need(len(man_vecs) == 16, 'MANIFEST_VECTOR_COUNT')
    for mv in man_vecs:
        need(sha(root / mv['path']) == mv['sha256'], 'MANIFEST_VECTOR_SHA_DRIFT:' + mv['path'])
    expected = json.loads(expected_path.read_bytes())
    need(isinstance(expected.get('vectors'), list), 'EXPECTED_SHAPE')
    records = {}
    for entry in expected['vectors']:
        vid = entry.get('vector_id')
        need(isinstance(vid, str) and vid.startswith('decision-'), 'EXPECTED_VECTOR_ID')
        need(vid not in records, 'EXPECTED_DUPLICATE:' + vid)
        records[vid] = entry
    want = {f'decision-{i:02d}' for i in range(1, VECTOR_COUNT + 1)}
    need(set(records) == want, 'EXPECTED_VECTOR_SET')
    inputs, input_digests = {}, {}
    for vid in sorted(want):
        p = golden / (vid + '.json')
        need(p.is_file(), 'VECTOR_MISSING:' + vid)
        doc = json.loads(p.read_bytes())
        need(set(doc) == {'input'}, 'VECTOR_SHAPE:' + vid)
        inputs[vid] = doc['input']
        input_digests[vid] = sha(p)
    # Every expectation must name a branch we know how to check, and every
    # selection must name an operation whose offer exists in that vector input.
    for vid, entry in records.items():
        for mode in MODES:
            need(mode in entry, f'EXPECTED_MODE_MISSING:{vid}:{mode}')
            branch = entry[mode]
            need(set(branch) in ({'selection'}, {'fault'}), f'EXPECTED_BRANCH:{vid}:{mode}')
            if 'selection' in branch:
                sel = branch['selection']
                need(set(sel) == {'operation', 'next_state'}, f'EXPECTED_SELECTION_SHAPE:{vid}:{mode}')
                need(isinstance(sel['operation'], dict) and 'op' in sel['operation'],
                     f'EXPECTED_OPERATION:{vid}:{mode}')
                need(isinstance(sel['next_state'], list), f'EXPECTED_NEXT_STATE:{vid}:{mode}')
                _match_offer(inputs[vid], sel['operation'], vid, mode)
            else:
                need(isinstance(branch['fault'], str) and branch['fault'], f'EXPECTED_FAULT:{vid}:{mode}')
    return {
        'schema': SCHEMA,
        'manifest_sha256': sha(manifest),
        'expected_sha256': sha(expected_path),
        'vector_sha256': input_digests,
        'records': records,
        'inputs': inputs,
    }


def _match_offer(decision_input, operation, vid, mode):
    """Require the expected operation to be one of the offers in the input."""
    offers = decision_input.get('offers')
    need(isinstance(offers, list), f'INPUT_OFFERS:{vid}')
    for offer in offers:
        if offer.get('operation') == operation:
            return offer
    raise OracleError(f'EXPECTED_OPERATION_NOT_OFFERED:{vid}:{mode}')


def expectation(contract, mode, vid):
    """Normalize one (mode, vector) expectation into a comparable record."""
    branch = contract['records'][vid][mode]
    if 'selection' in branch:
        sel = branch['selection']
        offer = _match_offer(contract['inputs'][vid], sel['operation'], vid, mode)
        return {
            'kind': 'selection',
            'operation': sel['operation'],
            'next_state': sel['next_state'],
            'offered_id': offer['id'],
        }
    return {'kind': 'fault', 'code': branch['fault']}


def cells(contract):
    """The 64 executable cells, in a fixed order."""
    for kind, mode in ARTIFACTS:
        for i in range(1, VECTOR_COUNT + 1):
            vid = f'decision-{i:02d}'
            yield kind, mode, vid, expectation(contract, mode, vid)


def operation_of(observed, decision_input):
    """Recover the operation behind an observed selection.

    The guest returns a local offer id; the operation is a property of the
    input offer table, so resolve it here rather than trusting the guest.
    """
    sel = observed.get('selection')
    if not isinstance(sel, dict):
        return None, 'NO_SELECTION'
    oid = sel.get('offer_id')
    for offer in decision_input.get('offers') or []:
        if offer.get('id') == oid:
            return offer.get('operation'), None
    return None, f'UNKNOWN_OFFER_ID:{oid}'


def compare(record, observed, decision_input):
    """Compare one observation against one independent expectation.

    Returns a list of ``(field, expected, observed)`` failures; empty means the
    cell matched. Never mutates the record.
    """
    fails = []
    if not isinstance(observed, dict):
        return [('observation', 'dict', type(observed).__name__)]
    if observed.get('admitted') is False:
        return [('admission', True, observed.get('code'))]
    if record['kind'] == 'fault':
        if observed.get('class') != 'fault':
            fails.append(('class', 'fault', observed.get('class')))
        if observed.get('code') != record['code']:
            fails.append(('code', record['code'], observed.get('code')))
        return fails
    if observed.get('class') != 'selection':
        fails.append(('class', 'selection', observed.get('class')))
        if observed.get('code') is not None:
            fails.append(('code', None, observed.get('code')))
        return fails
    operation, err = operation_of(observed, decision_input)
    if err:
        fails.append(('operation', record['operation'], err))
    elif operation != record['operation']:
        fails.append(('operation', record['operation'], operation))
    got_state = (observed.get('selection') or {}).get('next_state')
    if got_state != record['next_state']:
        fails.append(('next_state', record['next_state'], got_state))
    return fails


def selfcheck(contract, observations):
    """Prove the comparator rejects wrong results.

    ``observations`` is an iterable of ``(mode, vid, observed, decision_input)``
    taken from a real run. For each one we build three mutations that must be
    detected, so a comparator that silently returns "equal" cannot pass.

    Returns a dict of mutation -> number of cases caught.
    """
    caught = {'wrong_operation': 0, 'wrong_next_state': 0, 'fault_forged': 0}
    tried = {'wrong_operation': 0, 'wrong_next_state': 0, 'fault_forged': 0}
    for mode, vid, observed, decision_input in observations:
        record = expectation(contract, mode, vid)
        if record['kind'] == 'fault':
            # Forge a selection where a fault is required.
            forged = dict(observed)
            forged['class'] = 'selection'
            forged['code'] = None
            forged['selection'] = {'offer_id': (decision_input.get('offers') or [{}])[0].get('id'),
                                   'next_state': []}
            tried['fault_forged'] += 1
            if compare(record, forged, decision_input):
                caught['fault_forged'] += 1
            continue
        # Wrong operation: swap to a different offered operation if one exists.
        others = [o for o in (decision_input.get('offers') or [])
                  if o.get('operation') != record['operation']]
        if others:
            forged = json.loads(json.dumps(observed))
            forged['selection']['offer_id'] = others[0]['id']
            tried['wrong_operation'] += 1
            if compare(record, forged, decision_input):
                caught['wrong_operation'] += 1
        # Wrong next_state.
        forged = json.loads(json.dumps(observed))
        state = list(record['next_state'])
        forged['selection']['next_state'] = state + [1]
        tried['wrong_next_state'] += 1
        if compare(record, forged, decision_input):
            caught['wrong_next_state'] += 1
    return {'tried': tried, 'caught': caught,
            'complete': all(tried[k] == caught[k] for k in tried) and sum(tried.values()) > 0}


def contract_digest(contract):
    """Stable digest of the loaded expectation source, for round comparison."""
    payload = {
        'manifest_sha256': contract['manifest_sha256'],
        'expected_sha256': contract['expected_sha256'],
        'vector_sha256': contract['vector_sha256'],
    }
    return hashlib.sha256(canonical(payload)).hexdigest()
