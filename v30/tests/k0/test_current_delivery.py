#!/usr/bin/env python3
"""K0.7 receipt seam controls; no engine execution or cold-closure claim."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

from test_engine_admission import LOCK, admit_delivery, canonical


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def require_refused(label, code, fn, observations):
    try:
        fn()
    except ValueError as e:
        if str(e) != code:
            raise RuntimeError((label, str(e), code)) from None
    else:
        raise RuntimeError(f"unexpected acceptance: {label}")
    observations[label]=code


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--historical-receipt",type=Path,required=True)
    p.add_argument("--new-delivery",type=Path,required=True)
    p.add_argument("--producer-sha256",required=True)
    p.add_argument("--output-parent",type=Path,required=True)
    args=p.parse_args()
    os.umask(0o077)
    root=Path(tempfile.mkdtemp(prefix="k07-receipt-controls-",dir=args.output_parent)).resolve()
    assert digest(LOCK.read_bytes())=="98990fc3afb648d038f62457691782e4e120effc810e0a47cb6b01571c5d9f73"
    lock=json.loads(LOCK.read_bytes())
    reference,new=args.historical_receipt,args.new_delivery
    expected=args.producer_sha256
    doc=json.loads((new/"build.json").read_bytes())
    kw={"historical_receipt":reference,"current_sha256":expected}
    old=admit_delivery(lock,reference.parent)
    valid=admit_delivery(lock,new,**kw)
    assert all(old[mode].read_bytes()==valid[mode].read_bytes() for mode in old)
    results={}
    def clone(label):
        target=root/label
        shutil.copytree(new,target)
        return target
    def reject_doc(label,code,change):
        target=clone(label)
        forged=copy.deepcopy(doc)
        change(forged)
        raw=canonical(forged)+b"\n"
        (target/"build.json").write_bytes(raw)
        # Even a caller-supplied hash for these exact forged bytes must not suffice.
        require_refused(label,code,lambda:admit_delivery(lock,target,historical_receipt=reference,current_sha256=digest(raw)),results)
    require_refused("legacy-default-rejects-new","ARTIFACT_PROVENANCE",lambda:admit_delivery(lock,new),results)
    require_refused("wrong-producer-digest","CURRENT_RECEIPT_PIN",lambda:admit_delivery(lock,new,**(kw|{"current_sha256":"0"*64})),results)
    # Keep the same pinned receipt and same manifest bytes, but place a changed
    # lock at its manifest-declared path in a new private synthetic root.
    source_root=root/"producer-drift"
    manifest_source=LOCK.parents[1]/"manifest.toml"
    source_manifest=source_root/"v30/contracts/manifest.toml"
    source_manifest.parent.mkdir(parents=True)
    shutil.copyfile(manifest_source,source_manifest)
    changed_lock=source_root/"v30/contracts/build/vigoo.lock"
    changed_lock.parent.mkdir()
    changed_lock.write_bytes((manifest_source.parent/"build/vigoo.lock").read_bytes()+b"\n")
    require_refused("current-producer-input-drift","CURRENT_RECEIPT_INPUTS",
                    lambda:admit_delivery(lock,new,manifest=source_manifest,root=source_root,**kw),results)
    require_refused("historical-replay-as-current","CURRENT_RECEIPT_MANIFEST",lambda:admit_delivery(lock,reference.parent,**(kw|{"current_sha256":lock["artifact_report_sha256"]})),results)
    require_refused("reference-not-locked","HISTORICAL_RECEIPT_PIN",lambda:admit_delivery(lock,new,**(kw|{"historical_receipt":new/"build.json"})),results)
    reject_doc("missing-rejection", "CURRENT_RECEIPT_SEMANTICS", lambda d:d["negatives"].pop("decoded-import"))
    reject_doc("missing-build-cell", "CURRENT_RECEIPT_SEMANTICS", lambda d:d["rounds"].pop())
    reject_doc("boolean-not-a-return-code", "CURRENT_RECEIPT_SEMANTICS", lambda d:d["rounds"][0].update(check=False))
    reject_doc("forgotten-source-provenance", "CURRENT_RECEIPT_SEMANTICS", lambda d:d["provenance"].pop("compiler_source_sha256"))
    target=clone("duplicate-json-member")
    raw=(target/"build.json").read_bytes(); raw=b'{"schema":"untrusted",'+raw[1:]; (target/"build.json").write_bytes(raw)
    require_refused("duplicate-json-member","CURRENT_RECEIPT_PIN",lambda:admit_delivery(lock,target,**(kw|{"current_sha256":digest(raw)})),results)
    target=clone("asset-altered"); (target/"direct.wasm").write_bytes(b"not wasm")
    require_refused("asset-altered","ARTIFACT_DRIFT",lambda:admit_delivery(lock,target,**kw),results)
    target=clone("extra-asset"); (target/"unrequested.txt").write_text("extra")
    require_refused("extra-asset","CURRENT_DELIVERY_FILE_SET",lambda:admit_delivery(lock,target,**kw),results)
    print(json.dumps({"schema":"v30-k0-7-current-delivery-admission-v1","status":"pass",
                      "engine_execution":False,"full_k0_7_pass":False,"historical_report_sha256":lock["artifact_report_sha256"],
                      "current_report_sha256":expected,"artifact_sha256":lock["artifact_sha256"],"refusals":results},sort_keys=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
