"""Freeze/check P0 numeric reference inputs; never enables the M1 runner.

--freeze-pgnum requires a fresh private evidence directory and executes both
raw Rust fixture and independent PostgreSQL text oracle. No corpus sampling.
Other M1 families remain explicitly incomplete until independently frozen.
"""
from __future__ import annotations
import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import random
import struct
import sys
import tempfile

ROOT=Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from v25.harness.common import EvidenceStore, cancellation_scope, canonical, sha256, private_file_excl, ContractError
from v25.harness.fixture import PrivateFixture
from v25.harness.m1_pgnum_probe import (ProbeClient, build_probe, files_identity, observe, require, PROBE, SOURCES)
from v25.harness.m1_pgnum_reference import exact_text, reference_outcome, descriptor_span
from v24.host.journal import canonical_json

V6=ROOT/'v25/vectors/v6'
NORMATIVE=('docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md',
 'docs/reviews/v25-m1-pgnum-adjudication-2026-11-09.md',
 'docs/reviews/v25-m1-anchor-recovery-adjudication-2026-11-09.md',
 'docs/reviews/v25-m1-v5-count-adjudication-2026-11-09.md')
INPUTS=NORMATIVE+tuple(PROBE+'/'+p for p in SOURCES)+(
 'v25/harness/m1_pgnum_probe.py','v25/harness/m1_pgnum_reference.py','v25/vectors/generate_m1.py',
 'v24/host/canonical.py','v24/host/journal.py','v24/host/deepseek.py','v24/host/registry.py',
 'v25/harness/common.py','v25/harness/fixture.py','v25/harness/network_guard.py',
 'v25/harness/m1_preflight.py','v25/harness/m1_ipc_schema.py','v25/tests/test_m1_pgnum_gate.py',
 'v25/harness/m1_p0_schemas.py','v25/harness/m1_p0_supplements.py','v25/harness/m1_p0_index.py',
 'v25/harness/m1_p0_contracts.py','v25/harness/m1_bootstrap_schema.py','v25/harness/m1_reference_capabilities.py','v25/harness/m1_reference_os.py',
 'v25/tests/test_m1_bootstrap_schema.py','v25/tests/test_m1_codec_isolation.py',
 'v25/tests/test_m1_p0_contracts.py','v25/tests/test_m1_reference_capabilities.py','v25/tests/fixtures/m1_p0_case_ids.json',
 'v25/vectors/v5/index.json','v25/gate/delta_rules.json','v25/harness/normalize.py')


def seed_profile(seed):
    rng=random.Random(seed);patterns=[];skipped=0
    while len(patterns)<4096:
        bits=rng.getrandbits(64)
        value=struct.unpack('>d',bits.to_bytes(8,'big'))[0]
        if not math.isfinite(value): skipped+=1;continue
        patterns.append(f'{bits:016x}')
    return dict(seed=seed,patterns=patterns,skipped_nonfinite=skipped,
                method='Python Random(seed).getrandbits(64); skip nonfinite; preserve sequence')


def descriptor_source(token):
    # Both default and enum exercise the reachable legacy schema numeric domain.
    return ('{"v":1,"tool":{"description":"P0 PGNUM reference","parameters":'
            '{"type":"object","properties":{"x":{"type":"number","default":'+token+
            ',"enum":['+token+']}}}}}').encode()


def deterministic_sources():
    tokens=['1','1.0','-0.0','-0','1e-5','-1e-5','1e16','-1e16','1.25','1.2300',
      '1.00e2','1.00e-2','0e-3','0.000','1e-4','1e15','1E+2','1.00E-2',
      '5e-324','2.225073858507201e-308','2.2250738585072014e-308',
      '1.7976931348623157e308','1.7976931348623159e308',
      '0.123456789012345678901234567890','9007199254740993','100','1e2','1.00',
      '1e131070','1e131071','1e131072','1e-16382','1e-16383','1e-16384',
      '0e+131072','-0e+131072','0e1073741823','0e1073741824','0e-16383','0e-16384',
      '0e-1073741823','0e-1073741824','1e2147483647','1e-2147483648',
      '1e9999999999999999999999','0e9999999999999999999999']
    for sign in ('','-'):
        for n in (131071,131072,131073): tokens.append(sign+'9'*n)
        for n in (16382,16383,16384): tokens.append(sign+'0.'+'0'*(n-1)+'1')
        for n in (4299,4300,4301): tokens.append(sign+'7'*n)
    tokens.extend(['1e'+'0'*5000+'1','1e+'+'0'*5000+'1','1e-'+'0'*5000+'1',
                   '1.'+'0'*16383,'1.'+'0'*16384,
                   '9'*131072+'.'+'0'*16383,'9'*131073+'.'+'0'*16383])
    for i,token in enumerate(tokens):
        yield f'NUMERIC-{i:03}',token.encode(),'NUMERIC-DOMAIN'
    for name,source in [
      ('unicode','{"é":"雪","aa":1,"a":"\\n\\t\\r\\b\\f\\\\\\\"/"}'),
      ('control-escapes','"\\u0001\\u001f\\u007f\\u2028"'),
      ('pair','"\\ud800\\udc00"'),('high-surrogate','"\\ud800"'),
      ('low-surrogate','"\\udc00"'),('nul','"\\u0000"'),
      ('duplicate','{"x":1.2300,"x":2.00}'),('constant','NaN'),('infinity','Infinity'),
      ('bad-number','01'),('bad-exponent','1E+'),('trailing','[1,]'),
    ]:
        yield 'SOURCE-'+name,source.encode(),'NONNUMERIC-LIMITS'
    yield 'SOURCE-invalid-utf8',b'"\xff"','NONNUMERIC-LIMITS'
    for depth in (16,17,127,128,129,512,1000,2000,10000):
        yield f'SOURCE-depth-{depth}',('['*depth+'1'+']'*depth).encode(),'NONNUMERIC-LIMITS'
    for n in (16383,16384,16385):
        yield f'SOURCE-legacy-bytes-{n}',('"'+'x'*(n-2)+'"').encode(),'NONNUMERIC-LIMITS'


def semantic_view(raw):
    # Exactly the old json.loads limits, without changing global int settings.
    try: value=json.loads(raw)
    except (ValueError,RecursionError,UnicodeError) as exc:
        return dict(status='rejected',category=None,canonical_hex=None,failure_phase='python_decode',error=type(exc).__name__)
    try: encoded=canonical_json(value).encode()
    except (ValueError,RecursionError,UnicodeError) as exc:
        return dict(status='rejected',category=None,canonical_hex=None,failure_phase='python_canonical_encode',error=type(exc).__name__)
    kind=type(value).__name__
    if isinstance(value,dict) and 'tool' in value:
        kind=type(value['tool']['parameters']['properties']['x']['default']).__name__
    return dict(status='accepted',category=kind,canonical_hex=encoded.hex(),failure_phase=None,error=None)


def collect_case(probe, oracle, case_id, source, family, *, seed=None,bits=None,shape='direct',store=None):
    raw=probe.call(dict(op='oracle',source_hex=source.hex()))
    # The independent test query does not produce or reconstruct the raw
    # snapshot. It compares a separate text result against FromSql bytes.
    import psycopg2
    with oracle.cursor() as cur:
        try:
            cur.execute("SELECT convert_from(%s,'UTF8')::jsonb::text", (psycopg2.Binary(source),))
            text=cur.fetchone()[0].encode();independent_state=None
        except psycopg2.Error as exc:
            text=None;independent_state=exc.pgcode
    oracle.rollback()
    require(raw['sqlstate']==independent_state,'pgnum_independent_sqlstate:'+case_id)
    expected,reference_state=reference_outcome(source)
    require(reference_state==independent_state,'pgnum_reference_sqlstate:'+case_id)
    if store is not None:
        # Raw driver response and independent SQL observations are captured at
        # execution, then bound into the separate immutable response transcript.
        store.observations.append(dict(id=case_id,source_sha256=sha256(source),raw=raw,
            independent_sqlstate=independent_state,independent_text_sha256=sha256(text) if text is not None else None))
    if raw['sqlstate'] is None:
        wire=bytes.fromhex(raw['wire_hex'])
        require(wire[0]==1 and wire[1:]==text,'pgnum_raw_sql_source:'+case_id)
        try:
            expected=exact_text(source)
            require(expected==text,'pgnum_reference_bytes:'+case_id)
        except Exception:
            if store is not None:
                store.write('reference-failure-'+case_id+'.json',dict(id=case_id,source_hex=source.hex(),
                    actual=raw,independent_text_hex=text.hex(),milestone_acceptance=False))
            raise
        wrapped=bytes.fromhex(raw['wrapped_wire_hex']);span=tuple(raw['descriptor_span'])
        require(span==descriptor_span(wrapped) and wrapped[span[0]:span[1]]==text,'pgnum_wrapped_span:'+case_id)
        view=semantic_view(text)
        outcome='accepted';kind='numeric_pair'
    else:
        require(raw['wire_hex'] is None and len(raw['sqlstate'])==5,'pgnum_error_source:'+case_id)
        expected=None;view=dict(status='not_returned',category=None,canonical_hex=None,failure_phase=None,error=None)
        outcome='rejected';kind='invalid_source'
    return dict(id=case_id,kind=kind,family=family,codec='pg_exact',entry='fixture_jsonb_binary_and_independent_text',
        source=dict(domain='python_canonical' if seed is not None else 'direct_json_bytes',hex=source.hex(),
                    sha256=sha256(source),seed=seed,binary64_bits=bits,shape=shape),
        pg=dict(status=outcome,wire_hex=raw['wire_hex'],descriptor_hex=None,
                text_hex=text.hex() if text is not None else None,
                sha256=sha256(text) if text is not None else None,sqlstate=raw['sqlstate'],server_version_num=180004,
                wrapped_wire_hex=raw['wrapped_wire_hex'],descriptor_span=raw['descriptor_span']),
        python_view=view,reference_hex=expected.hex() if expected is not None else None,
        approval_applicability='separate_registry_matrix_not_inferred_from_numeric_pair')


from v25.harness.m1_reference_capabilities import SqlWitness,audited_reference,python_observation


@audited_reference
def numeric_freeze(evidence,*,replay=False):
    import psycopg2
    from psycopg2.extensions import parse_dsn
    store=EvidenceStore(evidence);store.observations=[]
    before=files_identity(ROOT,INPUTS)
    profiles=[seed_profile(seed) for seed in (0,1,25)]
    require(sys.get_int_max_str_digits()==4300,'pgnum_python_integer_profile')
    rows=[]
    with tempfile.TemporaryDirectory(prefix='v25-p0-numeric-') as temporary:
        scratch=Path(temporary).resolve();scratch.chmod(0o700)
        binary,build=build_probe(store,scratch)
        frozen_binary=sha256(binary.read_bytes())
        with PrivateFixture() as fixture:
            require(fixture.server_version_num==180004,'pgnum_requires_pg18_4')
            params=parse_dsn(fixture.db.admin_dsn)
            socket=Path(params['host'])/('.s.PGSQL.'+params.get('port','5432'))
            config={r:fixture.db.role_dsn(r) for r in ('admin','service')}
            sql_witness=SqlWitness(fixture,store,'numeric')
            with closing(psycopg2.connect(fixture.db.admin_dsn)) as oracle, ProbeClient(binary,config,socket) as probe:
                sql_witness.register_observer(oracle)
                canary=probe.capability_canary()
                with oracle.cursor() as cur:
                    cur.execute('SHOW server_encoding');server_encoding=cur.fetchone()[0]
                    cur.execute('SHOW client_encoding');client_encoding=cur.fetchone()[0]
                oracle.rollback()
                require(server_encoding==client_encoding=='UTF8','pgnum_requires_utf8')
                for case_id,source,family in deterministic_sources():
                    row=collect_case(probe,oracle,case_id,source,family,store=store)
                    rows.append(row)
                store.write('deterministic.json',dict(rows=rows))
                for profile in profiles:
                    for index,bits in enumerate(profile['patterns']):
                        value=struct.unpack('>d',bytes.fromhex(bits))[0]
                        scalar=canonical_json(value).encode()
                        for shape,source in (('scalar',scalar),('descriptor',descriptor_source(scalar.decode()))):
                            case_id=f'SEED-{profile["seed"]}-{index:04}-{shape}'
                            rows.append(collect_case(probe,oracle,case_id,source,'NUMERIC-DOMAIN',
                                        seed=profile['seed'],bits=bits,shape=shape,store=store))
                    witness=observe(oracle,probe.tag,sql_witness.logins)
                    require(all(r['state']=='idle' for r in witness),'pgnum_oracle_not_idle')
                    store.write(f'seed-{profile["seed"]}-witness.json',dict(rows=witness))
            guard_profile=probe.profile_sha256
            sql_observation=sql_witness.finish(probe.tag,mode='numeric',expected_queries=len(rows))
        require(sha256(binary.read_bytes())==frozen_binary,'pgnum_binary_drift')
    after=files_identity(ROOT,INPUTS)
    require(before==after,'pgnum_input_drift')
    response_artifact=store.write('pg-responses.json',dict(rows=store.observations))
    response_artifact['root_relative_path']=(store.path/'pg-responses.json').relative_to(ROOT).as_posix()
    document=dict(format='v25-m1-pgnum-numeric-reference',v=1,scope='P0 numeric reference only',
        milestone_acceptance=False,source_before=before,source_after=after,
        python=dict(version=sys.version,implementation=sys.implementation.name,int_max_str_digits=sys.get_int_max_str_digits()),
        build_identity=build,pg_profile_sha256=guard_profile,seed_profiles=profiles,cases=rows,
        encoding=dict(server=server_encoding,client=client_encoding),response_artifact=response_artifact,
        reference_capabilities=dict(python=python_observation(),sql=sql_observation,process=probe.measurement,canary=canary))
    artifact=store.write('pg-numeric.json',document)
    # Freeze only after the entire numeric corpus passed. Other v6 files and
    # the overall P0 status are not manufactured by this independent operation.
    target=V6/'canonical/pg_numeric.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    if replay:
        frozen=json.loads(target.read_bytes());numeric_document(frozen)
        require(frozen['cases']==rows and frozen['seed_profiles']==profiles,'pgnum_live_replay_corpus')
        store.write('live-corpus-comparison.json',dict(status='PASS',cases=len(rows),frozen_sha256=sha256(target.read_bytes())))
    else:
        require(not target.exists(),'pgnum_vector_already_frozen')
        private_file_excl(target,canonical(document)+b'\n')
    result=dict(status='PASS',exit=0,scope='numeric corpus only',milestone_acceptance=False,
        cases=len(rows),seed_shapes=24576,artifact=artifact,vector_sha256=sha256(target.read_bytes()),
        p0_complete=False,source_before=before,source_after=after)
    store.write('numeric-result.json',result)
    print(json.dumps(dict(status='PASS',cases=len(rows),seed_shapes=24576,vector_sha256=result['vector_sha256'])))
    return 0


def numeric_row(row,source,*,bits=None,seed=None,shape='direct',family='NUMERIC-DOMAIN'):
    from v25.harness.m1_p0_schemas import schemas as case_schemas
    from v25.harness.m1_ipc_schema import validate
    branches=case_schemas()['oneOf']
    require(row.get('kind') in ('numeric_pair','invalid_source'),'numeric_kind')
    validate(branches[0 if row['kind']=='numeric_pair' else 1],row)
    require(set(row)=={'id','kind','family','codec','entry','source','pg','python_view','reference_hex','approval_applicability'},'numeric_row_fields')
    require(row['source']==dict(domain='python_canonical' if seed is not None else 'direct_json_bytes',
        hex=source.hex(),sha256=sha256(source),seed=seed,binary64_bits=bits,shape=shape),'numeric_source_binding')
    require(row['family']==family and row['codec']=='pg_exact','numeric_family_codec')
    exact,state=reference_outcome(source)
    pg=row['pg']
    if state is not None:
        require(row['kind']=='invalid_source' and pg==dict(status='rejected',wire_hex=None,descriptor_hex=None,
            text_hex=None,sha256=None,sqlstate=state,server_version_num=180004,wrapped_wire_hex=None,descriptor_span=None),'numeric_error_binding')
        require(row['reference_hex'] is None and row['python_view']==dict(status='not_returned',category=None,
            canonical_hex=None,failure_phase=None,error=None),'numeric_error_view')
    else:
        require(row['kind']=='numeric_pair','numeric_kind')
        wrapped=bytes.fromhex(pg['wrapped_wire_hex']);span=descriptor_span(wrapped)
        require(list(span)==pg['descriptor_span'] and wrapped[span[0]:span[1]]==exact and
                exact_text(wrapped[1:])==wrapped[1:],'numeric_span_binding')
        require(pg==dict(status='accepted',wire_hex=(b'\x01'+exact).hex(),descriptor_hex=None,text_hex=exact.hex(),
            sha256=sha256(exact),sqlstate=None,server_version_num=180004,
            wrapped_wire_hex=wrapped.hex(),descriptor_span=list(span)),'numeric_byte_binding')
        require(row['reference_hex']==exact.hex() and row['python_view']==semantic_view(exact),'numeric_view_binding')


def numeric_document(document):
    require(document['milestone_acceptance'] is False,'numeric_not_acceptance')
    require(document['python']==dict(version=sys.version,implementation=sys.implementation.name,
                int_max_str_digits=sys.get_int_max_str_digits()),'numeric_python_profile')
    require(document['encoding']==dict(server='UTF8',client='UTF8'),'numeric_encoding')
    expected=[seed_profile(s) for s in (0,1,25)]
    require(document['seed_profiles']==expected,'numeric_seed_profile')
    cases={r['id']:r for r in document['cases']}
    require(len(cases)==len(document['cases']),'numeric_duplicate_case')
    expected_ids=set()
    for case_id,source,family in deterministic_sources():
        expected_ids.add(case_id);require(case_id in cases,'numeric_missing_deterministic')
        numeric_row(cases[case_id],source,family=family)
    for profile in expected:
        for i,bits in enumerate(profile['patterns']):
            scalar=canonical_json(struct.unpack('>d',bytes.fromhex(bits))[0]).encode()
            for shape,source in (('scalar',scalar),('descriptor',descriptor_source(scalar.decode()))):
                case_id=f'SEED-{profile["seed"]}-{i:04}-{shape}';expected_ids.add(case_id)
                require(case_id in cases,'numeric_missing_seed_shape')
                numeric_row(cases[case_id],source,bits=bits,seed=profile['seed'],shape=shape)
    require(set(cases)==expected_ids,'numeric_extra_case')
    require(document['source_before']==document['source_after']==files_identity(ROOT,INPUTS),'numeric_source_drift')
    build=document['build_identity']
    require(build['source_before']==build['source_after']==files_identity(ROOT/PROBE,SOURCES),'numeric_build_source')
    require(all(c['exit']==0 for c in build['commands']) and len(build['commands'])==3 and
        len(build['binary']['sha256'])==64 and len(document['pg_profile_sha256'])==64,'numeric_build_evidence')
    artifact=document['response_artifact'];path=ROOT/artifact['root_relative_path']
    require(path.is_relative_to(ROOT/'prompt-exports') and not path.is_symlink(),'numeric_response_path')
    raw=path.read_bytes();require(len(raw)==artifact['size'] and sha256(raw)==artifact['sha256'],'numeric_response_digest')
    observations=json.loads(raw)['rows'];require(len(observations)==len(cases),'numeric_response_count')
    for observation in observations:
        row=cases[observation['id']];pg=row['pg']
        require(observation['source_sha256']==row['source']['sha256'] and observation['raw']==dict(
            wire_hex=pg['wire_hex'],sqlstate=pg['sqlstate'],wrapped_wire_hex=pg['wrapped_wire_hex'],descriptor_span=pg['descriptor_span']) and
            observation['independent_sqlstate']==pg['sqlstate'] and observation['independent_text_sha256']==pg['sha256'],
            'numeric_response_binding')
    from v25.harness.m1_reference_capabilities import validate_capabilities
    validate_capabilities(document['reference_capabilities'],mode='numeric',expected_queries=len(cases))
    return cases


def check_numeric():
    document=json.loads((V6/'canonical/pg_numeric.json').read_bytes())
    rows=numeric_document(document)
    print(json.dumps(dict(status='PASS',scope='P0 numeric corpus only',cases=len(rows),p0_complete=False)))
    return 0


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--freeze-pgnum',action='store_true');mode.add_argument('--replay-pgnum',action='store_true');mode.add_argument('--check',action='store_true')
    parser.add_argument('--evidence-dir',type=Path)
    args=parser.parse_args()
    if args.freeze_pgnum or args.replay_pgnum:
        if args.evidence_dir is None: parser.error('--evidence-dir required')
        return numeric_freeze(args.evidence_dir,replay=args.replay_pgnum)
    return check_numeric()

if __name__=='__main__':
    with cancellation_scope(): raise SystemExit(main())
