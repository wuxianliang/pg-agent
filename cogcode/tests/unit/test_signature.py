"""U-SIG: CPython 3.12 signature/body normalization."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from cogcode.skeleton.signature import (  # noqa: E402
    REQUIRED, UNSPECIFIED, body_hash, normalize_signature, parse_python,
    signature_hash,
)
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)

SOURCE = '''
from functools import lru_cache

@lru_cache(maxsize=None)
@staticmethod
def decorate(value: "Task", *, flag: bool = True) -> int:
    """doc"""
    return len(value)  # comment

def full(a, b: int = 1, /, c: str = "x", *args: float, d, e: int = 2, **kw: object) -> "Task":
    return a

async def coro(x: bytes) -> None:
    await x

def no_annotations(x, y=None):
    pass

def type_commented(a, b):  # type: (int, str) -> bool
    return True
'''


def fn(source: str, name: str):
    import ast
    module = parse_python(source)
    for node in module.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node
    raise AssertionError(f"missing {name}")


def test_full_params() -> None:
    sig = normalize_signature(fn(SOURCE, "full"))
    names = [p.name for p in sig.params]
    equal(names, ["a", "b", "c", "args", "d", "e", "kw"])
    kinds = [p.kind for p in sig.params]
    equal(kinds, ["positional_only", "positional_only",
                  "positional_or_keyword", "var_positional",
                  "keyword_only", "keyword_only", "var_keyword"])
    equal(sig.params[0].default, REQUIRED)
    equal(sig.params[1].default, "1")
    equal(sig.params[2].default, "'x'")
    equal(sig.params[3].default, UNSPECIFIED)
    equal(sig.params[4].default, REQUIRED)
    equal(sig.params[5].default, "2")
    equal(sig.params[6].default, UNSPECIFIED)
    equal(sig.params[1].annotation, "int")
    equal(sig.returns, "'Task'")
    check(sig.async_ is False)
    equal(sig.decorators, ())


def test_decorators_and_async() -> None:
    sig = normalize_signature(fn(SOURCE, "decorate"))
    equal(sig.decorators, ("lru_cache(maxsize=None)", "staticmethod"))
    equal(sig.returns, "int")
    equal(sig.params[1].kind, "keyword_only")
    equal(sig.params[1].default, "True")
    equal(sig.params[0].annotation, "'Task'")
    coro = normalize_signature(fn(SOURCE, "coro"))
    check(coro.async_ is True)
    equal(coro.returns, "None")
    equal(coro.params[0].annotation, "bytes")


def test_unspecified_vs_required() -> None:
    sig = normalize_signature(fn(SOURCE, "no_annotations"))
    equal(sig.params[0].annotation, UNSPECIFIED)
    equal(sig.params[0].default, REQUIRED)
    equal(sig.params[1].annotation, UNSPECIFIED)
    equal(sig.params[1].default, "None")
    equal(sig.returns, UNSPECIFIED)


def test_type_comment() -> None:
    sig = normalize_signature(fn(SOURCE, "type_commented"))
    equal(sig.type_comment, "(int, str) -> bool")
    equal(sig.returns, UNSPECIFIED)


def test_hash_stability() -> None:
    left = normalize_signature(fn(SOURCE, "full"))
    right = normalize_signature(fn('''
def full(a, b: int=1, /, c: str="x", *args: float, d, e: int=2, **kw: object) -> "Task":
    return a  # different comment and spacing
''', "full"))
    equal(signature_hash(left), signature_hash(right))
    a = fn(SOURCE, "full")
    b = fn('''
def full(a, b: int=1, /, c: str="x", *args: float, d, e: int=2, **kw: object) -> "Task":
    """different docstring"""
    return a
''', "full")
    equal(body_hash(a), body_hash(b), "docstring/formatting does not change body")
    c = fn(SOURCE.replace("return a\n", "return b\n"), "full")
    check(body_hash(a) != body_hash(c), "semantic body change must change hash")
    # Line movement alone does not change either projection.
    d = fn("\n\n\n" + SOURCE, "full")
    equal(signature_hash(normalize_signature(d)), signature_hash(left))
    equal(body_hash(d), body_hash(a))


def test_invalid() -> None:
    exc = raises(CogcodeError, lambda: parse_python("def f(:\n"), "syntax")
    equal(exc.code, ErrorCode.INVALID_CANDIDATE)
    good = fn("def f():\n    pass\n", "f")
    good.name = "f"
    # normalize_signature rejects non-function nodes.
    raises(CogcodeError, lambda: normalize_signature(good.body[0]), "non-function")


def main_entry() -> None:
    case("full_params", test_full_params)
    case("decorators_async", test_decorators_and_async)
    case("unspecified_vs_required", test_unspecified_vs_required)
    case("type_comment", test_type_comment)
    case("hash_stability", test_hash_stability)
    case("invalid", test_invalid)
    main("U-SIG signature normalization")


if __name__ == "__main__":
    main_entry()
