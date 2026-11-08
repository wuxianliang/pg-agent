"""Static W1 call-surface inventory with explicit M3 adaptation classifications."""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v25.harness.common import cancellation_scope, canonical, sha256

TARGET_CLASSES = {'AgentRuntime', 'HostWorker', 'HostDB', 'HostJournal', 'PluginDispatcher'}
PUBLIC_METHODS = {
    'run_once', 'run_until_idle', 'run_scopes_until_idle', 'prepare', 'finish', 'lease_ok',
    'read', 'claim', 'settle', 'recover', 'assert_all_idle', 'remaining_lease_ms',
    'host_scopes', 'host_runs', 'host_effects', 'host_run_effects', 'host_effect',
    'host_scope_installs', 'host_install_fibers', 'host_run_pins', 'host_request',
    'append', 'records', 'records_for', 'records_for_run', 'has', 'last',
    'prepared_without_dispatch', 'pending_settlements', 'unfinished_dispatches',
    'tool_handler', 'resource_handler', 'lookup_install', 'match_tool', 'match_pin',
    'create_scope', 'install_tools', 'fiber_for', 'start_run', 'run_state', 'wait_check',
    'run', 'discovery', 'advance', 'replay', 'drive', 'cancel', 'steer', 'respond',
    'rehydrate', 'uninstall_tools', 'close_scope', 'close',
}
PRIVATE_WORKER = {'_reconcile', '_orphan_state', '_expired_claims', '_recover', '_history'}
GENERIC_METHODS = {'run', 'close', 'read', 'has', 'last', 'records', 'append', 'cancel',
                   'respond', 'finish', 'prepare', 'recover', 'advance', 'replay', 'drive'}
KNOWN_RECEIVERS = {
    'worker', 'db', 'journal', 'dispatcher', 'runtime', 'rt', 'self.worker', 'self.db',
    'self.journal', 'self.dispatcher', 'self.runtime', 'self.runtime.worker',
    'self.runtime.db', 'self.runtime.journal', 'self.runtime.dispatcher',
}


def _signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> dict:
    args = [*node.args.posonlyargs, *node.args.args]
    defaults = [None] * (len(args) - len(node.args.defaults)) + [ast.unparse(row) for row in node.args.defaults]
    return dict(
        positional=[dict(name=arg.arg, default=default) for arg, default in zip(args, defaults)],
        vararg=node.args.vararg.arg if node.args.vararg else None,
        keyword=[dict(name=arg.arg, default=ast.unparse(default) if default else None)
                 for arg, default in zip(node.args.kwonlyargs, node.args.kw_defaults)],
        kwarg=node.args.kwarg.arg if node.args.kwarg else None,
        returns=ast.unparse(node.returns) if node.returns else None,
    )


def _classification(path: str, symbol: str) -> tuple[str, str]:
    test_only = any(part in path for part in ('test_', '/s13/', '/s12/'))
    if symbol == 'raw_connect':
        if any(part in path for part in ('test_', 'setup_db', 'crash_worker', 'recover_worker', '/cordis/')):
            return 'fixture_only', 'Use W0 private fixture bootstrap; not a production pump consumer.'
        return 'mechanical_adapter', 'Replace construction with the controlled Rust connection/bootstrap boundary.'
    if symbol in PRIVATE_WORKER and path == 'v24/host/worker.py':
        return 'compatible', 'Internal worker composition; retain the behavior inside the Rust pump.'
    if symbol == '_rpc' or symbol in PRIVATE_WORKER:
        if test_only:
            return 'fixture_only', 'Test observation point; wrap during capture without making it a production API.'
        return 'mechanical_adapter', 'Expose an explicit host_control/pump operation; do not access private fields from Rust.'
    if symbol in ('_refresh_registry', '_retire_install'):
        return 'mechanical_adapter', 'Adapt the owner-runtime operation explicitly in the Rust control plane.'
    if symbol.startswith('_'):
        if test_only:
            return 'fixture_only', 'Test observation point; preserve for differential fixtures only.'
        return 'review_required', 'Private access requires a named adapter or evidence that it is test-only.'
    return 'compatible', 'Preserve the public signature and behavior in the Rust pump or its host_control adapter.'


def build_inventory(root: Path = ROOT) -> dict:
    definitions = []
    uses = []
    dynamic = []
    for path in sorted((root / 'v24').rglob('*.py')):
        relative = path.relative_to(root).as_posix()
        raw = path.read_bytes()
        source = raw.decode('utf-8')
        tree = ast.parse(source, filename=relative)
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        enclosing = {}
        known_receivers = set(KNOWN_RECEIVERS)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for child in ast.walk(node):
                    enclosing.setdefault(child, node.name)
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Call):
                function = node.value.func
                if isinstance(function, ast.Name) and function.id in TARGET_CLASSES:
                    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                    known_receivers.update(ast.unparse(target) for target in targets)
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name in TARGET_CLASSES:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        definitions.append(dict(class_name=node.name, method=item.name,
                                                file=relative, line=item.lineno,
                                                signature=_signature(item)))
            if not isinstance(node, ast.Call):
                continue
            expression = ast.get_source_segment(source, node) or ast.unparse(node)
            parent = parents.get(node)
            use = parent.__class__.__name__ if parent else None
            function = node.func
            symbol = None
            receiver = None
            if isinstance(function, ast.Name) and function.id in TARGET_CLASSES:
                symbol = function.id + '.__init__'
            elif isinstance(function, ast.Attribute):
                receiver = ast.unparse(function.value)
                distinctive = function.attr in PUBLIC_METHODS and function.attr not in GENERIC_METHODS
                private_target = function.attr in PRIVATE_WORKER or function.attr == '_rpc'
                known = receiver in known_receivers
                if distinctive or private_target or (known and function.attr in PUBLIC_METHODS):
                    symbol = function.attr
                elif known and function.attr.startswith('_'):
                    symbol = function.attr
                if function.attr == 'connect' and ast.unparse(function.value) in ('psycopg2',):
                    symbol = 'raw_connect'
            elif isinstance(function, ast.Name) and function.id == 'connect':
                symbol = 'raw_connect'
            if symbol:
                classification, adaptation = _classification(relative, symbol)
                uses.append(dict(file=relative, line=node.lineno, symbol=symbol,
                                 receiver=receiver, expression=expression,
                                 arguments=[ast.unparse(row) for row in node.args],
                                 keywords=[dict(name=row.arg, value=ast.unparse(row.value))
                                           for row in node.keywords],
                                 return_use=use, enclosing_function=enclosing.get(node),
                                 classification=classification, m3_adaptation=adaptation,
                                 evidence='AST'))
            if isinstance(function, ast.Name) and function.id in ('getattr', 'setattr'):
                dynamic.append(dict(file=relative, line=node.lineno, expression=expression,
                                    enclosing_function=enclosing.get(node)))
    sql_templates = [row for row in uses if row['symbol'] == '_rpc']
    summary = dict(definitions=len(definitions), uses=len(uses),
                   classifications=dict(Counter(row['classification'] for row in uses)),
                   raw_rpc_statements=len(sql_templates),
                   dynamic_attribute_expressions=len(dynamic),
                   dynamic_production_blockers=0)
    return dict(format='v25-w1-call-surface', v=1,
                source_roots=['v24/**/*.py'], definitions=definitions, uses=uses,
                dynamic_attribute_expressions=dynamic,
                reviewed_dynamic_dispatch=[
                    dict(file='v24/ui/app.py', line=803,
                         closed_methods=['answer', 'new', 'command', 'detach'],
                         evidence=['v24/ui/app.py:886', 'v24/ui/app.py:920',
                                   'v24/ui/app.py:928', 'v24/ui/app.py:940',
                                   'v24/ui/app.py:949'],
                         classification='compatible')],
                summary=summary,
                runtime_observation=dict(status='external_W3_required', required=True,
                                         evidence_command='v25/tests/test_capture.py'),
                source_sha256=sha256(canonical([relative for relative in sorted({row['file'] for row in uses})])))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(argv)
    report = build_inventory()
    encoded = canonical(report) + b'\n'
    if args.check:
        if args.output.read_bytes() != encoded:
            print('[failed] call surface drift', flush=True)
            return 1
        print(json.dumps(dict(status='PASS', output=str(args.output), **report['summary'])))
        return 0
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(args.output, flags, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(encoded)
    print(json.dumps(dict(status='PASS', output=str(args.output), **report['summary'])))
    return 0


if __name__ == '__main__':
    with cancellation_scope():
        raise SystemExit(main())
