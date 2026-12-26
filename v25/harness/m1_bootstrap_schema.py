"""P0 bootstrap and immutable approval serialization reference, never a host.

Secrets are confined to a one-use bootstrap reader. Registry metadata uses
Python canonical; descriptor/schema hex fields contain Python canonical bytes.
Independent PG/raw A sources retain their separate bytes in the PGNUM batch.
This reference does not provide the later B3 type-level P-to-A prohibition.
Original constructors validate entries; this does not replace PGNUM match gates,
attest files, open a DB, instantiate transport, or grant execution capability.
"""
from __future__ import annotations
from dataclasses import dataclass,fields,asdict
import inspect
import json
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,sha256
from v24.host.journal import canonical_json
from v24.host.registry import ApprovedAdapter,ApprovedPlugin,ApprovedTool,ApprovedAdapterRegistry,RegistryError
from v24.host.renderers import RendererRef

MAX_FRAME=16*1024*1024
ENTRY_FIELDS={cls.__name__:tuple(f.name for f in fields(cls) if f.init)
              for cls in (ApprovedAdapter,ApprovedPlugin,ApprovedTool)}


def snapshot_schema():
    from v25.harness.m1_ipc_schema import obj,TEXT,SHA,HEX,INT,nullable
    HEX={**HEX,'pattern':'^(?:[0-9a-f]{2})*$'}
    text={**TEXT,'minLength':1};strings=dict(type='array',items=text)
    # Metadata schemas are closed; serialized JSON source fields deliberately
    # use bytes rather than JSON numbers or a normalized Decimal representation.
    tool=obj(dict(key=text,descriptor_hex=HEX,descriptor_digest=SHA,timeout_ms=INT,
        render=nullable(obj(dict(id=text,version=INT,digest=SHA))),output_schema_hex=nullable(HEX)))
    base=dict(adapter_id=text,language=text,identity=text,version=text,manifest_digest=SHA,
        artifact_digest=SHA,adapter_digest=SHA,argv=strings,cwd=text,environment_allowlist=strings,
        timeout_ms=INT,stdout_limit=INT,stderr_limit=INT)
    legacy=obj(dict(entry_kind={'const':'ApprovedAdapter'},**base,descriptor_digest=SHA,
                    tool_key=text,description=text,parameters_hex=HEX))
    plugin=obj(dict(entry_kind={'const':'ApprovedPlugin'},**base,tools=dict(type='array',items=tool),
                    workspace_root=text,timeout_cap_ms=INT,protocol={'const':2}))
    declaration=obj(dict(adapter={'const':'v25.line-json'},version={'const':1},
        protocol={'const':'v24.line-json.v2'},language={'enum':['python','javascript','typescript','go','rust','swift']},
        artifact_mode={'enum':['script','executable']},bundle_policy={'const':'single-file-v1'},runtime_digest=SHA))
    execution=obj(dict(runtime_digest=SHA,declaration=nullable(declaration)))
    item=obj(dict(entry={'oneOf':[legacy,plugin]},execution=execution))
    return obj(dict(v={'const':1},revision=text,entries=dict(type='array',items=item)))


def bootstrap_schema():
    from v25.harness.m1_ipc_schema import obj,TEXT,SHA,INT,NONNEG,nullable
    text={**TEXT,'minLength':1}
    worker=obj(dict(default_lease_ms={**INT,'default':30000},
        recover_key_prefix={**TEXT,'default':'v24-host-recover'},
        offload_kinds={'oneOf':[{'const':[]},{'const':['model_call']}],'default':['model_call']}),[])
    provider=obj(dict(timeout_s={'type':'number','default':120.0},body_byte_ceiling=nullable(INT)),[])
    # Gate faults are finite transport facts, not arbitrary Python/SQL/argv.
    fake=obj(dict(kind={'enum':['response','known_not_sent','send_uncertain','no_completion','panic']},
        status_code=nullable(INT),body_hex=nullable({'type':'string','pattern':'^(?:[0-9a-fA-F]{2})*$'}),delay_ms=NONNEG))
    return obj(dict(v={'const':1},protocol={'const':'v25.host-control.v1'},control_dsn=text,service_dsn=text,
        journal_path=text,registry=snapshot_schema(),registry_digest=SHA,worker=worker,
        provider=provider,provider_key=nullable(TEXT),fake_script=dict(type='array',items=fake),
        profile=obj(dict(request_cache_entries={'const':4096},request_cache_bytes={'const':64*1024*1024},
                         shutdown_join_grace_ms={'const':5000}))),
        ['v','protocol','control_dsn','service_dsn','journal_path','registry','registry_digest','worker','provider','profile'])


def strict_json(raw):
    if type(raw) is not bytes:raise ContractError('bootstrap_source_bytes_required')
    def pairs(rows):
        result={}
        for key,value in rows:
            if key in result:raise ContractError('bootstrap_duplicate_key')
            result[key]=value
        return result
    def constant(_):raise ContractError('bootstrap_constant')
    try:result=json.loads(raw.decode('utf-8'),object_pairs_hook=pairs,parse_constant=constant)
    except (ValueError,UnicodeError,RecursionError):raise ContractError('bootstrap_json') from None
    import math
    stack=[result]
    while stack:
        value=stack.pop()
        if type(value) is dict:stack.extend(value.keys());stack.extend(value.values())
        elif type(value) is list:stack.extend(value)
        elif type(value) is float and not math.isfinite(value):raise ContractError('bootstrap_nonfinite')
        elif type(value) is str and any(0xd800<=ord(c)<=0xdfff for c in value):raise ContractError('bootstrap_surrogate')
    return result


def _source(value):
    return canonical_json(value).encode().hex()


def serialize_tool(tool):
    if type(tool) is not ApprovedTool:raise ContractError('snapshot_tool_type')
    return dict(key=tool.key,descriptor_hex=_source(tool.descriptor),descriptor_digest=tool.descriptor_digest,
        timeout_ms=tool.timeout_ms,render=None if tool.render is None else asdict(tool.render),
        output_schema_hex=None if tool.output_schema is None else _source(tool.output_schema))


def serialize_entry(entry,*,runtime_digest,declaration=None):
    if type(entry) not in (ApprovedAdapter,ApprovedPlugin):raise ContractError('snapshot_approved_entry_required')
    row={name:getattr(entry,name) for name in ENTRY_FIELDS[type(entry).__name__]}
    for name in ('argv','environment_allowlist'):row[name]=list(row[name])
    if type(entry) is ApprovedAdapter:row['parameters_hex']=_source(row.pop('parameters'))
    else:row['tools']=[serialize_tool(tool) for tool in row['tools']]
    row['entry_kind']=type(entry).__name__
    return dict(entry=row,execution=dict(runtime_digest=runtime_digest,declaration=declaration))


def _canonical_source(encoded):
    raw=bytes.fromhex(encoded);value=strict_json(raw)
    if canonical_json(value).encode()!=raw:raise ContractError('snapshot_source_not_canonical')
    return value


def _decode_tool(row):
    data=dict(row);data['descriptor']=_canonical_source(data.pop('descriptor_hex'))
    raw=data.pop('output_schema_hex');data['output_schema']=None if raw is None else _canonical_source(raw)
    if data['render'] is not None:data['render']=RendererRef(**data['render'])
    return ApprovedTool(**data)


def _decode_entry(row):
    data=dict(row);kind=data.pop('entry_kind')
    data['argv']=tuple(data['argv']);data['environment_allowlist']=tuple(data['environment_allowlist'])
    if kind=='ApprovedAdapter':
        data['parameters']=_canonical_source(data.pop('parameters_hex'))
        return ApprovedAdapter(**data)
    data['tools']=tuple(_decode_tool(tool) for tool in data['tools'])
    return ApprovedPlugin(**data)


@dataclass(frozen=True,repr=False)
class FrozenSnapshot:
    source: bytes
    digest: str
    revision: str
    origin: str
    def __repr__(self):return 'FrozenSnapshot(<immutable approved source>)'
    def copy(self):return strict_json(self.source)
    def validate(self):
        if type(self.source) is not bytes or sha256(self.source)!=self.digest:raise ContractError('snapshot_digest')
        document=strict_json(self.source)
        if type(document) is not dict:raise ContractError('snapshot_document')
        if canonical_json(document).encode()!=self.source:raise ContractError('snapshot_source_not_canonical')
        if document.get('revision')!=self.revision:raise ContractError('snapshot_revision')
        rebuilt=freeze_snapshot(document,self.digest,origin=self.origin)
        if rebuilt.source!=self.source:raise ContractError('snapshot_source_not_canonical')
        return document


def freeze_snapshot(document,digest,*,origin):
    from v25.harness.m1_ipc_schema import validate
    if origin not in ('bootstrap','replace_registry'):raise ContractError('snapshot_source_origin')
    validate(snapshot_schema(),document)
    raw=canonical_json(document).encode()
    if sha256(raw)!=digest:raise ContractError('snapshot_digest')
    entries=[]
    try:
        for item in document['entries']:
            entry=_decode_entry(item['entry']);entries.append(entry)
            if len(entry.argv)!=2 or any(not os.path.isabs(p) or '\0' in p for p in entry.argv):
                raise ContractError('snapshot_argv')
            execution=item['execution'];declaration=execution['declaration']
            if declaration is None:
                # Legacy declarations retain their identity and script default.
                if entry.language!='node':raise ContractError('snapshot_legacy_language')
            else:
                from v24.host.canonical import compact_json
                if sha256(compact_json(declaration))!=entry.adapter_digest:raise ContractError('snapshot_declaration_digest')
                language=declaration['language'];mode='script' if language in ('python','javascript','typescript') else 'executable'
                if declaration['artifact_mode']!=mode or entry.language!=language or declaration['runtime_digest']!=execution['runtime_digest']:
                    raise ContractError('snapshot_execution_binding')
        # Preserve original five-field collision/duplicate semantics.
        ApprovedAdapterRegistry(tuple(entries))
    except (RegistryError,ValueError,TypeError,KeyError,UnicodeError,RecursionError):
        raise ContractError('snapshot_original_constructor') from None
    return FrozenSnapshot(raw,digest,document['revision'],origin)


class SnapshotReference:
    """Single-owner serialized reference; concurrent publication belongs to C4."""
    def __init__(self,snapshot):
        if type(snapshot) is not FrozenSnapshot:raise ContractError('snapshot_source_required')
        snapshot.validate();self.current=snapshot;self.revisions={snapshot.revision:snapshot.source}
    def replace(self,expected_revision,document,digest):
        if expected_revision!=self.current.revision:raise ContractError('snapshot_expected_revision')
        replacement=freeze_snapshot(document,digest,origin='replace_registry')
        if replacement.revision in self.revisions:raise ContractError('snapshot_revision_reuse')
        self.revisions[replacement.revision]=replacement.source
        self.current=replacement
        return replacement


class SecretValue:
    __slots__=('_value',)
    def __init__(self,value):self._value=value
    def __repr__(self):return '<secret>'
    def __str__(self):return '<secret>'
    def reveal_for_bootstrap_only(self):return self._value


@dataclass(frozen=True,repr=False)
class BootstrapReference:
    control_dsn: SecretValue
    service_dsn: SecretValue
    provider_key: SecretValue
    registry: FrozenSnapshot
    metadata: bytes
    def __repr__(self):return 'BootstrapReference(<private bootstrap>)'


def parse_bootstrap(raw,*,build_feature):
    from v25.harness.m1_ipc_schema import validate
    document=strict_json(raw);validate(bootstrap_schema(),document)
    if build_feature not in ('gate-fake','live-http'):raise ContractError('bootstrap_feature')
    if not os.path.isabs(document['journal_path']) or '\0' in document['journal_path']:raise ContractError('bootstrap_journal_path')
    if build_feature!='gate-fake' and 'fake_script' in document:raise ContractError('bootstrap_fake_forbidden')
    if build_feature=='live-http' and not document.get('provider_key'):raise ContractError('credentials_absent')
    timeout=document['provider'].get('timeout_s',120.0)
    from v24.host.deepseek import DeepSeekAdapter
    try:DeepSeekAdapter.lease_ms(timeout)
    except ValueError:raise ContractError('bootstrap_timeout') from None
    snapshot=freeze_snapshot(document['registry'],document['registry_digest'],origin='bootstrap')
    safe={k:v for k,v in document.items() if k not in ('control_dsn','service_dsn','provider_key')}
    # Inspect strings before encoding, including keys and embedded hex JSON.
    secrets=[s for s in (document['control_dsn'],document['service_dsn'],document.get('provider_key')) if s]
    stack=[safe]
    while stack:
        value=stack.pop()
        if type(value) is dict:
            stack.extend(value.keys());stack.extend(value.values())
            for key,encoded in value.items():
                if key.endswith('_hex') and type(encoded) is str:
                    try:decoded=bytes.fromhex(encoded)
                    except ValueError:continue
                    if any(s.encode() in decoded for s in secrets):raise ContractError('bootstrap_secret_boundary')
                    try:stack.append(strict_json(decoded))
                    except ContractError:pass
        elif type(value) is list:stack.extend(value)
        elif type(value) is str:
            if any(s in value or s.encode().hex() in value.lower() for s in secrets):raise ContractError('bootstrap_secret_boundary')
    safe_bytes=canonical_json(safe).encode()
    # This reference never constructs a sender, including live-http validation.
    return BootstrapReference(SecretValue(document['control_dsn']),SecretValue(document['service_dsn']),
        SecretValue(document.get('provider_key')),snapshot,safe_bytes)


class BootstrapPipe:
    """Owns a single inherited fd. Always closes it, including parse failures."""
    def __init__(self,fd):self.fd=fd;self.used=False
    def read_once(self,*,build_feature):
        if self.used:raise ContractError('bootstrap_already_consumed')
        self.used=True
        try:
            data=bytearray()
            while len(data)<=MAX_FRAME:
                chunk=os.read(self.fd,min(65536,MAX_FRAME+1-len(data)))
                if not chunk:break
                data.extend(chunk)
            if not data or len(data)>MAX_FRAME:raise ContractError('bootstrap_size')
            return parse_bootstrap(bytes(data),build_feature=build_feature)
        except ContractError:raise
        except OSError:raise ContractError('bootstrap_pipe') from None
        finally:
            primary=sys.exc_info()[0]
            try:os.close(self.fd)
            except OSError:
                # Preserve the primary read/parse classification (e.g. EBADF).
                if primary is None:raise ContractError('bootstrap_pipe') from None


def matrix_sources(candidates):
    """Capture per-case approved snapshots before the target fixture exists.

    Constructor-negative inputs remain explicitly rejected proposals; they never
    acquire a snapshot or move their original rejection stage earlier.
    """
    from dataclasses import replace
    from v25.harness.m1_preflight import _adapter
    rows=[]
    for candidate in candidates:
        descriptor=strict_json(bytes.fromhex(candidate['A_hex']))
        try:
            entry=replace(_adapter(descriptor,ROOT,candidate['D']),**candidate['I'])
        except RegistryError as exc:
            from v25.harness.m1_pgnum_gate import construction_code
            if construction_code(exc)!='constructor_descriptor_digest_mismatch':
                raise ContractError('snapshot_matrix_constructor') from None
            rows.append(dict(id=candidate['id'],source_capture_id=candidate['source_capture_id'],
                constructor_status='rejected',stage='ApprovedAdapter',snapshot=None,digest=None))
            continue
        document=dict(v=1,revision=candidate['id'],entries=[serialize_entry(entry,runtime_digest='4'*64)])
        digest=sha256(canonical_json(document).encode())
        captured=freeze_snapshot(document,digest,origin='bootstrap')
        rows.append(dict(id=candidate['id'],source_capture_id=candidate['source_capture_id'],
            constructor_status='accepted',stage='ApprovedAdapter',snapshot=captured.copy(),digest=digest))
    return dict(format='v25-m1-p0-approved-snapshot-sources',v=1,cases=rows,
        scope='independent reference fixture inputs; nonexecuting synthetic runtime identity',milestone_acceptance=False)


def validate_matrix_sources(source,candidates):
    # Recompute from the independently frozen reference batch, never target P.
    if canonical_json(source)!=canonical_json(matrix_sources(candidates)):
        raise ContractError('snapshot_matrix_source_binding')
    return len(source['cases'])


def schema_document():
    from v24.host.worker import HostWorker
    from v24.host.deepseek import DeepSeekAdapter
    worker=inspect.signature(HostWorker.__init__).parameters
    provider=inspect.signature(DeepSeekAdapter.__init__).parameters
    schema=bootstrap_schema()
    for name in ('default_lease_ms','recover_key_prefix','offload_kinds'):
        default=worker[name].default
        if isinstance(default,tuple):default=list(default)
        if schema['properties']['worker']['properties'][name]['default']!=default:raise ContractError('bootstrap_worker_default')
    for name in ('timeout_s','body_byte_ceiling'):
        if schema['properties']['provider']['properties'][name].get('default')!=provider[name].default:
            raise ContractError('bootstrap_provider_default')
    return dict(format='v25-m1-p0-bootstrap-snapshot-schema',v=1,bootstrap=schema,snapshot=snapshot_schema(),
        original_constructor_fields={k:list(v) for k,v in ENTRY_FIELDS.items()},
        semantics='reference serialization only; product bootstrap/registry/secret/fd verification remains C4/B3',
        milestone_acceptance=False)
