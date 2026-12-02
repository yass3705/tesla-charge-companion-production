"""A prepared runtime is never built from a different or unverified last-good site."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import prepare_v9_scheduled_preview as preview


class ScheduledPreviewTests(unittest.TestCase):
    def test_bad_baseline_prevents_download(self):
        with tempfile.TemporaryDirectory() as work, patch.object(preview,"receive") as download:
            root=Path(work)
            (root/"manifest.json").write_text(json.dumps({"kind":"wrong"}))
            with self.assertRaisesRegex(ValueError,"Last-good site"):
                preview.prepare("1",root/"baseline",root,root.parent/"other-store")
            download.assert_not_called()

    def test_store_cannot_modify_previous(self):
        with tempfile.TemporaryDirectory() as work, patch.object(preview,"receive") as download:
            root=Path(work)
            with self.assertRaisesRegex(ValueError,"Isolated private"):
                preview.prepare("1",root/"bundle",root,root/"nested")
            download.assert_not_called()
