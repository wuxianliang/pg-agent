"""U-VERIFY: fixed pytest runner, JUnit mapping and behavior status."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.fourstate import FourState  # noqa: E402
from cogcode.verification.junit import parse_junit, testcase_id_for  # noqa: E402
from cogcode.verification.manifest import (  # noqa: E402
    TestEntry, TestManifest, VerificationStatus, behavior_status,
)
from cogcode.verification.runner import PytestRunner, RunnerConfig  # noqa: E402
from tests.support import builders  # noqa: E402
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)

TEST_SOURCE = '''
import os

def test_ok():
    assert os.environ.get("DEEPSEEK_API_KEY") is None
    assert os.environ.get("PGHOST") is None
    assert os.environ.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD") == "1"

def test_bad():
    assert 1 == 2

class TestGroup:
    def test_member(self):
        assert True

def test_skipped():
    import pytest
    pytest.skip("not applicable")
'''


def workspace() -> tempfile.TemporaryDirectory:
    temp = tempfile.TemporaryDirectory()
    root = Path(temp.name)
    (root / "tests").mkdir()
    (root / "tests" / "test_sample.py").write_text(TEST_SOURCE)
    return temp


def manifest(entries, *, paths=("tests/test_sample.py",), snapshot_hash=None):
    return TestManifest(
        snapshot_hash=snapshot_hash or builders.BLOB,
        test_paths=tuple(paths), entries=tuple(entries),
        dependency_lock_sha256="d" * 64,
        runner_config_hash=builders.CONFIG,
    )


def test_passing() -> None:
    import os
    old = {key: os.environ.get(key) for key in ("DEEPSEEK_API_KEY", "PGHOST")}
    os.environ["DEEPSEEK_API_KEY"] = "secret"
    os.environ["PGHOST"] = "must-not-leak"
    try:
        _test_passing_body()
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _test_passing_body() -> None:
    with workspace() as temp:
        m = manifest((TestEntry("tests/test_sample.py::test_ok", ("c1",)),),
                     paths=("tests/test_sample.py::test_ok",))
        bundle = PytestRunner(RunnerConfig(timeout_s=30)).run(
            temp, m, snapshot_id=builders.SNAPSHOT,
            verification_run_id=builders.VERIFICATION)
        equal(bundle.status, VerificationStatus.PASSED)
        equal(bundle.exit_code, 0)
        equal(behavior_status(bundle, m), FourState.PASS)
        equal(len(bundle.cases), 1)
        equal(bundle.cases[0].contract_ids, ("c1",))
        check(bundle.junit_xml_sha256)
        check(bundle.stdout_sha256)
        equal(bundle.run_key,
              m.run_key(snapshot_hash=builders.BLOB,
                        config_hash=builders.CONFIG))
        equal(bundle.bundle_sha256, bundle.bundle_sha256)
        # Class-based id is stable.
        group = manifest(
            (TestEntry("tests/test_sample.py::TestGroup::test_member", ("c1",)),),
            paths=("tests/test_sample.py::TestGroup::test_member",))
        group_bundle = PytestRunner().run(temp, group,
                                          snapshot_id=builders.SNAPSHOT)
        ids = {item.testcase_id for item in group_bundle.cases}
        check("tests/test_sample.py::TestGroup::test_member" in ids, ids)


def test_failing_and_skipped() -> None:
    with workspace() as temp:
        m = manifest((TestEntry("tests/test_sample.py::test_bad", ("c1",)),),
                     paths=("tests/test_sample.py::test_bad",))
        bundle = PytestRunner().run(temp, m, snapshot_id=builders.SNAPSHOT)
        equal(bundle.status, VerificationStatus.FAILED)
        equal(bundle.exit_code, 1)
        equal(behavior_status(bundle, m), FourState.FAIL)
        m2 = manifest((TestEntry("tests/test_sample.py::test_skipped", ("c1",)),),
                      paths=("tests/test_sample.py::test_skipped",))
        bundle2 = PytestRunner().run(temp, m2, snapshot_id=builders.SNAPSHOT)
        equal(bundle2.status, VerificationStatus.PASSED)
        equal(behavior_status(bundle2, m2), FourState.FAIL)


def test_missing_required_case_and_contract() -> None:
    with workspace() as temp:
        m = manifest((TestEntry("tests/test_sample.py::test_missing", ("c1",)),),
                     paths=("tests/test_sample.py::test_ok",))
        bundle = PytestRunner().run(temp, m, snapshot_id=builders.SNAPSHOT)
        equal(bundle.status, VerificationStatus.PASSED)
        equal(behavior_status(bundle, m), FourState.UNKNOWN)
        # A mapped contract is covered by the manifest's own mapping.
        m2 = manifest((TestEntry("tests/test_sample.py::test_ok", ("c2",)),),
                      paths=("tests/test_sample.py::test_ok",))
        bundle2 = PytestRunner().run(temp, m2, snapshot_id=builders.SNAPSHOT)
        equal(behavior_status(bundle2, m2), FourState.PASS)
        # A second required case (and its contract) that did not run is unknown.
        m3 = manifest((TestEntry("tests/test_sample.py::test_ok", ("c2",)),
                       TestEntry("tests/test_sample.py::test_skipped", ("c3",))),
                      paths=("tests/test_sample.py::test_ok",))
        bundle3 = PytestRunner().run(temp, m3, snapshot_id=builders.SNAPSHOT)
        equal(behavior_status(bundle3, m3), FourState.UNKNOWN)


def test_no_tests_and_runner_error() -> None:
    with workspace() as temp:
        (Path(temp) / "tests" / "test_empty.py").write_text("x = 1\n")
        m = manifest((TestEntry("tests/test_empty.py::test_none"),),
                     paths=("tests/test_empty.py",))
        bundle = PytestRunner().run(temp, m, snapshot_id=builders.SNAPSHOT)
        equal(bundle.status, VerificationStatus.NO_TESTS)
        equal(bundle.exit_code, 5)
        equal(behavior_status(bundle, m), FourState.UNKNOWN)
        m2 = manifest((TestEntry("tests/test_missing.py::test_x"),),
                      paths=("tests/test_missing.py",))
        bundle2 = PytestRunner().run(temp, m2, snapshot_id=builders.SNAPSHOT)
        check(bundle2.status in (VerificationStatus.RUNNER_ERROR,
                                 VerificationStatus.NO_TESTS,
                                 VerificationStatus.INTERRUPTED), bundle2.status)
        equal(behavior_status(bundle2, m2), FourState.UNKNOWN)


def test_truncation() -> None:
    with workspace() as temp:
        (Path(temp) / "tests" / "test_noisy.py").write_text(
            "import os\ndef test_noisy():\n    os.write(2, b'x' * 5000)\n    assert True\n")
        m = manifest((TestEntry("tests/test_noisy.py::test_noisy", ("c1",)),),
                     paths=("tests/test_noisy.py",))
        bundle = PytestRunner(RunnerConfig(max_output_bytes=1024)).run(
            temp, m, snapshot_id=builders.SNAPSHOT)
        equal(bundle.truncated, True)
        equal(bundle.status, VerificationStatus.PASSED)


def test_junit_parse() -> None:
    equal(testcase_id_for("tests/test_a.py", "tests.test_a", "test_x"),
          "tests/test_a.py::test_x")
    equal(testcase_id_for("tests/test_a.py", "tests.test_a.TestC", "test_y"),
          "tests/test_a.py::TestC::test_y")
    equal(testcase_id_for(None, "mod.TestC", "test_z"),
          "mod.TestC::test_z")
    xml = b'''<?xml version="1.0"?>
    <testsuites><testsuite>
      <testcase file="tests/test_a.py" classname="tests.test_a" name="test_x" time="0.01"/>
      <testcase file="tests/test_a.py" classname="tests.test_a" name="test_bad">
        <failure message="x"/>
      </testcase>
    </testsuite></testsuites>'''
    cases = parse_junit(xml, {"tests/test_a.py::test_x": ("c1",)})
    equal(cases[0].status, "passed")
    equal(cases[0].duration_ms, 10.0)
    equal(cases[0].contract_ids, ("c1",))
    equal(cases[1].status, "failed")


def test_manifest_validation() -> None:
    raises(Exception, lambda: TestManifest(
        snapshot_hash="bad", test_paths=("a",), entries=(),
        dependency_lock_sha256=None, runner_config_hash=builders.CONFIG),
        "snapshot hash")
    raises(Exception, lambda: manifest((TestEntry("a"), TestEntry("a"))),
           "duplicate")
    raises(Exception, lambda: manifest(
        (TestEntry("a", path="../x"),)), "path")


def main_entry() -> None:
    case("passing", test_passing)
    case("failing_skipped", test_failing_and_skipped)
    case("missing_case_contract", test_missing_required_case_and_contract)
    case("no_tests_runner_error", test_no_tests_and_runner_error)
    case("truncation", test_truncation)
    case("junit_parse", test_junit_parse)
    case("manifest_validation", test_manifest_validation)
    main("U-VERIFY pytest/JUnit")


if __name__ == "__main__":
    main_entry()
