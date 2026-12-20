import copy
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from ev_scope_guard import OVERLAY, REVIEW, PREFIX
from rehearse_ev_scope import MANIFEST, rehearse

def dump(obj):
    return json.dumps(obj, sort_keys=True).encode()

class Rehearsal(unittest.TestCase):
    def setUp(self):
        old, new = {}, {}
        tile = PREFIX+"tile.json.gz"
        irve = "snapshot-inputs/FR/irve-renewal.json"
        for root, price in ((old,1),(new,2)):
            root[tile] = gzip.compress(dump({"price":price}))
            root[OVERLAY] = dump({"tiles":[{"file":"tile.json.gz","sha256":sha256(root[tile]).hexdigest()}]})
            root[REVIEW] = gzip.compress(dump({"platforms":{"electroverse":
                {"manifestSha256":sha256(root[OVERLAY]).hexdigest()}}}))
            root[irve] = dump({"artifactId":123})
            root["spain"] = b"live Spain"
            root[MANIFEST] = dump({"engine":"current","reveOverlay":{"runId":9},
                "files":{path:sha256(data).hexdigest() for path,data in root.items()}})
        pointer = {"revision":"f"*40,"manifestSha256":sha256(old[MANIFEST]).hexdigest()}
        old["current.json"] = dump(pointer)
        pins={"main":"b"*40,"tip":"a"*40,"sourceRun":4,"artifact":5,"sourceHead":"c"*40,"digest":"sha256:"+ "d"*64}
        receipt={"mode":"prepare","publication":False,"sha":pins["main"],"pins":pins,"base":pointer,
                 "parent":"e"*64,"engine":"current","irve":123,"reveOverlay":{"runId":9},
                 "manifest":sha256(new[MANIFEST]).hexdigest(),"changed":1,"checks":["2026-12-20T08:00:00+00:00"]}
        self.files={Path("baseline"):old,Path("rebuilt"):new}
        self.args=[Path("baseline"),Path("rebuilt"),receipt,copy.deepcopy(receipt),copy.deepcopy(pins),
                   datetime(2026,12,20,13,tzinfo=timezone.utc)]
    def run_rehearsal(self):
        with patch("rehearse_ev_scope.body", side_effect=lambda r,p:self.files[r][p]):
            return rehearse(*self.args)
    def test_exact_reconstruction(self):
        result=self.run_rehearsal()
        self.assertEqual(result["changedOffers"],1)
        self.assertEqual(len(result["changedFiles"]),3)
        self.assertFalse(result["publishable"])
    def test_moved_tip(self):
        self.args[4]["tip"]="7"*40
        with self.assertRaisesRegex(ValueError,"tip moved"): self.run_rehearsal()
    def test_incomplete_receipt(self):
        self.args[2].pop("parent")
        with self.assertRaisesRegex(ValueError,"Incomplete receipt"): self.run_rehearsal()
    def test_stale(self):
        self.args[-1]=datetime(2026,12,28,13,tzinfo=timezone.utc)
        with self.assertRaisesRegex(ValueError,"Stale"): self.run_rehearsal()
    def test_changed_bytes(self):
        self.files[Path("rebuilt")]["spain"]=b"different"
        with self.assertRaisesRegex(ValueError,"Bundle bytes differ"): self.run_rehearsal()
