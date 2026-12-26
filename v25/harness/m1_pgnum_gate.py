"""P0 reference compatibility gate; no product registry/IPC/runner is enabled.

Approval sources are frozen before the target fixture exists. Raw target pin
snapshots have a distinct type and cannot be supplied to the approval factory.
"""
from __future__ import annotations
import argparse
from contextlib import closing
from dataclasses import dataclass, replace
import json
from pathlib import Path
import sys
import tempfile
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v25.harness.common import EvidenceStore, canonical, cancellation_scope, sha256, ContractError, private_file_excl
from v25.harness.fixture import PrivateFixture
from v25.harness.m1_pgnum_probe import (ProbeClient, build_probe, files_identity, require, PROBE, SOURCES)
from v25.harness.m1_pgnum_reference import exact_text, descriptor_span
from v25.harness.m1_preflight import _adapter, _legacy_descriptor
from v24.host.canonical import descriptor_digest, pg_jsonb_text
from v24.host.journal import canonical_json
from v24.host.registry import ApprovedAdapterRegistry, ApprovedTool, AdapterNotFound, RegistryError

TOKENS=('1','1.0','-0.0','1e-5','1e16','1.25','1.2300','0.123456789012345678901234567890')
FIELDS=('identity','version','manifest_digest','artifact_digest','adapter_digest')
INPUTS=('v25/harness/m1_pgnum_gate.py','v25/harness/m1_pgnum_reference.py',
 'v25/harness/m1_pgnum_probe.py','v24/host/registry.py','v24/host/canonical.py',
 'v25/harness/m1_preflight.py','v25/harness/common.py','v25/harness/fixture.py',
 'v25/harness/network_guard.py','v25/harness/m1_ipc_schema.py','v25/tests/test_m1_pgnum_gate.py',
 'v25/harness/m1_p0_schemas.py','v25/harness/m1_p0_supplements.py','v25/harness/m1_p0_index.py',
 'v25/harness/m1_p0_contracts.py','v25/harness/m1_bootstrap_schema.py','v25/harness/m1_reference_capabilities.py','v25/harness/m1_reference_os.py',
 'v25/tests/test_m1_bootstrap_schema.py','v25/tests/test_m1_codec_isolation.py',
 'v25/tests/test_m1_p0_contracts.py','v25/tests/test_m1_reference_capabilities.py','v25/tests/fixtures/m1_p0_case_ids.json',
 'docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md',
 'docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md',
 'docs/reviews/v25-m1-v5-count-adjudication-2026-11-09.md')+tuple(PROBE+'/'+p for p in SOURCES)

@dataclass(frozen=True)
class ReferenceApprovalBatch:
    capture_id: str
    source_bytes: bytes
    digest: str
    revision: str
    fixture_identity: str

@dataclass(frozen=True)
class ReferenceCapture:
    fixture: PrivateFixture
    capture_id: str
    frozen_candidates: bytes
    fixture_identity: str

@dataclass(frozen=True)
class FrozenApproval:
    batch: ReferenceApprovalBatch
    index: int

@dataclass(frozen=True)
class RawPin:
    capture_id: str
    wire: bytes
    descriptor: bytes
    semantic_bytes: bytes
    digest: str
    descriptor_span: tuple[int,int]


def reference_capture(fixture,capture_id,candidates):
    require(type(fixture) is PrivateFixture and fixture.state=='ACTIVE','approval_source_unproven')
    identity=sha256(str(fixture.directory).encode())
    require(capture_id=='reference-'+identity and type(candidates) is tuple and
            all(type(row) is dict and row['source_capture_id']==capture_id for row in candidates),'approval_source_unproven')
    return ReferenceCapture(fixture,capture_id,canonical(list(candidates)),identity)


def freeze_approvals(capture):
    # Only an active reference capture frozen before cleanup can reach this
    # factory. Target pin/dict input cannot be re-labelled into an approval.
    require(type(capture) is ReferenceCapture,'approval_source_unproven')
    fixture=capture.fixture
    require(fixture.state=='CLOSED' and not fixture.cleanup_failed and not fixture.directory.exists() and
            capture.fixture_identity==sha256(str(fixture.directory).encode()),'approval_source_unproven')
    raw=capture.frozen_candidates;digest=sha256(raw)
    batch=ReferenceApprovalBatch(capture.capture_id,raw,digest,'reference:'+digest,capture.fixture_identity)
    return batch,tuple(FrozenApproval(batch,i) for i in range(len(json.loads(raw))))


def batch_document(batch):
    return dict(capture_id=batch.capture_id,source_hex=batch.source_bytes.hex(),digest=batch.digest,
                revision=batch.revision,fixture_identity=batch.fixture_identity,reference_fixture_closed=True)


def load_approvals(path):
    # The validator consumes an independently frozen source file; never grants
    # authority by constructing a batch from the document under validation.
    source=json.loads(path.read_bytes());raw=bytes.fromhex(source['source_hex']);digest=sha256(raw)
    require(source['digest']==digest and source['revision']=='reference:'+digest and
            source['capture_id']=='reference-'+source['fixture_identity'] and
            source['reference_fixture_closed'] is True,'approval_revision_integrity')
    batch=ReferenceApprovalBatch(source['capture_id'],raw,digest,source['revision'],source['fixture_identity'])
    return batch,tuple(FrozenApproval(batch,i) for i in range(len(json.loads(raw))))


def approval_document(approval, target_capture):
    require(type(approval) is FrozenApproval and type(approval.batch) is ReferenceApprovalBatch,'approval_source_unproven')
    batch=approval.batch
    require(batch.capture_id=='reference-'+batch.fixture_identity and target_capture.startswith('target-') and
            target_capture!='target-'+batch.fixture_identity,
            'approval_source_unproven')
    require(sha256(batch.source_bytes)==batch.digest and batch.revision=='reference:'+batch.digest,
            'approval_revision_integrity')
    rows=json.loads(batch.source_bytes)
    require(type(approval.index) is int and 0<=approval.index<len(rows),'approval_index')
    return rows[approval.index]


def construction_code(exc):
    # Stable closed classes, not arbitrary exception text.
    if str(exc)=='descriptor_digest does not match the approved descriptor':
        return 'constructor_descriptor_digest_mismatch'
    raise ContractError('unexpected_constructor_rejection') from None


def old_chain(document, pin, install, directory, method):
    descriptor=json.loads(bytes.fromhex(document['A_hex']))
    digest=document['D']
    try:
        entry=replace(_adapter(descriptor,directory,digest),
            **{name:document['I'][name] for name in FIELDS})
    except RegistryError as exc:
        return dict(status='rejected',stage='ApprovedAdapter',reason=construction_code(exc))
    registry=ApprovedAdapterRegistry((entry,))
    try:
        if method=='match_pin': registry.match_pin(install,pin)
        else: registry.match_tool(install,pin,'p0.probe')
    except AdapterNotFound as exc:
        return dict(status='rejected',stage=method,reason=exc.reason)
    return dict(status='accepted',stage=method,reason=None)


def validate_approval(approval, pin, install, directory, method):
    require(type(pin) is RawPin,'pin_exact_source_missing')
    document=approval_document(approval,pin.capture_id)
    require(pin.wire[:1]==b'\x01','pin_exact_source_missing')
    envelope=json.loads(pin.wire[1:]);items=envelope.get('items',[])
    require(len(items)==1,'pin_exact_source_binding')
    semantic=json.loads(pin.semantic_bytes)
    current={'key':items[0].get('key'),'descriptor':semantic,'descriptor_digest':pin.digest}
    # Preserve the original constructor/matching stage and reason before the
    # additional provenance predicate; never move an old rejection earlier.
    old=old_chain(document,current,install,directory,method)
    if old['status']=='rejected': return old
    # Match the original lookup: identity/version exact; digest strings lower.
    key=lambda row:tuple(row[k] if k in ('identity','version') else str(row[k]).lower() for k in FIELDS)
    require(key(install)==key(document['I']),'install_identity_mismatch')
    a=bytes.fromhex(document['A_hex']);descriptor=json.loads(a)
    h=pg_jsonb_text(descriptor).encode();n=exact_text(a);p=pin.descriptor
    # The pin's parsed descriptor must be bound to that very response, not an
    # independently reconstructed document with an asserted hash.
    require(canonical_json(items[0]['descriptor']).encode()==pin.semantic_bytes and
            items[0]['descriptor_digest']==pin.digest,'pin_exact_source_binding')
    require(exact_text(pin.wire[1:])==pin.wire[1:],'pin_wire_not_pg_text')
    # Span extraction is recorded by the raw driver and compared to independent
    # descriptor::text when RawPin is formed by capture_pin below.
    start,end=pin.descriptor_span
    require((start,end)==descriptor_span(pin.wire) and 0<start<end<=len(pin.wire) and
            pin.wire[start:end]==p,'pin_exact_source_binding')
    require(h==n==p,'pg_identity_incompatible')
    require(document['D']==sha256(h)==sha256(n)==sha256(p)==pin.digest,'pin_digest_integrity_error')
    return old


def capture_pin(probe, row, capture_id):
    response=probe.call(dict(op='read',run=row['run']))
    raw=bytes.fromhex(response['wire_hex']);start,end=response['descriptor_span']
    p=bytes.fromhex(response['descriptor_hex'])
    require(raw[:1]==b'\x01' and raw[start:end]==p==bytes.fromhex(row['P_hex']),'matrix_raw_source')
    envelope=json.loads(raw[1:]);pin=envelope['items'][0]
    require(pin['descriptor_digest']==sha256(p),'matrix_pin_digest')
    return RawPin(capture_id,raw,p,canonical_json(pin['descriptor']).encode(),pin['descriptor_digest'],(start,end))


def setup_installs(fixture, manifests=None):
    import psycopg2
    from v24.b0.test_multi_provides import _new_root,_activate,_start
    from v24.host.db import HostDB,error_code
    config={role:fixture.db.role_dsn(role) for role in ('admin','owner','service')}
    rows=[]
    with closing(psycopg2.connect(config['admin'])) as admin, closing(psycopg2.connect(config['owner'])) as owner, \
         HostDB(config['admin'],config['service']) as host:
        for index,token in enumerate(TOKENS):
            if manifests is None:
                realm='p0-matrix-'+uuid4().hex
                # Actual manifest source tokens retain decimal scale/precision;
                # the independent original Python approval decodes these bytes
                # under its historical rules, without rewriting the manifest.
                marker='__p0_numeric_source__'
                descriptor=_legacy_descriptor(marker)
                manifest=canonical(dict(identity='p0.synthetic',version='1',requires=[],
                    provides=[dict(realm=realm,key='p0.probe',descriptor=descriptor)],adapter_digest='\\x'+'3'*64))
                require(manifest.count(canonical(marker))==2,'matrix_source_marker')
                manifest=manifest.replace(canonical(marker),token.encode())
            else:
                manifest=bytes.fromhex(manifests[index]);realm=json.loads(manifest)['provides'][0]['realm']
            scope=_new_root(admin,realm,'p0-matrix-root-'+uuid4().hex)
            with admin.cursor() as cur:
                cur.execute('SELECT v24.install(%s,NULL,%s,%s,%s)',
                    (scope,manifest,bytes.fromhex('2'*64),'p0-matrix-install-'+uuid4().hex))
                installed=cur.fetchone()[0]
            admin.commit()
            require(error_code(installed) is None and installed['disposition']=='committed','matrix_install')
            install_id=installed['emitted'][0];fiber,_=_activate(admin,owner,host,install_id)
            started=_start(admin,scope,fiber,'p0-matrix-start-'+uuid4().hex,('p0.probe',))
            require(error_code(started) is None and started['disposition']=='committed','matrix_start')
            run=started['emitted'][0];pin=host.host_run_pins(run)['items'][0]
            install=next(r for r in host.host_scope_installs(scope)['items'] if r['install_id']==install_id)
            identity={k:install[k] for k in FIELDS}
            require(identity==dict(identity='p0.synthetic',version='1',manifest_digest=sha256(manifest),
                                   artifact_digest='2'*64,adapter_digest='3'*64),'matrix_install_reader_identity')
            with owner.cursor() as cur:
                cur.execute('SELECT descriptor::text FROM v24.slots WHERE slot_id=%s',(pin['slot_id'],))
                p=cur.fetchone()[0].encode()
            owner.rollback()
            rows.append(dict(token=token,run=run,manifest_hex=manifest.hex(),I=identity,P_hex=p.hex(),
                             D_pin=pin['descriptor_digest']))
        host.assert_all_idle()
    return config,rows


def probe_for(fixture,binary,config):
    from psycopg2.extensions import parse_dsn
    params=parse_dsn(fixture.db.admin_dsn)
    socket=Path(params['host'])/('.s.PGSQL.'+params.get('port','5432'))
    return ProbeClient(binary,config,socket)


from v25.harness.m1_reference_capabilities import SqlWitness,audited_reference,python_observation


@audited_reference
def matrix_run(store,*,replay=False):
    before=files_identity(ROOT,INPUTS)
    with tempfile.TemporaryDirectory(prefix='v25-p0-matrix-') as temp:
        scratch=Path(temp).resolve();scratch.chmod(0o700)
        binary,build=build_probe(store,scratch)
        candidates=[];capabilities=[]
        corpus_path=ROOT/'v25/vectors/v6/registry/pg_numeric_identity.json'
        frozen=json.loads(corpus_path.read_bytes()) if replay else None
        with PrivateFixture() as fixture:
            reference_id='reference-'+sha256(str(fixture.directory).encode())
            config,reference=setup_installs(fixture,None if frozen is None else frozen['manifest_sources'])
            sql_witness=SqlWitness(fixture,store,'reference')
            with probe_for(fixture,binary,config) as probe:
                canary=probe.capability_canary()
                for index,row in enumerate(reference):
                    raw=capture_pin(probe,row,reference_id)
                    original=json.loads(bytes.fromhex(row['manifest_hex']))['provides'][0]['descriptor']
                    for origin,a in [('O',canonical_json(original).encode()),('R',raw.semantic_bytes)]:
                        h=pg_jsonb_text(json.loads(a)).encode()
                        for digest_kind,d in [('H',sha256(h)),('P',row['D_pin'])]:
                            candidates.append(dict(id=f'APPROVAL-{index:02}-{origin}-{digest_kind}',token=row['token'],
                                origin=origin,digest_kind=digest_kind,A_hex=a.hex(),D=d,I=row['I'],
                                reference_wire_hex=raw.wire.hex(),reference_descriptor_hex=raw.descriptor.hex(),
                                source_capture_id=reference_id))
            capabilities.append(dict(sql=sql_witness.finish(probe.tag,mode='reader',expected_queries=len(TOKENS)),
                process=probe.measurement,canary=canary))
            captured=reference_capture(fixture,reference_id,tuple(candidates))
            from v25.harness.m1_bootstrap_schema import matrix_sources
            bootstrap_sources=matrix_sources(tuple(candidates))
        # The reference server is gone. Snapshot bytes/revision are frozen and
        # persisted before any target PGDATA/server/pin exists.
        batch,approvals=freeze_approvals(captured)
        source_artifact=store.write('approval-source.json',batch_document(batch))
        source_target=ROOT/'v25/vectors/v6/registry/approval_source.json'
        source_target.parent.mkdir(parents=True,exist_ok=True)
        if not replay:private_file_excl(source_target,canonical(batch_document(batch))+b'\n')
        bootstrap_artifact=store.write('bootstrap-approval-source.json',bootstrap_sources)
        bootstrap_target=ROOT/'v25/vectors/v6/registry/bootstrap_approval_source.json'
        if not replay:private_file_excl(bootstrap_target,canonical(bootstrap_sources)+b'\n')
        rows=[]
        with PrivateFixture() as fixture:
            target_capture='target-'+sha256(str(fixture.directory).encode())
            require(target_capture!='target-'+batch.fixture_identity,'approval_source_unproven')
            config,target=setup_installs(fixture,[r['manifest_hex'] for r in reference])
            sql_witness=SqlWitness(fixture,store,'target')
            with probe_for(fixture,binary,config) as probe:
                canary=probe.capability_canary()
                pins=[capture_pin(probe,row,target_capture) for row in target]
                for i,approval in enumerate(approvals):
                    candidate=approval_document(approval,target_capture);index=i//4;pin=pins[index]
                    require(target[index]['I']==reference[index]['I'],'matrix_identity_continuity')
                    current=dict(key='p0.probe',descriptor=json.loads(pin.semantic_bytes),descriptor_digest=pin.digest)
                    methods={}
                    for method in ('match_pin','match_tool'):
                        old=old_chain(candidate,current,target[index]['I'],scratch,method)
                        new=validate_approval(approval,pin,target[index]['I'],scratch,method)
                        require(new==old,'matrix_bidirectional_compatibility')
                        methods[method]=dict(old=old,reference=new)
                    try:
                        ApprovedTool(key='p0.probe',descriptor=json.loads(bytes.fromhex(candidate['A_hex'])),
                            descriptor_digest=candidate['D'],timeout_ms=5000,render=None,output_schema=None)
                        tool=dict(status='accepted',stage='ApprovedTool',reason=None,
                                  match_applicability='not_applicable_v1_tool_is_not_registry_entry')
                    except RegistryError as exc:
                        tool=dict(status='rejected',stage='ApprovedTool',reason=construction_code(exc),
                                  match_applicability='not_applicable_v1_tool_is_not_registry_entry')
                    a=bytes.fromhex(candidate['A_hex']);h=pg_jsonb_text(json.loads(a)).encode();n=exact_text(a)
                    rows.append(dict(**candidate,kind='approval_matrix',family='APPROVAL-MATRIX',
                        codec='python_legacy_and_pg_exact',entry='ApprovedAdapter/match_pin/match_tool;ApprovedTool/v1_constructor',
                        revision=batch.revision,source_digest=batch.digest,reference_fixture_closed_before_target=True,
                        target_capture_id=target_capture,H_hex=h.hex(),N_hex=n.hex(),P_hex=pin.descriptor.hex(),
                        target_wire_hex=pin.wire.hex(),target_semantic_hex=pin.semantic_bytes.hex(),
                        target_descriptor_span=list(pin.descriptor_span),
                        pin_digest=pin.digest,I_reader=target[index]['I'],methods=methods,tool_constructor=tool))
                negatives=negative_sources(approvals[0],pins[0],target[0]['I'],scratch)
            capabilities.append(dict(sql=sql_witness.finish(probe.tag,mode='reader',expected_queries=len(TOKENS)),
                process=probe.measurement,canary=canary))
        for method in ('match_pin','match_tool'):
            primary=rows[:24]
            accepted=[r['id'] for r in primary if r['methods'][method]['old']['status']=='accepted']
            require(len(accepted)==16,'matrix_24_acceptance_count')
            for r in primary:
                expected=(r['token'] in ('1','1.0','1.25') or
                         r['token'] in ('-0.0','1e16') and r['origin']=='R')
                require((r['methods'][method]['old']['status']=='accepted')==expected,'matrix_24_exact_cells')
        after=files_identity(ROOT,INPUTS);require(before==after,'matrix_source_drift')
        report=dict(format='v25-m1-pgnum-approval-reference',v=1,status='PASS',milestone_acceptance=False,
            source_before=before,source_after=after,build_identity=build,source_batch=batch_document(batch),
            approval_source_sha256=source_artifact['sha256'],approval_source_artifact=source_artifact,
            bootstrap_source_sha256=bootstrap_artifact['sha256'],bootstrap_source_artifact=bootstrap_artifact,
            manifest_sources=[r['manifest_hex'] for r in reference],
            cases=rows,negative_cases=negatives,primary_cells=24,primary_accept=16,primary_reject=8,
            extra_cells=8,reference_capabilities=dict(python=python_observation(),probes=capabilities))
        target=corpus_path
        if replay:
            compared=('id','token','origin','digest_kind','A_hex','D','I','H_hex','N_hex','P_hex','pin_digest','I_reader','methods','tool_constructor')
            require([{k:r[k] for k in compared} for r in frozen['cases']]==[{k:r[k] for k in compared} for r in rows], 'matrix_live_replay_corpus')
            report['live_corpus_comparison']=dict(status='PASS',cases=len(rows),frozen_sha256=sha256(target.read_bytes()),fields=list(compared))
        else:
            target.parent.mkdir(parents=True,exist_ok=True);require(not target.exists(),'matrix_already_frozen')
            private_file_excl(target,canonical(report)+b'\n')
        store.write('approval-reference.json',report)
        return report


def negative_sources(approval,pin,install,directory):
    checks=[]
    def rejects(name,call,reason):
        try: call()
        except ContractError as exc:
            require(str(exc)==reason,'matrix_negative_wrong_reason:'+name);checks.append(name)
        else: raise ContractError('matrix_negative_escaped:'+name)
    rejects('copied_pin_dict_cannot_be_approval',lambda:freeze_approvals(dict(
        capture_id='reference-forged',A_hex=pin.descriptor.hex(),D=pin.digest)),'approval_source_unproven')
    rejects('pin_cannot_be_approval',lambda:validate_approval(pin,pin,install,directory,'match_pin'),'approval_source_unproven')
    rejects('forged_revision',lambda:validate_approval(replace(approval,batch=replace(approval.batch,revision='forged')),
        pin,install,directory,'match_pin'),'approval_revision_integrity')
    rejects('snapshot_mutated',lambda:validate_approval(replace(approval,batch=replace(approval.batch,source_bytes=b'[]')),
        pin,install,directory,'match_pin'),'approval_revision_integrity')
    rejects('target_is_reference',lambda:validate_approval(approval,replace(pin,capture_id=approval.batch.capture_id),
        install,directory,'match_pin'),'approval_source_unproven')
    rejects('missing_raw',lambda:validate_approval(approval,replace(pin,wire=b''),install,directory,'match_pin'),
        'pin_exact_source_missing')
    rejects('copied_pin_descriptor',lambda:validate_approval(approval,replace(pin,descriptor=b'{}'),install,directory,'match_pin'),
        'pin_exact_source_binding')
    rejects('forged_source_span',lambda:validate_approval(approval,replace(pin,descriptor_span=(1,3)),install,directory,'match_pin'),
        'pin_exact_source_binding')
    envelope=json.loads(pin.wire[1:]);envelope['a']=json.loads(pin.semantic_bytes)
    wire=b'\x01'+exact_text(canonical(envelope))
    decoy=wire.index(pin.descriptor)
    rejects('valid_decoy_wrong_path',lambda:validate_approval(approval,replace(pin,wire=wire,
        descriptor_span=(decoy,decoy+len(pin.descriptor))),install,directory,'match_pin'),'pin_exact_source_binding')
    rejects('non_pg_wire_spacing',lambda:validate_approval(approval,replace(pin,wire=pin.wire[:2]+b' '+pin.wire[2:]),
        install,directory,'match_pin'),'pin_wire_not_pg_text')
    upper=pin.digest.upper();wire=pin.wire.replace(pin.digest.encode(),upper.encode())
    rejects('pin_digest_case_integrity',lambda:validate_approval(approval,replace(pin,wire=wire,digest=upper),
        install,directory,'match_pin'),'pin_digest_integrity_error')
    changed_install={**install,'identity':install['identity']+'-unapproved'}
    original=old_chain(approval_document(approval,pin.capture_id),
        dict(key='p0.probe',descriptor=json.loads(pin.semantic_bytes),descriptor_digest=pin.digest),
        changed_install,directory,'match_pin')
    require(original==dict(status='rejected',stage='match_pin',reason='adapter_not_approved') and
        validate_approval(approval,pin,changed_install,directory,'match_pin')==original,'matrix_install_old_rejection')
    checks.append('install_mismatch_preserves_original_stage_reason')
    upper_install={**install,'manifest_digest':install['manifest_digest'].upper()}
    require(validate_approval(approval,pin,upper_install,directory,'match_pin')==
        validate_approval(approval,pin,install,directory,'match_pin'),'matrix_lookup_case_preservation')
    # Synthetic predicate counterexample: old H/P passes, N(A) preserves scale.
    # It exercises the extra predicate, never grants an external approval source.
    a=canonical_json(_legacy_descriptor(1.0)).encode();h=pg_jsonb_text(json.loads(a)).encode();d=sha256(h)
    document=approval_document(approval,pin.capture_id);document={**document,'A_hex':a.replace(b'1.0',b'1.00').hex(),'D':d}
    source=canonical([document]);batch=replace(approval.batch,source_bytes=source,digest=sha256(source),revision='reference:'+sha256(source))
    synthetic=FrozenApproval(batch,0)
    envelope={'items':[dict(key='p0.probe',descriptor=json.loads(a),descriptor_digest=d)]}
    wire=b'\x01'+exact_text(canonical(envelope));trial=RawPin(pin.capture_id,wire,h,a,d,descriptor_span(wire))
    rejects('old_accepts_but_pg_source_scale_differs',lambda:validate_approval(synthetic,trial,install,directory,'match_pin'),
        'pg_identity_incompatible')
    return checks


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--evidence-dir',type=Path,required=True)
    parser.add_argument('--replay',action='store_true');args=parser.parse_args()
    from v25.harness.m1_p0_supplements import validate_applicability
    validate_applicability(json.loads((ROOT/'v25/vectors/v6/v5-applicability.json').read_bytes()))
    report=matrix_run(EvidenceStore(args.evidence_dir),replay=args.replay)
    print(json.dumps(dict(status='PASS',primary_cells=report['primary_cells'],primary_accept=16,
                         primary_reject=8,extra_cells=8,p0_complete=False)))
    return 0

if __name__=='__main__':
    with cancellation_scope(): raise SystemExit(main())
