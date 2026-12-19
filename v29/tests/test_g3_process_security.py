#!/usr/bin/env python3
"""V29 G3-S7 gate (1/4): trusted-root admission is closed by default."""
from __future__ import annotations

import os
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.exec.process import TrustedRoots, admit, require_admitted  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _script(directory: str, name: str = "run.sh", mode: int = 0o600) -> str:
    path = os.path.join(directory, name)
    Path(path).write_text("#!/bin/sh\nexit 0\n")
    os.chmod(path, mode)
    return path


def main() -> int:
    global CASES
    CASES = 0
    uid = os.getuid()

    with tempfile.TemporaryDirectory(prefix="g3-roots-") as base:
        root = os.path.join(base, "root")
        os.mkdir(root, 0o700)
        roots = TrustedRoots.from_paths([root], uid)

        # 1. A clean script inside the root is admitted.
        good = _script(root)
        check(admit(good, roots).admitted, "a clean script inside the root is admitted")
        check(require_admitted(good, roots).admitted, "require_admitted returns the decision")

        # 2. Relative paths are refused before any filesystem work.
        check(admit("run.sh", roots).code == "not_absolute", "a relative path is refused")

        # 3. Lexical escapes are refused.
        check(admit(os.path.join(root, "..", "root", "run.sh"), roots).code == "unclean_path",
              "a path containing .. is refused")

        # 4. A real escape through a symlink is refused after canonicalization.
        outside = os.path.join(base, "outside")
        os.mkdir(outside, 0o700)
        escaped = _script(outside)
        link = os.path.join(root, "link.sh")
        os.symlink(escaped, link)
        check(admit(link, roots).code == "escape", "a symlink out of the root is refused")

        # 5. A symlink that stays inside the root is admitted (canonicalize, not ban).
        inside_target = _script(root, "target.sh")
        inside_link = os.path.join(root, "inside.sh")
        os.symlink(inside_target, inside_link)
        check(admit(inside_link, roots).admitted, "a symlink inside the root is admitted")

        # 6. Group- or world-writable scripts are refused.
        writable = _script(root, "writable.sh", mode=0o666)
        check(admit(writable, roots).code == "writable_by_group_or_world",
              "a world-writable script is refused")
        group_writable = _script(root, "group.sh", mode=0o660)
        check(admit(group_writable, roots).code == "writable_by_group_or_world",
              "a group-writable script is refused")

        # 7. A missing script is refused, not skipped.
        check(admit(os.path.join(root, "absent.sh"), roots).code == "missing",
              "a missing script is refused")

        # 8. A directory is not a script.
        check(admit(root, roots).code == "not_regular_file", "a directory is refused")

        # 9. A root that is itself writable by others cannot be trusted.
        loose = os.path.join(base, "loose")
        os.mkdir(loose, 0o777)
        os.chmod(loose, 0o777)
        loose_script = _script(loose)
        check(admit(loose_script, TrustedRoots.from_paths([loose], uid)).code
              == "writable_by_group_or_world",
              "a world-writable root is refused")

        # 10. An empty root set refuses everything.
        check(admit(good, TrustedRoots.from_paths([], uid)).code == "escape",
              "no trusted root means no admission")

        # 11. require_admitted raises rather than returning a soft failure.
        try:
            require_admitted(os.path.join(root, "absent.sh"), roots)
            check(False, "require_admitted must raise on refusal")
        except PermissionError as exc:
            check("missing" in str(exc), "the refusal names its reason")

    print(f"[passed] v29 g3 process security; cases={CASES}; stage=G3-S7")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
