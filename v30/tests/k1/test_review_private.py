#!/usr/bin/env python3
"""K1.7 final two-round gate source over the scoped seven-case production gate.

This file is intentionally not a second product path. It builds the existing
candidate generation once, then runs every scoped case against a fresh private
PostgreSQL root in two independent rounds. The matrix names the acceptance
cases; the scoped gate remains the only implementation of each transaction.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

import test_review_batch as scoped

k11 = scoped.k11
ROOT, require, h = scoped.ROOT, scoped.require, scoped.h
NAMES = scoped.NAMES
SCOPED = Path(scoped.__file__).resolve()
THIS = Path(__file__).resolve()
FINAL_NOT_RUN = ['independent_native_verification', 'snapshot_export_surfaces', 'real_provider',
                 'external_network', 'owner_lifecycle', 'k1.8', 'k2']
ABSENT_SURFACES = ['snapshot_export']

KNOWN = tuple(case for case in scoped.ANSWER_CASES if case != 'unknown')
REVIEW = ('ack', 'review-unknown', 'optional-review', 'review-denied')
DEDICATED = ('normal', 'ack', 'review-unknown', 'review-denied')
PUBLISHED = ('ack', 'direct', 'optional-review')
P5 = ('ack', 'optional-review')

CASE_MATRIX = (
    {'id': 'mandatory-affirmative', 'cases': ('ack',), 'labels': ('actual-review-affirmative', 'mandatory-review-then-publish')},
    {'id': 'direct-publish', 'cases': ('direct',), 'labels': ('direct-publish-at-point-four',)},
    {'id': 'optional-affirmative', 'cases': ('optional-review',), 'labels': ('actual-review-affirmative', 'optional-review-then-publish')},
    {'id': 'direct-no-choice', 'cases': ('normal',), 'labels': ('direct-policy-no-fallback',)},
    {'id': 'review-denial', 'cases': ('review-denied',), 'labels': ('actual-review-denial', 'denial-failed-empty-seal',
                                                                    'denial-no-successor-or-publication', 'denial-no-resend')},
    {'id': 'answer-unknown', 'cases': ('unknown',), 'labels': ('actual-answer-unknown', 'no-recovery-or-successor')},
    {'id': 'review-unknown', 'cases': ('review-unknown',), 'labels': ('actual-review-unknown', 'unknown-review-no-successor-or-publication')},
    {'id': 'wrong-offer-policy-binding-try', 'cases': scoped.ANSWER_CASES, 'labels': ('answer-wrong-offer-policy-binding-stale-try',)},
    {'id': 'wrong-candidate', 'cases': KNOWN, 'labels': ('wrong-candidate-scope',)},
    {'id': 'wrong-effect', 'cases': REVIEW, 'labels': ('wrong-review-effect',)},
    {'id': 'wrong-attempt', 'cases': REVIEW, 'labels': ('wrong-review-attempt',)},
    {'id': 'wrong-model', 'cases': REVIEW, 'labels': ('wrong-review-model',)},
    {'id': 'policy-state-not-approval', 'cases': DEDICATED, 'labels': ('strategy-state-not-approval',)},
    {'id': 'deadline', 'cases': P5, 'labels': ('publish-deadline',)},
    {'id': 'closing-hold', 'cases': P5, 'labels': ('publish-closing',)},
    {'id': 'unsettled-effect', 'cases': P5, 'labels': ('publish-rejects-unsettled-effect',)},
    {'id': 'concurrent-claim', 'cases': KNOWN, 'labels': ('concurrent-claim-same-key',)},
    {'id': 'review-replay-rollback', 'cases': P5, 'labels': ('publish-rollback-hidden', 'same-key-and-alias-replay')},
    {'id': 'direct-replay-rollback', 'cases': ('direct',), 'labels': ('direct-publish-rollback-hidden', 'direct-same-key-and-alias-replay')},
    {'id': 'review-artifact-boundary', 'cases': P5, 'labels': ('artifact-readback-required', 'approved-reader-only')},
    {'id': 'direct-artifact-boundary', 'cases': ('direct',), 'labels': ('direct-artifact-readback-required', 'direct-approved-reader-only')},
    {'id': 'review-no-external-work', 'cases': P5, 'labels': ('atomic-seal-without-external-work',)},
    {'id': 'direct-no-external-work', 'cases': ('direct',), 'labels': ('direct-atomic-seal-without-external-work',)},
    {'id': 'zero-draft-before-approval', 'cases': P5, 'labels': ('zero-draft-before-approval',)},
    {'id': 'zero-draft-pg-surfaces', 'cases': KNOWN, 'labels': ('zero-draft-pg-surfaces',)},
)


def source_hashes():
    return {THIS.relative_to(ROOT).as_posix(): h(THIS.read_bytes()).hex(),
            SCOPED.relative_to(ROOT).as_posix(): h(SCOPED.read_bytes()).hex()}


def validate_matrix():
    require(len(CASE_MATRIX) >= 16, 'FINAL_MATRIX_TOO_SMALL')
    require(len({item['id'] for item in CASE_MATRIX}) == len(CASE_MATRIX), 'FINAL_MATRIX_DUPLICATE_ID')
    require(all(item['cases'] and item['labels'] for item in CASE_MATRIX), 'FINAL_MATRIX_EMPTY_CASE')


def matrix_only():
    validate_matrix()
    print(k11.encoded({'status': 'matrix_only', 'scope': 'k1.7-final-two-round-source',
                       'case_count': len(CASE_MATRIX), 'case_ids': [item['id'] for item in CASE_MATRIX],
                       'answer_cases': list(scoped.ANSWER_CASES), 'source_sha256': source_hashes(),
                       'absent_surfaces': ABSENT_SURFACES, 'not_run': FINAL_NOT_RUN}), end='')
    return 0


def coverage(results):
    by_case = {result['answer_case']: set(result['checks']) for result in results}
    covered = {}
    for item in CASE_MATRIX:
        for case in item['cases']:
            missing = sorted(set(item['labels']) - by_case[case])
            require(not missing, 'FINAL_CASE_MISSING:' + item['id'] + ':' + case + ':' + ','.join(missing))
        covered[item['id']] = sorted(item['labels'])
    return covered


def run_round(built, flags, root, number):
    round_root = root / f'round-{number}'
    round_root.mkdir(mode=0o700)
    results = []
    for case in scoped.ANSWER_CASES:
        sub = round_root / case
        sub.mkdir(mode=0o700)
        sub.with_name(sub.name + '-denied').mkdir(mode=0o700)
        profile = sub / 'offline.sb'
        profile.write_text(k11.offline_profile(sub), encoding='utf-8')
        rc, raw = k11.run_child([k11.SANDBOX, '-f', profile, sys.executable, '-B', SCOPED, *flags,
                                '--child', sub, '--build', built, '--answer-case', case], sub)
        if rc:
            if raw:
                sys.stdout.buffer.write(raw)
            return rc, []
        require(b'K17 private candidate' not in raw, 'FINAL_CHILD_PRIVATE_LEAK')
        result = json.loads(raw)
        require(result['status'] == 'pass' and result['answer_case'] == case, 'FINAL_CHILD_CASE')
        require(result['offline'] == {'inet_denials': 8, 'private_unix': True, 'outside_unix_denied': True}, 'FINAL_OFFLINE')
        require(result['not_run'] == scoped.NOT_RUN, 'FINAL_SCOPED_NOT_RUN_DRIFT')
        require(len(result['checks']) == len(set(result['checks'])), 'FINAL_DUPLICATE_CHECK_LABEL')
        results.append(result)
    require({result['answer_case'] for result in results} == set(scoped.ANSWER_CASES), 'FINAL_CASE_SET')
    return 0, results


def main():
    if '--matrix-only' in sys.argv:
        return matrix_only()
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    for name in NAMES:
        ap.add_argument('--' + name, type=Path, required=True)
    args = ap.parse_args()
    try:
        validate_matrix()
        before = source_hashes()
        # One pinned build plus fourteen fresh PG traces. The two rounds do not
        # share PGDATA, sockets, private stores, or command evidence.
        subprocess.run([sys.executable, '-B', ROOT / 'tools/retention.py', 'preflight', '--peak-gib', '6'],
                       cwd=ROOT, check=True)
        root = Path(tempfile.mkdtemp(prefix='pg30-k17-final-', dir=k11.TMP))
        print('Private retained final-gate evidence:', root, file=sys.stderr, flush=True)
        built = root / 'compiled'
        built.mkdir(mode=0o700)
        flags = []
        for name in NAMES:
            flags.extend(('--' + name, getattr(args, name.replace('-', '_'))))
        compiled = subprocess.run([k11.SANDBOX, '-p', '(version 1) (allow default) (deny network*)',
                                   sys.executable, '-B', SCOPED, *flags, '--compile-only', built],
                                  cwd=root, env=k11.pg_boot.dev_env(root), capture_output=True, timeout=660)
        (root / 'build.stdout').write_bytes(compiled.stdout)
        (root / 'build.stderr').write_bytes(compiled.stderr)
        require(compiled.returncode == 0, 'FINAL_PINNED_BUILD_FAILED')
        rounds = []
        for number in (1, 2):
            rc, results = run_round(built, flags, root, number)
            if rc:
                return rc
            rounds.append(results)
        first, second = rounds
        first_coverage, second_coverage = coverage(first), coverage(second)
        require(first_coverage == second_coverage, 'FINAL_ROUND_COVERAGE_DRIFT')
        first_checks = {result['answer_case']: sorted(result['checks']) for result in first}
        second_checks = {result['answer_case']: sorted(result['checks']) for result in second}
        require(first_checks == second_checks, 'FINAL_ROUND_CHECK_DRIFT')
        first_sources = {result['answer_case']: result['sources'] for result in first}
        second_sources = {result['answer_case']: result['sources'] for result in second}
        require(first_sources == second_sources, 'FINAL_ROUND_SOURCE_DRIFT')
        first_states = {result['answer_case']: result['acl_sqlstates'] for result in first}
        second_states = {result['answer_case']: result['acl_sqlstates'] for result in second}
        require(first_states == second_states, 'FINAL_ROUND_ACL_DRIFT')
        require(source_hashes() == before, 'FINAL_GATE_SOURCE_DRIFT')
        print(k11.encoded({'status': 'pass', 'scope': 'k1.7-final-two-round',
                           'rounds': [{'round': number, 'answer_cases': [result['answer_case'] for result in results],
                                       'coverage': coverage(results)} for number, results in enumerate(rounds, 1)],
                           'case_count': len(CASE_MATRIX), 'case_ids': [item['id'] for item in CASE_MATRIX],
                           'source_sha256': before, 'absent_surfaces': ABSENT_SURFACES,
                           'not_run': FINAL_NOT_RUN}), end='')
        return 0
    except (ValueError, OSError, KeyError, subprocess.SubprocessError, k11.pg_boot.GateError) as exc:
        print(k11.encoded({'status': 'fail', 'scope': 'k1.7-final-two-round', 'reason': str(exc),
                           'absent_surfaces': ABSENT_SURFACES, 'not_run': FINAL_NOT_RUN}), end='')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
