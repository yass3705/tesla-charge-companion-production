import unittest,sys,json,hashlib,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/"scripts/v9"))
from de_mobidata_source_scope import verify_pages,exact_scope
E=json.loads((Path(__file__).resolve().parents[2]/"docs/v9-rebuild/evidence/de-mobidata-observed-20261223.json").read_text())
S=E["location"]["source"]; BEFORE="2026-12-23T21:00:00Z"; AFTER="2026-12-23T21:10:00Z"
def page(resource, rows, offset=0, total=None, next_offset=None):
    total=len(rows) if total is None else total
    path="/ocpdb/api/public/ocpi/3.0/"+resource
    def url(off):return path+"?source_uid="+S+"&sorted_by=id&limit=1&offset="+str(off)
    body={"items":rows,"total_count":total}
    if next_offset is not None:body.update(next_offset=next_offset,next_path=url(next_offset))
    raw=json.dumps(body).encode()
    return ({"url":"https://api.mobidata-bw.de"+url(offset),"sha256":hashlib.sha256(raw).hexdigest(),"status":200,"requestedAt":BEFORE,"receivedAt":AFTER},raw)
class Cases(unittest.TestCase):
    def test_exact_positive(self):
        a,t=exact_scope([E["tariff"]],[E["association"]],S,E["location"]["charging_pool"][0]["evses"][0],AFTER)
        self.assertEqual((a["id"],t["id"]),("140843","133692"))
    def test_same_power_not_priced(self):
        with self.assertRaisesRegex(ValueError,"missing_or_conflicting"):
            exact_scope([E["tariff"]],[E["association"]],S,E["location"]["charging_pool"][0]["evses"][1],AFTER)
    def test_duplicate_association(self):
        a=copy.deepcopy(E["association"]);a["id"]="other"
        with self.assertRaisesRegex(ValueError,"missing_or_conflicting"):
            exact_scope([E["tariff"]],[E["association"],a],S,E["location"]["charging_pool"][0]["evses"][0],AFTER)
    def test_terminal_scope(self):
        self.assertEqual(verify_pages([page("tariffs",[E["tariff"]])],S,"tariffs",BEFORE,AFTER),[E["tariff"]])
    def test_two_pages(self):
        t=copy.deepcopy(E["tariff"]);t["id"]="other"
        ps=[page("tariffs",[E["tariff"]],0,2,1),page("tariffs",[t],1,2)]
        self.assertEqual(len(verify_pages(ps,S,"tariffs",BEFORE,AFTER)),2)
    def test_incomplete(self):
        with self.assertRaisesRegex(ValueError,"pagination_not_terminal"):verify_pages([page("tariffs",[E["tariff"]],0,2,1)],S,"tariffs",BEFORE,AFTER)
    def test_drift(self):
        t=copy.deepcopy(E["tariff"]);t["id"]="other"
        with self.assertRaisesRegex(ValueError,"live_count_drift_partial"):
            verify_pages([page("tariffs",[E["tariff"]],0,2,1),page("tariffs",[t],1,3)],S,"tariffs",BEFORE,AFTER)
    def test_hash_mutation(self):
        m,raw=page("tariffs",[E["tariff"]])
        with self.assertRaisesRegex(ValueError,"raw_page_digest_status"):verify_pages([(m,raw+b" ")],S,"tariffs",BEFORE,AFTER)
    def test_wrong_source(self):
        t=copy.deepcopy(E["tariff"]);t["source"]="untrusted"
        with self.assertRaisesRegex(ValueError,"object_scope"):verify_pages([page("tariffs",[t])],S,"tariffs",BEFORE,AFTER)
if __name__=="__main__":unittest.main()
