import gzip,json,tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from ev_fr_preserve_native import preserve, digest, encode, PREFIX, STATIC, REVIEW
def write(root,files,path,value):
    raw=encode(value)
    if path.endswith(".gz"): raw=gzip.compress(raw,mtime=0)
    p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);files[path]=digest(raw)
def make_offer(i,price,marked=True):
    return {"id":"ev:"+i,"provider":"Electroverse","countries":["FR"],"currency":"EUR","verifiedScope":"exact_evse","evseIds":["FR"+i],
            "pricing":{"rules":[{"pricePerKwh":price}]},"metadata":{"checkedAt":"2026-12-21T01:00:00Z",
             **({"identityEvidence":"historical-exact-verified","lotReceipt":"a"*64,"sourceRawSha256":"b"*64} if marked else {})}}
def data(root,rows,points):
    files={}
    static=[["FRstation","Station","Address",48.6,1.9,"Operator",5,"",[[0,"CCS 100kW","DC",100,5,[],["FR"+i for i in points]]],None,None]]
    write(root,files,STATIC,static)
    tile=PREFIX+"t_97_3.json.gz"
    write(root,files,tile,{"country":"FR","emspOffers":rows})
    write(root,files,PREFIX+"manifest.json",{"country":"FR","stats":{"publishedOffers":len(rows),"publishedEvses":len(rows)},"tiles":[{"file":"t_97_3.json.gz","count":len(rows),"sha256":files[tile],"bytes":(root/tile).stat().st_size}]})
    write(root,files,REVIEW,{"platforms":{"electroverse":{"manifestSha256":files[PREFIX+"manifest.json"]}}})
    write(root,files,"data/exchange_rates.json",{"unrelated":True})
    return {"engine":"same","files":files}
class Preservation(unittest.TestCase):
    def test_exact_native_preserves_and_holds(self):
        with tempfile.TemporaryDirectory() as work:
            prior,now=Path(work)/"old",Path(work)/"new"
            old=data(prior,[make_offer("A",.58),make_offer("B",.49),make_offer("C",.37),make_offer("D",.35,False)],"ABCD")
            new=data(now,[make_offer("A",.79,False),make_offer("X",.46,False)],"ABX")
            baseline=new["files"].copy()
            r=preserve(prior,now,old,new)
            self.assertEqual(r["counts"],{"replaced_older":1,"restored_missing":1,"held_identity":1})
            tile=json.loads(gzip.decompress((now/(PREFIX+"t_97_3.json.gz")).read_bytes()))
            self.assertEqual({x["id"]:x["pricing"]["rules"][0]["pricePerKwh"] for x in tile["emspOffers"]},{"ev:A":.58,"ev:B":.49,"ev:X":.46})
            self.assertEqual(new["files"][STATIC],baseline[STATIC])
            self.assertEqual(new["files"]["data/exchange_rates.json"],baseline["data/exchange_rates.json"])
            self.assertEqual(preserve(prior,now,old,new)["counts"]["newer_or_same_verified"],2)
    def test_new_native_not_overwritten(self):
        with tempfile.TemporaryDirectory() as work:
            prior,now=Path(work)/"old",Path(work)/"new"
            old=data(prior,[make_offer("A",.58)],"A")
            row=make_offer("A",.42);row["metadata"]["checkedAt"]="2026-12-22T01:00:00Z"
            new=data(now,[row],"A")
            baseline=new["files"].copy()
            self.assertEqual(preserve(prior,now,old,new)["counts"],{"newer_or_same_verified":1})
            self.assertEqual(new["files"],baseline)
    def test_reject_tampered_prior_tile(self):
        with tempfile.TemporaryDirectory() as work:
            prior,now=Path(work)/"old",Path(work)/"new"
            old=data(prior,[make_offer("A",.58)],"A");new=data(now,[],"A")
            (prior/(PREFIX+"t_97_3.json.gz")).write_bytes(b"tamper")
            with self.assertRaisesRegex(ValueError,"Unverified"):preserve(prior,now,old,new)

    def test_exact_native_v1_allowlist_no_inline_hashes(self):
        with tempfile.TemporaryDirectory() as work:
            prior,now=Path(work)/"old",Path(work)/"new"
            row=make_offer("ALLEGO6000181",.58,False)
            row["id"]="local-preview:FRALLEGO6000181"
            row["metadata"]={"identityEvidence":"historical-exact-verified","publication":False,"sourceStatus":"AVAILABLE","checkedAt":"2026-12-21T01:00:00Z"}
            rogue=make_offer("FAKE99",.49,False)
            rogue["id"]="local-preview:FRFAKE99";rogue["metadata"]=row["metadata"]
            old=data(prior,[row,rogue],["ALLEGO6000181","FAKE99"])
            new=data(now,[],["ALLEGO6000181","FAKE99"])
            self.assertEqual(preserve(prior,now,old,new)["counts"],{"restored_missing":1})
