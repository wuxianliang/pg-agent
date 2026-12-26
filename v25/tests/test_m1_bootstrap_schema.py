"""P0 bootstrap/snapshot serialization, original constructors and secret/fd negatives."""
from __future__ import annotations
import argparse
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,EvidenceStore,canonical,sha256,private_file_excl
from v25.harness.m1_bootstrap_schema import (snapshot_schema,schema_document,serialize_entry,freeze_snapshot,
 SnapshotReference,FrozenSnapshot,BootstrapPipe,parse_bootstrap,SecretValue,strict_json)
from v25.harness.m1_pgnum_probe import require,files_identity
from v25.harness.m1_preflight import _adapter,_legacy_descriptor,_v2_descriptor
from v24.host.canonical import descriptor_digest,compact_json
from v24.host.registry import ApprovedPlugin,ApprovedTool
from v24.host.journal import canonical_json

VECTOR=ROOT/'v25/vectors/v6/ipc/bootstrap_registry.schema.json'
INPUTS=('v25/harness/m1_bootstrap_schema.py','v25/tests/test_m1_bootstrap_schema.py',
 'v25/harness/m1_ipc_schema.py','v24/host/registry.py','v24/host/worker.py','v24/host/deepseek.py',
 'v24/host/canonical.py','docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md',
 'docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md',
 'v25/harness/m1_preflight.py','v24/host/journal.py','v24/host/renderers.py',
 'v25/harness/common.py','v25/harness/m1_pgnum_probe.py')


def run(store,freeze=False):
    before=files_identity(ROOT,INPUTS);negatives=[];positives=[]
    sentinels=['P0_CONTROL_DSN_SENTINEL','P0_SERVICE_DSN_SENTINEL','P0_PROVIDER_SENTINEL','P0"KEY','P0\\KEY','P0雪KEY']
    def reject(name,call,reason):
        try:call()
        except ContractError as exc:
            require(str(exc)==reason,'bootstrap_wrong_reason:'+name)
            for secret in sentinels:
                for variant in (secret,secret.encode().hex(),json.dumps(secret)[1:-1],json.dumps(secret,ensure_ascii=False)[1:-1]):
                    require(variant not in str(exc),'bootstrap_error_secret')
            negatives.append(dict(id=name,reason=str(exc)))
        else:raise ContractError('bootstrap_negative_escaped:'+name)
    with tempfile.TemporaryDirectory(prefix='v25-p0-snapshot-') as temporary:
        directory=Path(temporary).resolve()
        descriptor=_legacy_descriptor(1.25)
        legacy=_adapter(descriptor,directory,descriptor_digest(descriptor))
        v2=_v2_descriptor();tool=ApprovedTool.from_descriptor(v2,key='p0.probe')
        plugin=ApprovedPlugin(adapter_id='p0.plugin',language='node',identity='p0.plugin',version='1',
            manifest_digest='1'*64,artifact_digest='2'*64,adapter_digest='3'*64,
            argv=('/p0-not-executed/node','/p0-not-executed/plugin.mjs'),cwd=str(directory),
            environment_allowlist=(),tools=(tool,),workspace_root=str(directory))
        entries=[serialize_entry(entry,runtime_digest='4'*64) for entry in (legacy,plugin)]
        document=dict(v=1,revision='p0-reference-1',entries=entries)
        digest=sha256(canonical_json(document).encode())
        captured=freeze_snapshot(document,digest,origin='bootstrap')
        require(captured.copy()==document and captured.validate()==document,'bootstrap_snapshot_roundtrip')
        positives.append('SNAPSHOT-LEGACY-V2-ROUNDTRIP')
        # Original constructors deep-freeze source values; the serialized capture
        # also owns bytes independently of producer dicts and decoded views.
        original=captured.source
        document['entries'][0]['entry']['description']='mutated producer'
        decoded=captured.copy();decoded['entries'].clear()
        require(captured.source==original and len(captured.copy()['entries'])==2,'snapshot_alias')
        positives.append('SNAPSHOT-IMMUTABLE-CAPTURE')
        document=captured.copy();reference=SnapshotReference(captured)
        replacement=deepcopy(document);replacement['revision']='p0-reference-2'
        updated=reference.replace(captured.revision,replacement,sha256(canonical_json(replacement).encode()))
        require(reference.current is updated and captured.source==original,'snapshot_replacement_capture')
        positives.append('SNAPSHOT-ATOMIC-REPLACEMENT')
        reject('SNAPSHOT-OLD-REVISION',lambda:reference.replace(captured.revision,document,digest),'snapshot_expected_revision')
        reject('SNAPSHOT-FAILED-REPLACEMENT',lambda:reference.replace(updated.revision,document,'0'*64),'snapshot_digest')
        require(reference.current is updated,'snapshot_failed_replacement_changed_old')
        reject('SNAPSHOT-FORGED-DIGEST',lambda:replace(captured,digest='0'*64).validate(),'snapshot_digest')
        reject('SNAPSHOT-FORGED-REVISION',lambda:replace(captured,revision='forged').validate(),'snapshot_revision')
        reject('SNAPSHOT-PIN-SOURCE',lambda:freeze_snapshot(document,digest,origin='pin'),'snapshot_source_origin')
        reject('SNAPSHOT-COPIED-PIN-OBJECT',lambda:freeze_snapshot(dict(items=[{'descriptor':descriptor}]),digest,origin='bootstrap'),'ipc_schema_required')
        for name,source,origin,reason in [
            ('SNAPSHOT-DIRECT-PIN',captured.source,'pin','snapshot_source_origin'),
            ('SNAPSHOT-REHASHED-NONCANONICAL',b' '+captured.source,'bootstrap','snapshot_source_not_canonical'),
            ('SNAPSHOT-REHASHED-SCHEMA',b'{"revision":"r"}','bootstrap','ipc_schema_required'),
            ('SNAPSHOT-REHASHED-NONOBJECT',b'[]','bootstrap','snapshot_document')]:
            rev='r' if name=='SNAPSHOT-REHASHED-SCHEMA' else captured.revision
            reject(name,lambda s=source,o=origin,r=rev:SnapshotReference(FrozenSnapshot(s,sha256(s),r,o)),reason)
        reject('SNAPSHOT-REVISION-CURRENT-REUSE',lambda:reference.replace(updated.revision,replacement,updated.digest),'snapshot_revision_reuse')
        reject('SNAPSHOT-REVISION-HISTORY-REUSE',lambda:reference.replace(updated.revision,document,digest),'snapshot_revision_reuse')
        reused=deepcopy(document);reused['entries'][0]['execution']['runtime_digest']='5'*64
        reject('SNAPSHOT-REVISION-DIFFERENT-BYTES',lambda:reference.replace(updated.revision,reused,sha256(canonical_json(reused).encode())),'snapshot_revision_reuse')
        reject('SNAPSHOT-UNAPPROVED-PRODUCER',lambda:serialize_entry(dict(descriptor=descriptor),runtime_digest='4'*64),'snapshot_approved_entry_required')
        reasons={'SNAPSHOT-UNKNOWN-FIELD':'ipc_schema_extra','SNAPSHOT-ENTRY-UNKNOWN-FIELD':'ipc_schema_union',
            'SNAPSHOT-FIVE-FIELD-AMBIGUITY':'snapshot_original_constructor','SNAPSHOT-ARGV-EXTRA':'snapshot_argv',
            'SNAPSHOT-ARGV-RELATIVE':'snapshot_original_constructor','SNAPSHOT-TOOL-DIGEST':'snapshot_original_constructor',
            'SNAPSHOT-TOOL-RENDER':'snapshot_original_constructor','SNAPSHOT-NONHEX-SOURCE':'ipc_schema_union'}
        def changed(name,mutate):
            bad=deepcopy(document);mutate(bad)
            reject(name,lambda:freeze_snapshot(bad,sha256(canonical_json(bad).encode()),origin='bootstrap'),reasons[name])
        changed('SNAPSHOT-UNKNOWN-FIELD',lambda d:d.update(sql='SELECT forbidden'))
        changed('SNAPSHOT-ENTRY-UNKNOWN-FIELD',lambda d:d['entries'][0]['entry'].update(runtime_argv=[]))
        changed('SNAPSHOT-FIVE-FIELD-AMBIGUITY',lambda d:d['entries'].append({**deepcopy(d['entries'][0]),
            'entry':{**deepcopy(d['entries'][0]['entry']),'argv':['/different/runtime','/different/artifact']}}))
        changed('SNAPSHOT-ARGV-EXTRA',lambda d:d['entries'][0]['entry']['argv'].append('--extra'))
        changed('SNAPSHOT-ARGV-RELATIVE',lambda d:d['entries'][0]['entry']['argv'].__setitem__(0,'node'))
        changed('SNAPSHOT-TOOL-DIGEST',lambda d:d['entries'][1]['entry']['tools'][0].update(descriptor_digest='0'*64))
        changed('SNAPSHOT-TOOL-RENDER',lambda d:d['entries'][1]['entry']['tools'][0]['render'].update(digest='0'*64))
        changed('SNAPSHOT-NONHEX-SOURCE',lambda d:d['entries'][0]['entry'].update(parameters_hex='x'))
        for name,field,index in [('SNAPSHOT-PARAMETERS-NONCANONICAL','parameters_hex',0),('SNAPSHOT-DESCRIPTOR-NONCANONICAL','descriptor_hex',1)]:
            bad=deepcopy(document)
            row=bad['entries'][index]['entry'] if index==0 else bad['entries'][index]['entry']['tools'][0]
            row[field]=(b' '+bytes.fromhex(row[field])).hex()
            raw_bad=canonical_json(bad).encode()
            reject(name,lambda b=raw_bad:SnapshotReference(FrozenSnapshot(b,sha256(b),document['revision'],'bootstrap')),'snapshot_source_not_canonical')
        # All six target declarations are validated in addition to legacy node.
        for language in ('python','javascript','typescript','go','rust','swift'):
            declaration=dict(adapter='v25.line-json',version=1,protocol='v24.line-json.v2',language=language,
                artifact_mode='script' if language in ('python','javascript','typescript') else 'executable',
                bundle_policy='single-file-v1',runtime_digest='4'*64)
            target=replace(plugin,language=language,adapter_digest=sha256(compact_json(declaration)))
            item=serialize_entry(target,runtime_digest='4'*64,declaration=declaration)
            doc=dict(v=1,revision='target-'+language,entries=[item])
            freeze_snapshot(doc,sha256(canonical_json(doc).encode()),origin='bootstrap')
            positives.append('SNAPSHOT-DECLARATION-'+language)
            if language=='python':
                # ApprovedAdapter language is open in the original constructor;
                # a bound declaration does not invent a new v1 rejection.
                old=replace(legacy,language=language,adapter_digest=sha256(compact_json(declaration)))
                proposal=dict(v=1,revision='legacy-declaration',entries=[serialize_entry(old,runtime_digest='4'*64,declaration=declaration)])
                freeze_snapshot(proposal,sha256(canonical_json(proposal).encode()),origin='bootstrap')
                positives.append('SNAPSHOT-LEGACY-BOUND-DECLARATION')
            bad=deepcopy(doc);bad['entries'][0]['execution']['runtime_digest']='5'*64
            reject('SNAPSHOT-RUNTIME-BINDING-'+language,
                lambda d=bad:freeze_snapshot(d,sha256(canonical_json(d).encode()),origin='bootstrap'),'snapshot_execution_binding')
        # No credential is real. They must not be printable, retained in public
        # metadata, reflected in errors, or accepted via ordinary IPC.
        control='P0_CONTROL_DSN_SENTINEL';service='P0_SERVICE_DSN_SENTINEL';key='P0_PROVIDER_SENTINEL'
        bootstrap=dict(v=1,protocol='v25.host-control.v1',control_dsn=control,service_dsn=service,
            journal_path=str(directory/'journal.jsonl'),registry=document,registry_digest=digest,worker={},provider={},
            provider_key=key,profile=dict(request_cache_entries=4096,request_cache_bytes=64*1024*1024,shutdown_join_grace_ms=5000))
        from v24.host.worker import HostWorker
        for lease in (-1,0,30000,2**40):
            config=deepcopy(bootstrap);config['worker']=dict(default_lease_ms=lease,recover_key_prefix='',offload_kinds=[])
            old_worker=HostWorker(None,None,**config['worker'])
            require(old_worker.default_lease_ms==lease,'bootstrap_worker_original_config')
            parse_bootstrap(canonical_json(config).encode(),build_feature='gate-fake')
        positives.append('BOOTSTRAP-WORKER-ORIGINAL-CONFIG')
        raw=canonical_json(bootstrap).encode()
        with patch('socket.socket',side_effect=ContractError('unexpected_socket')),patch('subprocess.Popen',side_effect=ContractError('unexpected_spawn')):
            parsed=parse_bootstrap(raw,build_feature='gate-fake')
            for secret in (control,service,key):
                require(secret not in repr(parsed) and secret not in repr(parsed.control_dsn) and secret.encode() not in parsed.metadata,'bootstrap_secret_repr')
            positives.append('BOOTSTRAP-SECRET-REFERENCE-ZERO-IO')
            absent=deepcopy(bootstrap);absent.pop('provider_key')
            parse_bootstrap(canonical_json(absent).encode(),build_feature='gate-fake')
            positives.append('BOOTSTRAP-FAKE-NO-KEY')
            reject('BOOTSTRAP-LIVE-NO-KEY',lambda:parse_bootstrap(canonical_json(absent).encode(),build_feature='live-http'),'credentials_absent')
        for name,mutate,reason in [
            ('EXTRA',lambda d:d.update(sql='SELECT forbidden'),'ipc_schema_extra'),
            ('BAD-PROTOCOL',lambda d:d.update(protocol='other'),'ipc_schema_const'),
            ('RELATIVE-JOURNAL',lambda d:d.update(journal_path='relative'),'bootstrap_journal_path'),
            ('SECRET-ECHO',lambda d:d.update(journal_path='/'+key),'bootstrap_secret_boundary'),
            ('PROFILE-CHANGE',lambda d:d['profile'].update(request_cache_entries=1),'ipc_schema_const'),
            ('TIMEOUT-BOOL',lambda d:d['provider'].update(timeout_s=True),'ipc_schema_type'),
            ('TIMEOUT-RANGE',lambda d:d['provider'].update(timeout_s=240),'bootstrap_timeout'),
            ('WORKER-FAULT-AS-PRODUCT',lambda d:d['worker'].update(crash_after='started'),'ipc_schema_extra'),
            ('ARBITRARY-OFFLOAD',lambda d:d['worker'].update(offload_kinds=['tool_call']),'ipc_schema_union'),
            ('REGISTRY-DIGEST',lambda d:d.update(registry_digest='0'*64),'snapshot_digest'),
        ]:
            bad=deepcopy(bootstrap);mutate(bad)
            reject('BOOTSTRAP-'+name,lambda d=bad:parse_bootstrap(canonical_json(d).encode(),build_feature='gate-fake'),reason)
        for index,secret in enumerate(sentinels[3:]):
            bad=deepcopy(bootstrap);bad['provider_key']=secret;bad['journal_path']='/'+secret
            reject('BOOTSTRAP-ESCAPED-SECRET-'+str(index),lambda d=bad:parse_bootstrap(canonical_json(d).encode(),build_feature='gate-fake'),'bootstrap_secret_boundary')
            bad=deepcopy(bootstrap);bad['provider_key']=secret
            bad['registry']['entries'][0]['entry']['parameters_hex']=canonical_json({'default':secret}).encode().hex()
            bad['registry_digest']=sha256(canonical_json(bad['registry']).encode())
            # Scan through a valid fake body hex JSON; registry remains original.
            bad['registry']=deepcopy(document);bad['registry_digest']=digest
            bad['fake_script']=[dict(kind='response',status_code=200,body_hex=canonical_json({secret:'value'}).encode().hex(),delay_ms=0)]
            reject('BOOTSTRAP-HEX-SECRET-'+str(index),lambda d=bad:parse_bootstrap(canonical_json(d).encode(),build_feature='gate-fake'),'bootstrap_secret_boundary')
        fake=deepcopy(bootstrap);fake['fake_script']=[dict(kind=k,status_code=None,body_hex=None,delay_ms=0) for k in ('response','known_not_sent','send_uncertain','no_completion','panic')]
        parse_bootstrap(canonical_json(fake).encode(),build_feature='gate-fake');positives.append('BOOTSTRAP-FAKE-SCRIPT-POSITIVE')
        reject('BOOTSTRAP-LIVE-FAKE',lambda:parse_bootstrap(canonical_json(fake).encode(),build_feature='live-http'),'bootstrap_fake_forbidden')
        for name,bad in [('DUPLICATE',raw.replace(b'"v":1',b'"v":1,"v":1',1)),('UTF8',b'\xff'),
            ('CONSTANT',b'{"v":NaN}'),('NONFINITE',b'{"v":1e999}'),('SURROGATE',b'{"v":"\\ud800"}')]:
            reason={'DUPLICATE':'bootstrap_duplicate_key','UTF8':'bootstrap_json','CONSTANT':'bootstrap_constant','NONFINITE':'bootstrap_nonfinite','SURROGATE':'bootstrap_surrogate'}[name]
            reject('BOOTSTRAP-'+name,lambda b=bad:strict_json(b),reason)
        for name,payload in [('VALID',raw),('MALFORMED',b'{'),('EMPTY',b'')]:
            read_fd,write_fd=os.pipe()
            try:
                os.write(write_fd,payload)
            finally:os.close(write_fd)
            reader=BootstrapPipe(read_fd)
            if name=='VALID':reader.read_once(build_feature='gate-fake');positives.append('BOOTSTRAP-PIPE-ONCE')
            else:reject('BOOTSTRAP-PIPE-'+name,lambda:reader.read_once(build_feature='gate-fake'),'bootstrap_json' if name=='MALFORMED' else 'bootstrap_size')
            try:os.fstat(read_fd)
            except OSError:pass
            else:raise ContractError('bootstrap_fd_not_closed')
            reject('BOOTSTRAP-SECOND-READ-'+name,lambda:reader.read_once(build_feature='gate-fake'),'bootstrap_already_consumed')
        # Real EBADF and injected close failure preserve stable primary errors.
        read_fd,write_fd=os.pipe();os.close(read_fd);os.close(write_fd)
        reject('BOOTSTRAP-PIPE-EBADF',lambda:BootstrapPipe(read_fd).read_once(build_feature='gate-fake'),'bootstrap_pipe')
        from v25.harness.m1_bootstrap_schema import MAX_FRAME
        with patch('os.read',side_effect=[b'x'*MAX_FRAME,b'x']),patch('os.close',side_effect=OSError('sentinel close')):
            reject('BOOTSTRAP-PIPE-OVERLIMIT',lambda:BootstrapPipe(-1).read_once(build_feature='gate-fake'),'bootstrap_size')
        with patch('os.read',side_effect=[b'{',b'']),patch('os.close',side_effect=OSError('sentinel close')):
            reject('BOOTSTRAP-PIPE-CLOSE-PRIORITY',lambda:BootstrapPipe(-1).read_once(build_feature='gate-fake'),'bootstrap_json')
        from v25.harness.m1_ipc_schema import parse_request
        reject('BOOTSTRAP-SECRET-IN-IPC',lambda:parse_request(canonical(dict(v=1,request_id='x',operation='status',args={'provider_key':key}))),'ipc_schema_extra')
    schema=schema_document();encoded=canonical(schema)+b'\n'
    if freeze:private_file_excl(VECTOR,encoded)
    require(VECTOR.read_bytes()==encoded,'bootstrap_schema_drift')
    require(len(positives)==len(set(positives)) and len(negatives)==len({r['id'] for r in negatives}),'bootstrap_case_ids')
    after=files_identity(ROOT,INPUTS);require(before==after,'bootstrap_source_drift')
    report=dict(format='v25-m1-p0-bootstrap-reference',v=1,status='PASS',positive_cases=positives,negative_cases=negatives,
        source_before=before,source_after=after,schema_sha256=sha256(encoded),p0_complete=False,milestone_acceptance=False)
    store.write('bootstrap-validation.json',report)
    print(json.dumps(dict(status='PASS',positive_cases=len(positives),negative_cases=len(negatives),p0_complete=False)))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--freeze',action='store_true')
    parser.add_argument('--evidence-dir',type=Path,required=True);args=parser.parse_args()
    run(EvidenceStore(args.evidence_dir),args.freeze)

if __name__=='__main__':main()
