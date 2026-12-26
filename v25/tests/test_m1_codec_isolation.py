"""P0: original v2 size/type limits do not become legacy/PG limits."""
from __future__ import annotations
import argparse
from copy import deepcopy
from pathlib import Path
import sys
import json
ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from v25.harness.common import ContractError,EvidenceStore,canonical,sha256,private_file_excl
from v25.harness.m1_pgnum_probe import require,files_identity
from v25.harness.m1_preflight import _adapter,_v2_descriptor
from v24.host.descriptor import validate_descriptor,descriptor_pg_bytes,DescriptorError
from v24.host.canonical import descriptor_digest
from v24.host.journal import canonical_json

VECTOR=ROOT/'v25/vectors/v6/wire/p0_codec_isolation.json'
INPUTS=('v25/tests/test_m1_codec_isolation.py','v25/harness/m1_preflight.py','v24/host/descriptor.py',
 'v24/host/tool_schema.py','v24/host/registry.py','v24/host/canonical.py',
 'docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md','docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md')


def sources():
    base=_v2_descriptor();base['tool']['parameters']=dict(type='object',properties={'x':dict(type='string',enum=[''])},additionalProperties=False)
    overhead=descriptor_pg_bytes(base)
    for size in (16383,16384,16385):
        value=deepcopy(base);value['tool']['parameters']['properties']['x']['enum']=['x'*(size-overhead)]
        require(descriptor_pg_bytes(value)==size,'codec_size_source')
        yield 'CODEC-V2-SIZE-'+str(size),value,size<=16384,'v2'
        legacy=dict(v=1,tool=dict(description=value['tool']['description'],parameters=value['tool']['parameters']))
        yield 'CODEC-LEGACY-SIZE-'+str(size),legacy,True,'legacy'
    for name,value in [('float',1.25),('wide',2**90),('negative_zero',-0.0)]:
        v2=_v2_descriptor();v2['tool']['parameters']=dict(type='object',properties={'x':dict(type='integer',enum=[value])},additionalProperties=False)
        yield 'CODEC-V2-TYPE-'+name,v2,False,'v2'
        legacy=dict(v=1,tool=dict(description=v2['tool']['description'],parameters=v2['tool']['parameters']))
        yield 'CODEC-LEGACY-TYPE-'+name,legacy,True,'legacy'


def document():
    rows=[]
    for case_id,value,accepted,domain in sources():
        try:
            if domain=='v2':validate_descriptor(value,provide_key='p0.probe')
            else:_adapter(value,ROOT,descriptor_digest(value))
            actual=dict(status='accepted',stage='validate_descriptor' if domain=='v2' else 'ApprovedAdapter',reason=None)
        except DescriptorError as exc:
            actual=dict(status='rejected',stage='validate_descriptor',reason=exc.reason)
        require((actual['status']=='accepted')==accepted,'codec_isolation:'+case_id)
        rows.append(dict(id=case_id,domain=domain,source_hex=canonical_json(value).encode().hex(),expected=actual))
    return dict(format='v25-m1-p0-codec-isolation',v=1,cases=rows,source_identity=files_identity(ROOT,INPUTS),
        scope='original constructor/v2 validator reference; formal Rust replay remains A2/B1/B3',milestone_acceptance=False)


def run(store,freeze=False):
    data=document();raw=canonical(data)+b'\n'
    if freeze:
        VECTOR.parent.mkdir(parents=True,exist_ok=True);private_file_excl(VECTOR,raw)
    require(VECTOR.read_bytes()==raw,'codec_isolation_vector_drift')
    report=dict(status='PASS',cases=[r['id'] for r in data['cases']],vector_sha256=sha256(raw),p0_complete=False,milestone_acceptance=False)
    store.write('codec-isolation-validation.json',report)
    print(json.dumps(dict(status='PASS',cases=len(data['cases']),p0_complete=False)))
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--freeze',action='store_true')
    parser.add_argument('--evidence-dir',type=Path,required=True);args=parser.parse_args()
    run(EvidenceStore(args.evidence_dir),args.freeze)

if __name__=='__main__':main()
