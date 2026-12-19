"""Synthetic future receipt tests; the live workflow never imports the proposed resolver."""
import copy
import unittest

from scripts import verify_tcc_exact_pages_readonly as handoff


class TestProposedResolver(unittest.TestCase):
    def setUp(self):
        self.public="2"*64
        self.shell={key:"3"*64 for key in handoff.ALLOWLIST["assets"]}
        self.receipt={"publication":True,"deploymentRun":123,"approvedArtifact":True,
                      "engineCommit":"a"*40,"engine":"4"*64,"shell":self.shell,
                      "expectPreviousTip":"d"*40,
                      "siteManifestSha256":"1"*64,"publicManifestSha256":self.public,
                      "resultingPointer":{"schemaVersion":1,"revision":"b"*40,"manifestSha256":self.public}}
        self.proof={"id":123,"repository":handoff.REPO,"path":handoff.PROPOSED_WRITER,
                    "branch":"main","event":"workflow_dispatch","attempt":1,"conclusion":"success","deployedJob":True}
        self.observed={"engine":"4"*64,"shell":copy.deepcopy(self.shell),
                       "pointer":copy.deepcopy(self.receipt["resultingPointer"])}

    def resolve(self,receipt=None,proof=None,observed=None,*,override_sha=None):
        data=receipt or self.receipt
        signed=handoff.sha(handoff.canon(data))
        official={**(proof or self.proof),"signedReceiptDigest":signed}
        return handoff.approved_future_resolver(data,override_sha or signed,official,observed or self.observed)

    def test_exact_main_signed_release_is_resolvable(self):
        self.assertEqual(self.resolve(),"a"*40)

    def test_old_independent_preview_or_pr_cannot_authorize_refresh(self):
        for difference in ({"event":"pull_request"},{"path":handoff.LEGACY_WRITER},
                           {"branch":"qualify/final-tcc-v9-20261219"},{"deployedJob":False}):
            with self.subTest(difference=difference),self.assertRaisesRegex(ValueError,"provenance"):
                self.resolve(proof={**self.proof,**difference})
        with self.assertRaisesRegex(ValueError,"provenance"):
            self.resolve(receipt={**self.receipt,"publication":False})

    def test_tampering_or_half_cutover_is_fail_closed(self):
        with self.assertRaisesRegex(ValueError,"integrity"):
            self.resolve(override_sha="2"*64)
        changed={**self.observed,"engine":"0"*64}
        with self.assertRaisesRegex(ValueError,"differs"):
            self.resolve(observed=changed)
        old={**self.observed,"pointer":{"schemaVersion":1,"revision":"c"*40,"manifestSha256":"7"*64}}
        with self.assertRaisesRegex(ValueError,"differs"):
            self.resolve(observed=old)


if __name__=="__main__":
    unittest.main()
