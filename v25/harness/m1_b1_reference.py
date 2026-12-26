"""Owned B1 byte observation child. Uses unchanged Python implementations only.

No fallback is used by Rust. This process emits comparison evidence and never
changes interpreter limits, module globals, old expected files or registry state.
"""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from v24.host import canonical as C, descriptor as D, tool_schema as S
from v24.host import renderers as R, tool_results as T, tool_pages as P
from v25.harness.common import sha256
from v25.harness.m1_b1_contracts import strict_json
from v25.harness.m1_a1_identity import require


class DirectDictSubclass(dict):
    """Exact:false recipes are Python dict subclasses, never upgraded dicts."""


def decode(spec):
    kind = spec['kind']
    if kind in ('python_bytes', 'j_bytes'):
        if kind == 'python_bytes':
            profile = spec['int_max_str_digits']
            require(type(profile) is int and profile in (0, 4300), 'b1_reference_integer_profile')
        raw = bytes.fromhex(spec['raw_hex'])
        if kind == 'python_bytes':
            actual = sys.get_int_max_str_digits()
            # Mixed requests use child0 only when each declared4300 raw input
            # proves the same json.loads semantics without changing any limits.
            require(actual == profile or (actual == 0 and profile == 4300 and len(raw) <= 4300),
                'b1_reference_integer_profile')
        return json.loads(raw) if kind == 'python_bytes' else C.strict_loads(raw)
    require(kind == 'direct', 'b1_reference_recipe_kind')
    nodes = spec['nodes']
    values = [None] * len(nodes)
    for i, node in enumerate(nodes):
        kind = node['type']
        if kind == 'list': values[i] = []
        elif kind == 'dict':
            require(type(node.get('exact')) is bool, 'b1_reference_exact_flag')
            values[i] = {} if node['exact'] else DirectDictSubclass()
        elif kind == 'null': values[i] = None
        elif kind == 'bool': values[i] = node['value']
        elif kind == 'text': values[i] = ''.join(map(chr, node['points']))
        elif kind == 'number': values[i] = json.loads(node['token'])
        elif kind == 'opaque': values[i] = object()
        elif kind != 'tuple': raise ValueError('b1_reference_node')
    # Tuples in frozen recipes may contain containers but not unresolved tuples.
    pending = {i for i, n in enumerate(nodes) if n['type'] == 'tuple'}
    while pending:
        ready = [i for i in pending if not any(j in pending for j in nodes[i]['items'])]
        require(bool(ready), 'b1_reference_tuple_cycle')
        for i in ready:
            values[i] = tuple(values[j] for j in nodes[i]['items']); pending.remove(i)
    for i, node in enumerate(nodes):
        if node['type'] == 'list': values[i].extend(values[j] for j in node['items'])
        elif node['type'] == 'dict':
            for item in node['members']:
                key = None if item['key'] is None else ''.join(map(chr, item['key']))
                values[i][key] = values[item['node']]
    return values[spec['root']]


def failure_stage(op, cls, reason):
    if op == 'descriptor.helper' and cls in ('UnicodeEncodeError', 'ValueError', 'TypeError'):
        return 'H.encode'
    fixed = {'DescriptorError': 'descriptor', 'ToolPageError': 'page', 'ToolResultError': 'results',
             'RendererError': 'renderer', 'CanonicalError': 'J', 'InstanceError': 'schema.instance',
             'AttributeError': 'schema.instance.sort'}
    if cls in fixed: return fixed[cls]
    if cls == 'SchemaError': return 'schema.enum' if reason == 'duplicate_enum' else 'schema.approval'
    if cls == 'TypeError' and op == 'results.classify': return 'results.classify'
    if cls == 'ValueError' and op.startswith('schema.'): return 'schema.kind'
    if cls == 'UnicodeEncodeError': return 'page.read.line_utf8' if op == 'page.validate' else 'schema.instance.sort'
    # Resource output is explicitly diagnostic and cannot satisfy compare_one.
    if cls in ('RecursionError', 'MemoryError'): return 'reference.resource'
    raise ValueError('b1_reference_unmapped_exception')


def execute(request):
    op, spec = request['op'], request['input']
    def value(key): return decode(spec[key])
    def encoded(v): return {'j_hex': C.compact_json(v).hex()}
    def ref(): return R.RendererRef(**spec['ref'])
    if op == 'descriptor.parse': return encoded(D.parse_descriptor(bytes.fromhex(spec['raw_hex'])))
    if op == 'descriptor.helper':
        raw = C.pg_jsonb_text(value('document')).encode('utf-8')
        return dict(helper_hex=raw.hex(), helper_size=len(raw), helper_sha256=sha256(raw))
    if op == 'descriptor.validate':
        document = value('document'); provide = spec.get('provide_key')
        if isinstance(provide, dict): provide = decode(provide)
        registry = R.RENDERERS
        if 'registry_digest' in spec:
            entry = R.RENDERERS.by_id('v24.fs.read.text', 1)
            registry = R.RendererRegistry((R.Renderer(R.RendererRef(entry.ref.id, entry.ref.version, spec['registry_digest']), entry.projection, entry.fn),))
        D.validate_descriptor(document, provide_key=provide, render_registry=registry)
        raw = C.pg_jsonb_text(document).encode('utf-8')
        return dict(j_hex=C.compact_json(document).hex(), helper_hex=raw.hex(), helper_bytes=len(raw), helper_sha256=sha256(raw), container_depth=D.descriptor_depth(document))
    if op.startswith('schema.'):
        schema = value('schema'); kind = spec['kind']
        if op == 'schema.approve': S.assert_supported(schema, kind=kind)
        elif op in ('schema.compile', 'schema.instance'):
            compiled = S.compile_schema(schema, kind=kind)
            if op == 'schema.instance': compiled(value('instance'))
        elif op != 'schema.metrics': raise ValueError('b1_reference_schema_op')
        return dict(metrics=S.schema_metrics(schema))
    if op == 'view.safe_int':
        v = value('value')
        return dict(safe=v if type(v) is int and -9007199254740991 <= v <= 9007199254740991 else None)
    if op == 'renderer.fault':
        cls = {'RecursionError': RecursionError, 'MemoryError': MemoryError, 'RendererError': R.RendererError}.get(spec['class'], RuntimeError)
        def injected(_args, _value): raise cls('invalid_tool_content')
        reference = R.RendererRef('v24.fs.test.text', 1, '1' * 64)
        R.RendererRegistry((R.Renderer(reference, 1, injected),)).render(reference, None, None)
        return {}
    if op in ('renderer.render', 'renderer.validate_result'):
        content, meta = R.RENDERERS.render(ref(), value('args'), value('value')) if op == 'renderer.render' else R._validate_result(value('result'))
        return dict(content_hex=C.compact_json(content).hex(), meta_hex=C.compact_json(meta).hex())
    if op == 'renderer.digest':
        cases = [decode(c) for c in spec['cases']]
        return dict(golden_digest=R.golden_digest(cases), render_digest=R.render_digest(spec['id'], spec['version'], spec['projection'], cases))
    if op in ('page.validate', 'page.validate_non_renderer'):
        reference = value('non_renderer') if op.endswith('non_renderer') else ref()
        P.validate_page(reference, value('args'), value('value')); return {}
    assertions = {'results.success': T.assert_success_output, 'results.failure': T.assert_failure_output,
                  'results.unknown': T.assert_unknown_output, 'results.usage': T.assert_usage, 'results.builtin_meta': T.assert_builtin_meta}
    if op in assertions: assertions[op](value('value')); return {}
    if op == 'results.build_success': return encoded(T.success_output(value('value'), value('content'), value('meta') if 'meta' in spec else None))
    if op == 'results.build_failure': return encoded(T.failure_output(value('code'), value('message'), value('content'), value('meta') if 'meta' in spec else None))
    if op == 'results.build_unknown': return encoded(T.unknown_output(value('code'), value('message')))
    if op == 'results.dispatch': T.ToolDispatchResult(value('class'), value('result'), value('model_text')); return {}
    if op == 'results.join': return dict(text_points=list(map(ord, T.join_content(value('content')))))
    if op == 'results.frame': return dict(frame=T.frame_bytes(value('value')))
    if op == 'results.measure': return T.measure(value('args'), value('value'), value('content'), value('meta') if 'meta' in spec else None)
    if op == 'results.classify': return dict(classification=T.classify_frame(value('total')))
    raise ValueError('b1_reference_operation')


def response(request):
    try:
        return dict(case_id=request['case_id'], ok=True, data=execute(request))
    except Exception as error:
        cls = type(error).__name__
        reason = getattr(error, 'reason', None) if isinstance(error, (
            C.CanonicalError, D.DescriptorError, S.SchemaError, S.InstanceError,
            R.RendererError, T.ToolResultError, P.ToolPageError)) else None
        # Public InstanceError stores path as a str; raw traceback/cause are not reasons.
        path = getattr(error, 'path', None)
        return {
            'case_id': request['case_id'], 'ok': False, 'failure': {
                'class': cls, 'reason': reason, 'stage': failure_stage(request['op'], cls, reason),
                'path_points': list(map(ord, path)) if path is not None else None, 'rule': getattr(error, 'rule', None)}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requests-file', required=True, type=Path)
    parser.add_argument('--responses-file', required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    require(sys.getrecursionlimit() == 1000 and sys.gettrace() is None and sys.getprofile() is None, 'b1_reference_original_profile')
    require(not args.requests_file.is_symlink() and not args.responses_file.exists(), 'b1_reference_file_state')
    from v25.harness.common import private_file_excl
    # The owner bounds lifetime/output and denies network. This child never
    # raises interpreter limits to convert an original resource failure to PASS.
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(args.responses_file, flags, 0o600)
    with args.requests_file.open('rb') as source, os.fdopen(fd, 'wb') as sink:
        os.fchmod(sink.fileno(), 0o600)
        total = 0
        while True:
            line = source.readline(16 * 1024 * 1024 + 1)
            if not line:
                break
            require(len(line) <= 16 * 1024 * 1024 and line.endswith(b'\n'), 'b1_reference_frame_budget')
            raw = json.dumps(response(strict_json(line)), ensure_ascii=True, separators=(',', ':')).encode() + b'\n'
            total += len(raw)
            require(len(raw) <= 16 * 1024 * 1024 and total <= 512 * 1024 * 1024, 'b1_reference_output_budget')
            sink.write(raw)
        sink.flush()
        os.fsync(sink.fileno())


if __name__ == '__main__':
    main()
