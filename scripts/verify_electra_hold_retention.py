"""Proof that the next data-only rebuild preserves precisely the verified hold removal."""
import json,shutil,subprocess,tempfile,sys
from pathlib import Path
import stage_electra_scoped as core
import retain_electra_hold_requalification as r

def restore_candidate(staged,original,next_root):
    mf=original["files"]
    index_raw=subprocess.check_output(["git","-C",str(staged),"show","HEAD:"+core.INDEX])
    index=json.loads(index_raw)
    for p in [core.STATIC,r.DYNAMIC,core.INDEX,core.REVIEW]+[core.PREFIX+t["file"] for t in index["tiles"]]:
        dest=next_root/p;dest.parent.mkdir(parents=True,exist_ok=True)
        if p in (core.INDEX,core.REVIEW):
            dest.write_bytes(subprocess.check_output(["git","-C",str(staged),"show","HEAD:"+p]))
        else:shutil.copyfile(staged/p,dest)
        assert core.sha(dest.read_bytes())==mf[p]
def main():
    staged=Path(sys.argv[1]).resolve();old=json.loads((staged/core.DATA).read_bytes())
    original=json.loads(subprocess.check_output(["git","-C",str(staged),"show","HEAD:"+core.DATA]))
    proof=core.read(staged,old["files"],core.INDEX)[r.KEY]
    assert r.receipt(proof)["eligible"]==13
    with tempfile.TemporaryDirectory() as t:
        nxt=Path(t);restore_candidate(staged,original,nxt);before=original["files"].copy()
        report=r.retain(staged,nxt,old,original)
        assert report["released"]==13 and set(report["paths"])=={core.INDEX,core.REVIEW}
        assert set(k for k in before if before[k]!=original["files"][k])=={core.INDEX,core.REVIEW}
        assert original["files"]==old["files"]  # exact same replay result; all other source data unchanged
    original=json.loads(subprocess.check_output(["git","-C",str(staged),"show","HEAD:"+core.DATA]))
    with tempfile.TemporaryDirectory() as t:
        nxt=Path(t);restore_candidate(staged,original,nxt)
        d=core.read(nxt,original["files"],r.DYNAMIC)
        key=proof["groups"][0]["eligibleMembers"][0];d["enServicePdcIds"]=[k for k in d["enServicePdcIds"] if core.norm(k)!=key]
        core.write(nxt,original["files"],r.DYNAMIC,d)
        before=original["files"].copy();out=r.retain(staged,nxt,old,original)
        assert out["released"]==0 and "status changed" in out["requalificationHeld"] and original["files"]==before
    print("Exact independent next-rebuild retention, changed-status negative: PASS")
if __name__=="__main__":main()
