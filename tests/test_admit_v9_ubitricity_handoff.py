import hashlib
from pathlib import Path
import tempfile
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from admit_v9_ubitricity_handoff import compose


class UKGenerationTest(unittest.TestCase):
    def test_bad_acquisition_sha_can_never_create_bundle(self):
        with tempfile.TemporaryDirectory() as work:
            root=Path(work)
            data=b'{}'
            generation=root/hashlib.sha256(data).hexdigest()
            generation.mkdir()
            (generation/"manifest.json").write_bytes(data)
            archive=root/"input.zip"
            archive.write_bytes(b'broken')
            with self.assertRaisesRegex(ValueError,"acquisition ZIP hash"):
                compose(root/"base",generation,archive,"0"*64,root/"output")
            self.assertFalse((root/"output").exists())
