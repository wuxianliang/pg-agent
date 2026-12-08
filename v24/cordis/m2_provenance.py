"""Shared post-M2 provenance audit for the v24 frozen SQL/s1-s12 surface.

This replaces the pre-M2 plain-git-diff model: filesystem hashes see untracked
files before staging, while the git layer independently covers tracked diffs
and worktree status.  The manifest is intentionally exact and closed.
"""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

M1_BASELINE = "94a9d02c24307ca0fc530fe41b285c66805602f2"
FROZEN_SCOPE = ("v24/load.py", "v24/sql", *(f"v24/s{i}" for i in range(1, 13)))
APPROVED_POST_M2 = {
    'v24/load.py': ('M', 'a370c2377673eb6f3b30518031454a8af4e10e7800502e7ffad91d632074fd35'),
    'v24/s1/README.md': ('M', 'c3ec99638b0a9743ea2666ded567bbe577893edcaffbbff2207c5f3e4089e912'),
    'v24/s1/setup_db.py': ('M', '48fdb3c497c879940a472eb283c721b75af20539f2828494e7ca67d6ad1a9624'),
    'v24/s1/test_ddl.py': ('M', '6b9b1460e4d853e0f20c924e41fbd75c4b0938b9e69d719c3f711bcd9160e7b5'),
    'v24/s1/test_g1.py': ('M', 'fcd55d43fe1724a8c220090389dfa2e47a935c34b2c4fd9c44885d25c35fc9cf'),
    'v24/s9/README.md': ('M', '93065c8615adc95d5ddfa7d41e5766ce0984ce12ceace099b8341802d7954471'),
    'v24/s9/h_support.py': ('M', '9aedc10cfd49b5e45bb02cbe1d30c94a1eed0eed75a15db3f32aae845dfda354'),
    'v24/s9/test_g8.py': ('M', '1a1bbf8e62d5b3288c148f8c7a00d6df0bd73b94f3436f0403a76a196334b762'),
    'v24/s10/test_g9.py': ('M', '26f7fa5774776c21f010c99684ffc5aa10658e42fdb3292adc022a76d79e9887'),
    'v24/sql/10_schema.sql': ('M', '41fff8f0763d0b4f66e60e83d1a5d4d4ab5e3ec8f8984fc51a5c691af51a6bab'),
    'v24/sql/20_triggers.sql': ('M', 'aa92f29812336afb2bdcf5248423fa16a445146a8a378cfbbf8ece9b9ab4dd8d'),
    'v24/sql/48_session.sql': ('A', 'd77d747e4fd465bb799022ab7b61ff81fbe09f1c04deb552295e0ce0f1e37517'),
    'v24/sql/49_recovery.sql': ('M', '7f84cb22d53f6d70871432b16eb7b49ab612d969bc02d3587dd0afcd0b30cdca'),
    'v24/sql/50_permissions.sql': ('M', 'a2554057d31d75cb82e31e754816b89067205a9dbaabb4038655c26649e19f1d'),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate(approved, current_bytes, git_status):
    expected_status = {path: row[0] for path, row in approved.items()}
    expected_hash = {path: row[1] for path, row in approved.items()}
    assert git_status == expected_status, (git_status, expected_status)
    assert set(current_bytes) == set(approved), (sorted(current_bytes), sorted(approved))
    actual_hash = {path: hashlib.sha256(raw).hexdigest() for path, raw in current_bytes.items()}
    assert actual_hash == expected_hash, (actual_hash, expected_hash)


def _scoped(path: str) -> bool:
    return any(path == root or path.startswith(root.rstrip("/") + "/") for root in FROZEN_SCOPE)


def git_layer_status(root: Path) -> dict[str, str]:
    result = {}
    porcelain = subprocess.check_output(
        ["git", "status", "--porcelain=v1", "--untracked-files=all", "--", *FROZEN_SCOPE],
        cwd=root, text=True)
    for line in porcelain.splitlines():
        xy, path = line[:2], line[3:]
        if not _scoped(path):
            continue
        status = "A" if xy == "??" else "D" if "D" in xy else "M"
        result[path] = status
    tracked = subprocess.check_output(
        ["git", "diff", "--name-status", "--no-renames", M1_BASELINE, "--", *FROZEN_SCOPE],
        cwd=root, text=True)
    for line in tracked.splitlines():
        if not line:
            continue
        status, path = line.split("	", 1)
        if _scoped(path):
            result[path] = status[0]
    return result


def filesystem_layer(root: Path) -> dict[str, bytes]:
    current = {}
    for path in APPROVED_POST_M2:
        target = root / path
        assert target.is_file() and not target.is_symlink(), path
        current[path] = target.read_bytes()
    return current


def audit_post_m2(root: Path):
    current = filesystem_layer(root)
    status = git_layer_status(root)
    validate(APPROVED_POST_M2, current, status)
    return current, status


def negative_controls(root: Path):
    current, status = audit_post_m2(root)
    def reject(data, statuses):
        try:
            validate(APPROVED_POST_M2, data, statuses)
        except AssertionError:
            return
        raise AssertionError("post-M2 provenance negative control admitted")
    for path in APPROVED_POST_M2:
        reject(dict(current, **{path: current[path] + b" "}), status)
        reject({p: raw for p, raw in current.items() if p != path}, status)
        reject(current, {p: s for p, s in status.items() if p != path})
        reject(current, dict(status, **{path: "D" if status[path] != "D" else "M"}))
    reject(current, dict(status, **{"v24/sql/unapproved.sql": "A"}))
