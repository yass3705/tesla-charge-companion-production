import json
from pathlib import Path
import tempfile
import unittest

from scripts import guarded_tcc_exact_release as cut
from scripts import tcc_refresh_exact_handoff_resolver as resolver


class VerifyCutoverAndRollback(unittest.TestCase):
    def make_tree(self,p):
        p.mkdir()
        cut.git(p,"init","-q")
        cut.git(p,"config","user.name","TCC Test")
        cut.git(p,"config","user.email","test@example.invalid")
        old_sha=cut.sha(b"old")
        cut.write(p/"data-manifest.json",{"engine":"f"*64,"files":{"old.json":old_sha}})
        (p/"old.json").write_bytes(b"old")
        old_pointer={"schemaVersion":1,"revision":"c"*40,
                     "manifestSha256":cut.sha((p/"data-manifest.json").read_bytes())}
        cut.write(p/"current.json",old_pointer)
        cut.git(p,"add","-A")
        cut.git(p,"commit","-qm","Incumbent")
        return cut.git(p,"rev-parse","HEAD"),old_pointer

    def test_exact_git_cas_local_tree_and_rollback(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            tree=root/"repo"
            old,old_pointer=self.make_tree(tree)
            source=root/"new"
            source.mkdir()
            (source/"new.json").write_bytes(b"new")
            new={"engine":"e"*64,"files":{"new.json":cut.sha(b"new")}}
            cut.write(source/"data-manifest.json",new)
            public_sha=cut.sha((source/"data-manifest.json").read_bytes())
            shell={p:"d"*64 for p in cut.ALLOWLIST["assets"]}
            ptr={"branchTip":old,"pointer":old_pointer}
            candidate={"engine":"e"*64,"siteManifestSha256":"a"*64,"publicManifestSha256":public_sha,
                       "head":"1"*40,"shell":shell}
            plan={"candidate":candidate,"oldLive":ptr,"approvalRequired":{"proof":"test"},
                  "candidateSnapshotId":"2026-12-19-r50483344124","rollback":{"verified":True}}
            with self.assertRaisesRegex(ValueError,"CAS"):
                cut.stage_revision(tree,source,{**plan,"oldLive":{**ptr,"branchTip":"0"*40}},123)
            with self.assertRaisesRegex(ValueError,"bytes differ"):
                (source/"new.json").write_bytes(b"wrong")
                cut.stage_revision(tree,source,plan,123)
            # Restore isolated failed trial's worktree, then stage the correct candidate.
            cut.git(tree,"reset","--hard",old)
            (source/"new.json").write_bytes(b"new")
            proof=cut.stage_revision(tree,source,plan,123)
            new_head=cut.git(tree,"rev-parse","HEAD")
            self.assertEqual(cut.git(tree,"rev-list","--count",old+".."+new_head),"2")
            self.assertEqual(cut.sha(cut.canon(proof["receipt"])),proof["receiptSha256"])
            self.assertEqual(cut.doc(tree/"current.json"),proof["receipt"]["resultingPointer"])
            self.assertFalse((tree/"old.json").exists())
            with self.assertRaisesRegex(ValueError,"CAS"):
                cut.restore_local_tree(tree,old,"0"*40)
            rolled=cut.restore_local_tree(tree,old,new_head)
            self.assertEqual(cut.git(tree,"rev-parse",rolled+"^{tree}"),cut.git(tree,"rev-parse",old+"^{tree}"))
            self.assertEqual(cut.doc(tree/"current.json"),old_pointer)
            self.assertTrue((tree/"old.json").exists())
            self.assertEqual(cut.git(tree,"rev-parse",rolled+"^"),new_head)

    def test_explicit_approval_binds_both_hashes_tip_and_frontier(self):
        req={"siteManifestSha256":"a"*64,"publicManifestSha256":"b"*64,
             "expectedPublicTip":"c"*40,"observedReveFrontier":99}
        p={"readyForActivation":True,"approvalRequired":req}
        cut.require_approval(p,"a"*64,"b"*64,"c"*40,99)
        for args in (("9"*64,"b"*64,"c"*40,99),("a"*64,"b"*64,"c"*40,100)):
            with self.assertRaisesRegex(ValueError,"explicitly approved"):
                cut.require_approval(p,*args)
        with self.assertRaisesRegex(ValueError,"explicitly approved"):
            cut.require_approval({**p,"readyForActivation":False},"a"*64,"b"*64,"c"*40,99)


class VerifyProductionResolverProjection(unittest.TestCase):
    def test_exact_guard_continues_after_signed_descendant_and_rejects_half_cutover(self):
        shell={p:"d"*64 for p in cut.ALLOWLIST["assets"]}
        rec={"version":1,"publication":True,"deploymentRun":123,"approvedArtifact":True,
             "engineCommit":"a"*40,"engine":"e"*64,"shell":shell,"siteManifestSha256":"0"*64,
             "publicManifestSha256":"b"*64,"candidateSnapshotId":"2026-12-19-r50483344124",
             "resultingPointer":{"schemaVersion":1,"revision":"c"*40,"manifestSha256":"b"*64}}
        envelope={"receipt":rec,"receiptSha256":cut.sha(cut.canon(rec))}
        repo={"full_name":cut.REPO}
        action={"id":123,"path":cut.PROPOSED_WRITER,"repository":repo,"head_repository":repo,
                "head_branch":"main","event":"workflow_dispatch","run_attempt":1,"conclusion":"success"}
        job={"name":"cutover","conclusion":"success",
             "steps":[{"name":step,"conclusion":"success"} for step in resolver.REQUIRED_STEPS]}
        observed={"engine":"e"*64,"shell":shell,"snapshotId":rec["candidateSnapshotId"],
                  "freshDataTip":"f"*40}
        self.assertEqual(resolver.verify_durable(envelope,observed,action,job,True),"a"*40)
        with self.assertRaisesRegex(ValueError,"outside"):
            resolver.verify_durable(envelope,observed,action,job,False)
        with self.assertRaisesRegex(ValueError,"outside"):
            resolver.verify_durable(envelope,{**observed,"engine":"f"*64},action,job,True)
        with self.assertRaisesRegex(ValueError,"origin"):
            resolver.verify_durable(envelope,observed,{**action,"event":"pull_request"},job,True)
        with self.assertRaisesRegex(ValueError,"malformed"):
            resolver.verify_durable({**envelope,"receiptSha256":"7"*64},observed,action,job,True)


if __name__=="__main__":
    unittest.main()
