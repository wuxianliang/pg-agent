"""Clean-room W5 selection/fair oracle and controlled legacy cross-checks."""
from __future__ import annotations

import argparse
from contextlib import closing
from copy import deepcopy
import hashlib
from itertools import product
import json
from pathlib import Path
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import EvidenceStore, cancellation_scope, sha256
from v25.harness.fixture import PrivateFixture


def choose(host_ids, business_ids, streak, cursor):
    if business_ids and (not host_ids or streak == 3):
        klass, ids, next_streak = 'business', business_ids, 0
    elif host_ids:
        klass, ids, next_streak = 'host', host_ids, min(3, streak + 1)
    else:
        return None, None, streak
    index = 0
    if cursor in ids:
        index = (ids.index(cursor) + 1) % len(ids)
    elif cursor is not None:
        index = next((i for i, value in enumerate(ids) if value > cursor), 0)
    return klass, ids[index], next_streak


def enumerate_selection():
    rows = []
    for nh, nb, streak in product(range(3), range(3), range(4)):
        hosts = [str(UUID(int=i + 1)) for i in range(nh)]
        business = [str(UUID(int=i + 10)) for i in range(nb)]
        for cursor in [None] + hosts + business:
            klass, target, next_streak = choose(hosts, business, streak, cursor)
            if target is None:
                continue
            rows.append(dict(id=f'selection-nh{nh}-nb{nb}-s{streak}-c{cursor}',
                             input=dict(host_ids=hosts, business_ids=business,
                                        streak=streak, cursor=cursor),
                             expected=dict(klass=klass, effect_id=target, next_streak=next_streak,
                                           cursor=target),
                             status='accepted', origin='spec'))
    return rows


def simulate_fair(initial_state, visit_budget, scripted_claim_results):
    state = deepcopy(initial_state)
    roots = state['roots']
    remaining = state['remaining']
    cursors = state['cursors']
    streaks = state['streaks']
    outcome = scripted_claim_results
    expected, visits = [], []
    suppressed, completed = set(), set()
    pass_seen, residual, pass_progress = set(), {}, False
    stop = 'budget_exhausted'
    for index in range(visit_budget):
        root = roots[index % len(roots)]
        visits.append(root)
        visible = [value for values in remaining[root].values() for value in values]
        available = {klass: [value for value in values if value not in suppressed]
                     for klass, values in remaining[root].items()}
        klass = 'business' if available['business'] and (not available['host'] or streaks[root] == 3) else 'host'
        selected_class, effect_id, next_streak = choose(
            available['host'], available['business'], streaks[root], cursors[(root, klass)])
        if effect_id is not None:
            expected.append((root, selected_class, effect_id))
            cursors[(root, selected_class)] = effect_id
            streaks[root] = next_streak
            suppressed.add(effect_id)
            if outcome == 'success':
                remaining[root][selected_class].remove(effect_id)
                completed.add(effect_id)
                pass_progress = True
        residual[root] = bool(visible)
        pass_seen.add(root)
        if len(pass_seen) == len(roots):
            if not any(residual.values()):
                stop = 'idle'
                break
            if not pass_progress:
                stop = 'blocked_no_progress'
                break
            pass_seen.clear()
            pass_progress = False
    cursor_rows = [dict(scope=scope, klass=klass, effect_id=effect_id)
                   for (scope, klass), effect_id in sorted(cursors.items())]
    return dict(visits=visits, selected=expected, completed=sorted(completed),
                cursors=cursor_rows, streaks=streaks,
                stats=dict(new_opportunities=len(expected), executed=len(completed),
                           claim_conflicts=len(expected) if outcome == 'deferred' else 0,
                           stop_reason=stop))


def _entry_case(s, nh, nb, streak, outcome, anchor, budget):
    roots = [str(UUID(int=10000 + i)) for i in range(s)]
    remaining = {root: {'host': [], 'business': []} for root in roots}
    cursors, streaks = {}, {root: streak for root in roots}
    for si, root in enumerate(roots):
        for klass, n, offset in (('host', nh, 1), ('business', nb, 10)):
            for i in range(n):
                remaining[root][klass].append(str(UUID(int=100 * si + offset + i)))
    for root in roots:
        for klass, values in remaining[root].items():
            values.sort()
            cursors[(root, klass)] = values[min(anchor, len(values) - 1)] if anchor >= 0 and values else None
    initial = dict(roots=roots, remaining=remaining, cursors=cursors, streaks=streaks)
    trace = simulate_fair(initial, budget, outcome)
    identifier = f'entry-s{s}-nh{nh}-nb{nb}-st{streak}-o{outcome}-a{anchor}-b{budget}'
    return dict(id=identifier,
                input=dict(s=s, nh=nh, nb=nb, streak=streak, outcome=outcome,
                           anchor=anchor, budget=budget),
                expected=trace, status='accepted', origin='spec')


def enumerate_entry():
    rows = []
    for s, nh, nb, streak, outcome in product(range(1, 4), range(3), range(3), range(4), ('success', 'deferred')):
        for anchor in range(-1, max(nh, nb)):
            for budget in range(1, 3 * s + 1):
                rows.append(_entry_case(s, nh, nb, streak, outcome, anchor, budget))
    return rows


def _chain_digest(rows):
    digest = hashlib.sha256()
    for row in rows:
        digest.update(json.dumps(row['expected']['selected']).encode())
    return digest.hexdigest()


def _crosscheck_selection(rows):
    from v24.s12.fair_support import reference_choice
    for row in rows:
        arguments = row['input']
        actual = reference_choice(arguments['host_ids'], arguments['business_ids'],
                                  arguments['streak'], arguments['cursor'])
        expected = (row['expected']['klass'], row['expected']['effect_id'], row['expected']['next_streak'])
        if actual != expected:
            raise AssertionError(('selection_crosscheck', row['id'], actual, expected))
    return len(rows)


def _legacy_entry_digest(owner):
    from v24.s12 import test_g11
    test_g11.exhaustive_model(owner)
    with owner.cursor() as cursor:
        cursor.execute("SELECT payload FROM v24_fake.journal WHERE op='model_enum' "
                       "ORDER BY effect_id DESC LIMIT 1")
        row = cursor.fetchone()
    if not row:
        raise AssertionError('missing model_enum')
    return row[0]


def _legacy_selection_stdout():
    import io
    from contextlib import redirect_stdout
    from v24.s12 import test_g11
    stream = io.StringIO()
    with redirect_stdout(stream):
        test_g11.model_check()
    text = stream.getvalue()
    import re
    match = re.search(r'\[G11/model\] (\d+) finite selection states', text)
    if not match:
        raise AssertionError('missing selection count')
    return dict(count=int(match.group(1)), trace=text.strip())


def oracle_suite(store):
    selection = enumerate_selection()
    entry = enumerate_entry()
    if len(selection) != 104 or len(entry) != 3168:
        raise AssertionError((len(selection), len(entry)))
    checked = _crosscheck_selection(selection)
    selection_document = dict(format='v25-fair-selection', v=1,
                              count=len(selection), crosschecked=checked, cases=selection)
    entry_document = dict(format='v25-fair-entry', v=1, count=len(entry),
                          chain_trace_sha256=_chain_digest(entry), cases=entry)
    store.write('fair/selection.json', selection_document)
    store.write('fair/entry.json', entry_document)
    legacy_selection = _legacy_selection_stdout()
    if legacy_selection['count'] != len(selection):
        raise AssertionError(('selection_count_mismatch', legacy_selection))
    with PrivateFixture() as fixture:
        with closing(fixture.db.connect()) as owner:
            legacy = _legacy_entry_digest(owner)
    report = dict(format='v25-fair-oracle', v=1, status='PASS',
                  selection_count=len(selection), entry_count=len(entry),
                  selection_crosscheck=checked, legacy_selection=legacy_selection,
                  cleanroom_chain_trace_sha256=entry_document['chain_trace_sha256'],
                  legacy_model_enum=legacy,
                  digest_matches=entry_document['chain_trace_sha256'] == legacy['trace_sha256'])
    if not report['digest_matches']:
        raise AssertionError(report)
    store.write('fair/report.json', report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    try:
        report = oracle_suite(store)
    except Exception as exc:
        print('[failed] fair oracle: ' + type(exc).__name__, flush=True)
        return 1
    print(json.dumps(report))
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
