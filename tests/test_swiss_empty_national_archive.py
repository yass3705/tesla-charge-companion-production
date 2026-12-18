import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import refresh_swiss_national as swiss
from stage_v9_collection import stage_available


def archive(feed, ident, retrieved):
    national = json.dumps(feed).encode()
    digest = swiss.sha(national)
    manifest = dict(source=swiss.swiss.NATIONAL_URL, runId=str(ident), sha256=digest, bytes=len(national), retrievedAt=retrieved)
    report = dict(nationalSha256=digest, status="complete", scope="national_projection_only", freshTariffProof=False)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr(swiss.NATIONAL, national)
        z.writestr(swiss.MANIFEST, json.dumps(manifest))
        z.writestr(swiss.PROJECTION, json.dumps(report))
    body = buf.getvalue()
    meta = dict(id=ident, size_in_bytes=len(body), digest="sha256:" + swiss.sha(body), created_at="2026-12-19T00:00:00Z",
                workflow_run=dict(id=ident, head_sha="a"*40))
    return meta, body


class SwissNationalArchiveTests(unittest.TestCase):
    def test_skip_complete_receipt_with_empty_evse_data(self):
        newest, empty = archive({"EVSEData":[]}, 1, "2026-12-18T08:19:47Z")
        prior, body = archive({"EVSEData":[{"OperatorID":"CH*TST","EvseID":"CH*TST*E1",
                     "Address":{"Country":"CH"},"GeoCoordinates":{"Google":"46.92,7.44"}}]}, 2, "2026-12-17T08:19:47Z")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"stage"
            receipt = stage_available([newest,prior], swiss.SOURCE, path,
                fetch={1:empty,2:body}.__getitem__, prepare=swiss.prepare)
            self.assertEqual(receipt["artifactId"], 2)
            self.assertEqual(receipt["sourceRetrievedAt"], "2026-12-17T08:19:47Z")
            self.assertEqual(receipt["rejectedNewerArchives"], [{"artifactId":1,"reason":"SwissNationalEmpty"}])
            self.assertFalse(receipt["publication"])

    def test_does_not_overwrite_newer_incumbent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline = root/"baseline"
            baseline.mkdir()
            (baseline/"manifest.json").write_text(json.dumps({"generatedAt":"2026-12-18T08:00:00Z"}))
            (root/"source-receipt.json").write_text(json.dumps({"sourceRetrievedAt":"2026-12-17T08:00:00Z"}))
            with self.assertRaisesRegex(ValueError, "does not advance"):
                swiss.compile_inventory(root, baseline, root/"offers", root/"out")
            self.assertFalse((root/"out").exists())
