import base64
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1] / 'scripts'))
from install_france_display_proof import install_display_proof, STATIC, PLATFORM, OUTPUT

class InstallReviewedProof(unittest.TestCase):
    def test_hash_gate_and_non_blocking_missing_proof(self):
        with tempfile.TemporaryDirectory() as td:
            out=Path(td)
            evidence={}
            for key, path in [('staticSha256', STATIC),('platformSha256', PLATFORM)]:
                (out/path).parent.mkdir(parents=True,exist_ok=True)
                payload=path.encode()
                (out/path).write_bytes(payload)
                evidence[key]=hashlib.sha256(payload).hexdigest()
            proof=out/'proof.b64'
            raw=gzip.compress(json.dumps({'schemaVersion':1,'kind':'displayOnlyFranceSiteProof','groups':[],
                                           'evidence':evidence}).encode(),mtime=0)
            proof.write_bytes(base64.b64encode(raw))
            self.assertEqual(install_display_proof(out,proof),'exact_display_proof_installed')
            self.assertEqual((out/OUTPUT).read_bytes(),raw)
            (out/STATIC).write_bytes(b'changed source generation')
            self.assertEqual(install_display_proof(out,proof),'no_exact_display_inputs')
            self.assertFalse((out/OUTPUT).exists())
            proof.write_text('broken')
            self.assertEqual(install_display_proof(out,proof),'invalid_display_proof')
            self.assertFalse((out/OUTPUT).exists())
