#!/usr/bin/env python3
"""Verify repeated gen_negatives.py generation is byte-deterministic.
Writes only this report outside artifacts; the generator itself writes artifacts/."""
from __future__ import annotations
import hashlib, json, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
LANE=Path(__file__).resolve().parent
ART=LANE/"artifacts"
GEN=LANE/"gen_negatives.py"
OUT=LANE/"determinism-report.json"

def sha(b:bytes)->str:return hashlib.sha256(b).hexdigest()
def inventory():
    items={}
    for p in sorted(x for x in ART.rglob("*") if x.is_file()):
        items[p.relative_to(ART).as_posix()]={"sha256":sha(p.read_bytes()),"size_bytes":p.stat().st_size}
    return items
before=inventory()
cp=subprocess.run([sys.executable,str(GEN),"--out",str(ART)],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
after=inventory()
diff=[]
for path in sorted(set(before)|set(after)):
    if before.get(path)!=after.get(path): diff.append({"path":path,"before":before.get(path),"after":after.get(path)})
report={
 "schema_version":"w6-lane-c-negative-determinism-v1",
 "command":"uv run --frozen python v26/w6/abi_negatives/verify_determinism.py",
 "generator_invocation_exit_code":cp.returncode,
 "generator_stdout_sha256":sha(cp.stdout),
 "generator_stderr_sha256":sha(cp.stderr),
 "file_count_before":len(before),
 "file_count_after":len(after),
 "changed_or_added_or_removed_count":len(diff),
 "byte_deterministic":cp.returncode==0 and before==after,
 "differences":diff,
 "artifact_sha256_summary":{path:meta["sha256"] for path,meta in sorted(after.items()) if path.endswith((".wasm",".cwasm",".json"))},
}
OUT.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
print(json.dumps({k:report[k] for k in ("generator_invocation_exit_code","file_count_before","file_count_after","changed_or_added_or_removed_count","byte_deterministic")},indent=2,sort_keys=True))
sys.exit(0 if report["byte_deterministic"] else 1)
