"""Isolated exact restoration of the previously admitted 89 Electroverse offers.
The workflow, not this script, controls owner approval, shared lock, and final CAS.
"""
import json
from pathlib import Path
from collections import defaultdict
import sys
import time
from ev_fr_preserve_native import (LEGACY_V1_PDCS, PREFIX, REVIEW, admitted,
                                    checked, digest, encode, offer_tiles, preserve)

PRIOR="ac44eeff0dbf53ed04dde22d632dd38caea5fa20"
REPLACEMENTS={"electroverse-evse:1640850:2205952","electroverse-evse:1640850:2205953"}
ADDITIONS={"local-preview:"+p for p in LEGACY_V1_PDCS}
def verified_manifest(root):
    content=(root/"data-manifest.json").read_bytes()
    pointer=json.loads((root/"current.json").read_bytes())
    if pointer["manifestSha256"]!=digest(content):raise ValueError("Invalid public pointer")
    return json.loads(content)
def by_id(root,manifest):
    _,tiles=offer_tiles(root,manifest["files"])
    out=defaultdict(list)
    for name,tile in tiles.items():
        for row in tile["emspOffers"]:
            out[row["id"]].append((name,row))
    return dict(out)
def stage(prior,current):
    old=verified_manifest(prior);new=verified_manifest(current)
    before_files=dict(new["files"])
    before=by_id(current,new);baseline=by_id(prior,old)
    expected=ADDITIONS|REPLACEMENTS
    assert len(expected)==89 and expected <= baseline.keys()
    for key in expected:
        assert len(baseline[key])==1
        row=baseline[key][0][1]
        assert admitted(row) and checked(row)<=time.time() and time.time()-checked(row)<7*86400
    assert not (ADDITIONS & before.keys())
    assert REPLACEMENTS<=before.keys() and all(len(before[k])==1 for k in REPLACEMENTS)
    result=preserve(prior,current,old,new)
    assert result and result["held"]==[]
    assert result["counts"]=={"restored_missing":87,"replaced_older":2}
    after=by_id(current,new)
    before_count=sum(map(len,before.values()));after_count=sum(map(len,after.values()))
    assert after_count==before_count+87 and after.keys()-before.keys()==ADDITIONS and not(before.keys()-after.keys())
    assert {k for k in before if before[k]!=after[k]}==REPLACEMENTS
    assert all(after[k]==baseline[k] for k in expected)
    files=sorted(k for k in new["files"] if new["files"][k]!=before_files[k])
    assert set(files)=={PREFIX+baseline[k][0][0] for k in expected}|{PREFIX+"manifest.json",REVIEW}
    data=encode(new)
    (current/"data-manifest.json").write_bytes(data)
    return {"publication":False,"prior":PRIOR,"candidateSha":digest(data),"retained":before_count,"after":after_count,
            "restored":87,"replacements":2,"files":files+["data-manifest.json"],"identityHolds":0}
if __name__=="__main__":
    print(json.dumps(stage(Path(sys.argv[1]),Path(sys.argv[2])),separators=(",",":")))
