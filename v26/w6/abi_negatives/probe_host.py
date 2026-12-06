#!/usr/bin/env python3
"""Non-authoritative Lane C probes using the existing Lane B host binary in
read-only execution mode.  Writes only probe inputs/results inside abi_negatives/probes."""
from __future__ import annotations
import copy, hashlib, json, subprocess, sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
LANE = Path(__file__).resolve().parent
W6 = LANE.parent
ART = LANE / "artifacts"
OUT = LANE / "probes"
HOST = W6 / "host" / "target" / "debug" / "w6_host"
EXPECTED = W6 / "abi" / "expected_abi.json"
FLAGS_SHA = hashlib.sha256(b"lane-c-negative-probe-flags-v1").hexdigest()

def sha(b: bytes) -> str: return hashlib.sha256(b).hexdigest()
def rel(p: Path) -> str: return p.resolve().relative_to(ROOT).as_posix()
def write(p: Path, data: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(data)
def jwrite(p: Path, x: Any) -> None: write(p, (json.dumps(x,indent=2,sort_keys=True,ensure_ascii=False)+"\n").encode())

def load() -> dict[str,Any]: return json.loads((ART/"mutation-manifest.json").read_text())

def identity_record(e: dict[str,Any], fixture_id: str) -> dict[str,Any]:
    f=dict(e["frontend"]); f["flags_sha256"]=FLAGS_SHA
    return {
      "fixture_id": fixture_id,
      "artifact_role": e["artifact_role"],
      "frontend": f,
      "source_digest": e["lane_c_recipe_source_digest"],
      "descriptor_digest": e["descriptor"]["canonical_sha256"],
      "artifact_digest": e["artifact_digest_lane_c_recipe"],
      "component_sha256": e["component"]["sha256"],
      "cwasm_digest": e["cwasm"]["digest"],
      "abi_version": "w6-pgagent-fiber-step-result-v1",
      "profile": "standard32/cm32p2",
      "presentation_lane": e["presentation_lane"],
      "source_lane": e["source_lane"],
      "approval_id": e["approval_id_lane_c_recipe"],
      "attestation_id": e["attestation_id_lane_c_recipe"],
      "expected_runtime_result": e["expected_runtime_result"],
    }

def run_host(args: list[str], outpath: Path, cid: str) -> dict[str,Any]:
    cp=subprocess.run(args,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    write(outpath,cp.stdout)
    write(outpath.with_suffix(outpath.suffix+".stderr"),cp.stderr)
    try: report=json.loads(cp.stdout)
    except Exception: report={"parse_error":True,"stdout_preview":cp.stdout[:300].decode(errors="replace")}
    return {"probe_id":cid,"command":args,"exit_code":cp.returncode,"stderr_preview":cp.stderr[:300].decode(errors="replace"),"output_path":rel(outpath),"stage":report.get("stage"),"call":report.get("call"),"lifecycle":report.get("lifecycle"), "report": report}

def main() -> int:
    manifest=load(); entries={e["case_id"]:e for e in manifest["entries"]}
    ids=[]
    probe_specs=[]
    # Broad inspect coverage for every generated artifact.  Raw mode is used only where no cwasm can exist.
    for e in manifest["entries"]:
        cid=e["case_id"]
        mode="raw" if cid in {"V11","V14"} else "cwasm"
        probe_specs.append((cid,e,mode,"inspect",EXPECTED))
    # H->G representative directions required by adjudication: baseline artifact + mutated expectation copies.
    mutated=[]
    base_obj=json.loads(EXPECTED.read_text())
    v01=copy.deepcopy(base_obj); v01["exports"][0]["name"]="STEP"
    p=OUT/"expected-mutations"/"v01-hg.expected-abi.json"; jwrite(p,v01); mutated.append(("V01-HG-probe",p))
    v05=copy.deepcopy(base_obj); v05["exports"][0]["params"].append({"name":"extra","type":"u8"})
    p=OUT/"expected-mutations"/"v05-hg.expected-abi.json"; jwrite(p,v05); mutated.append(("V05-HG-probe",p))
    v11=copy.deepcopy(base_obj); v11["exports"][0]["async"]=True
    p=OUT/"expected-mutations"/"v11-hg.expected-abi.json"; jwrite(p,v11); mutated.append(("V11-HG-probe",p))
    v13=copy.deepcopy(base_obj); v13["abi_version"]="w2-pgagent-fiber-step-v1"
    p=OUT/"expected-mutations"/"v13-hg.expected-abi.json"; jwrite(p,v13); mutated.append(("V13-HG-probe",p))
    for fixture,e in list(entries.items()):
        ids.append(identity_record(e,"probe-"+fixture.lower()))
    # extra identities reused for HG probes point at baseline artifact/control coordinates.
    for name,_ in mutated:
        rec=identity_record(entries["baseline-wat-control"],"probe-"+name.lower())
        ids.append(rec)
    idpath=OUT/"identities.json"; jwrite(idpath,{"schema_version":"w6-identities-v1","records":ids})
    results=[]
    for cid,e,mode,op,expected_path in probe_specs:
        args=[rel(HOST),"inspect","--fixture-id","probe-"+cid.lower(),"--identities",rel(idpath),"--descriptor",e["descriptor"]["path"],"--expected-abi",rel(expected_path),"--component",e["component"]["path"],"--case-id",cid]
        if mode=="cwasm": args += ["--cwasm",e["cwasm"]["path"]]
        else: args += ["--mode","raw"]
        results.append(run_host(args,OUT/"inspect"/f"{cid.lower()}.json",cid.lower()+"-inspect"))
    for name,epath in mutated:
        base=entries["baseline-wat-control"]
        args=[rel(HOST),"inspect","--fixture-id","probe-"+name.lower(),"--identities",rel(idpath),"--descriptor",base["descriptor"]["path"],"--expected-abi",rel(epath),"--component",base["component"]["path"],"--cwasm",base["cwasm"]["path"],"--case-id",name,"--allow-host-expectation-mutation"]
        results.append(run_host(args,OUT/"inspect"/f"{name.lower()}.json",name.lower()))
    # Semantic-negative call over frozen C04 input.
    sem=entries["W6-SEM-01"]
    args=[rel(HOST),"call","--fixture-id","probe-w6-sem-01","--identities",rel(idpath),"--descriptor",sem["descriptor"]["path"],"--expected-abi",rel(EXPECTED),"--component",sem["component"]["path"],"--cwasm",sem["cwasm"]["path"],"--input","v26/w6/corpus/inputs/C04.bin","--case-id","W6-SEM-01-C04"]
    semcall=run_host(args,OUT/"call"/"w6-sem-01-c04.json","w6-sem-01-c04")
    results.append(semcall)
    # Oracle comparison.  Use exact output hex when host exposes it; otherwise digest-only mismatch evidence.
    sys.path.insert(0,str(W6/"oracle"))
    import oracle  # type: ignore
    inp=(ROOT/"v26/w6/corpus/inputs/C04.bin").read_bytes()
    correct=oracle.evaluate_bytes(inp,"c17")
    call=semcall.get("call") or {}
    obs_hex=call.get("output_hex")
    comparison={"comparison":"digest-only"}
    if obs_hex:
        comparison=oracle.compare_exact(inp,bytes.fromhex(obs_hex),"c17")
    else:
        comparison={
          "comparison":"mismatch" if call.get("output_sha256") and call.get("output_sha256")!=hashlib.sha256(correct.output or b"").hexdigest() else "not-run",
          "expected_sha256":hashlib.sha256(correct.output or b"").hexdigest(),
          "observed_sha256":call.get("output_sha256"),
          "reason":"host did not expose output hex; digest comparison used",
        }
    summary={"schema_version":"w6-lane-c-host-probes-v1","authoritative_gate":False,"raw_mode_note":"raw mode used only for V11/V14 parser-stage negatives and never as gate evidence","oracle_c04_comparison":comparison,"results":[{"probe_id":r["probe_id"],"exit_code":r["exit_code"],"stage":r["stage"],"call_kind":(r["call"] or {}).get("kind"),"output_path":r["output_path"],"command":r["command"]} for r in results]}
    jwrite(OUT/"probe-summary.json",summary)
    print(json.dumps(summary,indent=2,sort_keys=True))
    return 0 if all(r["exit_code"]==0 for r in results) else 1
if __name__=="__main__": sys.exit(main())
