"""Synthetic provenance tests; no actual native acquisition claimed."""
import datetime as dt
import io,json,zipfile,unittest,sys,pathlib
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]/"scripts/v9"))
import de_mobidata_native_admission as a
from de_mobidata_readonly_admission import sha
def encode(x):return json.dumps(x).encode()
def build_fixture(native=True):
    start="2026-12-25T10:37:00+00:00";end="2026-12-25T10:38:00+00:00"
    origin={"GITHUB_REPOSITORY":a.REPO,"GITHUB_REF":"refs/heads/main","GITHUB_EVENT_NAME":"schedule","GITHUB_WORKFLOW_REF":a.REPO+"/"+a.WORKFLOW+"@refs/heads/main","GITHUB_RUN_ID":"1","GITHUB_RUN_ATTEMPT":"1","GITHUB_SHA":"b"*40}
    raw=b'{}'
    receipt={"source":"datex2_wirelane","locationId":"382083","complete":True,"schema":"tcc/mobidata-wirelane-native-acquisition/v1",
        "origin":origin,"retrievalStartedAt":start,"retrievalEndedAt":end,"requests":[{"file":"sources.json","status":200,"bytes":len(raw),"sha256":sha(raw)}]}
    if not native: receipt.pop("origin")
    z=io.BytesIO()
    with zipfile.ZipFile(z,"w") as f:
        f.writestr("preflight.json",encode({"runId":"1","state":"allowed"}))
        f.writestr("raw/receipt.json",encode(receipt))
        f.writestr("raw/sources.json",raw)
    archive=z.getvalue()
    run={"repository":{"id":a.REPO_ID,"full_name":a.REPO},"head_repository":{"id":a.REPO_ID},
        "path":a.WORKFLOW,"event":"schedule","head_branch":"main","status":"completed","conclusion":"success",
        "run_attempt":1,"id":1,"head_sha":"b"*40,"updated_at":end,"workflow_id":a.WORKFLOW_ID}
    job={"name":"collect","run_id":1,"head_sha":"b"*40,"run_attempt":1,"conclusion":"success","started_at":start,"completed_at":end,
         "steps":[{"name":n,"conclusion":"success"} for n in ("Verify native daily cooldown and prior refusals","Collect exact public source scope","Retain both complete and stopped attempts")]}
    jobs={"total_count":1,"jobs":[job]}
    artifact={"id":2,"name":a.ARTIFACT,"expired":False,"workflow_run":{"id":1,"repository_id":a.REPO_ID,"head_repository_id":a.REPO_ID,"head_branch":"main","head_sha":"b"*40},"digest":"sha256:"+sha(archive),"created_at":end}
    sources={"fixture.py":b"fixture"}
    lineage={"status":"ahead","behind_by":0,"base_commit":{"sha":a.APPROVED_MERGE},"merge_base_commit":{"sha":a.APPROVED_MERGE},"url":f"https://api.github.com/repos/{a.REPO}/compare/{a.APPROVED_MERGE}...{run['head_sha']}"}
    return run,jobs,artifact,archive,sources,lineage
class Provenance(unittest.TestCase):
    def assert_ok(self,x):
        with patch.object(a,"APPROVED_CODE",{"fixture.py":sha(b"fixture")}):
            return a.verify_native(*x)
    def test_synthetic_native_provenance(self):
        p,raw=self.assert_ok(build_fixture())
        self.assertEqual(p["run"],1);self.assertEqual(raw["sources.json"],b"{}")
    def test_local_capture_is_not_native(self):
        with self.assertRaises((ValueError, KeyError)):self.assert_ok(build_fixture(False))
    def test_wrong_workflow(self):
        x=build_fixture();x[0]["path"]="other.yml"
        with self.assertRaises(ValueError):self.assert_ok(x)
    def test_wrong_artifact_run(self):
        x=build_fixture();x[2]["workflow_run"]["id"]=7
        with self.assertRaises(ValueError):self.assert_ok(x)
    def test_artifact_tamper(self):
        x=build_fixture();x[2]["digest"]="sha256:"+"0"*64
        with self.assertRaises(ValueError):self.assert_ok(x)
    def test_unreviewed_executed_code(self):
        x=build_fixture();x[4]["fixture.py"]=b"changed"
        with self.assertRaises(ValueError):self.assert_ok(x)
    def test_failed_step(self):
        x=build_fixture();x[1]["jobs"][0]["steps"][1]["conclusion"]="failure"
        with self.assertRaises(ValueError):self.assert_ok(x)
    def test_wrong_lineage(self):
        x=build_fixture();x[5]["merge_base_commit"]["sha"]="c"*40
        with self.assertRaises(ValueError):self.assert_ok(x)
    def test_rerun(self):
        x=build_fixture();x[0]["run_attempt"]=2
        with self.assertRaises(ValueError):self.assert_ok(x)
if __name__=="__main__":unittest.main()
