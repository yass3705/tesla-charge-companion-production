import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import renew_v9_private_snapshot as renewal


class RotationTests(unittest.TestCase):
    def test_partial_generation_preserves_pointer_and_identical_run_skips_build(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            store = root/"private"
            store.mkdir()
            pointer = store/"prepared-current.json"
            site = store/"candidates"/"previous"
            site.mkdir(parents=True)
            (site/"manifest.json").write_text(json.dumps({"snapshotId":"verified-site"}))
            last = {"recipeSha256":renewal.recipe_sha(),"candidate":{"preparedBundle":"previous","snapshot":"verified-site","github":{"run":123,"attempt":1}}}
            pointer.write_text(json.dumps(last))
            original = pointer.read_bytes()
            with patch.object(renewal,"last_schedule",return_value=(123,1)), patch.object(renewal,"verify_preview_manifest",return_value=True), patch.object(renewal,"prepare") as build:
                self.assertEqual(renewal.renew(store,root/"bundle",root/"site"),last)
                build.assert_not_called()
            with patch.object(renewal,"last_schedule",return_value=(124,1)), patch.object(renewal,"verify_preview_manifest",return_value=True), patch.object(renewal,"prepare",side_effect=ValueError("incomplete")):
                with self.assertRaisesRegex(ValueError,"incomplete"):
                    renewal.renew(store,root/"bundle",root/"site")
            self.assertEqual(pointer.read_bytes(),original)
            (site/"manifest.json").write_text(json.dumps({"snapshotId":"other-valid-site"}))
            with patch.object(renewal,"last_schedule",return_value=(123,1)), patch.object(renewal,"verify_preview_manifest",return_value=True):
                with self.assertRaisesRegex(ValueError,"rotation receipt"):
                    renewal.renew(store,root/"bundle",root/"site")
            self.assertEqual(pointer.read_bytes(),original)

    def test_select_latest_complete_artifact_pair(self):
        newest = {"id":124,"run_attempt":1}
        complete = {"id":123,"run_attempt":2}
        source = [{"name":name,"expired":False} for name in renewal.ARTIFACTS]
        replies = ({"workflow_runs":[newest,complete]},
                   {"total_count":1,"artifacts":source[:1]},
                   {"total_count":2,"artifacts":source})
        with patch.object(renewal,"api",side_effect=map(json.dumps,replies)):
            self.assertEqual(renewal.last_schedule(),(123,2))
