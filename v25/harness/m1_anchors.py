"""Explicit historical M1 preservation anchors; M0 default is untouched.

M1-ADJ-ANCHOR-RECOVERY-20261109, narrowed by its bounded execution review:
only the actually recovered historical_exact / pre-a1 route is enabled.
Missing evidence is UNVERIFIED; conflicting identity or missing source is FAIL.
No discovery, fallback, database, build or network operations.
"""
from __future__ import annotations

import json
import os
from pathlib import Path, PurePosixPath
import stat

from v25.harness.anchors import M4_RECEIPTS, git, verify_m4_receipt
from v25.harness.common import (
    BASELINE, ROOT, ContractError, Unverified, canonical, scan_secrets, sha256,
)

ADJUDICATION = 'M1-ADJ-ANCHOR-RECOVERY-20261109'
PROFILE = 'v25/gate/m1_anchor_profile_20261109.json'
CANDIDATE_FILES = (PROFILE, 'v25/harness/m1_anchors.py',
                   'v25/tests/test_m1_anchor_recovery.py')
NORMATIVE = (
    'docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md',
    'docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md',
    'docs/reviews/v25-m1-anchor-recovery-adjudication-2026-11-09.md',
)


def _require(condition, reason):
    if not condition:
        raise ContractError(reason)


def _no_symlinks(path):
    for part in (path, *path.parents):
        _require(not part.is_symlink(), 'anchor_path_symlink')


def _path(base, relative):
    _require(isinstance(relative, str), 'anchor_path_type')
    value = PurePosixPath(relative)
    _require(relative == value.as_posix() and not value.is_absolute()
             and value.parts and all(p not in ('..', '.') for p in value.parts),
             'anchor_path_escape')
    target = base / relative
    _no_symlinks(target)
    for parent in (target.parent, *target.parent.parents):
        if not parent.is_relative_to(base):
            break
        try:
            info = parent.stat()
        except FileNotFoundError:
            raise Unverified('anchor_evidence_missing') from None
        _require(stat.S_ISDIR(info.st_mode) and stat.S_IMODE(info.st_mode) == 0o700,
                 'anchor_directory_permissions')
    return target


def _read(path, *, private=False, missing_is_unverified=False):
    _no_symlinks(path)
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
                     | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            _require(stat.S_ISREG(info.st_mode), 'anchor_not_regular')
            if private:
                _require(stat.S_IMODE(info.st_mode) == 0o600, 'anchor_file_permissions')
            raw = stream.read()
    except FileNotFoundError:
        if missing_is_unverified:
            raise Unverified('anchor_evidence_missing') from None
        raise ContractError('anchor_source_missing') from None
    if private:
        scan_secrets(raw)
    return raw


def _json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result, 'anchor_duplicate_key')
            result[key] = value
        return result
    try:
        value = json.loads(raw, object_pairs_hook=pairs)
    except (ValueError, UnicodeError):
        raise ContractError('anchor_json_invalid') from None
    _require(isinstance(value, dict), 'anchor_json_object')
    return value


def _verify_logs(receipt, directory, receipt_path, original_path):
    logs = []
    names = set()
    for row in receipt['results']:
        log = Path(row['log'])
        _require(log.is_absolute() and log.parent == Path(original_path).parent
                 and log.name == row['id'] + '.log' and log.name not in names,
                 'anchor_log_binding')
        names.add(log.name)
        relative = str(receipt_path.parent.relative_to(directory) / log.name)
        # Original paths remain immutable in the receipt. Explicit private
        # sibling copies are the durable evidence; /tmp is not an M1 dependency.
        data = _read(_path(directory, relative), private=True, missing_is_unverified=True)
        _require(sha256(data) == row['sha256'], 'anchor_log_integrity')
        _require(b'[SKIP]' not in data, 'anchor_log_skip')
        logs.append(dict(path=relative, size=len(data), sha256=sha256(data)))
    return logs


def _verify(raw_profile, evidence_root, phase, root=ROOT):
    """Internal byte-snapshot verifier; the public entry accepts a file path."""
    root = Path(os.path.abspath(root))
    _require(root == ROOT, 'anchor_root_context')
    _require(phase in ('pre-a1', 'm1'), 'anchor_phase')
    if phase == 'm1':
        raise Unverified('m1_phase_not_enabled')
    document = _json(raw_profile)
    scan_secrets(document)
    expected = {'format', 'v', 'adjudication', 'baseline_commit',
                'source_manifest', 'slots', 'm1_registration'}
    _require(set(document) == expected
             and document['format'] == 'v25-m1-anchor-profile'
             and type(document['v']) is int and document['v'] == 1
             and document['adjudication'] == ADJUDICATION
             and document['baseline_commit'] == BASELINE, 'anchor_profile_shape')
    _require(not (root / 'v25/rust').exists()
             and not (root / 'v25/rust').is_symlink(), 'pre_a1_product_forbidden')
    _require(document['m1_registration'] is None, 'pre_a1_product_registration')
    git('merge-base', '--is-ancestor', BASELINE, 'HEAD', root=root)
    _require(not git('diff', '--name-only', BASELINE, '--', 'v24', root=root)
             and not git('status', '--porcelain', '--', 'v24', root=root), 'v24_frozen_diff')
    from v24.ui.run_m4_checks import SOURCE_MANIFEST, source_hashes
    manifest_raw = _read(root / SOURCE_MANIFEST)
    sources = source_hashes(root, _json(manifest_raw))
    _require(all(isinstance(value, str) for value in sources.values()), 'm4_source_missing')
    _require(document['source_manifest'] == dict(path=SOURCE_MANIFEST,
                 sha256=sha256(manifest_raw), sources_sha256=sha256(canonical(sources))),
             'anchor_source_identity')
    directory = Path(os.path.abspath(evidence_root))
    _no_symlinks(directory)
    if not directory.exists():
        raise Unverified('anchor_evidence_root_missing')
    _require(directory.is_dir() and stat.S_IMODE(directory.stat().st_mode) == 0o700,
             'anchor_root_permissions')
    slots = document['slots']
    _require(isinstance(slots, list) and len(slots) == 2, 'anchor_slots')
    proofs = []
    for index, (slot, (original_path, original_sha)) in enumerate(zip(slots, M4_RECEIPTS), 1):
        _require(isinstance(slot, dict) and set(slot) == {
            'id', 'original_path', 'original_sha256', 'source', 'receipt', 'sha256'},
            'anchor_slot_shape')
        _require(slot['id'] == f'm4-{index}' and slot['original_path'] == original_path
                 and slot['original_sha256'] == original_sha, 'anchor_original_identity')
        _require(slot['source'] == 'historical_exact', 'anchor_source')
        _require(slot['sha256'] == original_sha, 'anchor_historical_digest')
        path = _path(directory, slot['receipt'])
        raw = _read(path, private=True, missing_is_unverified=True)
        _require(sha256(raw) == original_sha, 'm4_receipt_digest')
        receipt = _json(raw)
        try:
            proof = verify_m4_receipt(raw, original_sha, sources)
            logs = _verify_logs(receipt, directory, path, original_path)
        except (KeyError, TypeError, ValueError):
            raise ContractError('anchor_receipt_structure') from None
        proofs.append(dict(id=slot['id'], source=slot['source'], receipt=slot['receipt'],
                           logs=logs, **proof))
    return dict(format='v25-m1-current-anchors', v=1, phase=phase,
                adjudication=ADJUDICATION, profile_sha256=sha256(raw_profile),
                baseline_commit=BASELINE, head_commit=git('rev-parse', 'HEAD', root=root),
                frozen_v24=True, proofs=proofs)


def verify_m1_anchors(profile, evidence_root, phase, root=ROOT):
    """Read exactly one explicit profile; no dict/env/latest-file input."""
    raw = _read(Path(os.path.abspath(profile)), missing_is_unverified=True)
    return _verify(raw, evidence_root, phase, root)
