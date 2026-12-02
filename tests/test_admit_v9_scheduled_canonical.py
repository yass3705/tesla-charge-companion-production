import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from admit_v9_scheduled_canonical import admit
from package_v9_preproduction_map import digest, manifest_bytes


class AdmissionTests(unittest.TestCase):
    def test_scoped_updates_and_stale_generations(self):
        def bundle(root, day, station):
            source = "FR:test"
            body = manifest_bytes({
                "schemaVersion":1, "source":{"id":source,"artifactSha256":digest(day.encode()),
                "generatedAt":day+"T00:00:00Z"}, "countries":[{"code":"FR"}],
                "cpos":[{"country":"FR","id":"owner"}],
                "stations":[{"country":"FR","id":station,"cpoId":"owner"}],
                "evses":[], "connectors":[], "offers":[]})
            entry = {"source":source,"path":"FR__test.json","sha256":digest(body),
                     "sourceArtifactSha256":digest(day.encode()),"canonicalSchemaVersion":1}
            manifest = manifest_bytes({"schemaVersion":1,"state":"prepared","sources":[entry]})
            folder = root/digest(manifest)
            folder.mkdir(parents=True,exist_ok=True)
            (folder/"manifest.json").write_bytes(manifest)
            (folder/entry["path"]).write_bytes(body)
            return folder
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = bundle(root,"2026-11-28","s")
            for day,station,expected in [
                ("2026-12-02","s","admitted_equivalent_content"),
                ("2026-11-01","s","preserve_last_good_timestamp"),
                ("2026-12-02","different","changed_content_requires_review")]:
                incoming = bundle(root/"work",day,station)
                meta = manifest_bytes({"publication":False,"runtimeAdmission":False,
                    "canonical":{"bundle":incoming.name},"inputs":{"baselineBundle":base.name}})
                generation = root/digest(meta)
                (generation/"canonical").mkdir(parents=True)
                incoming.rename(generation/"canonical"/incoming.name)
                (generation/"manifest.json").write_bytes(meta)
                report=admit(base,generation,root/"out")
                self.assertEqual(report["decisions"]["FR:test"],expected)
                self.assertEqual(report["bundle"],incoming.name if expected.startswith("admitted") else base.name)
