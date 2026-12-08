#!/usr/bin/env python3
"""Offline Lane D W9 verdict synthesis from Lane B machine registers. Stdlib only."""
import copy,hashlib,json,re,sys
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from v26.w9.handoff.handofflib import materialize_decisions,materialize_next_steps,validate_verdict_input,validate_decisions,validate_next_steps,build_validation_context
from v26.w9.validate.materialize import validate_lane_d_input_for_lane_e
RUN_ID='w9-20261208T101528Z-repair3'
GEN=ROOT/'v26/w9/verdict/generated'
VERDICT_MD=ROOT/'v26/designs/feasibility-verdict-2026-12-08.md'
def load(rel): return json.loads((ROOT/rel).read_text())
def dump(rel,doc):
 p=ROOT/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(doc,indent=2,sort_keys=True)+'\n')
def refs(row,key): return copy.deepcopy(row.get(key,[]))
def clean_subs(row):
 out=[]
 for s in row.get('substitutions_and_missing_vectors',[]):
  x=copy.deepcopy(s);x['gap_refs']=x.pop('affected_gap_ids',[]);out.append(x)
 return out
def conditions(prop,row):
 subs=clean_subs(row);out=[]
 for i,s in enumerate(subs,1):
  cid=re.sub(r'[^A-Za-z0-9_.:-]','-',s.get('id') or f'{prop}-MV-{i:02d}')
  out.append({'id':cid,'statement':('Formal-version work must resolve or explicitly disposition this substituted/missing evidence vector before broader reliance: '+s.get('explanation','missing vector recorded in Lane B')),'source_refs':copy.deepcopy(s.get('source_refs') or row.get('counterevidence',[])[:1]),'gap_refs':[g for g in copy.deepcopy(s.get('gap_refs',[])) if g not in {'W4-MISS-17','W4-MISS-18'}],'debt_refs':[]})
 base=(row.get('counterevidence') or row.get('positive_evidence') or [])[:1]
 out.append({'id':f'{prop}-FVC-PRODUCTION-BOUNDARY','statement':'Formal-version design must separately decide production-scope evidence, authorization, schemas, executor integration, and gates; W9 spike adjudication does not answer them.','source_refs':copy.deepcopy(base),'gap_refs':['W9-MISS-05'],'debt_refs':[]})
 return out
ADJ={
'P1':('feasible_spike_only','medium','Lane B records two executed positive W2 freshness runs and twelve executed adversarial zero-import/tamper/reuse controls, all directly traceable. The claim is therefore feasible only for the explicitly scoped zero-import offline spike; host imports, capabilities, reentry, global/table non-inheritance, RSS, and production executor semantics remain formal-version work.'),
'P2':('conditionally_feasible_spike_only','low','W3 positive/adversarial rows exist but are class C_contested because R01-R05 comparator defects and the 065150/065602 provenance mismatch remain unrepaired. W7 gives narrow corroboration only for named behaviors, so P2 is feasible only under the reduced-weight, narrow scratch/admission/budget conditions explicitly recorded.'),
'P3':('conditionally_feasible_spike_only','medium','W4/W5 provide material executed positive and adversarial spike evidence, but literal successful-holder x seal-scanner overlap W4-MISS-17/18 was never directly proven and is substituted only by the adjudicated drain chain; fake external settlement and production compensation/roles/schema limits keep the result conditional.'),
'P4':('conditionally_feasible_spike_only','medium','W6 directly evidences C17 and C++20 sharing the frozen zero-import step ABI in one wasmtime Engine with adversarial ABI/semantic controls. Because both are LLVM/Clang-family and W6-MISS-09 remains open, this supports the narrow two-language spike claim only, not independent toolchain/ecosystem feasibility.'),
'P5':('conditionally_feasible_spike_only','medium','W8 final evidence is independently reviewed and exercises transaction-boundary crash recovery, but the COMMIT-in-flight committed branch was confirmed not hit and in-backend executor, production compensation, and concurrent whole-cluster matrices remain missing. P5 is conditional on the exact transaction-boundary scratch scope.')}
def build():
 em=load('v26/w9/mapping/generated/evidence-map.json');debt=load('v26/w9/debt/generated/integration-debt-delta.json')
 rows={r['proposition']:r for r in em['propositions']};props={}
 for p in ['P1','P2','P3','P4','P5']:
  row=rows[p];cat,conf,why=ADJ[p];subs=clean_subs(row)
  props[p]={'category':cat,'scope_statement':row['proposition_scope'],'decision_statement':f'{p} is adjudicated {cat}: {row["proposition_scope"]}','rationale':why,'positive_evidence_refs':refs(row,'positive_evidence'),'adversarial_evidence_refs':refs(row,'adversarial_evidence'),'counterevidence_refs':refs(row,'counterevidence'),'substitutions_or_missing_vectors':subs,'proves':[row['proposition_scope'],'only the exact executed positive and adversarial case/matrix-cell evidence cited in this machine verdict'],'does_not_prove':['production readiness, production implementation authority, release approval, or C1/C4/P0/P1 approval',row.get('insufficiency_or_missing_side_explanation','broader production semantics')],'residual_risks':[s.get('explanation','') for s in subs]+[row.get('insufficiency_or_missing_side_explanation','')],'formal_version_conditions':conditions(p,row),'confidence':conf,'source_refs':copy.deepcopy((row.get('positive_evidence') or [])[:1]+(row.get('adversarial_evidence') or [])[:1]+(row.get('counterevidence') or [])[:2]+(row.get('corroborating_evidence') or [])[:2])}
  if row.get('insufficiency_or_missing_side_explanation'): props[p]['insufficiency_or_missing_side_explanation']=row['insufficiency_or_missing_side_explanation']
 doc={'schema_version':'v26-w9-lane-d-verdict-input-v1','run_id':RUN_ID,'authorization_boundary':'spike_only_not_production','created_utc':datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00','Z'),'evidence_map_basis':'v26/w9/mapping/generated/evidence-map.json','propositions':props,'w8_commit_branch_inspection':copy.deepcopy(rows['P5']['w8_commit_branch_inspection'])}
 dump('v26/w9/verdict/generated/lane-d-verdict-input.json',doc)
 delta_rel='v26/w9/debt/generated/integration-debt-delta.json';data=(ROOT/delta_rel).read_bytes();sha=hashlib.sha256(data).hexdigest()
 pkg={'integration_debt_delta':{'ref_type':'artifact','path':f'v26/w9/evidence/{RUN_ID}/integration-debt-delta.json','sha256':sha,'bytes':len(data),'availability':'present','protected_input':False,'evidence_class':'F_context','role':'run_scoped_integration_debt_delta_input'}}
 created=doc['created_utc'];dec=materialize_decisions(RUN_ID,load('v26/w9/mapping/generated/decision-record-support.json'),debt,doc,created,pkg);nxt=materialize_next_steps(RUN_ID,debt,doc,load('v26/w9/handoff/generated/optional-follow-up-catalog.json').get('entries',[]),created,pkg)
 dump('v26/w9/verdict/generated/reference-decisions.json',dec);dump('v26/w9/verdict/generated/reference-next-steps.json',nxt)
 render(doc,dec,nxt)
 return doc,dec,nxt
def render(inp,dec,nxt):
 L=['# v26 W9 Feasibility Verdict — 2026-12-08','','Status: spike-only evidence adjudication and handoff input. This document supersedes `v26/designs/feasibility-verdict-2026-12-05.md` as the current adjudication while that historical verdict is preserved as history and is not overwritten or rewritten.','','This is not production readiness, not production implementation authority, not a W9 release, and not C1/C4/P0/P1 approval. It does not authorize dependency installation, upstream reruns, migration, deployment, or use of spike code as production code.','',f'Machine run input run_id: `{RUN_ID}`; machine verdict input: `v26/w9/verdict/generated/lane-d-verdict-input.json`.','## Consumer workflow','','Consume `verdict.json`, `decisions.json`, `next-steps.json`, the open-gap registry, source pins, and integration-debt delta together. Treat integration debt as questions, not answers; every formal-version condition is unresolved prerequisite work.','## Proposition adjudications','']
 for p,b in inp['propositions'].items():
  L += [f'### {p} — {b["category"]} (confidence: {b["confidence"]})','',f'- scope_statement: {b["scope_statement"]}',f'- decision_statement: {b["decision_statement"]}',f'- rationale: {b["rationale"]}',f'- positive evidence refs: '+', '.join(x.get('path','') for x in b['positive_evidence_refs']),f'- adversarial evidence refs: '+', '.join(x.get('path','') for x in b['adversarial_evidence_refs']),f'- counterevidence refs: '+', '.join(x.get('path','') for x in b['counterevidence_refs']),'- proves: '+' | '.join(b['proves']),'- does_not_prove: '+' | '.join(b['does_not_prove']),'- residual_risks: '+' | '.join(b['residual_risks']),'- substitutions_or_missing_vectors: '+' | '.join(x.get('id','')+': '+x.get('explanation','') for x in b['substitutions_or_missing_vectors']),'- formal_version_conditions: '+' | '.join(x['id']+': '+x['statement'] for x in b['formal_version_conditions']),'']
 w=inp['w8_commit_branch_inspection'];L += ['## W8 COMMIT branch inspection','',f'commit_in_flight_committed_branch_hit: `{str(w.get("commit_in_flight_committed_branch_hit")).lower()}`. Observed branch: `{w.get("observed_branch")}` in final run `{w.get("final_run_id")}`. This is a confirmed missing probe/limitation, not a pass by inference.','## W9 Decision Log','']
 for r in dec['decisions']:
  L += [f'### {r["id"]}','']
  for k in ['id','kind','subject','question','decision','rationale','status','non_authorization']: L.append(f'- {k}: {r.get(k)}')
  for k in ['verdict_refs','gap_refs','debt_refs']: L.append(f'- {k}: '+', '.join(r.get(k,[])))
  L.append('- source_refs: '+', '.join(x.get('path','') for x in r.get('source_refs',[])));L.append('')
 L += ['## Recommended Next Steps','']
 for r in nxt['recommendations']:
  L += [f'### {r["id"]}','']
  for k in ['id','classification','action','rationale','non_authorization']: L.append(f'- {k}: {r.get(k)}')
  a=r.get('addresses',{})
  for k in ['proposition_refs','gap_refs','debt_refs']: L.append(f'- {k}: '+', '.join(a.get(k,[])))
  L.append('- source_refs: '+', '.join(x.get('path','') for x in r.get('source_refs',[])));L.append('')
 VERDICT_MD.write_text('\n'.join(L)+'\n')
def validate():
 inp=load('v26/w9/verdict/generated/lane-d-verdict-input.json');errs=validate_verdict_input(inp)+validate_lane_d_input_for_lane_e(inp)
 pins=load('v26/w9/inventory/generated/baseline-source-pins.json');gaps=load('v26/w9/mapping/generated/open-gap-registry.json');debt=load('v26/w9/debt/generated/integration-debt-delta.json')
 dec=load('v26/w9/verdict/generated/reference-decisions.json');nxt=load('v26/w9/verdict/generated/reference-next-steps.json')
 add=[f'v26/w9/evidence/{RUN_ID}/integration-debt-delta.json'];ctx=build_validation_context([p.get('path') for p in pins.get('pins',[]) if p.get('path')],[g.get('id') for g in gaps.get('gaps',[])],debt,inp,add)
 errs+=validate_decisions(dec,ctx)+validate_next_steps(nxt,ctx,inp,debt)
 text=VERDICT_MD.read_text();ds=text.split('## W9 Decision Log',1)[1].split('## Recommended Next Steps',1)[0];ns=text.split('## Recommended Next Steps',1)[1]
 for r in dec['decisions']:
  for k in ['id','kind','subject','question','decision','rationale','status','non_authorization']:
   if str(r.get(k)) not in ds: errs.append(f'human decision parity missing {r["id"]} {k}')
 for r in nxt['recommendations']:
  for k in ['id','classification','action','rationale','non_authorization']:
   if str(r.get(k)) not in ns: errs.append(f'human next parity missing {r["id"]} {k}')
 if inp['w8_commit_branch_inspection'].get('commit_in_flight_committed_branch_hit') is True: errs.append('W8 committed branch inferred true')
 if errs:
  print('RESULT FAIL lane_d_offline_validation');[print('ERROR',e) for e in errs];return 1
 print('RESULT PASS lane_d_offline_validation');print(f'run_id={RUN_ID} decisions={len(dec["decisions"])} recommendations={len(nxt["recommendations"])}');return 0
if __name__=='__main__':
 if 'validate' in sys.argv: sys.exit(validate())
 build();sys.exit(validate())
