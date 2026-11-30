"""JUnit XML parsing with stable testcase IDs (§13.2)."""
from __future__ import annotations

import hashlib
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable

from ..domain.errors import CogcodeError, ErrorCode
from .manifest import VerificationCase

__all__ = ["parse_junit", "testcase_id_for", "JUnitParse"]


class JUnitParse(CogcodeError):
    pass


def _classname_to_file(classname: str, workspace: Path | None) -> tuple[str | None, str]:
    """Resolve ``tests.test_a.TestC`` to ``(tests/test_a.py, "TestC")``."""
    if workspace is None:
        return None, classname
    parts = [part for part in classname.split(".") if part]
    for index in range(len(parts), 0, -1):
        candidate = Path(*parts[:index]).with_suffix(".py")
        if (workspace / candidate).is_file():
            return candidate.as_posix(), ".".join(parts[index:])
        package = Path(*parts[:index]) / "__init__.py"
        if (workspace / package).is_file():
            return package.as_posix(), ".".join(parts[index:])
    return None, classname


def testcase_id_for(file: str | None, classname: str | None,
                    name: str, workspace: Path | None = None) -> str:
    if not name:
        raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                           "JUnit testcase has no name")
    if file:
        file = file.replace("\\", "/").lstrip("./")
        if not classname:
            return f"{file}::{name}"
        module_part = re.sub(r"\.py$", "", file).replace("/", ".")
        if classname == module_part or classname == "":
            return f"{file}::{name}"
        if classname.startswith(module_part + "."):
            remainder = classname[len(module_part) + 1:]
            if remainder and "." not in remainder:
                return f"{file}::{remainder}::{name}"
        return f"{file}::{classname}::{name}"
    if classname:
        resolved, rest = _classname_to_file(classname, workspace)
        if resolved:
            return (f"{resolved}::{rest}::{name}" if rest
                    else f"{resolved}::{name}")
        return f"{classname}::{name}"
    return name


def _duration_ms(value: str | None) -> float:
    try:
        return round(float(value or 0.0) * 1000.0, 3)
    except (TypeError, ValueError):
        return 0.0


def _attrib(element: ET.Element, name: str) -> str | None:
    value = element.attrib.get(name)
    return value if value else None


def parse_junit(xml_bytes: bytes,
                contract_map: dict[str, tuple[str, ...]] | None = None,
                workspace: Path | None = None
                ) -> tuple[VerificationCase, ...]:
    if not xml_bytes:
        raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                           "empty JUnit XML")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                           f"invalid JUnit XML: {exc}") from None
    contract_map = contract_map or {}
    cases: list[VerificationCase] = []
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag != "testcase":
            continue
        testcase_id = testcase_id_for(_attrib(element, "file"),
                                      _attrib(element, "classname"),
                                      _attrib(element, "name") or "",
                                      workspace)
        status = "passed"
        for child in element:
            child_tag = child.tag.rsplit("}", 1)[-1]
            if child_tag == "failure":
                status = "failed"
                break
            if child_tag == "error":
                status = "error"
                break
            if child_tag == "skipped":
                status = "skipped"
        cases.append(VerificationCase(
            testcase_id=testcase_id, status=status,
            duration_ms=_duration_ms(_attrib(element, "time")),
            contract_ids=contract_map.get(testcase_id, ()),
        ))
    ids = [case.testcase_id for case in cases]
    if len(set(ids)) != len(ids):
        raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                           "duplicate JUnit testcase id")
    return tuple(cases)


def junit_sha256(xml_bytes: bytes) -> str:
    return hashlib.sha256(xml_bytes).hexdigest()
