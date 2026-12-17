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

    def test_revalidate_live_generation_only_with_exact_access_and_provider(self):
        def packed(obj):
            return gzip.compress(json.dumps(obj).encode(), mtime=0)

        def sha(path):
            return hashlib.sha256(path.read_bytes()).hexdigest()

        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            static, electra, output = (out / p for p in (STATIC, PLATFORM, OUTPUT))
            for path in (static, electra):
                path.parent.mkdir(parents=True, exist_ok=True)
            sidecar = static.with_name('manifest.json')
            raw = out / 'raw.csv'
            proof = out / 'proof.b64'
            header = ('id_station_itinerance,id_station_local,id_pdc_itinerance,'
                      'condition_acces,implantation_station,horaires,observations\n')
            body = ('A,,P1,Accès libre,Parking public,24/7,\n'
                    'B,,P2,Accès libre,Parking public,24/7,\n')
            site, hours = ['Station', 'Rue', 48.0, 2.0, 'Opérateur'], ['24/7']
            verdicts = {'A': {'P1': [['Type 2', 'AC', 22]]}, 'B': {'P2': [['Type 2', 'AC', 22]]}}
            rows = [[sid, *site, 1, hours, [[0, 'Type 2', 'AC', 22, None, None, [point]]], '2026-12-17']
                    for sid, point in [('A', 'P1'), ('B', 'P2')]]
            locations = [{'country': 'FR', 'id': 'location', 'coordinates': {'latitude': 48, 'longitude': 2},
                          'evses': [{'evseId': 'P1'}, {'evseId': 'P2'}]}]
            static.write_bytes(packed(rows))
            electra.write_bytes(packed({'locations': locations}))
            proof.write_bytes(base64.b64encode(packed({'schemaVersion': 1, 'kind': 'displayOnlyFranceSiteProof',
                'evidence': {'staticSha256': sha(static), 'platformSha256': sha(electra)},
                'groups': [{'id': 'location', 'site': site, 'hours': hours, 'members': verdicts}]})))

            def stage(text):
                raw.write_text(text, encoding='utf-8')
                sidecar.write_text(json.dumps({'allSha256': sha(static), 'sourceSha256': sha(raw)}))

            def check(expected):
                self.assertEqual(install_display_proof(out, proof, raw),
                                 f'revalidated_display_proof_installed:{expected}')
                receipt = json.loads(gzip.decompress(output.read_bytes()))
                self.assertEqual(len(receipt['groups']), expected)
                self.assertEqual(receipt['evidence']['staticSha256'], sha(static))
                self.assertEqual(receipt['evidence']['platformSha256'], sha(electra))

            rows[0][-1] = '2026-12-18'
            static.write_bytes(packed(rows))
            stage(header + body)
            check(1)  # unrelated update with unchanged exact safe evidence
            raw.write_text(header + body + '\n')
            self.assertEqual(install_display_proof(out, proof, raw), 'invalid_display_proof')
            self.assertFalse(output.exists())
            stage(header + body.replace('B,,P2,Accès libre', 'B,,P2,Réservé aux clients'))
            check(0)
            stage(header + body.replace('B,,P2,Accès libre,Parking public,24/7,',
                                        'B,,P2,Accès libre,Parking public,24/7,Réservé aux salariés'))
            check(0)
            stage(header + body)
            locations.append({**locations[0], 'id': 'different-site'})
            electra.write_bytes(packed({'locations': locations}))
            check(0)
