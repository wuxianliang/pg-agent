"""R11 paired Python helper versus real PostgreSQL jsonb::text evidence."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import EvidenceStore, cancellation_scope
from v25.harness.fixture import PrivateFixture
from v24.host.canonical import pg_jsonb_text

CASES = [
    '{}', '{"a":1}', '{"a":1,"aa":2,"b":3}', '{"键":"雪","e":"é"}',
    '{"x":1.25}', '{"x":-0.0}', '{"x":9007199254740991}',
    '{"x":9007199254740992}', '{"x":9007199254740993}',
    '{"a":1,"a":2}', '{"x":"\\b\\f\\n\\r\\t\\"\\\\/"}',
    '{"a":[{"b":[1,2,{"c":true}]}]}',
]


def probe(store):
    from v24.host.canonical import pg_jsonb_text
    rows = []
    with PrivateFixture() as fixture:
        with closing(fixture.db.connect('admin')) as connection:
            for raw in CASES:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT %s::jsonb::text', (raw,))
                    actual = cursor.fetchone()[0]
                connection.commit()
                helper = pg_jsonb_text(json.loads(raw))
                rows.append(dict(input=raw, postgres=actual, helper=helper,
                                 equal=actual == helper))
    mismatches = [row for row in rows if not row['equal']]
    report = dict(format='v25-pg-jsonb-pairs', v=1,
                  status='PASS' if not mismatches else 'DEVIATION',
                  cases=rows, mismatch_count=len(mismatches),
                  deviation_id='DEV-M0-5' if mismatches else None,
                  authority='actual_postgresql_jsonb_text')
    store.write('pg-jsonb-pairs.json', report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    report = probe(store)
    print(json.dumps(report))
    return 0 if report['status'] in ('PASS', 'DEVIATION') else 1


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
