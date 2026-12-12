import gzip
import io
import json
import sys
import unittest
import zipfile
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import stage_v9_collection as stage
from reve_partial_runtime import refresh_offers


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

    def test_report_only_candidate_is_atomic(self):
        with TemporaryDirectory() as d:
            output = Path(d) / "ready"
            stage.write_candidate(output, {}, {"publication": False})
            self.assertEqual(list(output.iterdir()), [output / "source-receipt.json"])
            self.assertEqual(json.loads((output / "source-receipt.json").read_text()), {"publication": False})
            with self.assertRaisesRegex(ValueError, "already exists"):
                stage.write_candidate(output, {}, {})

    def test_bad_latest_archive_only_isolated(self):
        newest, older = self.artifact(2, 11), self.artifact(1, 10)
        ordered = stage.candidates([older, newest], stage.FR, self.run_metadata)
        with TemporaryDirectory() as d, patch.object(stage, "materialize", side_effect=[
            zipfile.BadZipFile("truncated"), {"source": stage.FR, "artifactId": 1}
        ]) as validate:
            result = stage.stage_available(ordered, stage.FR, Path(d) / "ready", fetch=lambda _: b"test")
        self.assertEqual(result["artifactId"], 1)
        self.assertEqual(validate.call_args_list[1].kwargs["rejected"], [
            {"artifactId": 2, "reason": "BadZipFile"}
        ])

    def test_transport_error_is_not_silently_reported_as_corruption(self):
        with patch.object(stage, "materialize") as validate:
            def failed_fetch(_):
                raise HTTPError("https://example.invalid", 429, "rate limited", {}, None)
            ordered = stage.candidates([self.artifact(2, 11), self.artifact(1, 10)], stage.FR, self.run_metadata)
            with self.assertRaises(HTTPError):
                stage.stage_available(ordered, stage.FR, Path("unused"), fetch=failed_fetch)
        validate.assert_not_called()

    def test_archive_attempts_are_bounded(self):
        rows = [self.artifact(i, i) for i in range(1, 6)]
        with patch.object(stage, "materialize", side_effect=ValueError("digest mismatch")) as validate:
            with self.assertRaisesRegex(ValueError, "No admissible archive"):
                stage.stage_available(stage.candidates(rows, stage.FR, self.run_metadata),
                                      stage.FR, Path("unused"), fetch=lambda _: b"")
        self.assertEqual(validate.call_count, stage.MAX_ARCHIVE_ATTEMPTS)

    def test_partial_reve_uses_proven_evse_and_keeps_source_tariff_components(self):
        names = ["received", "not-yet", "moved"]
        offers = [{"id": name, "evseIds": ["ES*V9*E1"], "metadata": {"reveConnectorId": name}}
                  for name in names]
        received = {"connector_id": "received", "evse_id": "internal", "tariffs": [{
            "currency": "EUR", "elements": [{"price_components": [
                {"type": "ENERGY", "price": 0.30, "vat": 21, "step_size": 1}
            ]}]
        }]}
        with TemporaryDirectory() as work:
            folder = Path(work)
            data = gzip.compress(json.dumps({"directOffers": offers}).encode())
            name = "offers_40_-4.json.gz"
            (folder / name).write_bytes(data)
            (folder / "manifest.json").write_text(json.dumps({"tiles": [{"file": name, "sha256": stage.sha(data)}]}))
            files, report = refresh_offers(folder, {
                "received": received, "moved": {**received, "connector_id": "moved", "evse_id": "other"}
            }, {"internal": {"id": "internal", "evse_id": "ES*V9*E1"}},
                {"sourceRetrievedAt": "2026-12-12T09:00:00Z", "complete": False})
        [offer] = json.loads(gzip.decompress(files[name]))["directOffers"]
        self.assertEqual(offer["id"], "received")
        self.assertAlmostEqual(offer["pricing"]["componentGroups"][0]["rules"][0]["pricePerKwh"], 0.363)
        self.assertEqual(report["excludedPriorOffers"], {"not_yet_extracted": 1, "identity_review": 1})
        self.assertFalse(json.loads(files["manifest.json"])["collectionComplete"])

    def test_batch_isolates_a_missing_source_and_accounts_for_runtime_references(self):
        from refresh_v9_sources import ROUTES, runtime_dispositions, stage_all

        def stage(_archives, source, _destination, **_options):
            if source == "MA:evgo":
                raise ValueError("unusable generation")
            return {"runId": 2, "artifactId": 3, "sourceRetrievedAt": "2026-12-12T00:00:00Z",
                    "rejectedNewerArchives": []}

        with TemporaryDirectory() as work:
            result = stage_all(Path(work), Path(work) / "staging", qualify=lambda *_: {},
                               candidates=lambda _source: (), stage=stage)
        rows = {item["collection"]: item for item in result["sources"]}
        self.assertEqual(len(rows), len(ROUTES))
        self.assertEqual(rows["MA:evgo"]["disposition"], "no_admissible_archive")
        self.assertEqual(rows["FR:irve_national"]["disposition"], "staged")
        report = runtime_dispositions({"sources": [
            {"id": "france-national"}, {"id": "another-runtime-source"},
        ]}, result, {"france-national": {"state": "accepted"}})
        self.assertEqual(report["sources"][0]["disposition"], "accepted")
        self.assertEqual(report["sources"][1]["disposition"], "runtime_reference_without_current_receipt")

    def _args(self, options):
        data, artifact = self.archive(**options)
        return data, stage.FR, artifact


if __name__ == "__main__":
    unittest.main()
