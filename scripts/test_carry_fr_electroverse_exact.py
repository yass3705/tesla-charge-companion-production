import gzip
import json
from pathlib import Path
import tempfile
import unittest

from carry_fr_electroverse_exact import ANCHORS, INDEX, PREFIX, REVIEW, carry, digest, encode


class CarryFrance(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.tile = PREFIX + "t_97_3.json.gz"
        self.live, self.candidate = {}, {}
        for table, price in ((self.live, 58), (self.candidate, 79)):
            table.update({p: b"anchor" for p in ANCHORS})
            table[self.tile] = gzip.compress(encode({"country":"FR","emspOffers":[{"id":"a","price":price}]}))
            table[INDEX] = encode({"country":"FR","schemaVersion":1,"tiles":[{"file":"t_97_3.json.gz","sha256":digest(table[self.tile])}]})
            table[REVIEW] = gzip.compress(encode({"platforms":{
                "electroverse":{"manifestSha256":digest(table[INDEX]),"version":price},
                "electra":{"unrelated":price},
            }}))
        for p,b in self.candidate.items():
            dest=self.root/p
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(b)
        self.old = {p:digest(b) for p,b in self.live.items()}
        self.new = {p:digest(b) for p,b in self.candidate.items()}

    def test_only_exact_verified_scope_is_carried(self):
        result=carry(self.root,self.old,self.new,self.live.__getitem__)
        self.assertEqual(set(result),{self.tile,INDEX,REVIEW})
        for p in (self.tile, INDEX):
            self.assertEqual((self.root/p).read_bytes(), self.live[p])
        platforms=json.loads(gzip.decompress((self.root/REVIEW).read_bytes()))["platforms"]
        self.assertEqual(platforms["electra"]["unrelated"],79)
        self.assertEqual(platforms["electroverse"]["version"],58)

    def test_french_input_change_holds(self):
        self.new[ANCHORS[0]] = "f"*64
        with self.assertRaisesRegex(ValueError,"eligibility"):
            carry(self.root,self.old,self.new,self.live.__getitem__)
        self.assertEqual((self.root/self.tile).read_bytes(),self.candidate[self.tile])

    def test_tampered_live_tile_holds_before_write(self):
        self.live[self.tile] = b"corrupted"
        with self.assertRaisesRegex(ValueError,"not qualified"):
            carry(self.root,self.old,self.new,self.live.__getitem__)
        self.assertEqual((self.root/INDEX).read_bytes(),self.candidate[INDEX])


if __name__ == "__main__":
    unittest.main()
