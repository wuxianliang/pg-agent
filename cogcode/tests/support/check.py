"""Tiny standalone test harness: exit 0 means passed.

The repository convention is one runnable script per gate (no pytest plugin
state).  ``case`` records a named check; ``main`` prints the summary.
"""
from __future__ import annotations

import sys
import traceback
from typing import Callable

_FAILED: list[str] = []
_PASSED = 0


class CheckFailure(AssertionError):
    pass


def check(condition: object, message: str = "check failed") -> None:
    global _PASSED
    if not condition:
        raise CheckFailure(message)
    _PASSED += 1


def equal(actual, expected, message: str = "") -> None:
    if actual != expected:
        raise CheckFailure(f"{message}: expected {expected!r}, got {actual!r}")


def raises(exc_type, fn: Callable[[], object], message: str = "") -> BaseException:
    try:
        fn()
    except exc_type as exc:  # type: ignore[misc]
        return exc
    except Exception as exc:  # noqa: BLE001
        raise CheckFailure(
            f"{message}: expected {exc_type.__name__}, got {type(exc).__name__}: {exc}"
        ) from exc
    raise CheckFailure(f"{message}: expected {exc_type.__name__}, nothing raised")


def case(name: str, fn: Callable[[], None]) -> None:
    global _PASSED
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        _FAILED.append(name)
        print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
        traceback.print_exc(limit=4)
    else:
        _PASSED += 1
        print(f"[ok] {name}")


def main(name: str) -> None:
    if _FAILED:
        print(f"[failed] {name}; checks={_PASSED}; failed={len(_FAILED)}: "
              + ", ".join(_FAILED))
        sys.exit(1)
    print(f"[passed] {name}; checks={_PASSED}")
