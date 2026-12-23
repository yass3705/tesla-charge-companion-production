import json,tempfile,pathlib,shutil,sys,unittest,copy
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
from prepare_exact_shell_data import prepare,verify_release,verify_current,dump,sha,BRIDGE,CONFIG,INDEX,CONTRACT
from package_v9_public_data import engine_fingerprint
class ExactShell(unittest.TestCase):
    def fixture(self,root):
        original=root/"original";live=root/"live";public=root/"public"
        original.mkdir();public.mkdir()
        def write(p,b):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
        for p,b in {BRIDGE:b"old bridge",INDEX:b"shell index",CONTRACT:dump({"snapshotId":"2026-12-22-r1"}),
                    "runtime/assets/v9/pricing-engine.js":b"pricing",
                    "runtime/assets/v9/session-engine.js":b"session",
                    "runtime/data/v9/old.json":b"obsolete",
                    "snapshot-inputs/FR/direct/one.json":b"old price","data/exchange_rates.json":b"xrates",
                    "control/index.html":b"control"}.items():write(original/p,b)
        cfg={"snapshotId":"2026-12-22-r1","observedCandidateSha":"b"*40,"runtimeFingerprint":"sha256:"+"c"*64}
        def indexed():
            return [{"path":p.relative_to(original).as_posix(),"bytes":p.stat().st_size,"sha256":sha(p.read_bytes())} for p in original.rglob("*") if p.is_file()]
        m={"schemaVersion":1,"policy":"fail-closed","snapshotId":cfg["snapshotId"],"files":indexed()}
        cfg["publicDataEngine"]=engine_fingerprint(m)
        write(original/CONFIG,dump(cfg));m["files"]=indexed();m["fileCount"]=len(m["files"]);m["bytes"]=sum(r["bytes"] for r in m["files"])
        write(original/"manifest.json",dump(m));shutil.copytree(original,live)
        files={"snapshot-inputs/FR/direct/one.json":b"exact fresh price","runtime/data/v9/new.json":b"new inventory","data/exchange_rates.json":b"new fx"}
        for p,b in files.items():write(public/p,b)
        md={"schemaVersion":1,"snapshotId":cfg["snapshotId"],"engine":cfg["publicDataEngine"],"files":{p:sha(b) for p,b in files.items()},"reveOverlay":{"runId":7}}
        write(public/"data-manifest.json",dump(md));write(public/"current.json",dump({"schemaVersion":1,"revision":"d"*40,"manifestSha256":sha(dump(md))}))
        bridge=root/"bridge.js";write(bridge,b"guardElectraDirectCongestion partitionElectraDirectPdcGroups")
        return original,public,live,bridge,md
    @patch("prepare_exact_shell_data.verify_candidate",lambda root:None)
    def test_exact_data_preservation_and_only_engine_rebind(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);original,public,live,bridge,old=self.fixture(root)
            out=root/"out"
            r=prepare(original,public,live,bridge,"2026-12-24-r2","a"*40,{"id":123},out)
            self.assertEqual(r["publicDataFileCount"],3);self.assertEqual(r["runtimeAssetsPreserved"],2)
            candidate=out/"v9-global-preview"
            self.assertFalse((candidate/"runtime/data/v9/old.json").exists())
            for p,d in old["files"].items():self.assertEqual(sha((candidate/p).read_bytes()),d)
            self.assertEqual((candidate/"runtime/assets/v9/pricing-engine.js").read_bytes(),b"pricing")
            self.assertEqual((candidate/"control/index.html").read_bytes(),b"control")
            self.assertNotEqual(r["oldEngine"],r["newEngine"])
            self.assertEqual(json.loads((out/"public-data-rebind.json").read_bytes())["reveOverlay"],old["reveOverlay"])
            verify_release(candidate,out);verify_current(public,"a"*40,out)
            with self.assertRaises(ValueError):verify_current(public,"c"*40,out)
            (candidate/"snapshot-inputs/FR/direct/one.json").write_bytes(b"tampered")
            with self.assertRaises(ValueError):verify_release(candidate,out)
    @patch("prepare_exact_shell_data.verify_candidate",lambda root:None)
    def test_rejects_live_source_and_public_data_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);original,public,live,bridge,old=self.fixture(root)
            (live/BRIDGE).write_bytes(b"other bridge")
            with self.assertRaises(ValueError):prepare(original,public,live,bridge,"2026-12-24-r2","a"*40,{"id":1},root/"out")
            shutil.copyfile(original/BRIDGE,live/BRIDGE)
            (public/"runtime/data/v9/new.json").write_bytes(b"tampered")
            with self.assertRaises(ValueError):prepare(original,public,live,bridge,"2026-12-24-r2","a"*40,{"id":1},root/"out")
if __name__=="__main__":unittest.main()
