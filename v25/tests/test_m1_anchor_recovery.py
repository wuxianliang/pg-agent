#!/usr/bin/env python3
"""Full dated M1 preservation checks with explicit profile/evidence selection.

Not a milestone runner. Executes original GROUPS; only historical is replaced.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v25.harness.anchors import verify_m4_receipt
from v25.harness.common import (
    ContractError, EvidenceStore, Result, Unverified, cancellation_scope,
    canonical, sha256, source_identity,
)
from v25.harness.m1_anchors import (
    CANDIDATE_FILES, NORMATIVE, PROFILE, _read, _verify, _verify_logs,
)
from v25.tests.test_baseline import GROUPS, historical


def candidate_identity(root=ROOT):
    manifest = json.loads((root / 'v25/gate/source_manifest.json').read_bytes())
    base = source_identity(manifest, root=root)
    extra = [{'path': name, 'sha256': sha256(_read(root / name))}
             for name in (*NORMATIVE, *CANDIDATE_FILES)]
    return dict(source=base, explicit=extra,
                aggregate=sha256(canonical(dict(source=base, explicit=extra))))


def capture_identity(root=ROOT):
    try:
        return candidate_identity(root), None
    except (OSError, ValueError, ContractError):
        return None, 'candidate_identity_unavailable'


def _identity_result(result, before, after):
    if before is None or after is None:
        result.fail('candidate_identity_unavailable')
    elif before != after:
        result.fail('source_drift')
    return dict(**result.as_dict(), source_before=before, source_after=after)


def anchor_negative_controls(raw_profile, evidence_root, phase):
    profile = json.loads(raw_profile)
    names = []

    def reject(name, action, reason, kind=ContractError):
        try:
            action()
        except kind as exc:
            if str(exc) != reason:
                raise ContractError('negative_wrong_reason:' + name) from None
        else:
            raise ContractError('negative_accepted:' + name)
        names.append(name)

    def mutate_profile(name, mutate, reason, *, selected_phase=phase):
        doc = deepcopy(profile)
        mutate(doc)
        reject(name, lambda: _verify(canonical(doc), evidence_root, selected_phase), reason)

    mutate_profile('missing-slot', lambda p: p['slots'].pop(), 'anchor_slots')
    mutate_profile('duplicate-slot', lambda p: p['slots'].__setitem__(1, p['slots'][0]),
                   'anchor_original_identity')
    mutate_profile('wrong-original-path', lambda p: p['slots'][0].update(original_path='/tmp/wrong'),
                   'anchor_original_identity')
    mutate_profile('wrong-slot-id', lambda p: p['slots'][0].update(id='m4-wrong'),
                   'anchor_original_identity')
    mutate_profile('wrong-historical-sha', lambda p: p['slots'][0].update(sha256='0' * 64),
                   'anchor_historical_digest')
    mutate_profile('wrong-source-map', lambda p: p['source_manifest'].update(sources_sha256='0' * 64),
                   'anchor_source_identity')
    for name, path in (('parent-escape', '../outside'), ('absolute-escape', '/tmp/outside'),
                       ('noncanonical-path', 'slot-2//acceptance-receipt.json')):
        mutate_profile(name, lambda p, path=path: p['slots'][0].update(receipt=path),
                       'anchor_path_escape')
    for source in ('latest', 'fresh_current'):
        mutate_profile('disabled-source-' + source,
                       lambda p, source=source: p['slots'][0].update(source=source), 'anchor_source')
    for name, mutate in (
        ('extra-profile-field', lambda p: p.update(extra=True)),
        ('bool-version', lambda p: p.update(v=True)),
        ('wrong-baseline', lambda p: p.update(baseline_commit='0' * 40)),
    ):
        mutate_profile(name, mutate, 'anchor_profile_shape')
    reject('duplicate-profile-key',
           lambda: _verify(b'{"v":1,"v":1}', evidence_root, phase), 'anchor_duplicate_key')
    mutate_profile('unknown-phase', lambda p: None, 'anchor_phase', selected_phase='latest')
    mutate_profile('product-before-a1', lambda p: p.update(m1_registration={}),
                   'pre_a1_product_registration')
    reject('disabled-m1-phase', lambda: _verify(raw_profile, evidence_root, 'm1'),
           'm1_phase_not_enabled', Unverified)

    from v24.ui.run_m4_checks import SOURCE_MANIFEST, source_hashes
    sources = source_hashes(ROOT, json.loads((ROOT / SOURCE_MANIFEST).read_bytes()))
    with tempfile.TemporaryDirectory(prefix='v25-m1-anchor-negative-') as directory:
        temporary = Path(directory).resolve()
        copied = temporary / 'copy'
        shutil.copytree(evidence_root, copied)
        copied.chmod(0o755)
        reject('insecure-root', lambda: _verify(raw_profile, copied, phase), 'anchor_root_permissions')
        copied.chmod(0o700)
        for index, slot in enumerate(profile['slots']):
            prefix = f'slot-{index + 1}-'
            target = copied / slot['receipt']
            raw = target.read_bytes()
            target.unlink()
            reject(prefix + 'missing-receipt', lambda: _verify(raw_profile, copied, phase),
                   'anchor_evidence_missing', Unverified)
            target.symlink_to(evidence_root / slot['receipt'])
            reject(prefix + 'symlink-receipt', lambda: _verify(raw_profile, copied, phase),
                   'anchor_path_symlink')
            target.unlink()
            target.write_bytes(raw)
            target.chmod(0o644)
            reject(prefix + 'insecure-receipt', lambda: _verify(raw_profile, copied, phase),
                   'anchor_file_permissions')
            target.chmod(0o600)
            target.parent.chmod(0o755)
            reject(prefix + 'insecure-directory', lambda: _verify(raw_profile, copied, phase),
                   'anchor_directory_permissions')
            target.parent.chmod(0o700)
            log = next(target.parent.glob('*.log'))
            original_log = log.read_bytes()
            log.chmod(0o644)
            reject(prefix + 'insecure-log', lambda: _verify(raw_profile, copied, phase),
                   'anchor_file_permissions')
            log.chmod(0o600)
            log.write_bytes(original_log + b'\ncorruption\n')
            reject(prefix + 'corrupt-log', lambda: _verify(raw_profile, copied, phase),
                   'anchor_log_integrity')
            log.write_bytes(original_log)
            target.write_bytes(raw + b' ')
            reject(prefix + 'receipt-byte-corruption', lambda: _verify(raw_profile, copied, phase),
                   'm4_receipt_digest')
            target.write_bytes(raw)

            # Validate receipt structure with a rebound checksum at the existing
            # pure validator boundary. Never introduce a fresh_current shortcut.
            for name, mutate, reason in (
                ('deleted-command', lambda r: r['results'].pop(), 'm4_receipt_incomplete'),
                ('wrong-argv', lambda r: r['results'][0].update(argv=['wrong']), 'm4_command_mismatch'),
                ('wrong-exit', lambda r: r['results'][0].update(exit=2), 'm4_command_mismatch'),
                ('source-drift', lambda r: r['source_after'].update(extra='changed'), 'm4_source_mismatch'),
            ):
                receipt = json.loads(raw)
                mutate(receipt)
                encoded = canonical(receipt)
                reject(prefix + name,
                       lambda: verify_m4_receipt(encoded, sha256(encoded), sources), reason)
            receipt = json.loads(raw)
            receipt['results'][0]['log'] = '/tmp/outside.log'
            reject(prefix + 'log-binding',
                   lambda: _verify_logs(receipt, copied, target, slot['original_path']), 'anchor_log_binding')
            # Test SKIP detection independently of the hash gate using only a
            # private log-stage fixture; no proof is emitted from this fixture.
            receipt = json.loads(raw)
            first = receipt['results'][0]
            first_log = target.parent / Path(first['log']).name
            saved = first_log.read_bytes()
            skipped = saved + b'\n[SKIP]\n'
            first_log.write_bytes(skipped)
            first['sha256'] = sha256(skipped)
            reject(prefix + 'skip-log',
                   lambda: _verify_logs(receipt, copied, target, slot['original_path']), 'anchor_log_skip')
            first_log.write_bytes(saved)

        missing = temporary / 'missing-source'
        missing.mkdir()
        reject('missing-frozen-source', lambda: _read(missing / 'manifest.json'), 'anchor_source_missing')
        before, initial_error = capture_identity(missing)
        after, final_error = capture_identity(missing)
        if initial_error is None or final_error is None:
            raise ContractError('negative_identity_not_missing')
        failed = Result()
        landed = _identity_result(failed, before, after)
        failure_store = EvidenceStore(temporary / 'identity-failure')
        row = failure_store.write('failure.json', landed)
        report = json.loads((failure_store.path / row['path']).read_bytes())
        if report['status'] != 'FAIL' or report['source_before'] is not None or report['source_after'] is not None:
            raise ContractError('negative_identity_failure_landing')
        names.append('missing-identity-failure-landed')
    return names


def run(args):
    if not __debug__:
        raise ContractError('optimized_python_forbidden')
    store = EvidenceStore(Path(args.evidence_dir))
    result = Result()
    rows = []
    proof = None
    negatives = []
    before, initial_error = capture_identity()
    current_check = 'candidate.before'
    profile_sha = None
    try:
        if initial_error:
            raise ContractError(initial_error)
        profile_raw = _read(Path(args.profile).absolute(), missing_is_unverified=True)
        profile_sha = sha256(profile_raw)
        evidence_root = Path(args.evidence_root).absolute()
        replaced = 0
        for group, checks in GROUPS.items():
            for check in checks:
                name = 'm1_current_anchors' if check is historical else check.__name__
                current_check = f'{group}.{name}'
                if check is historical:
                    proof = _verify(profile_raw, evidence_root, args.phase)
                    negatives = anchor_negative_controls(profile_raw, evidence_root, args.phase)
                    replaced += 1
                else:
                    check()
                rows.append(dict(id=current_check, status='PASS'))
                print(f'[passed] {current_check}', flush=True)
        if replaced != 1 or len(rows) != sum(map(len, GROUPS.values())):
            raise ContractError('preservation_check_set')
    except Unverified as exc:
        result.missing(str(exc))
    except Exception as exc:
        result.fail(str(exc) if type(exc) is ContractError else type(exc).__name__)
    after, _ = capture_identity()
    identity = _identity_result(result, before, after)
    report = dict(format='v25-m1-anchor-recovery-result', v=1,
                  **identity, phase=args.phase, profile_sha256=profile_sha,
                  worktree_committed=False,
                  milestone_acceptance=False,
                  expected_checks=sum(map(len, GROUPS.values())),
                  executed_checks=len(rows), checks=rows, negatives=negatives,
                  failed_check=None if int(result.status) == 0 else current_check,
                  anchors=proof,
                  python=dict(path=sys.executable, sha256=sha256(Path(sys.executable).read_bytes())),
                  argv=sys.argv[1:])
    store.write('recovery-result.json', report)
    print(f'[{result.status.name}] M1 current preservation; '
          f'checks={len(rows)}; negative_controls={len(negatives)}; '
          f'milestone_acceptance=false', flush=True)
    return int(result.status)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', required=True, help='explicit profile, e.g. ' + PROFILE)
    parser.add_argument('--evidence-root', required=True)
    parser.add_argument('--phase', choices=('pre-a1', 'm1'), required=True)
    parser.add_argument('--evidence-dir', required=True)
    return run(parser.parse_args(argv))


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
