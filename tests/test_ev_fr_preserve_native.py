import gzip,json,tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from ev_fr_preserve_native import preserve, digest, encode, proof_digest, admitted, GROUP, PREFIX, STATIC, REVIEW
def write(root,files,path,value):
    raw=encode(value)
    if path.endswith(".gz"): raw=gzip.compress(raw,mtime=0)
    p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);files[path]=digest(raw)
def make_offer(i,price,marked=True):
    return {"id":"ev:"+i,"provider":"Electroverse","countries":["FR"],"currency":"EUR","verifiedScope":"exact_evse","evseIds":["FR"+i],
            "pricing":{"rules":[{"pricePerKwh":price}]},"metadata":{"checkedAt":"2026-12-21T01:00:00Z",
             **({"identityEvidence":"historical-exact-verified","lotReceipt":"a"*64,"sourceRawSha256":"b"*64} if marked else {})}}
def data(root,rows,points,label='CCS 100kW',power=100):
    files={}
    static=[["FRstation","Station","Address",48.6,1.9,"Operator",5,"",[[0,label,"DC",power,5,[],["FR"+i for i in points]]],None,None]]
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

def make_group(i,price,updated=False,station='FRstation'):
    row=make_offer(i,price,False)
    row['pricing']={'rules':[{'currency':'EUR','billing':'kwh','pricePerKwh':price}]}
    obs='2026-12-22T01:00:00Z';r='c'*64
    e={'schema':'tcc/ev-fr-station-profile-tariff-equivalent/v2','country':'FR','stationId':station,'sourceLocationPk':'12345','sourceUnits':['1','2'],'targetPdcIds':['FRA','FRB'],'unresolvedTargetPdcIds':['FRA','FRB'],'profile':{'standard':'CCS','current':'DC','powerKw':'100'},'lotReceipt':r,'sourceRawSha256':r,'observedAt':obs,'pricingSha256':proof_digest(row['pricing']),'geometryPin':'d'*64,'inventoryPin':'e'*64,'selectionPin':'f'*64,'irveReceiptSha256':'1'*64,'irveVersion':'2'*64,'allSourceUnitsOperational':True,'physicalCorrespondence':False,'perPdcStatusInferred':False}
    e['proofSha256']=proof_digest(e)
    row['metadata']={'checkedAt':obs,'electroverseLocationPk':'12345','groupTariffEvidence':e}
    if updated:
        row['metadata'].update({'identityEvidence':'historical-exact-verified','electroverseEvsePk':'old-exact-id','lastExactSourceStatus':{'status':'AVAILABLE','observedAt':'2026-12-21T01:00:00Z'},'tariffUpdateEvidence':{'kind':GROUP,'lotReceipt':r,'sourceRawSha256':r,'previousObservedAt':'2026-12-21T01:00:00Z','groupProofSha256':e['proofSha256'],'normalizedGridSha256':e['pricingSha256']}})
    else:
        row['id']='local-preview:FR'+i;row['metadata'].update({'identityEvidence':GROUP,'lotReceipt':r,'sourceRawSha256':r})
    return row
class GroupPreservation(unittest.TestCase):
    def test_group_price_retained_without_individual_status_or_code(self):
        with tempfile.TemporaryDirectory() as work:
            prior,now=Path(work)/'old',Path(work)/'new'
            added,changed=make_group('A',.59),make_group('B',.59,True)
            self.assertTrue(admitted(added));self.assertTrue(admitted(changed))
            old=data(prior,[added,changed],['A','B'],'IRVE · CCS 100 kW')
            new=data(now,[make_offer('B',.79,False)],['A','B'],'IRVE · CCS 100 kW')
            before=new['files'].copy()
            r=preserve(prior,now,old,new)
            self.assertEqual(r['counts'],{'restored_missing':1,'replaced_older':1})
            tile=json.loads(gzip.decompress((now/(PREFIX+'t_97_3.json.gz')).read_bytes()))
            self.assertEqual({x['id']:x for x in tile['emspOffers']},{added['id']:added,changed['id']:changed})
            self.assertTrue(all('sourceStatus' not in x['metadata'] for x in tile['emspOffers']))
            self.assertEqual(new['files'][STATIC],before[STATIC]);self.assertEqual(new['files']['data/exchange_rates.json'],before['data/exchange_rates.json'])
    def test_group_tamper_and_wrong_station_held(self):
        import copy
        good=make_group('A',.59)
        for mutation in ('status','code','price','count','raw','physical'):
            bad=copy.deepcopy(good);m=bad['metadata'];e=m['groupTariffEvidence']
            if mutation=='status':m['sourceStatus']='AVAILABLE'
            elif mutation=='code':m['electroverseEvsePk']='invented'
            elif mutation=='price':bad['pricing']['rules'][0]['pricePerKwh']=.9
            elif mutation=='count':e['sourceUnits'].pop()
            elif mutation=='raw':e['sourceRawSha256']='a'*64
            else:e['physicalCorrespondence']=True
            self.assertFalse(admitted(bad),mutation)
        with tempfile.TemporaryDirectory() as work:
            prior,now=Path(work)/'old',Path(work)/'new'
            old=data(prior,[make_group('A',.59,station='FRwrong')],['A','B'],'IRVE · CCS 100 kW')
            new=data(now,[],['A','B'],'IRVE · CCS 100 kW')
            self.assertEqual(preserve(prior,now,old,new)['counts'],{'held_group_identity':1})
