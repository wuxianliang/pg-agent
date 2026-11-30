"""``.pyi`` projection and re-read (blueprint §6.3).

The stub is a public structural projection only.  Contracts, write scopes,
allowed calls and evidence requirements stay in :mod:`cogcode.skeleton.ir`
bypass data and are never inferred from a re-read stub.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Any

from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import symbol_key
from ..skeleton.ir import ModuleIR, SkeletonIR, SymbolIR
from ..skeleton.signature import (
    REQUIRED, UNSPECIFIED, Param, normalize_signature, parse_python,
)

__all__ = [
    "StubSymbol",
    "StubModule",
    "render_module",
    "render_stub",
    "parse_stub",
]


@dataclass(frozen=True)
class StubSymbol:
    symbol_key: str
    kind: str
    qualname: str
    async_: bool = False
    type_params: tuple[str, ...] = ()
    params: tuple[Param, ...] = ()
    returns: str = UNSPECIFIED
    decorators: tuple[str, ...] = ()
    bases: tuple[str, ...] = ()
    annotation: str = UNSPECIFIED
    value: str = UNSPECIFIED


@dataclass(frozen=True)
class StubModule:
    module: str
    symbols: tuple[StubSymbol, ...]
    diagnostics: tuple[dict[str, Any], ...] = ()


def _render_param(param: Param) -> str:
    text = param.name
    if param.annotation != UNSPECIFIED:
        text += f": {param.annotation}"
    if param.kind in ("var_positional", "var_keyword"):
        return text
    if param.default == REQUIRED:
        return text
    if param.default == UNSPECIFIED:
        return text
    return f"{text} = {param.default}"


def _render_params(params: tuple[Param, ...]) -> str:
    parts: list[str] = []
    positional_only = [item for item in params
                       if item.kind == "positional_only"]
    positional = [item for item in params
                  if item.kind == "positional_or_keyword"]
    var_positional = next((item for item in params
                           if item.kind == "var_positional"), None)
    keyword_only = [item for item in params if item.kind == "keyword_only"]
    var_keyword = next((item for item in params
                        if item.kind == "var_keyword"), None)
    parts.extend(_render_param(item) for item in positional_only)
    if positional_only:
        parts.append("/")
    parts.extend(_render_param(item) for item in positional)
    if var_positional is not None:
        parts.append("*" + _render_param(var_positional))
    elif keyword_only:
        parts.append("*")
    parts.extend(_render_param(item) for item in keyword_only)
    if var_keyword is not None:
        parts.append("**" + _render_param(var_keyword))
    return ", ".join(parts)


def _render_signature(symbol: SymbolIR) -> str:
    type_params = ""
    if symbol.type_params:
        type_params = "[" + ", ".join(symbol.type_params) + "]"
    prefix = "async def" if symbol.async_ else "def"
    text = f"{prefix} {symbol.qualname.split('.')[-1]}{type_params}({_render_params(symbol.params)})"
    if symbol.returns != UNSPECIFIED:
        text += f" -> {symbol.returns}"
    return text


def _indent(lines: list[str], spaces: int = 4) -> list[str]:
    pad = " " * spaces
    return [pad + line if line else line for line in lines]


def _render_symbol(symbol: SymbolIR, members: list[SymbolIR]) -> list[str]:
    lines: list[str] = []
    if symbol.decorators:
        lines.extend(f"@{item}" for item in symbol.decorators)
    if symbol.kind == "class":
        bases = f"({', '.join(symbol.bases)})" if symbol.bases else ""
        lines.append(f"class {symbol.qualname.split('.')[-1]}{bases}:")
        body: list[str] = []
        for member in members:
            body.extend(_render_symbol(member, []))
        if not body:
            body = ["..."]
        lines.extend(_indent(body))
        return lines
    if symbol.kind == "function":
        lines.append(_render_signature(symbol) + ":")
        lines.append("    ...")
        return lines
    # constant
    name = symbol.qualname.split(".")[-1]
    if symbol.annotation != UNSPECIFIED:
        text = f"{name}: {symbol.annotation}"
        if symbol.value != UNSPECIFIED:
            text += f" = {symbol.value}"
    elif symbol.value != UNSPECIFIED:
        text = f"{name} = {symbol.value}"
    else:
        text = f"{name}: ..."
    lines.append(text)
    return lines


def render_module(module: ModuleIR) -> str:
    """Render one module's public symbols in declaration order."""
    symbols = [symbol for symbol in module.symbols if not symbol.private]
    by_parent: dict[str, list[SymbolIR]] = {}
    for symbol in symbols:
        if "." in symbol.qualname:
            parent = symbol.qualname.rsplit(".", 1)[0]
            by_parent.setdefault(parent, []).append(symbol)
    lines: list[str] = []
    for symbol in symbols:
        if "." in symbol.qualname:
            continue
        members = by_parent.get(symbol.qualname, [])
        lines.extend(_render_symbol(symbol, members))
        lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + ("\n" if lines else "")


def render_stub(ir: SkeletonIR) -> dict[str, str]:
    """Return ``{module_name: stub_text}`` for every module in the IR."""
    return {module.module: render_module(module) for module in ir.modules}


def _constant_symbol(module: str, node: ast.AST,
                     qualname_prefix: str = "") -> StubSymbol | None:
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        name = node.target.id
        return StubSymbol(
            symbol_key=symbol_key(module, qualname_prefix + name, "constant"),
            kind="constant", qualname=qualname_prefix + name,
            annotation=ast.unparse(node.annotation).strip(),
            value=UNSPECIFIED if node.value is None else ast.unparse(node.value).strip(),
        )
    if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(
            node.targets[0], ast.Name):
        name = node.targets[0].id
        return StubSymbol(
            symbol_key=symbol_key(module, qualname_prefix + name, "constant"),
            kind="constant", qualname=qualname_prefix + name,
            value=ast.unparse(node.value).strip(),
        )
    return None


def _function_symbol(module: str, node: ast.FunctionDef | ast.AsyncFunctionDef,
                     qualname_prefix: str = "") -> StubSymbol:
    signature = normalize_signature(node)
    qualname = qualname_prefix + node.name
    type_params = tuple(getattr(item, "name", getattr(item, "id", str(item)))
                        for item in getattr(node, "type_params", ()))
    return StubSymbol(
        symbol_key=symbol_key(module, qualname, "function"),
        kind="function", qualname=qualname,
        async_=signature.async_, type_params=type_params,
        params=signature.params, returns=signature.returns,
        decorators=signature.decorators,
    )


def _parse_body(module: str, body: list[ast.stmt], *,
                class_qualname: str = "") -> tuple[list[StubSymbol],
                                                   list[dict[str, Any]]]:
    symbols: list[StubSymbol] = []
    diagnostics: list[dict[str, Any]] = []
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(_function_symbol(module, node, class_qualname))
        elif isinstance(node, ast.ClassDef):
            bases = []
            for base in node.bases:
                try:
                    bases.append(ast.unparse(base).strip())
                except Exception:  # noqa: BLE001
                    diagnostics.append({"code": "unparsable_base",
                                        "lineno": getattr(node, "lineno", None)})
            decorators = []
            for item in node.decorator_list:
                try:
                    decorators.append(ast.unparse(item).strip())
                except Exception:  # noqa: BLE001
                    diagnostics.append({"code": "unparsable_decorator",
                                        "lineno": getattr(node, "lineno", None)})
            qualname = class_qualname + node.name
            type_params = tuple(
                getattr(item, "name", getattr(item, "id", str(item)))
                for item in getattr(node, "type_params", ()))
            symbols.append(StubSymbol(
                symbol_key=symbol_key(module, qualname, "class"),
                kind="class", qualname=qualname, bases=tuple(bases),
                decorators=tuple(decorators), type_params=type_params,
            ))
            child_symbols, child_diagnostics = _parse_body(
                module, node.body, class_qualname=qualname + ".")
            symbols.extend(child_symbols)
            diagnostics.extend(child_diagnostics)
        elif isinstance(node, ast.AnnAssign) or isinstance(node, ast.Assign):
            constant = _constant_symbol(module, node, class_qualname)
            if constant is not None:
                symbols.append(constant)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and (isinstance(node.value.value, str)
                     or node.value.value is Ellipsis):
            continue  # docstring or ``...`` body
        elif isinstance(node, ast.Pass):
            continue
        else:
            diagnostics.append({
                "code": "unsupported_stub_statement",
                "type": type(node).__name__,
                "lineno": getattr(node, "lineno", None),
            })
    return symbols, diagnostics


def parse_stub(module_name: str, text: str) -> StubModule:
    try:
        tree = parse_python(text, filename=f"<stub:{module_name}>")
    except CogcodeError:
        raise
    symbols, diagnostics = _parse_body(module_name, list(tree.body))
    return StubModule(module=module_name, symbols=tuple(symbols),
                      diagnostics=tuple(diagnostics))
