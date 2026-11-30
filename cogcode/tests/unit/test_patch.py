"""U-PATCH: strict unified diff, path safety and atomic patch application."""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.codegen import patch as patch_module  # noqa: E402
from cogcode.codegen.patch import (  # noqa: E402
    ApplyResult,
    DiffFile,
    ExpectedFile,
    PatchLimits,
    SENSITIVE_PATTERNS,
    apply_patch,
    is_sensitive_path,
    parse_unified_diff,
    sha256_hex,
)
from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from cogcode.executors import patch_exec  # noqa: E402
from cogcode.executors.patch_exec import (  # noqa: E402
    git_env,
    materialize_tree,
    run_git_apply,
    scan_tree,
)
from tests.support.check import (  # noqa: E402
    case,
    check,
    equal,
    main,
    raises,
)

A_OLD = b"line1\nline2\nline3\nline4\nline5\nline6\nline7\nline8\n"
A_NEW = b"LINE1\nline2\nline3\nline4\nline5\nline6\nline7\nLINE8\n"
NEW_FILE = b"def new():\n    return 1\n"
OLD_FILE = b"gone\n"

FULL_BASE = {"src/a.py": A_OLD, "src/old.py": OLD_FILE}
FULL_PATCH = """diff --git a/src/a.py b/src/a.py
index 1111111..2222222 100644
--- a/src/a.py
+++ b/src/a.py
@@ -1,2 +1,2 @@
-line1
+LINE1
 line2
@@ -7,2 +7,2 @@
 line7
-line8
+LINE8
diff --git a/src/new.py b/src/new.py
new file mode 100644
--- /dev/null
+++ b/src/new.py
@@ -0,0 +1,2 @@
+def new():
+    return 1
diff --git a/src/old.py b/src/old.py
deleted file mode 100644
--- a/src/old.py
+++ /dev/null
@@ -1 +0,0 @@
-gone
"""

SIMPLE_BASE = {"src/x.py": b"old\n"}
SIMPLE_PATCH = """--- a/src/x.py
+++ b/src/x.py
@@ -1 +1 @@
-old
+new
"""


def full_expected() -> list[ExpectedFile]:
    return [
        ExpectedFile("src/a.py", sha256_hex(A_OLD), sha256_hex(A_NEW)),
        ExpectedFile("src/new.py", None, sha256_hex(NEW_FILE)),
        ExpectedFile("src/old.py", sha256_hex(OLD_FILE), None),
    ]


def simple_expected(new_hash: str | None = None) -> ExpectedFile:
    return ExpectedFile(
        "src/x.py",
        sha256_hex(b"old\n"),
        sha256_hex(b"new\n") if new_hash is None else new_hash,
    )


# ---------------------------------------------------------------------------
# Models and hashing
# ---------------------------------------------------------------------------


def test_models() -> None:
    equal(sha256_hex(b"abc"), hashlib.sha256(b"abc").hexdigest())
    equal(sha256_hex(b""), hashlib.sha256(b"").hexdigest())

    item = ExpectedFile("src/a.py", "a" * 64, None)
    equal(item.path, "src/a.py")
    equal(item.old_blob_sha256, "a" * 64)

    exc = raises(CogcodeError,
                 lambda: ExpectedFile("../x.py", None, "a" * 64), "path")
    equal(exc.code, ErrorCode.INVALID_PATH)
    exc = raises(CogcodeError,
                 lambda: ExpectedFile("x.py", "A" * 64, None), "uppercase")
    equal(exc.code, ErrorCode.INVALID_CANDIDATE)
    exc = raises(CogcodeError,
                 lambda: ExpectedFile("x.py", "a" * 63, None), "short")
    equal(exc.code, ErrorCode.INVALID_CANDIDATE)
    exc = raises(CogcodeError,
                 lambda: ExpectedFile("x.py", None, None), "both null")
    equal(exc.code, ErrorCode.INVALID_CANDIDATE)

    equal(PatchLimits(), PatchLimits(64, 1_000_000, 1024))
    raises(ValueError, lambda: PatchLimits(max_files=0), "zero files")
    raises(ValueError, lambda: PatchLimits(max_patch_bytes=-1), "negative")


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def test_parse_valid() -> None:
    files = parse_unified_diff(FULL_PATCH)
    equal(len(files), 3)
    equal([item.path for item in files],
          ["src/a.py", "src/new.py", "src/old.py"])
    modified, added, deleted = files
    check(isinstance(modified, DiffFile))
    equal(modified.old_path, "src/a.py")
    check(not modified.is_new and not modified.is_delete)
    equal(len(modified.hunks), 2, "multi-hunk")
    equal(added.old_path, None)
    check(added.is_new and not added.is_delete)
    equal(added.hunks[0].splitlines()[0], "@@ -0,0 +1,2 @@")
    equal(deleted.old_path, "src/old.py")
    check(deleted.is_delete and not deleted.is_new)
    for item in files:
        check(not item.is_binary)
        check(not item.is_mode_change)
        check(item.hunks and all(hunk.endswith("\n") for hunk in item.hunks))


def test_parse_no_prefix_and_dev_null() -> None:
    text = """--- x.py
+++ x.py
@@ -1 +1 @@
-old
+new
"""
    files = parse_unified_diff(text)
    equal(files[0].path, "x.py")
    equal(files[0].old_path, "x.py")

    add = """--- /dev/null
+++ plain/new.txt
@@ -0,0 +1 @@
+hello
"""
    parsed = parse_unified_diff(add)
    equal(parsed[0].path, "plain/new.txt")
    check(parsed[0].is_new)

    delete = """--- a/old.txt
+++ /dev/null
@@ -1 +0,0 @@
-hello
"""
    parsed = parse_unified_diff(delete)
    equal(parsed[0].path, "old.txt")
    check(parsed[0].is_delete)


def test_parse_rejects() -> None:
    cases = [
        ("empty", "", ErrorCode.PATCH_INVALID),
        ("nul", "--- a/x\n\x00\n", ErrorCode.PATCH_INVALID),
        ("surrogate", "\ud800", ErrorCode.PATCH_INVALID),
        ("binary patch",
         "diff --git a/x.bin b/x.bin\n"
         "new file mode 100644\n"
         "index 0000000..1111111\n"
         "GIT binary patch\n"
         "literal 3\n",
         ErrorCode.PATCH_INVALID),
        ("binary files",
         "Binary files a/x.bin and b/x.bin differ\n",
         ErrorCode.PATCH_INVALID),
        ("mode only",
         "diff --git a/x b/x\nold mode 100644\nnew mode 100755\n",
         ErrorCode.PATCH_INVALID),
        ("executable new file",
         "diff --git a/x b/x\nnew file mode 100755\n"
         "--- /dev/null\n+++ b/x\n@@ -0,0 +1 @@\n+x\n",
         ErrorCode.PATCH_INVALID),
        ("index executable",
         "diff --git a/x b/x\nindex 1111111..2222222 100755\n"
         "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.PATCH_INVALID),
        ("submodule",
         "--- a/sub\n+++ b/sub\n@@ -1 +1 @@\n"
         "-Subproject commit 111\n+Subproject commit 222\n",
         ErrorCode.PATCH_INVALID),
        ("rename header",
         "diff --git a/x b/y\nsimilarity index 90%\n"
         "rename from x\nrename to y\n",
         ErrorCode.INVALID_PATH),
        ("duplicate target",
         "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n"
         "--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-c\n+d\n",
         ErrorCode.PATCH_INVALID),
        ("absolute",
         "--- /etc/passwd\n+++ b/etc/passwd\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.INVALID_PATH),
        ("parent traversal",
         "--- a/../x\n+++ b/../x\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.INVALID_PATH),
        ("leading parent traversal",
         "--- ../x\n+++ ../x\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.INVALID_PATH),
        ("backslash",
         "--- a/x\\y\n+++ b/x\\y\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.INVALID_PATH),
        (".git path",
         "--- a/.git/config\n+++ b/.git/config\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.INVALID_PATH),
        ("empty path",
         "--- a/\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.INVALID_PATH),
        ("quoted path",
         '--- "a/x"\n+++ "b/x"\n@@ -1 +1 @@\n-a\n+b\n',
         ErrorCode.INVALID_PATH),
        ("missing headers", "@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.PATCH_INVALID),
        ("missing +++",
         "--- a/x\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.PATCH_INVALID),
        ("malformed hunk",
         "--- a/x\n+++ b/x\n@@ -1 +1\n-a\n+b\n",
         ErrorCode.PATCH_INVALID),
        ("short hunk body",
         "--- a/x\n+++ b/x\n@@ -1,2 +1,2 @@\n-a\n+b\n",
         ErrorCode.PATCH_INVALID),
        ("long hunk body",
         "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n+c\n",
         ErrorCode.PATCH_INVALID),
        ("misplaced no-newline marker",
         "--- a/x\n+++ b/x\n@@ -1 +1 @@\n"
         "\\ No newline at end of file\n-a\n+b\n",
         ErrorCode.PATCH_INVALID),
        ("duplicate no-newline marker",
         "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n"
         "\\ No newline at end of file\n\\ No newline at end of file\n+b\n",
         ErrorCode.PATCH_INVALID),
        ("both dev null",
         "--- /dev/null\n+++ /dev/null\n@@ -0,0 +0,0 @@\n",
         ErrorCode.PATCH_INVALID),
        ("mismatched headers",
         "--- a/x\n+++ b/y\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.PATCH_INVALID),
        ("mismatched diff --git",
         "diff --git a/x b/y\n--- a/x\n+++ b/y\n@@ -1 +1 @@\n-a\n+b\n",
         ErrorCode.INVALID_PATH),
    ]
    for name, text, code in cases:
        exc = raises(CogcodeError,
                     lambda text=text: parse_unified_diff(text), name)
        equal(exc.code, code, name)


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------


def test_apply_modify_add_delete() -> None:
    before_base = dict(FULL_BASE)
    result = apply_patch(FULL_BASE, FULL_PATCH, full_expected(), ["src"])
    check(isinstance(result, ApplyResult))
    equal(result.touched, ("src/a.py", "src/new.py", "src/old.py"))
    equal(result.content["src/a.py"], A_NEW)
    equal(result.content["src/new.py"], NEW_FILE)
    check("src/old.py" not in result.content)
    equal(result.before["src/a.py"], sha256_hex(A_OLD))
    equal(result.before["src/old.py"], sha256_hex(OLD_FILE))
    check("src/new.py" not in result.before)
    equal(result.after["src/new.py"], sha256_hex(NEW_FILE))
    check("src/old.py" not in result.after)
    equal(result.after["src/a.py"], sha256_hex(A_NEW))
    equal(FULL_BASE, before_base, "base mapping is never mutated")


def test_apply_unprefixed_patch() -> None:
    base = {"x.py": b"old\n"}
    expected = [ExpectedFile("x.py", sha256_hex(b"old\n"),
                             sha256_hex(b"new\n"))]
    result = apply_patch(base, SIMPLE_PATCH.replace("src/x.py", "x.py"),
                         expected, ["."])
    equal(result.content["x.py"], b"new\n")


def test_apply_no_newline_marker() -> None:
    patch = """--- a/f.txt
+++ b/f.txt
@@ -1 +1 @@
-x
\\ No newline at end of file
+y
\\ No newline at end of file
"""
    expected = [ExpectedFile("f.txt", sha256_hex(b"x"), sha256_hex(b"y"))]
    result = apply_patch({"f.txt": b"x"}, patch, expected, ["f.txt"])
    equal(result.content["f.txt"], b"y")


def test_apply_limits() -> None:
    exc = raises(CogcodeError,
                 lambda: apply_patch(FULL_BASE, FULL_PATCH, full_expected(),
                                     ["src"],
                                     limits=PatchLimits(max_files=1)),
                 "max_files")
    equal(exc.code, ErrorCode.PATCH_INVALID)
    exc = raises(CogcodeError,
                 lambda: apply_patch(SIMPLE_BASE, SIMPLE_PATCH,
                                     [simple_expected()], ["src"],
                                     limits=PatchLimits(max_patch_bytes=10)),
                 "max_patch_bytes")
    equal(exc.code, ErrorCode.PATCH_INVALID)
    long_path = "src/" + ("a" * 40) + ".py"
    base = {long_path: b"old\n"}
    patch = (f"--- a/{long_path}\n+++ b/{long_path}\n@@ -1 +1 @@\n"
             "-old\n+new\n")
    expected_long = [ExpectedFile(long_path, sha256_hex(b"old\n"),
                                  sha256_hex(b"new\n"))]
    exc = raises(CogcodeError,
                 lambda: apply_patch(base, patch, expected_long, ["src"],
                                     limits=PatchLimits(max_path_bytes=10)),
                 "max_path_bytes")
    equal(exc.code, ErrorCode.PATCH_INVALID)


def test_expected_set_must_match() -> None:
    exc = raises(CogcodeError,
                 lambda: apply_patch(SIMPLE_BASE, SIMPLE_PATCH,
                                     [ExpectedFile(
                                         "src/other.py",
                                         sha256_hex(b"old\n"),
                                         sha256_hex(b"new\n"))],
                                     ["src"]),
                 "different path")
    equal(exc.code, ErrorCode.PATCH_INVALID)
    exc = raises(CogcodeError,
                 lambda: apply_patch(SIMPLE_BASE, SIMPLE_PATCH,
                                     [simple_expected(), simple_expected()],
                                     ["src"]),
                 "duplicate expected")
    equal(exc.code, ErrorCode.PATCH_INVALID)
    # Patch adds the file but the expected preimage claims it existed.
    add = ("--- /dev/null\n+++ b/new.py\n@@ -0,0 +1 @@\n+x\n")
    exc = raises(CogcodeError,
                 lambda: apply_patch({}, add,
                                     [ExpectedFile("new.py", "a" * 64,
                                                   sha256_hex(b"x\n"))],
                                     ["."]),
                 "new/old flag mismatch")
    equal(exc.code, ErrorCode.PATCH_INVALID)


def test_preimage_mismatch() -> None:
    exc = raises(CogcodeError,
                 lambda: apply_patch(
                     SIMPLE_BASE, SIMPLE_PATCH,
                     [ExpectedFile("src/x.py", "0" * 64,
                                   sha256_hex(b"new\n"))],
                     ["src"]),
                 "wrong old hash")
    equal(exc.code, ErrorCode.SOURCE_PREIMAGE_MISMATCH)
    equal(exc.disposition, "stopped")
    exc = raises(CogcodeError,
                 lambda: apply_patch({}, SIMPLE_PATCH, [simple_expected()],
                                     ["src"]),
                 "missing base file")
    equal(exc.code, ErrorCode.SOURCE_PREIMAGE_MISMATCH)
    add = ("--- /dev/null\n+++ b/new.py\n@@ -0,0 +1 @@\n+x\n")
    exc = raises(CogcodeError,
                 lambda: apply_patch({"new.py": b"already\n"}, add,
                                     [ExpectedFile("new.py", None,
                                                   sha256_hex(b"x\n"))],
                                     ["new.py"]),
                 "added file exists")
    equal(exc.code, ErrorCode.SOURCE_PREIMAGE_MISMATCH)


def test_postimage_mismatch() -> None:
    exc = raises(CogcodeError,
                 lambda: apply_patch(SIMPLE_BASE, SIMPLE_PATCH,
                                     [simple_expected("f" * 64)], ["src"]),
                 "wrong new hash")
    equal(exc.code, ErrorCode.PATCH_INVALID)
    check("postimage" in exc.message, exc.message)


def test_write_scope() -> None:
    for scope in (["src"], ["src/"], ["src/x.py"], ["src/*.py"],
                  ["**/*.py"], ["."]):
        result = apply_patch(SIMPLE_BASE, SIMPLE_PATCH, [simple_expected()],
                             scope)
        equal(result.content["src/x.py"], b"new\n")
    exc = raises(CogcodeError,
                 lambda: apply_patch(SIMPLE_BASE, SIMPLE_PATCH,
                                     [simple_expected()], ["tests"]),
                 "outside scope")
    equal(exc.code, ErrorCode.UNAUTHORIZED)
    exc = raises(CogcodeError,
                 lambda: apply_patch(SIMPLE_BASE, SIMPLE_PATCH,
                                     [simple_expected()], []),
                 "empty scope")
    equal(exc.code, ErrorCode.UNAUTHORIZED)
    exc = raises(CogcodeError,
                 lambda: apply_patch(SIMPLE_BASE, SIMPLE_PATCH,
                                     [simple_expected()], ["../src"]),
                 "unsafe scope")
    equal(exc.code, ErrorCode.INVALID_PATH)

    nested = "src/deep/x.py"
    nested_patch = (f"--- a/{nested}\n+++ b/{nested}\n@@ -1 +1 @@\n"
                    "-old\n+new\n")
    nested_expected = [ExpectedFile(nested, sha256_hex(b"old\n"),
                                    sha256_hex(b"new\n"))]
    result = apply_patch({nested: b"old\n"}, nested_patch, nested_expected,
                         ["src/**"])
    equal(result.content[nested], b"new\n")


def test_sensitive_scope() -> None:
    patch = """--- a/conftest.py
+++ b/conftest.py
@@ -1 +1 @@
-import os
+import sys
"""
    base = {"conftest.py": b"import os\n"}
    expected = [ExpectedFile("conftest.py", sha256_hex(b"import os\n"),
                             sha256_hex(b"import sys\n"))]
    exc = raises(CogcodeError,
                 lambda: apply_patch(base, patch, expected, ["conftest.py"]),
                 "no approval")
    equal(exc.code, ErrorCode.UNAUTHORIZED)
    exc = raises(CogcodeError,
                 lambda: apply_patch(base, patch, expected, ["conftest.py"],
                                     sensitive_change_approval_id="  "),
                 "blank approval")
    equal(exc.code, ErrorCode.UNAUTHORIZED)
    result = apply_patch(base, patch, expected, ["conftest.py"],
                         sensitive_change_approval_id="approval-1")
    equal(result.content["conftest.py"], b"import sys\n")


def test_sensitive_patterns() -> None:
    for path in ("conftest.py", "tests/conftest.py", "pytest.ini",
                 "pyproject.toml", "sub/tox.ini", "setup.cfg",
                 "requirements.txt", "requirements-dev.txt", "uv.lock",
                 "poetry.lock", "Pipfile", "Pipfile.lock",
                 ".github/workflows/ci.yml", "Dockerfile",
                 "docker/Dockerfile.dev", "docker-compose.yml", ".env",
                 "config/.env.local", "certs/server.pem",
                 "keys/server.key", "Makefile", "sub/Makefile",
                 "GNUmakefile"):
        check(is_sensitive_path(path), f"expected sensitive: {path}")
    for path in ("src/app.py", "README.md", "tests/test_app.py",
                 "docs/guide.md", "src/keywords.py"):
        check(not is_sensitive_path(path), f"expected ordinary: {path}")
    check(is_sensitive_path("../escape.py"), "invalid paths fail closed")
    check("conftest.py" in SENSITIVE_PATTERNS)
    check(".github/**" in SENSITIVE_PATTERNS)


def test_whitespace_rejected() -> None:
    patch = ("--- a/src/x.py\n+++ b/src/x.py\n@@ -1 +1,2 @@\n"
             " old\n+    pass   \n")
    base = {"src/x.py": b"old\n"}
    expected = [ExpectedFile("src/x.py", sha256_hex(b"old\n"),
                             sha256_hex(b"old\n    pass   \n"))]
    exc = raises(CogcodeError,
                 lambda: apply_patch(base, patch, expected, ["src"]),
                 "trailing whitespace")
    equal(exc.code, ErrorCode.PATCH_INVALID)
    check("whitespace" in exc.message.lower(), exc.message)
    equal(base, {"src/x.py": b"old\n"})


# ---------------------------------------------------------------------------
# Atomicity, symlinks, executors
# ---------------------------------------------------------------------------


def test_failure_is_atomic() -> None:
    base = dict(SIMPLE_BASE)
    real_td = tempfile.TemporaryDirectory
    created: list[Path] = []

    class TrackingTD(real_td):  # type: ignore[misc, valid-type]
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created.append(Path(self.name))

    patch_module.tempfile.TemporaryDirectory = TrackingTD
    try:
        exc = raises(CogcodeError,
                     lambda: apply_patch(base, SIMPLE_PATCH,
                                         [simple_expected("f" * 64)],
                                         ["src"]),
                     "postimage failure")
    finally:
        patch_module.tempfile.TemporaryDirectory = real_td
    equal(exc.code, ErrorCode.PATCH_INVALID)
    check(created, "the executor did create a temporary workspace")
    for path in created:
        check(not path.exists(), f"temporary workspace leaked: {path}")
    equal(base, SIMPLE_BASE, "base mapping is unaffected")
    check(not (Path.cwd() / "patch.diff").exists(),
          "no patch artifact left in the repository")


def test_symlink_base_rejected() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "root"
        root.mkdir()
        outside = Path(tmp) / "outside"
        outside.mkdir()
        os.symlink(outside, root / "link")
        exc = raises(CogcodeError,
                     lambda: materialize_tree(root, {"link/x.py": b"x"}),
                     "symlinked parent")
        equal(exc.code, ErrorCode.PATCH_INVALID)
        equal(list(outside.iterdir()), [], "no write through the symlink")

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "root"
        root.mkdir()
        (root / "ok.txt").write_bytes(b"ok")
        os.symlink(Path(tmp) / "missing", root / "evil")
        exc = raises(CogcodeError, lambda: scan_tree(root), "symlink file")
        equal(exc.code, ErrorCode.PATCH_INVALID)

    # A pre-populated temporary workspace with a symlink is rejected before
    # the requested base file (whose path traverses the symlink) is written.
    real_td = tempfile.TemporaryDirectory
    with tempfile.TemporaryDirectory() as tmp:
        outside = Path(tmp) / "outside"
        outside.mkdir()

        class SymlinkTD(real_td):  # type: ignore[misc, valid-type]
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                os.symlink(outside, Path(self.name) / "link")

        patch_module.tempfile.TemporaryDirectory = SymlinkTD
        try:
            patch = ("--- a/link/x.py\n+++ b/link/x.py\n@@ -1 +1 @@\n"
                     "-old\n+new\n")
            exc = raises(
                CogcodeError,
                lambda: apply_patch(
                    {"link/x.py": b"old\n"}, patch,
                    [ExpectedFile("link/x.py", sha256_hex(b"old\n"),
                                  sha256_hex(b"new\n"))],
                    ["link/x.py"]),
                "symlinked workspace",
            )
        finally:
            patch_module.tempfile.TemporaryDirectory = real_td
        equal(exc.code, ErrorCode.PATCH_INVALID)
        equal(list(outside.iterdir()), [], "no materialized bytes escaped")


def test_git_environment() -> None:
    polluted = {
        "PATH": "/usr/bin:/bin",
        "HOME": "/home/example",
        "LANG": "C",
        "LC_ALL": "C",
        "DEEPSEEK_API_KEY": "secret",
        "OPENAI_API_KEY": "secret",
        "PGHOST": "db",
        "PGPASSWORD": "secret",
        "PGPORT": "5432",
        "GIT_DIR": "/tmp/repo",
        "GIT_WORK_TREE": "/tmp/repo",
    }
    env = git_env(polluted)
    equal(set(env), {"PATH", "HOME", "LANG", "LC_ALL"})
    check("DEEPSEEK_API_KEY" not in env)
    check(not any(name.startswith("PG") for name in env))
    check(not any(name.startswith("GIT_") for name in env))
    # Missing allowlisted variables are omitted, not blanked.
    equal(git_env({"DEEPSEEK_API_KEY": "x"}), {})

    real_git = shutil.which("git")
    env_bin = shutil.which("env") or "/usr/bin/env"
    check(real_git is not None, "git is required for the patch gate")
    with tempfile.TemporaryDirectory() as tmp:
        record = Path(tmp) / "git-env.txt"
        script = Path(tmp) / "fake-git"
        script.write_text(
            "#!/bin/sh\n"
            f'"{env_bin}" > "{record}"\n'
            f'exec "{real_git}" "$@"\n',
            encoding="utf-8",
        )
        script.chmod(0o755)
        result = apply_patch(SIMPLE_BASE, SIMPLE_PATCH,
                             [simple_expected()], ["src"],
                             git_binary=str(script))
        equal(result.content["src/x.py"], b"new\n")
        names = {
            line.split("=", 1)[0]
            for line in record.read_text(encoding="utf-8").splitlines()
            if "=" in line
        }
        check("DEEPSEEK_API_KEY" not in names, sorted(names))
        check(not any(name.startswith("PG") for name in names), sorted(names))


def test_executor_helpers() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "root"
        root.mkdir()
        materialize_tree(root, {"b/x.py": b"x", "a.py": b"a"})
        equal(scan_tree(root), {"a.py": b"a", "b/x.py": b"x"})
        # patch.diff can be ignored while still being regular.
        (root / "patch.diff").write_text("dummy", encoding="utf-8")
        equal(scan_tree(root, ignore={"patch.diff"}),
              {"a.py": b"a", "b/x.py": b"x"})

        workspace = Path(tmp) / "workspace"
        workspace.mkdir()
        (workspace / "x.py").write_bytes(b"old\n")
        patch_file = workspace / "patch.diff"
        patch_file.write_text("not a patch\n", encoding="utf-8")
        process = run_git_apply(workspace, patch_file, check_only=True)
        check(process.returncode != 0)
        outside = Path(tmp) / "outside.diff"
        outside.write_text("", encoding="utf-8")
        exc = raises(CogcodeError,
                     lambda: run_git_apply(workspace, outside, check_only=True),
                     "patch outside workspace")
        equal(exc.code, ErrorCode.PATCH_INVALID)

    exc = raises(CogcodeError,
                 lambda: patch_module._assert_workspace_outside_repository(
                     Path.cwd()),
                 "repository workspace")
    equal(exc.code, ErrorCode.SANDBOX_FAILURE)
    with tempfile.TemporaryDirectory() as tmp:
        patch_module._assert_workspace_outside_repository(Path(tmp))


def main_entry() -> None:
    case("models_and_hash", test_models)
    case("parse_valid", test_parse_valid)
    case("parse_no_prefix", test_parse_no_prefix_and_dev_null)
    case("parse_rejects", test_parse_rejects)
    case("apply_modify_add_delete", test_apply_modify_add_delete)
    case("apply_unprefixed", test_apply_unprefixed_patch)
    case("apply_no_newline", test_apply_no_newline_marker)
    case("apply_limits", test_apply_limits)
    case("expected_set", test_expected_set_must_match)
    case("preimage", test_preimage_mismatch)
    case("postimage", test_postimage_mismatch)
    case("write_scope", test_write_scope)
    case("sensitive", test_sensitive_scope)
    case("sensitive_patterns", test_sensitive_patterns)
    case("whitespace", test_whitespace_rejected)
    case("atomic_failure", test_failure_is_atomic)
    case("symlink", test_symlink_base_rejected)
    case("git_environment", test_git_environment)
    case("executor_helpers", test_executor_helpers)
    main("U-PATCH strict diff / deterministic apply")


if __name__ == "__main__":
    main_entry()
