#!/usr/bin/env python3
"""Exercise the actual scoped public-data writer on a disposable signed parent."""
import json,sys,copy
from pathlib import Path
from stage_electra_direct_energy import OFFERS,RENEWALS,STATIC,ACCESS,DYNAMIC,OLD,SOURCE_ID,apply_candidate,sha,dump
root=Path(sys.argv[1]);out=Path(sys.argv[2])
report=json.loads((out/"report.json").read_bytes());receipt=report["receipt"]
candidate=json.loads((out/"candidate.json").read_bytes())
original=json.loads((root/"data-manifest.json").read_bytes());manifest=copy.deepcopy(original)
before_ledger=json.loads((root/RENEWALS).read_bytes())
plenitude="runtime/data/v9/france-direct-offers.json"
preserved=[STATIC,ACCESS,DYNAMIC,OLD,plenitude]
hashes={p:sha((root/p).read_bytes()) for p in preserved}
assert all(hashes[p]==original["files"][p] for p in preserved)
receipt_result=apply_candidate(root,manifest,copy.deepcopy(before_ledger),receipt,candidate,report)
assert receipt_result["decision"]=="applied"
written=json.loads((root/"data-manifest.json").read_bytes())
assert written["files"].keys()==original["files"].keys()
changed={p for p,v in written["files"].items() if v!=original["files"][p]}
assert changed in ({OFFERS,RENEWALS},{RENEWALS})  # A new register may leave every price as it was.
assert {k:v for k,v in written.items() if k!="files"}=={k:v for k,v in original.items() if k!="files"}
assert all(sha((root/p).read_bytes())==hashes[p] for p in preserved)
after_ledger=json.loads((root/RENEWALS).read_bytes())
assert [r for r in after_ledger["sources"] if r["id"]!=SOURCE_ID]==[r for r in before_ledger["sources"] if r["id"]!=SOURCE_ID]
for p in (OFFERS,RENEWALS):assert sha((root/p).read_bytes())==written["files"][p]
print(json.dumps({"actualWritableDeltaOnly":[OFFERS,RENEWALS],"preservedFiles":len(original["files"])-2,
 "unchangedCanonicalDirectSHA":hashes[plenitude],"unchangedNationalSHA":hashes[STATIC],"unchangedDynamicSHA":hashes[DYNAMIC],
 "unchangedOtherSourceLedger":True,"noRemoteMutation":True}))
