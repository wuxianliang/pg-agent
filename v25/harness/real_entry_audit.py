#!/usr/bin/env python3
"""W9 static real-entry audit; never opens a provider socket or database."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v25.harness.common import EvidenceStore, cancellation_scope


def lines(path):
    return (ROOT / path).read_text().splitlines()


def locate(path, needle):
    for number, text in enumerate(lines(path), 1):
        if needle in text:
            return f'{path}:{number}'
    raise AssertionError((path, needle))


def audit():
    entries = [
        dict(id='v24.host.smoke', status='compatible',
             contract='separate bounded host smoke; no UI scratch contract',
             evidence=[locate('v24/host/smoke.py', 'def _key()'),
                       locate('v24/host/smoke.py', "print(\"credentials_absent\")"),
                       locate('v24/host/smoke.py', 'adapter = DeepSeekAdapter'),
                       locate('v24/host/smoke.py', 'worker.run_until_idle')],
             rust_position='replace HostWorker while preserving key check before adapter and bounded run'),
        dict(id='v24.ui.app', status='compatible',
             contract='key → adapter/preflight → empty scratch → directories/DB/runtime',
             evidence=[locate('v24/ui/app.py', 'adapter = create_real_adapter(limits)'),
                       locate('v24/ui/app.py', 'real_workspace = _real_scratch_workspace'),
                       locate('v24/ui/app.py', 'data_dir.mkdir'),
                       locate('v24/ui/app.py', 'self.rt = AgentRuntime')],
             rust_position='AgentRuntime adapter boundary; no adapter or resource construction without key'),
        dict(id='v24.ui.real', status='compatible',
             contract='key → adapter/preflight → private evidence/scratch → DB/runtime',
             evidence=[locate('v24/ui/real.py', 'adapter = create_real_adapter(limits)'),
                       locate('v24/ui/real.py', 'return 2 if reason == "credentials_absent"'),
                       locate('v24/ui/real.py', 'evidence = Path(tempfile.mkdtemp'),
                       locate('v24/ui/real.py', 'with setup_db() as fixture:'),
                       locate('v24/ui/real.py', 'rt = AgentRuntime')],
             rust_position='manual CLI pump boundary; inherited subprocess tripwires remain authoritative'),
        dict(id='demo_v15.drive', status='compatible_reference_only',
             contract='separate v15 demo, not a v24 production runtime entry',
             evidence=[locate('demo_v15/drive.py', 'def build_real_provider():'),
                       locate('demo_v15/drive.py', 'return _early("credentials_absent", 2)'),
                       locate('demo_v15/drive.py', 'mode = environ.get("DEMO_MODE", "fake")')],
             rust_position='no shared pump migration; retain as independent reference entry'),
    ]
    test = locate('v24/ui/test_real_entry.py', 'def cli_subprocess_contracts():')
    return dict(format='v25-w9-real-entry-audit', v=1, status='PASS',
                provider_sockets=0, database_connections=0, entries=entries,
                runtime_no_key_evidence=[test, 'v24/ui/run_m4_checks.py:entry'],
                blockers=[], note='Static audit plus inherited fake/no-key gates; no real-provider acceptance claimed.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence-dir', type=Path, required=True)
    args = parser.parse_args(argv)
    store = EvidenceStore(args.evidence_dir)
    try:
        report = audit()
    except Exception as exc:
        print('[failed] real entry audit: ' + type(exc).__name__, flush=True)
        return 1
    store.write('real-entry-audit.json', report)
    print(json.dumps(dict(status=report['status'], entries=len(report['entries']),
                          blockers=report['blockers'])))
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
