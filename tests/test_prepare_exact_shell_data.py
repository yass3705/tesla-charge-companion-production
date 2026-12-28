import json,tempfile,pathlib,shutil,sys,unittest,copy
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"scripts"))
from prepare_exact_shell_data import prepare,interrupted,verify_release,verify_current,dump,sha,BRIDGE,CONFIG,INDEX,CONTRACT
from package_v9_public_data import engine_fingerprint
class ExactShell(unittest.TestCase):
    def fixture(self,root,served=b"old bridge"):
        original=root/"original";live=root/"live";public=root/"public"
        original.mkdir();public.mkdir()
        def write(p,b):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b)
        for p,b in {BRIDGE:served,INDEX:b"shell index",CONTRACT:dump({"snapshotId":"2026-12-22-r1"}),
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
    def engine(self,root):
        served=b"served guardElectraDirectCongestion partitionElectraDirectPdcGroups"
        original,public,live,_,old=self.fixture(root,served)
        a="runtime/assets/v9/session-engine.js"
        src=root/"repo/runtime-overrides/assets/v9/session-engine.js";src.parent.mkdir(parents=True);src.write_bytes(b"faster session")
        pins={a:("runtime-overrides/assets/v9/session-engine.js",sha(b"session"),sha(b"faster session"))}
        return original,public,live,old,a,src,pins
    @patch("prepare_exact_shell_data.verify_candidate",lambda root:None)
    def test_reviewed_engine_release_moves_only_pinned_modules(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);original,public,live,old,a,src,pins=self.engine(root);out=root/"out"
            with patch("prepare_exact_shell_data.REVIEWED_ENGINE_ASSETS",pins):
                r=prepare(original,public,live,original/BRIDGE,"2026-12-24-r2","a"*40,{"id":1},out,root/"repo")
                self.assertEqual(list(r["changedRuntimeAssets"]),[a]);self.assertEqual(r["runtimeAssetsPreserved"],1)
                candidate=out/"v9-global-preview"
                self.assertEqual((candidate/a).read_bytes(),b"faster session")
                self.assertEqual((candidate/BRIDGE).read_bytes(),(original/BRIDGE).read_bytes())
                for p,d in old["files"].items():self.assertEqual(sha((candidate/p).read_bytes()),d)
                verify_current(public,"a"*40,out)
                (candidate/a).write_bytes(b"tampered")
                with self.assertRaises(ValueError):verify_release(candidate,out)
            # Same receipt, other reviewed set: refused.
            with self.assertRaises(ValueError):verify_release(candidate,out)
    @patch("prepare_exact_shell_data.verify_candidate",lambda root:None)
    def test_interrupted_release_is_prepared_again_on_the_newer_data(self):
        with tempfile.TemporaryDirectory() as td:
            root=pathlib.Path(td);original,public,live,old,a,src,pins=self.engine(root);out=root/"first"
            source={"id":5,"workflow_run":{"id":1}}
            with patch("prepare_exact_shell_data.REVIEWED_ENGINE_ASSETS",pins):
                self.assertIsNone(interrupted(original,live,old["engine"])) # site and data agree
                first=prepare(original,public,live,original/BRIDGE,"2026-12-24-r2","a"*40,source,out,root/"repo")
                # The site is deployed, then another publication moves the data before the rebind.
                served=out/"v9-global-preview"
                (public/"runtime/data/v9/new.json").write_bytes(b"later lot")
                md={**old,"files":{**old["files"],"runtime/data/v9/new.json":sha(b"later lot")}}
                (public/"data-manifest.json").write_bytes(dump(md))
                (public/"current.json").write_bytes(dump({"schemaVersion":1,"revision":"e"*40,"manifestSha256":sha(dump(md))}))
                with self.assertRaises(ValueError):verify_current(public,"f"*40,out)
                with self.assertRaises(ValueError):prepare(served,public,served,original/BRIDGE,"2026-12-24-r3","f"*40,{"id":6},root/"no",root/"repo")
                waiting=interrupted(out,served,old["engine"])
                self.assertEqual((waiting["prepRun"],waiting["siteManifestSHA"]),(2,first["candidateManifestSHA"]))
                again=root/"again"
                with self.assertRaises(ValueError):prepare(original,public,served,original/BRIDGE,"2026-12-24-r3","f"*40,{"id":6},root/"no",root/"repo",waiting)
                r=prepare(original,public,served,original/BRIDGE,"2026-12-24-r3","f"*40,source,again,root/"repo",waiting)
                self.assertEqual((r["oldEngine"],r["newEngine"]),(first["oldEngine"],first["newEngine"]))
                self.assertEqual(r["resumed"]["shellHashes"][CONFIG],sha((served/CONFIG).read_bytes()))
                self.assertEqual((again/"v9-global-preview/runtime/data/v9/new.json").read_bytes(),b"later lot")
                verify_current(public,"f"*40,again)
                # Any other gap between the site and the data is refused.
                with self.assertRaises(ValueError):interrupted(out,served,"9"*64)
                with self.assertRaises(ValueError):interrupted(original,served,old["engine"])
    @patch("prepare_exact_shell_data.verify_candidate",lambda root:None)
    def test_engine_release_rejects_unreviewed_module_served_drift_or_new_bridge(self):
        for case in ("module","served","bridge"):
            with tempfile.TemporaryDirectory() as td:
                root=pathlib.Path(td);original,public,live,old,a,src,pins=self.engine(root);bridge=original/BRIDGE
                if case=="module":src.write_bytes(b"unreviewed")
                elif case=="served":pins={a:(pins[a][0],"0"*64,pins[a][2])}
                else:bridge=root/"bridge.js"
                with patch("prepare_exact_shell_data.REVIEWED_ENGINE_ASSETS",pins),self.assertRaises(ValueError):
                    prepare(original,public,live,bridge,"2026-12-24-r2","a"*40,{"id":1},root/"out",root/"repo")
    def test_reviewed_pins_match_the_repository(self):
        from prepare_exact_shell_data import REVIEWED_ENGINE_RELEASES
        repo=pathlib.Path(__file__).resolve().parents[1]
        self.assertEqual([len(r) for r in REVIEWED_ENGINE_RELEASES],[3,1,2,1,1,2,2,1])
        latest={source:after for release in REVIEWED_ENGINE_RELEASES for source,_,after in release.values()}
        for source,after in latest.items():self.assertEqual(sha((repo/source).read_bytes()),after)
    def test_releases_add_up_on_the_last_full_build(self):
        from prepare_exact_shell_data import REVIEWED_ENGINE_RELEASES as R,pinned
        from tcc_shell_only_release import engine_state
        ENGINE="runtime/assets/v9/pricing-engine.js"
        base={"run":1,"head":"b"*40};pin={"receipt":{"sourceArtifact":{"workflow_run":{"id":9,"head_sha":"c"*40}}}}
        self.assertEqual(engine_state(pin,{}),({"run":9,"head":"c"*40},{}))
        self.assertEqual(engine_state({**pin,"engineBase":base},pinned(R[0])),(base,pinned(R[0])))
        both={**pinned(R[0]),**pinned(R[1])}
        self.assertEqual(engine_state({**pin,"engineBase":base,"engineReleases":2},pinned(R[1])),(base,both))
        self.assertEqual(engine_state({**pin,"engineBase":base,"engineReleases":2},{}),(base,both))
        self.assertEqual(R[2][ENGINE][1],R[1][ENGINE][2]) # each release starts from the bytes of the previous one
        self.assertEqual(engine_state({**pin,"engineBase":base,"engineReleases":3},pinned(R[2])),(base,{**both,**pinned(R[2])}))
        for bad,changed in (({"engineBase":base,"engineReleases":2},pinned(R[0])),({"engineReleases":1},pinned(R[0])),({"engineBase":base,"engineReleases":3},pinned(R[1])),({"engineBase":base,"engineReleases":len(R)+1},{}),({},pinned(R[0]))):
            with self.assertRaises(ValueError):engine_state({**pin,**bad},changed)
if __name__=="__main__":unittest.main()
