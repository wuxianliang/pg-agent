"""Read-only verification of B-M4 and its two historical 34-command receipts."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

from v25.harness.common import BASELINE, ContractError, ROOT, sha256

M4_RECEIPTS = (
    ('/private/tmp/v24-m4-verify-20261106T1/acceptance-receipt.json',
     '49e62c21b6e7df9ecd5c87913bb5a823c01d8c319c2bb0167590f2a161b38b48'),
    ('/private/tmp/v24-m4-fresh-20261107T011239Z/acceptance-receipt.json',
     '60c56002d41e14bae1224d3e45d0550c41ecf3e8fdb8a1f01a8ae3376d4b68da'),
)


def git(*args, root=ROOT):
    result = subprocess.run(['git', *args], cwd=root, capture_output=True, check=False)
    if result.returncode:
        raise ContractError('git_verification_failed')
    return result.stdout.decode('utf-8').strip()


def verify_m4_receipt(raw, expected_digest, current_sources):
    if sha256(raw) != expected_digest:
        raise ContractError('m4_receipt_digest')
    receipt = json.loads(raw)
    if (receipt['format'] != 'v24-session-m4-acceptance-v1'
            or receipt['status'] != 'complete'
            or receipt['milestone_acceptance'] is not True
            or receipt['only'] is not None
            or receipt['expected_checks'] != 34
            or receipt['executed_checks'] != 34
            or len(receipt['results']) != 34
            or receipt['errors']):
        raise ContractError('m4_receipt_incomplete')
    if not receipt['source_before'] == receipt['source_after'] == current_sources:
        raise ContractError('m4_source_mismatch')
    from v24.ui.run_m4_checks import CHECKS, check_id
    for index, (row, expected) in enumerate(zip(receipt['results'], CHECKS), 1):
        group, argv, code, _ = expected
        if (row['id'] != check_id(index, group, argv)
                or row['group'] != group or row['argv'] != argv
                or row['exit'] != code or not row['passed'] or row['errors']
                or not row['source_before'] == row['source_after'] == current_sources):
            raise ContractError('m4_command_mismatch')
    return dict(status='complete', commands=34, sha256=expected_digest,
                source_files=len(current_sources))


def verify_anchors(*, root: Path = ROOT):
    from v24.ui.run_m4_checks import SOURCE_MANIFEST, source_hashes
    # A later local M0 commit must remain reproducible. Require ancestry and
    # the exact frozen v24 tree, rather than requiring HEAD never to advance.
    git('merge-base', '--is-ancestor', BASELINE, 'HEAD', root=root)
    if git('diff', '--name-only', BASELINE, '--', 'v24', root=root):
        raise ContractError('v24_frozen_diff')
    if git('status', '--porcelain', '--', 'v24', root=root):
        raise ContractError('v24_frozen_status')
    if (root / 'v25/rust').exists():
        raise ContractError('m0_production_rust_forbidden')
    sources = source_hashes(root, json.loads((root / SOURCE_MANIFEST).read_bytes()))
    proofs = []
    for path, digest in M4_RECEIPTS:
        raw = Path(path).read_bytes()
        proof = verify_m4_receipt(raw, digest, sources)
        proofs.append(dict(path=path, **proof))
    return dict(format='v25-m0-anchors', v=1, baseline_commit=BASELINE,
                head_commit=git('rev-parse', 'HEAD', root=root),
                python_fallback_commit=BASELINE,
                branch=git('branch', '--show-current', root=root),
                parents=git('show', '-s', '--format=%P', BASELINE, root=root).split(),
                upstream=git('for-each-ref', '--format=%(upstream:short)',
                             'refs/heads/' + git('branch', '--show-current', root=root), root=root),
                initial_untracked=git('ls-files', '--others', '--exclude-standard', root=root).splitlines(),
                frozen_v24=True, m4_receipts=proofs, push_authorized=False)
