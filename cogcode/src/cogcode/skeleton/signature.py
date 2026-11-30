"""CPython signature normalization (blueprint §6.2).

The raw source bytes and original decorator evidence stay in the snapshot;
this module only builds the canonical projection used for comparison.
``ast.unparse`` is the expression canonicalizer, and ``ast.dump`` (without
attributes) is the body canonicalizer.
"""
from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

from ..domain.canonical import CanonicalError, canonical_json, content_hash
from ..domain.errors import CogcodeError, ErrorCode

__all__ = [
    "Param",
    "Signature",
    "UNSPECIFIED",
    "REQUIRED",
    "canonical_expr",
    "canonical_optional_expr",
    "normalize_signature",
    "signature_hash",
    "body_hash",
    "parse_python",
    "PARAM_KINDS",
]

UNSPECIFIED = "UNSPECIFIED"
REQUIRED = "REQUIRED"
PARAM_KINDS = frozenset({
    "positional_only",
    "positional_or_keyword",
    "var_positional",
    "keyword_only",
    "var_keyword",
})


def parse_python(source: str | bytes, *, filename: str = "<unknown>") -> ast.Module:
    if isinstance(source, bytes):
        try:
            source = source.decode("utf-8")
        except UnicodeDecodeError:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "source is not valid UTF-8", path=filename) from None
    try:
        return ast.parse(source, filename=filename, type_comments=True,
                         feature_version=(3, 12))
    except SyntaxError as exc:
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            f"syntax error: {exc.msg}",
            path=filename,
            details={"lineno": exc.lineno, "offset": exc.offset},
        ) from None


def canonical_expr(node: ast.AST) -> str:
    return ast.unparse(node).strip()


def canonical_optional_expr(node: ast.AST | None) -> str:
    return UNSPECIFIED if node is None else canonical_expr(node)


@dataclass(frozen=True)
class Param:
    name: str
    kind: str
    annotation: str = UNSPECIFIED
    default: str = REQUIRED
    type_comment: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "parameter name must be non-empty", path="$.params")
        if self.kind not in PARAM_KINDS:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               f"invalid parameter kind: {self.kind}",
                               path="$.params")
        if not isinstance(self.annotation, str) or not self.annotation:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "annotation must be non-empty", path="$.params")
        if not isinstance(self.default, str) or not self.default:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "default must be non-empty", path="$.params")

    def to_dict(self) -> dict[str, Any]:
        result = {"name": self.name, "kind": self.kind,
                  "annotation": self.annotation, "default": self.default}
        if self.type_comment is not None:
            result["type_comment"] = self.type_comment
        return result

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Param":
        if not isinstance(raw, dict):
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "param must be an object", path="$.params")
        unknown = set(raw) - {"name", "kind", "annotation", "default",
                              "type_comment"}
        if unknown:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               f"unknown param fields: {sorted(unknown)}",
                               path="$.params")
        return cls(name=raw.get("name"), kind=raw.get("kind"),
                   annotation=raw.get("annotation", UNSPECIFIED),
                   default=raw.get("default", REQUIRED),
                   type_comment=raw.get("type_comment"))


@dataclass(frozen=True)
class Signature:
    params: tuple[Param, ...] = ()
    returns: str = UNSPECIFIED
    async_: bool = False
    decorators: tuple[str, ...] = ()
    type_comment: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "params", tuple(self.params))
        object.__setattr__(self, "decorators", tuple(self.decorators))
        for param in self.params:
            if not isinstance(param, Param):
                raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                                   "params must be Param objects",
                                   path="$.params")
        if not isinstance(self.returns, str) or not self.returns:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "returns must be non-empty", path="$.returns")
        # At most one of each variadic kind, and a stable declaration order.
        for kind in ("var_positional", "var_keyword"):
            if sum(1 for param in self.params if param.kind == kind) > 1:
                raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                                   f"duplicate {kind}", path="$.params")
        names = [param.name for param in self.params]
        if len(set(names)) != len(names):
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "duplicate parameter name", path="$.params")

    def content(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "params": [param.to_dict() for param in self.params],
            "returns": self.returns,
            "async": self.async_,
            "decorators": list(self.decorators),
        }
        if self.type_comment is not None:
            result["type_comment"] = self.type_comment
        return result

    def to_dict(self) -> dict[str, Any]:
        return self.content()

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Signature":
        if not isinstance(raw, dict):
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "signature must be an object", path="$.signature")
        unknown = set(raw) - {"params", "returns", "async", "decorators",
                              "type_comment"}
        if unknown:
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               f"unknown signature fields: {sorted(unknown)}",
                               path="$.signature")
        params = raw.get("params", [])
        if not isinstance(params, (list, tuple)):
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "params must be a list", path="$.params")
        decorators = raw.get("decorators", [])
        if not isinstance(decorators, (list, tuple)) or any(
                not isinstance(item, str) for item in decorators):
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               "decorators must be strings",
                               path="$.decorators")
        return cls(
            params=tuple(Param.from_dict(item) for item in params),
            returns=raw.get("returns", UNSPECIFIED),
            async_=bool(raw.get("async", False)),
            decorators=tuple(decorators),
            type_comment=raw.get("type_comment"),
        )


def _param(arg: ast.arg, kind: str, default: str) -> Param:
    return Param(
        name=arg.arg,
        kind=kind,
        annotation=canonical_optional_expr(arg.annotation),
        default=default,
        type_comment=getattr(arg, "type_comment", None),
    )


def normalize_signature(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> Signature:
    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "expected a function definition", path="$.symbol")
    a = fn.args
    positional = list(a.posonlyargs) + list(a.args)
    required_positional = len(positional) - len(a.defaults)
    params: list[Param] = []
    for index, arg in enumerate(positional):
        kind = ("positional_only" if index < len(a.posonlyargs)
                else "positional_or_keyword")
        default = (REQUIRED if index < required_positional
                   else canonical_expr(a.defaults[index - required_positional]))
        params.append(_param(arg, kind, default))
    if a.vararg:
        params.append(_param(a.vararg, "var_positional", UNSPECIFIED))
    for arg, default_node in zip(a.kwonlyargs, a.kw_defaults):
        default = REQUIRED if default_node is None else canonical_expr(default_node)
        params.append(_param(arg, "keyword_only", default))
    if a.kwarg:
        params.append(_param(a.kwarg, "var_keyword", UNSPECIFIED))
    return Signature(
        params=tuple(params),
        returns=canonical_optional_expr(fn.returns),
        async_=isinstance(fn, ast.AsyncFunctionDef),
        decorators=tuple(canonical_expr(item) for item in fn.decorator_list),
        type_comment=getattr(fn, "type_comment", None),
    )


def signature_hash(signature: Signature) -> str:
    return content_hash(signature.content())


def _strip_docstring(body: list[ast.stmt]) -> list[ast.stmt]:
    if (body and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        return body[1:]
    return body


def body_hash(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    """Hash the canonical body AST, excluding docstring and locations."""
    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "expected a function definition", path="$.symbol")
    body = _strip_docstring(list(fn.body))
    module = ast.Module(body=body, type_ignores=[])
    dumped = ast.dump(module, annotate_fields=True, include_attributes=False)
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()


def canonical_json_or_raise(value: Any) -> str:
    try:
        return canonical_json(value)
    except CanonicalError as exc:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE, str(exc)) from None
