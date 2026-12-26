Verdict: ACCEPTED

blocking: []

Independent task-3 Pair review, 2026-11-16. Scope: the r17d static forward release delta for prefix, full1 and full2, based on the already root-signed Task 2 durable addendum. This verdict grants no PREPARE, lane release, launch, PG, provider, carrier or launchd authority. B1 acceptance and M1 completion remain false. Root must separately sign the real release acceptance; the supplied candidate remains status=CANDIDATE, accepted=false and root_acceptance=false.

The r17b base has 48 JSON leaves and the r17d target has 78. Independent recursive, type-sensitive RFC 6901 flattening gives **30 ADDED, 0 REMOVED, 3 CHANGED**. All 33 added/changed leaves are whitelisted. The changed paths are /forward_reason, /forward_revision and /upstream_revision. The post-seal field-diff artifact renders every before/after value, presence indicator and classification; it is mode 0600 and absent from the sealed index.

Whitelist classification counts: 17 render/apply/closure/capacity-pin leaves; 4 upstream-acceptance leaves; 6 false authority/action booleans; 2 source-aggregate leaves; 1 static-forward-repair descriptor (changed_live_path_count=40); 3 release identity/reason/upstream-revision leaves. The unchanged static_forward_repairs descriptors, authority_fields, fresh_fields, rehearsal marking and future-opportunity fields are preserved exactly as JSON values. No whitelist exceptions were found.

The five required delta pins (apply_result, render_plan, python_closure, r17c_release_acceptance and r17d_capacity_equivalence) match actual bytes, sizes and modes. The five inherited failed-r17 packaging pins also match their historical files. The root-signed addendum matches the user-specified 17,432-byte / 69c2f60fb108fc431ff804999e015da8a28de2b101b265cb9169d8475f6f7e33 pin and records accepted=true, root_acceptance=true, blocking=[] for its limited static scope.

Every one of the 33,592 sealed-index rows was independently rehashed (0 duplicate paths, 0 missing, 0 mismatch). Closure v2 contains 112 distinct files, all rehashed successfully. The 750 source rows also rehash successfully; canonical ordered rows independently reproduce source aggregate 23eab867062dc31c0ae1f0f49d90acf4dd718b50ef2db76931506aca18ab645d. Compared with the accepted r17 source baseline, the only two additional changed files are v25/harness/m1_b1_outer.py and v25/harness/m1_reference_os.py. The signed addendum's distinction from the original P3 baseline (three historical changes) is retained.

Immutability scope is precise: immutable_fields_unchanged describes the r17b-to-r17d RUNTIME-DELTA leaf diff and preservation of the already root-accepted Task 2 sealed static state. It does not assert historical byte equality of the Task 1 re-rendered lane executables, source aggregate, Python closure, or embedded argv.

The immutable-field list and findings are:

| Immutable field | Result and boundary |
|---|---|
| source/closure/spec budget and argv | Declaration unchanged in the base/target delta. Current source/closure/spec and argv bytes are those already accepted and sealed in Task 2. Budget is unchanged against preserved pre-Task-1 specs. Prior source/closure/embedded-argv rebindings are explicitly acknowledged, not represented as historical byte identity. |
| capacity R/recipe | Declaration unchanged. prefix R=183300096, full1 R=2478190592, full2 R=2479206400; delta_R=0. Reserve R/metadata/payload and all numeric recipe fields equal the prior values. Prefix recipe uses minimum_* bounds, distinct from its admitted R; no equality between those different fields is asserted. Recipe identity/authority rebindings belong to the accepted prior static package. |
| carrier rules/bridge/capture pins | Declaration unchanged. All seven capture pins equal the r17b index. Full-lane rules and bridge pins equal the preserved templates and rehashed current files. |
| PREPARE.py/ROOT-OWNED-VALIDATION.py executable bytes | Declaration unchanged. All six live files exactly match the Task 2 sealed pins; no executable was edited or executed here. Their preserved pre-Task-1 bytes are different because Task 1 rebound literal pins. Historical whole-file byte identity is explicitly NOT claimed. |
| reader/schema/business predicates | Declaration unchanged. No such leaf changes occur in the metadata diff; sealed reader/schema/business artifacts remain unchanged. All sealed rows rehashed and capture/reader pins equal r17b. This is a static integrity review, not a rerun of runtime gates. |

The current three lanes all have status=STATIC_PENDING_INDEPENDENT_AND_ROOT and execution_state=PENDING_REVIEW_NOT_LAUNCHABLE. Their reserve accepted/independently_accepted/method_adopted_by_root/root_package_acceptance/production_authorized flags remain false. All 40 live rebind rows match the final rerender receipt; the index includes 12 prefix static rows plus 10 preserved preflight-01 files, 14 full1 rows and 14 full2 rows. Exact current pins, historical executable comparison and argv changed positions are in the field diff and candidate.

The consumer was parsed as text/AST only: LIVE resolves to the upstream r17-wi3-rss4gib-01 package and assert_lane_templates uses LIVE/'lanes'/lane. No r17d-release-01/lanes directory exists. No consumer function, package code, or runtime entrypoint was executed.

The delta's prepare_executed, launch, pg_started, provider_called, production_authorized, independent_acceptance, root_acceptance, b1_acceptance and m1_complete are all literally false. future_prefix_required=true; current_production_pending=true; future_FULL1_opportunity="C01-FULL1-REPLACEMENT-02".

Recursive scans under all three live lanes found no FROZEN/FROZEN.json, run-01, preflight-02, carrier-01, I12-CALLER.lock, ROOT-RELEASE.json or LAUNCH-INTENT.json. prefix/preflight-01 remains mode 0700 with its 10 mode-0600 files byte-identical to sealed pins. Historical offline preflight fixture directories elsewhere in the package are not production lane evidence.

The accepted r17c prefix precedent was read and its delta pin verified: it changed seven prefix files and the signed root receipt expressly admitted fresh-prefix PREPARE. That historic admission is not transferred to r17d. The r17d package returns the prefix to pending and is a static forward delta for all three lanes. The Task 2 signed addendum accepts its durable static package; neither that acceptance nor this review is production authorization.

Commands and exit codes (all run in the specified worktree):

| Command | Exit | Purpose/result |
|---|---:|---|
| pwd | 0 | Confirm the requested worktree. |
| python3 -B - <<'PY' (read-only JSON/code inventory probes) | 0, six invocations | Read base/target, accepted prefix precedent, signed addendum, artifact structure, consumer text, prior/current lane differences, recipe schema and canonical aggregate. Large exploratory displays were truncated; verdict-bearing checks use the complete program below. |
| python3 -B - <<'PY' (first full static verifier) | 1 | Audit-script KeyError: R_unmaterialized while treating the prefix minimum-bound recipe as a full-lane recipe. No writes. Corrected the audit schema handling; this was not a package failure. |
| python3 -B - <<'PY' (corrected complete static verifier below) | 0 | Full index/closure/source hashes, leaf whitelist, immutability boundary, pins, lane state, absence scan and preflight preservation all passed. |

No SEAL, VERIFY, WRITE-R17D-RECEIPT, PREPARE, launch, PG, provider, carrier, launchd or Git command was run. No package/runtime code was imported or executed. No lane, sealed index, delta, pgembed or .venv file was modified. Only the three user-authorized deliverables are written. Reading dependency bytes for pin verification does not execute them.

Pin table (SHA-256 over exact file bytes):

| Artifact | Bytes | Mode | SHA-256 |
|---|---:|---|---|
| addendum_acceptance: `R17-DURABLE-ADDENDUM-ACCEPTANCE.json` | 17432 | 0600 | `69c2f60fb108fc431ff804999e015da8a28de2b101b265cb9169d8475f6f7e33` |
| apply_result: `R17D-APPLY-RESULT.json` | 917991 | 0600 | `817f3fac0b2e0e69735a7af2732923c2a16d3c972d862be024d7f2e1b21bdac6` |
| base: `RUNTIME-DELTA.json` | 3401 | 0600 | `26f03582693ea945917889b6700b57f19805b02bd783b0c127c2d30a8b30cad6` |
| closure: `PYTHON-CLOSURE-R17.json` | 21916 | 0600 | `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03` |
| consumer: `PRODUCTION-CONSUMER.py` | 11534 | 0600 | `62be8d55c255be66ef0ce84133dbca348972088daa8ddd44bccfb2615bd161a5` |
| delta: `RUNTIME-DELTA.json` | 5457 | 0600 | `de497006afcf0ba07e3f235e8a28de4e84a02708985a4537d3efdace64db30d6` |
| index: `REVIEWABLE-STATIC-INDEX.json` | 12649924 | 0600 | `da8e3cd9958ba5efefc1206987b6c36f4d5a1abb14b36de3bf81fe60190e24a3` |
| python_closure: `PYTHON-CLOSURE-R17.json` | 21916 | 0600 | `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03` |
| r17c_prefix_delta: `RUNTIME-DELTA-2-PREFIX.json` | 25673 | 0600 | `57ca8e14b16580dd6c64fee4ca00d1d0dafa51980486741ea7d401e689d3ae94` |
| r17c_release_acceptance: `ROOT-RELEASE-ACCEPTANCE.json` | 15258 | 0600 | `adfb03af0b5d193757a3f489b1ca81002d0433dc51b5d9b95a0ba91b08391345` |
| r17d_capacity_equivalence: `C5-CAPACITY-EQUIVALENCE.json` | 763 | 0600 | `d973f655b90b8f0b9774300d5951ef35d7358f88e5f3f40e7c75f85239c4a0ce` |
| render_plan: `R17D-RENDER-PLAN.json` | 891592 | 0600 | `41f78d73d2d78bb3bf5b36fecf3955daaaedba8956a2ff4703ec889f4f7cfa38` |
| rerender_receipt: `R17D-RERENDER-RECEIPT.json` | 930335 | 0600 | `d0cdf8dbecd9898c270d083d7e91f20ffd2df0943aaf6cb609446786ec6b7d2c` |
| source_manifest: `CANDIDATE-SOURCE.json` | 95888 | 0600 | `c6bb71b314916544e70cccabada89793547bb5faaa060ac72c9d331e8b06100c` |
| field_diff: `R17D-DELTA-FIELD-DIFF.json` | 53626 | 0600 | `cc536662d2d6c8b95d9b91cb1d5c53aafce9c9773e58e88428c7d5c6e06d8db4` |


The candidate pins this review after it is written, avoiding a circular self-hash. The candidate is not the real root acceptance, has no signature, and does not change any sealed file or acceptance boolean.

Reproducible read-only verification command (exact successful verifier; no output files created):

```sh
python3 -B - <<'PY'
from pathlib import Path
import json, hashlib, stat, os, ast
ROOT=Path.cwd()
R=ROOT/'prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions'
D=R/'r17d-release-01'
LIVE=R/'r17-wi3-rss4gib-01'
def read(p): return json.loads(Path(p).read_bytes())
def canonical(x): return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def digest(b): return hashlib.sha256(b).hexdigest()
def pin(p):
 p=Path(p); b=p.read_bytes()
 return dict(path=str(p.absolute()),size=len(b),sha256=digest(b),mode=stat.S_IMODE(p.stat().st_mode))
def checkpin(p):
 actual=pin(p['path'])
 for k in ('size','sha256','mode'):
  if k in p:
   expected=int(p[k],8) if k=='mode' and isinstance(p[k],str) else p[k]
   assert actual[k]==expected,(p['path'],k,expected,actual[k])
 return actual
def flat(x,p=''):
 if isinstance(x,dict) and x:
  return {q:v for k,a in x.items() for q,v in flat(a,p+'/'+k.replace('~','~0').replace('/','~1')).items()}
 if isinstance(x,list) and x:
  return {q:v for k,a in enumerate(x) for q,v in flat(a,p+'/'+str(k)).items()}
 return {p:x}
def eq(a,b): return type(a)==type(b) and a==b
base=read(R/'r17b-wi3-rss4gib-01/RUNTIME-DELTA.json');target=read(D/'RUNTIME-DELTA.json')
bf,tf=flat(base),flat(target)
allowed={
 'apply_result':'render_apply_closure_capacity_pin',
 'render_plan':'render_apply_closure_capacity_pin',
 'python_closure':'render_apply_closure_capacity_pin',
 'python_closure_count':'render_apply_closure_capacity_pin',
 'r17d_capacity_equivalence':'render_apply_closure_capacity_pin',
 'r17c_release_acceptance':'upstream_acceptance',
 'forward_reason':'release_identity_reason_upstream_revision',
 'forward_revision':'release_identity_reason_upstream_revision',
 'upstream_revision':'release_identity_reason_upstream_revision',
 'source_aggregate_before':'source_aggregate',
 'source_aggregate_after':'source_aggregate',
 'changed_live_path_count':'static_forward_repair_descriptor',
}
flags=['prepare_executed','launch','pg_started','provider_called','production_authorized','independent_acceptance','root_acceptance','b1_acceptance','m1_complete']
allowed.update({k:'authority_or_action_boolean_false' for k in flags})
added=[];removed=[];changed=[]
for p in sorted(bf.keys()|tf.keys()):
 if p in bf and p in tf and eq(bf[p],tf[p]): continue
 classification=allowed.get(p.split('/')[1],'OUTSIDE_WHITELIST')
 row=dict(path=p,before=bf.get(p),after=tf.get(p),before_present=p in bf,after_present=p in tf,classification=classification)
 (added if p not in bf else removed if p not in tf else changed).append(row)
assert (len(added),len(removed),len(changed))==(30,0,3)
assert all(x['classification']!='OUTSIDE_WHITELIST' for x in added+changed)
assert all(target[k] is False for k in flags)
assert target['future_prefix_required'] is True and target['current_production_pending'] is True
assert target['future_FULL1_opportunity']=='C01-FULL1-REPLACEMENT-02'
for k in ('immutable_fields','authority_fields','fresh_fields','static_forward_repairs','rehearsal_fields_marked','failed_r17_packaging_artifacts','future_FULL1_opportunity','future_prefix_required','current_production_pending'):
 assert canonical(base[k])==canonical(target[k]),k
pins={'base':pin(R/'r17b-wi3-rss4gib-01/RUNTIME-DELTA.json'),'delta':pin(D/'RUNTIME-DELTA.json')}
assert pins['delta']['size']==5457 and pins['delta']['sha256']=='de497006afcf0ba07e3f235e8a28de4e84a02708985a4537d3efdace64db30d6'
for k in ('apply_result','render_plan','python_closure','r17c_release_acceptance','r17d_capacity_equivalence'):
 pins[k]=checkpin(target[k])
for p in target['failed_r17_packaging_artifacts'].values(): checkpin(p)
pins['addendum_acceptance']=pin(D/'R17-DURABLE-ADDENDUM-ACCEPTANCE.json')
assert pins['addendum_acceptance']['size']==17432
assert pins['addendum_acceptance']['sha256']=='69c2f60fb108fc431ff804999e015da8a28de2b101b265cb9169d8475f6f7e33'
accept=read(pins['addendum_acceptance']['path'])
assert accept['accepted'] is True and accept['root_acceptance'] is True and accept['status']=='ACCEPTED' and accept['blocking']==[]
assert accept['production_authorized'] is False
pins['index']=checkpin(accept['index']['pin']); idx=read(pins['index']['path'])
assert idx['file_count']==len(idx['files'])==33592
assert len({p['path'] for p in idx['files']})==33592
for row in idx['files']: checkpin(row)
assert str(D/'R17D-DELTA-FIELD-DIFF.json') not in {p['path'] for p in idx['files']}
assert checkpin(idx['runtime_delta'])==pins['delta']
pins['consumer']=checkpin(accept['consumer']['new'])
assert pins['consumer']['path']==str(D/'PRODUCTION-CONSUMER.py')
pins['closure']=checkpin(accept['closure']['pin'])
closure=read(pins['closure']['path'])
assert closure['format']=='v25-b1-full-python-closure' and closure['v']==2 and len(closure['files'])==112
assert len({p['path'] for p in closure['files']})==112
for row in closure['files']: checkpin(row)
assert pins['closure']==pins['python_closure']
pins['source_manifest']=checkpin(accept['source']['manifest'])
source=read(pins['source_manifest']['path'])
assert len(source['files'])==750
assert digest(canonical(source['files']))==source['aggregate']==target['source_aggregate_after']==idx['source_aggregate']
for row in source['files']: checkpin(dict(row,path=str(ROOT/row['path'])))
oldsource=read(LIVE/'qualification/CANDIDATE-SOURCE.json')
assert oldsource['aggregate']==target['source_aggregate_before']
oldmap={p['path']:p for p in oldsource['files']};newmap={p['path']:p for p in source['files']}
assert oldmap.keys()==newmap.keys()
source_changed=sorted(p for p in oldmap if oldmap[p]!=newmap[p])
assert source_changed==['v25/harness/m1_b1_outer.py','v25/harness/m1_reference_os.py']
cap=read(target['r17d_capacity_equivalence']['path'])
assert cap['delta_R']==0 and cap['new_measurement'] is False and cap['capacity_measurement_launched'] is False
assert cap['R']==dict(prefix=183300096,full1=2478190592,full2=2479206400)
pins['rerender_receipt']=checkpin(accept['receipt'])
receipt=read(pins['rerender_receipt']['path'])
assert len(receipt['files'])==target['changed_live_path_count']==40
for row in receipt['files']: checkpin(row['after']);checkpin(row['before'])
oldidx=read(R/'r17b-wi3-rss4gib-01/REVIEWABLE-STATIC-INDEX.json')
assert oldidx['capture_pins']==idx['capture_pins']
for p in idx['capture_pins'].values(): checkpin(p)
lanes={}; forbidden=['FROZEN','FROZEN.json','run-01','preflight-02','carrier-01','I12-CALLER.lock','ROOT-RELEASE.json','LAUNCH-INTENT.json']
for lane in ('prefix','full1','full2'):
 p=LIVE/'lanes'/lane
 hits=[str(x) for x in p.rglob('*') if x.name in forbidden]
 assert not hits,(lane,hits)
 rows=[row for row in idx['files'] if Path(row['path']).is_relative_to(p)]
 assert rows
 sp=read(p/'LITERAL-SPEC.json'); oldsp=read(D/'superseded'/lane/'LITERAL-SPEC.json')
 reserve=read(p/'RESERVE-ADMISSION.json');oldreserve=read(D/'superseded'/lane/'RESERVE-ADMISSION.json')
 assert sp['status']=='STATIC_PENDING_INDEPENDENT_AND_ROOT'
 assert sp['execution_state']=='PENDING_REVIEW_NOT_LAUNCHABLE'
 assert all(reserve[k] is False for k in ['accepted','independently_accepted','method_adopted_by_root','root_package_acceptance','production_authorized'])
 assert reserve['R_unmaterialized']==oldreserve['R_unmaterialized']==cap['R'][lane]
 assert sp['budget']==oldsp['budget']
 assert sp['source_aggregate']==source['aggregate']
 assert sp['python_closure']==pins['closure']
 # Business/spec fields are equal; prior accepted source/closure argv rebinding is explicit.
 spchanges=sorted(k for k in sp.keys()|oldsp.keys() if sp.get(k)!=oldsp.get(k))
 assert set(spchanges)<=set(['source_aggregate','python_closure','argv','expected_worker_argv','status','execution_state'])
 argv_changes={}
 for k in ['argv','expected_worker_argv']:
  assert len(sp[k])==len(oldsp[k])
  argv_changes[k]=[n for n,(a,b) in enumerate(zip(oldsp[k],sp[k])) if a!=b]
 exe={}
 for name in ['PREPARE.py','ROOT-OWNED-VALIDATION.py']:
  actual=pin(p/name); expected=idx['production_lanes'][lane][name]
  assert actual==expected
  old=pin(D/'superseded'/lane/name)
  exe[name]=dict(current=actual,prior_superseded=old,historical_byte_identical=actual['sha256']==old['sha256'],unchanged_from_task2_sealed_state=True)
 recipe=checkpin(reserve['static_recipe']); recipeobj=read(recipe['path'])
 for k in ['R_unmaterialized','metadata_charge','payload_charge']:
  assert reserve[k]==oldreserve[k]
  if lane!='prefix': assert reserve[k]==recipeobj[k]
 oldrecipe=read(oldreserve['static_recipe']['path'])
 for k in recipeobj:
  if isinstance(recipeobj[k],(int,float)) and not isinstance(recipeobj[k],bool):
   assert recipeobj[k]==oldrecipe[k],(lane,k)
 if lane!='prefix':
  template=read(p/'CARRIER-TEMPLATE.json');oldtemplate=read(D/'superseded'/lane/'CARRIER-TEMPLATE.json')
  assert template['rules']==oldtemplate['rules']==idx['capture_pins']['CARRIER-ATTEMPTS.py']
  assert template['native_reader_bridge']==oldtemplate['native_reader_bridge']==idx['capture_pins']['NATIVE-FOREGROUND-BRIDGE.py']
 lanes[lane]=dict(path=str(p),status=sp['status'],execution_state=sp['execution_state'],indexed_file_count=len(rows),static_files=rows,forbidden_hits=hits,R=reserve['R_unmaterialized'],recipe=recipe,budget_unchanged=True,spec_changed_top_keys_since_pre_task1=spchanges,argv_changed_positions_since_pre_task1=argv_changes,executables=exe,prepare_authorized=False,launch_authorized=False)
pre=LIVE/'lanes/prefix/preflight-01'; prefiles=sorted(p for p in pre.rglob('*') if p.is_file())
assert len(prefiles)==10 and stat.S_IMODE(pre.stat().st_mode)==0o700
indexmap={row['path']:row for row in idx['files']}
for p in prefiles:
 assert str(p) in indexmap
 assert checkpin(indexmap[str(p)])['mode']==0o600
# Parse, never execute, the consumer's lane-root assignments and template checks.
tree=ast.parse((D/'PRODUCTION-CONSUMER.py').read_text())
assignments={n.targets[0].id:ast.unparse(n.value) for n in tree.body if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name)}
assert assignments['LIVE']=="HERE.parent / 'r17-wi3-rss4gib-01'"
fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='assert_lane_templates')
assert "LIVE / 'lanes' / lane" in ast.unparse(fn)
assert not (D/'lanes').exists()
prefixdelta=read(R/'r17c-release-01/RUNTIME-DELTA-2-PREFIX.json')
prefixaccept=read(target['r17c_release_acceptance']['path'])
checkpin(prefixaccept['delta'])
assert prefixaccept['accepted'] is True and prefixaccept['lane']=='prefix'
assert prefixaccept['production_authorized'] is False
pins['r17c_prefix_delta']=pin(R/'r17c-release-01/RUNTIME-DELTA-2-PREFIX.json')
summary=dict(format='task3.static-check-results.v1',blocking=[],counts=dict(added=len(added),removed=len(removed),changed=len(changed),base_leaves=len(bf),target_leaves=len(tf)),added=added,removed=removed,changed=changed,immutable_fields=target['immutable_fields'],immutable_fields_unchanged=True,whitelist_ok=True,pins=pins,lanes=lanes,index=dict(rows=33592,duplicates=0,missing=0,mismatch=0,field_diff_indexed=False),closure=dict(v=2,rows=112,missing=0,mismatch=0),source=dict(aggregate=source['aggregate'],rows=750,changed_vs_r17=source_changed,missing=0,mismatch=0),preflight_01=dict(path=str(pre),file_count=10,mode=448,intact=True,files=[pin(p) for p in prefiles]),flags={k:target[k] for k in flags},future_prefix_required=target['future_prefix_required'],current_production_pending=target['current_production_pending'],future_FULL1_opportunity=target['future_FULL1_opportunity'],capture_pins_unchanged=True,consumer_lane_root_static_check=True,all_three_lanes_static_only=True)
print(json.dumps(summary,sort_keys=True))

PY
```
