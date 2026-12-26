"""Standalone negative controls for the P0 probe (no DB/network/provider IO).

A PASS here validates the detector, never M1 or the blocked P0 contract.
"""
from __future__ import annotations

import copy
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import Cancelled, ContractError, Status, Unverified, sha256  # noqa: E402
from v24.host.canonical import pg_jsonb_text  # noqa: E402
from v25.harness import m1_preflight as preflight  # noqa: E402
from v25.harness.m1_preflight import (  # noqa: E402
    CASES, approval_reachability, classify_pair, evaluate,
)


def rejected(call, reason):
    try:
        call()
    except ContractError as exc:
        assert str(exc) == reason, (str(exc), reason)
    else:
        raise AssertionError('negative control accepted')


def main():
    assert classify_pair({'x': 1}, '{"x": 1}') == 'equal'
    assert classify_pair({'x': 1.0}, '{"x": 1.0}') == 'equal'
    assert classify_pair({'x': -0.0}, '{"x": 0.0}') == 'DEV-M1-1'
    assert classify_pair({'x': 1e-5}, '{"x": 0.00001}') == 'additional_pg_text_difference'
    assert classify_pair({'x': 1e16}, '{"x": 10000000000000000}') == 'additional_pg_text_difference'
    # Negative-zero scope cannot hide scale loss, another numeric difference,
    # a changed string, a different value or a changed key order.
    for document, actual in (
        ({'x': -0.0}, '{"x": 0}'),
        ({'x': -0.0, 'y': 1e-5}, '{"x": 0.0, "y": 0.00001}'),
        ({'x': '-0.0'}, '{"x": "0.0"}'),
        ({'x': 1}, '{"x": 2}'),
        ({'x': -0.0, 'yy': 1}, '{"yy": 1, "x": 0.0}'),
    ):
        assert classify_pair(document, actual) == 'additional_pg_text_difference'

    rows = []
    with tempfile.TemporaryDirectory(prefix='v25-m1-p0-selftest-') as directory:
        for name, lexical in CASES:
            value = json.loads(lexical)
            descriptor, reachability = approval_reachability(value, Path(directory))
            _, reachability = approval_reachability(
                value, Path(directory), pg_digest=sha256(pg_jsonb_text(descriptor).encode()))
            assert all(reachability[key] is True for key in
                       ('legacy_adapter', 'legacy_tool', 'legacy_pin', 'legacy_binding'))
            assert reachability['v2_rejected']['default'] is True
            should_reject = type(value) is float or abs(value) > 2**53 - 1
            assert reachability['v2_rejected']['enum'] is should_reject
            assert reachability['v2_rejected']['strict_parser'] is should_reject
            for shape, document in (('scalar', {'x': value}), ('legacy_descriptor', descriptor)):
                helper = pg_jsonb_text(document)
                rows.append(dict(id=f'P0-PG-{name}-{shape}', input=json.dumps(document),
                                 helper_text=helper, postgres_text=helper,
                                 helper_sha256=sha256(helper.encode()),
                                 postgres_sha256=sha256(helper.encode()), classification='equal',
                                 reachability=reachability))
    assert evaluate(rows).status == Status.PASS
    unreachable = copy.deepcopy(rows)
    unreachable[0]['reachability']['legacy_pin'] = False
    unreachable[0]['reachability']['reasons']['legacy_pin'] = 'registry_rejected'
    assert evaluate(unreachable).status == Status.PASS
    rejected(lambda: evaluate([{}] * 24), 'p0_rows_malformed')
    malformed = copy.deepcopy(rows)
    del malformed[0]['reachability']['v2_rejected']
    rejected(lambda: evaluate(malformed), 'p0_rows_malformed')
    forged = copy.deepcopy(rows)
    forged[0]['input'] = '{"x":1.0}'
    rejected(lambda: evaluate(forged), 'p0_input_binding')
    forged = copy.deepcopy(rows)
    forged[0]['reachability']['legacy_pin'] = False
    rejected(lambda: evaluate(forged), 'p0_legacy_reachability')
    forged = copy.deepcopy(rows)
    forged[0]['reachability']['v2_rejected']['enum'] = True
    rejected(lambda: evaluate(forged), 'p0_v2_reachability')
    rejected(lambda: evaluate(rows[:-1]), 'p0_case_set_mismatch')
    rejected(lambda: evaluate([rows[0], *rows[1:-1], rows[0]]), 'p0_case_set_mismatch')

    changed = copy.deepcopy(rows)
    row = next(row for row in changed if row['id'] == 'P0-PG-small_exponent-scalar')
    row.update(postgres_text='{"x": 0.00001}',
               postgres_sha256=sha256(b'{"x": 0.00001}'),
               classification='additional_pg_text_difference')
    result = evaluate(changed)
    assert result.status == Status.FAIL
    assert result.errors == ['P0_PG_TEXT_REVISION_REQUIRED:P0-PG-small_exponent-scalar']
    row['reachability']['legacy_pin'] = False
    row['reachability']['reasons']['legacy_pin'] = 'registry_rejected'
    assert evaluate(changed).status == Status.FAIL  # §3.6 stop does not depend on reachability.
    row['classification'] = 'DEV-M1-1'
    rejected(lambda: evaluate(changed), 'p0_pair_integrity')
    row['classification'] = 'additional_pg_text_difference'
    row['helper_sha256'] = '0' * 64
    rejected(lambda: evaluate(changed), 'p0_pair_integrity')
    # A missing capability, actual policy violation and cancellation remain
    # distinguishable; cancellation must not write a normal evidence report.
    for failure, status in (
        (Unverified('os_network_guard_unavailable'), Status.UNVERIFIED),
        (ContractError('fixture_requires_pg18'), Status.UNVERIFIED),
        (ContractError('fixture_disk_floor'), Status.UNVERIFIED),
        (ContractError('guard_listener_accepted'), Status.FAIL),
        (ContractError('fixture_tcp_forbidden'), Status.FAIL),
    ):
        store = Mock()
        with patch.object(preflight, 'source_identity', return_value={}), \
                patch.object(preflight, 'probe_guard', side_effect=failure):
            assert preflight.run(store).status == status
        store.write.assert_called_once()
    store = Mock()
    with patch.object(preflight, 'source_identity', return_value={}), \
            patch.object(preflight, 'probe_guard', side_effect=Cancelled('execution_cancelled')):
        rejected(lambda: preflight.run(store), 'execution_cancelled')
    store.write.assert_not_called()

    report = {}
    child = SimpleNamespace(returncode=2, stderr=b'p0_pg_child_error:ModuleNotFoundError\n', stdout=b'')
    try:
        preflight._child_rows(child, report)
    except Unverified:
        pass
    else:
        raise AssertionError('missing child capability became a probe result')
    assert report['child_error'] == 'p0_pg_child_error:ModuleNotFoundError'
    child.returncode = 1
    child.stderr = b'SYNTHETIC_SECRET_ERROR_DETAIL\n'
    rejected(lambda: preflight._child_rows(child, report), 'p0_guarded_pg_child_failed')
    assert report['child_error'] == 'p0_child_failure'
    with patch.object(preflight, '_pg_child', side_effect=ModuleNotFoundError('SYNTHETIC_SECRET')), \
            redirect_stderr(io.StringIO()) as stderr:
        assert preflight.main(['--pg-child']) == 2
    assert stderr.getvalue() == 'p0_pg_child_error:ModuleNotFoundError\n'
    with patch.object(preflight, '_pg_child', side_effect=Cancelled('execution_cancelled')):
        rejected(lambda: preflight.main(['--pg-child']), 'execution_cancelled')

    print('PASS P0 detector controls; M1 remains INCOMPLETE')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
