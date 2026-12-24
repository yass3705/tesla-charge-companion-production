"""Carry the exact last independently qualified Electra Direct scopes into a data-only build.
No provider access; reuse the current signed public receipt as the native writer does."""
import argparse,json
from pathlib import Path
from package_v9_public_data import engine_fingerprint
from prepare_reve_ui_handoff import live_tip,read_live,read
from retain_electra_direct_energy import retain
from verify_candidate_manifest import main as verify
from stage_electra_direct_energy import OFFERS,RENEWALS

def apply(root,expected):
    verify(root)
    tip=live_tip();pointer,public,_=read_live(tip)
    path=root/"manifest.json";m=json.loads(path.read_bytes())
    indexed={r["path"]:r for r in m["files"]}
    if public["engine"]!=expected or engine_fingerprint(m)!=expected:
        raise ValueError("Exact shell-only engine differs from data-only candidate")
    change=retain(root,public["files"],{p:r["sha256"] for p,r in indexed.items()},lambda p:read(pointer["revision"],p))
    if change and set(change)!={OFFERS,RENEWALS}:raise ValueError("Unexpected native Electra retention scope")
    for p,row in change.items():indexed[p].update(row)
    if change:
        m["bytes"]=sum(r["bytes"] for r in m["files"])
        path.write_text(json.dumps(m,ensure_ascii=False,separators=(",",":"))+"\n")
    if engine_fingerprint(m)!=expected:raise ValueError("Electra retention altered the engine")
    verify(root)
    print(json.dumps({"retainedNativeElectraFiles":list(change),"currentSourceRevision":pointer["revision"],"engine":expected}))
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--root",type=Path,required=True);p.add_argument("--engine",required=True)
    a=p.parse_args();apply(a.root,a.engine)
