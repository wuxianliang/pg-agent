#!/usr/bin/env python3
"""D6=A: read-only preservation, never M5 acceptance or a snapshot rerun.

Only stdlib; audit_m5 is parsed with AST, never imported/executed. Read exactly
these manifests and their listed files, the abandonment record, and two scripts;
no directory traversal and no writes under prompt-exports.

Script byte baselines prefer the retained final audit snapshot's
``deliverable_sha256[path]`` (the completion-mode snapshot of 2026-11-04
06:18:42 UTC), pinned below. The literal fallback hashes were read from each
script's first tracking commit da293a9daad2d721f581aa4024a52494a0348e6c using
``git log --diff-filter=A --format=%H -- <path>`` and ``git show <commit>:<path>``.
They were untracked at a6ba596; that commit cannot supply their blobs.

V-D6: audit_m5 requires --output inside EVIDENCE and resolves current-sources
beside that output. The optional auditor_never_accepts_drifted_tree probe is
therefore omitted: executing it would require writing into historical evidence.
"""
from __future__ import annotations

import ast
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = 'prompt-exports/v24-m5-evidence'
# Full SHA256 copied from the checkpoint report, line 52 (not a prefix).
RESUME_SHA256 = '31622c4d18034f89864e8bcd612fa7bcedc3cd6f77e05c9a5b468348df5a09d0'
RETAINED_SHA256 = '1d6f4b33d2176d711aca0ce69e6ab5331eaab940bfb7c5d095addacbd66386c6'
SNAPSHOT = 'wi3-checks-20261104T061842393756Z-completion/wi3-audit-completion.json'
SNAPSHOT_SHA256 = '14dd31f4a3393b2a3590933ad021af4a2a5a37c24d5ec817a9489fd25b01b909'
FIRST_TRACKING_SHA256 = {
    'v24/ui/audit_m5.py': 'a9944a0c3c5d50191fe4e16049ef0801120854bdcfd39254d16c0badc3f8c405',
    'v24/ui/test_audit_m5.py': 'd11081f59222dbe5ccb0426ed7606872d3c716fecce3f0dc0b325e5f168efa66',
}
ABANDONMENT = 'docs/reviews/v24-ui-m5-evidence-abandonment-2026-11-04.json'


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def audit_literals(raw):
    """Decode literals and tuple(dict_name); never evaluate arbitrary AST code."""
    tree = ast.parse(raw)
    constants = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        name = node.targets[0]
        if not isinstance(name, ast.Name):
            continue
        try:
            value = ast.literal_eval(node.value)
        except (ValueError, TypeError):
            call = node.value
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == 'tuple' and len(call.args) == 1
                    and not call.keywords and isinstance(call.args[0], ast.Name)
                    and call.args[0].id in constants):
                value = tuple(constants[call.args[0].id])
            else:
                continue
        constants[name.id] = value
    browser = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == 'check' and len(node.args) == 2
                and isinstance(node.args[1], ast.Constant)
                and node.args[1].value == 'browser_manifest_hash'):
            compare = node.args[0]
            if (isinstance(compare, ast.Compare) and len(compare.ops) == 1
                    and isinstance(compare.ops[0], ast.Eq)
                    and isinstance(compare.left, ast.Call)
                    and isinstance(compare.left.func, ast.Name)
                    and compare.left.func.id == 'digest'
                    and len(compare.left.args) == 1
                    and isinstance(compare.left.args[0], ast.Name)
                    and compare.left.args[0].id == 'browser_manifest'):
                browser.append(ast.literal_eval(compare.comparators[0]))
    if len(browser) != 1 or not isinstance(browser[0], str) or len(browser[0]) != 64:
        raise ValueError('browser_manifest_hash inline literal missing/ambiguous')
    return constants, browser[0]


def validate(root=ROOT):
    """Return failures; read only fixed paths and authenticated manifest members."""
    root = Path(root)
    evidence = root / EVIDENCE
    errors = []

    def read(path):
        try:
            return path.read_bytes()
        except FileNotFoundError:
            errors.append('evidence_missing:' + str(path.relative_to(root)))
        except OSError:
            errors.append('evidence_unreadable:' + str(path.relative_to(root)))
        return None

    def check(ok, reason):
        if not ok:
            errors.append(reason)

    def pinned(path, expected, reason):
        raw = read(path)
        if raw is not None:
            check(sha256(raw) == expected, reason)
        return raw if raw is not None and sha256(raw) == expected else None

    def listed_files(raw, base, reason):
        if raw is None:
            return
        files = json.loads(raw)['files_sha256']
        for name, expected in files.items():
            relative = Path(name)
            if relative.is_absolute() or '..' in relative.parts:
                errors.append(reason + ':invalid_path')
                continue
            path = base / relative
            if not path.resolve().is_relative_to(base.resolve()):
                errors.append(reason + ':path_escape')
                continue
            pinned(path, expected, reason + ':' + name)

    scripts = {name: read(root / name) for name in FIRST_TRACKING_SHA256}
    audit = scripts['v24/ui/audit_m5.py']
    if audit is None:
        return errors
    constants, browser_sha = audit_literals(audit)
    pinned(evidence / 'resume-baseline.json', RESUME_SHA256, 'resume_baseline_hash')
    check(constants.get('RETAINED_MANIFEST_SHA256') == RETAINED_SHA256,
          'retained_manifest_constant')
    retained = pinned(evidence / 'wi3-retained-manifest.json', RETAINED_SHA256,
                      'retained_manifest_hash')
    listed_files(retained, evidence, 'retained_evidence_hash')
    browser_root = evidence / 'wi3-missing-key-ui'
    browser = pinned(browser_root / 'wi3-browser-manifest.json', browser_sha,
                     'browser_manifest_hash')
    listed_files(browser, browser_root, 'browser_evidence_hash')
    # This one explicitly named preserved snapshot takes priority when present.
    # If unavailable, the first-tracking-commit literal remains the baseline.
    snapshot = evidence / SNAPSHOT
    baseline = {}
    if snapshot.is_file():
        raw = pinned(snapshot, SNAPSHOT_SHA256, 'script_baseline_snapshot_hash')
        if raw is not None:
            baseline = json.loads(raw).get('deliverable_sha256', {})
    for path, raw in scripts.items():
        if raw is not None:
            check(sha256(raw) == baseline.get(path, FIRST_TRACKING_SHA256[path]),
                  'audit_scripts_unmodified:' + path)
    abandoned = read(root / ABANDONMENT)
    if abandoned is not None:
        rows = json.loads(abandoned)['abandoned']
        expected = constants.get('ABANDONED_EVIDENCE_IDS')
        check(isinstance(expected, tuple) and len(expected) == 2
              and len(rows) == 2 and len({r['id'] for r in rows}) == 2
              and {r['id'] for r in rows} == set(expected), 'abandonment_record_present')
    return errors


def main(root=ROOT, *, negative_check=True):
    try:
        errors = validate(root)
    except (ValueError, TypeError, KeyError, SyntaxError) as exc:
        print(f'[failed] evidence_invalid:{type(exc).__name__}')
        return 1
    if errors:
        for error in errors:
            print('[failed] ' + error)
        return 1
    for name in ('resume_baseline_hash', 'retained_manifest_hash',
                 'browser_manifest_hash', 'audit_scripts_unmodified',
                 'abandonment_record_present'):
        print('[passed] ' + name)
    if negative_check:
        missing_evidence_fails_loudly()
        print('[passed] missing_evidence_fails_loudly')
    print('[passed] v24 M5 historical evidence preserved; milestone_acceptance=false')
    return 0


def missing_evidence_fails_loudly():
    # Copy scripts only, so the failure exercises missing evidence, not imports.
    # Nothing is written into prompt-exports, including in this scratch fixture.
    with tempfile.TemporaryDirectory(prefix='v24-m5-missing-evidence-') as directory:
        root = Path(directory)
        for path in FIRST_TRACKING_SHA256:
            target = root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / path).read_bytes())
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(root, negative_check=False)
        assert code == 1
        assert 'evidence_missing:' + EVIDENCE + '/resume-baseline.json' in output.getvalue()
        assert 'evidence_missing:' + ABANDONMENT in output.getvalue()
        assert '[SKIP]' not in output.getvalue()


if __name__ == '__main__':
    raise SystemExit(main())
