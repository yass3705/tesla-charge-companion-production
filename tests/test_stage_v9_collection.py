import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stage_v9_collection as stage


class StageTests(unittest.TestCase):
    def artifact(self, ident, day, **overrides):
        return {"id": ident, "created_at": f"2026-12-{day:02d}T12:00:00Z",
                "name": "tcc-v9-collection-FR_irve_national",
                "expired": False, "digest": "sha256:" + "a" * 64, "size_in_bytes": 100,
                "workflow_run": {"id": ident, "head_branch": "main", "head_sha": "b" * 40,
                                 "repository_id": 1, "head_repository_id": 1}, **overrides}

    def run_metadata(self, run_id):
        return {"id": run_id, "status": "completed", "path": stage.WORKFLOW,
                "head_branch": "main", "head_sha": "b" * 40, "event": "schedule",
                "repository": {"id": 1}, "conclusion": "failure"}

    def test_latest_valid_despite_sibling_failure(self):
        older, latest, expired = self.artifact(1, 10), self.artifact(2, 11), self.artifact(3, 12, expired=True)
        self.assertEqual(stage.choose([older, expired, latest], stage.FR, self.run_metadata), latest)

    def test_unapproved_or_running_workflow(self):
        def run(ident):
            return {**self.run_metadata(ident),
                    **({"path": ".github/workflows/other.yml"} if ident == 2 else {"status": "in_progress"})}
        with self.assertRaisesRegex(ValueError, "No current collection"):
            stage.choose([self.artifact(2, 11), self.artifact(1, 10)], stage.FR, run)

    def archive(self, source=stage.FR, rel="data/file", bad_member=False):
        payload = b"example"
        prefix = "objects/FR_irve_national/" + "f" * 64 + "/"
        manifest = {"schema_version": 1, "status": "complete", "sources": [
            {"source": source, "status": "ok", "artifact_set_sha256": "f" * 64,
             "artifact": prefix + rel, "sha256": stage.sha(payload),
             "files": [{"path": rel, "bytes": len(payload), "sha256": stage.sha(payload)}]}]}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest))
            archive.writestr(prefix + rel, b"wrong bytes" if bad_member else payload)
        data = buf.getvalue()
        return data, {"size_in_bytes": len(data), "digest": "sha256:" + stage.sha(data)}

    def test_archive_qualification(self):
        data, artifact = self.archive()
        self.assertEqual(stage.verified_files(data, stage.FR, artifact)[1], {"data/file": b"example"})

    def test_mismatch_and_traversal(self):
        for options, message in [({"bad_member": True}, "member mismatch"),
                                 ({"source": "ES:other"}, "source or status"),
                                 ({"rel": "../file"}, "collection path")]:
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                stage.verified_files(*self._args(options))
        data, artifact = self.archive()
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            stage.verified_files(data + b"x", stage.FR, artifact)

    def _args(self, options):
        data, artifact = self.archive(**options)
        return data, stage.FR, artifact


if __name__ == "__main__":
    unittest.main()
