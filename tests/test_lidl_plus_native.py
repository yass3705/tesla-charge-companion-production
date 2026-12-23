import copy,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from stage_lidl_plus_native import evidence_rates,project,exact_rules,sha
def proof(ac=.18,dc=.29):
    s=f"Sur une borne de type AC : {ac} € par kWh (prolongement exceptionnel du prix) Sur une borne de type DC : {dc} € par kWh (prolongement exceptionnel du prix)"
    return {"parser":"lidl-plus-visible-promotion-v2","promotion":"prolongement exceptionnel du prix","scopeText":s,"scopeSha256":sha(s.encode()),"rates":{"AC":ac,"DC":dc}}
def payload():
    out={"country":"FR","directOffers":[]}
    for mode in ("AC","DC"):
        id="lidl-plus-"+mode.lower()
        out["directOffers"].append({"id":id,"selectionId":id,"provider":"Lidl Plus","countries":["FR"],"connectorKinds":[mode],"currency":"EUR",
           "operatorAliases":["Lidl","Lidl Plus","LIDL"],"networkAliases":["Lidl","Lidl Plus","LIDL"],"directOperatorOnly":False,
           "verifiedScope":"operator_or_network","pricing":{"type":"rules","rules":[{"scope":"allDay","start":"00:00","end":"24:00","billing":"kwh","currency":"EUR","pricePerKwh":.29}]}})
    out["directOffers"].append({"id":"other","value":.4})
    return out
class Scope(unittest.TestCase):
    def test_exact_visible_app_values(self):
        e=proof();rates=evidence_rates(e)
        raw=payload()
        p={"rates":rates,"sourceRetrievedAt":"2026-12-23T12:00:00Z","archiveSha256":"a"*64,"artifactId":1,"evidence":e}
        new=project(raw,p)
        self.assertEqual(exact_rules(new)["AC"]["pricing"]["rules"][0]["pricePerKwh"],.18)
        self.assertEqual(exact_rules(new)["DC"]["pricing"]["rules"][0]["pricePerKwh"],.29)
        self.assertEqual(raw["directOffers"][-1],new["directOffers"][-1])
    def test_conflicting_or_erased_scope_rejected(self):
        e=proof();e["scopeText"]+=" Sur une borne de type AC : 0,29 € par kWh (prolongement exceptionnel du prix)"
        e["scopeSha256"]=sha(e["scopeText"].encode())
        with self.assertRaises(ValueError):evidence_rates(e)
        e=proof();e["rates"]["AC"]=.29
        with self.assertRaises(ValueError):evidence_rates(e)
    def test_cannot_broaden_existing_rule(self):
        raw=payload();raw["directOffers"][0]["connectorKinds"]=["AC","DC"]
        with self.assertRaises(ValueError):exact_rules(raw)

class Retain(unittest.TestCase):
    def test_exact_component_no_other_price_rollback(self):
        import json,tempfile
        from retain_lidl_plus_latest import retain
        from stage_lidl_plus_native import DATA,REGISTRY,RENEWALS,RID,COMPONENT
        from stage_verified_uk_pcpr import encode
        p=proof();rates=evidence_rates(p)
        src={"rates":rates,"sourceRetrievedAt":"2026-12-23T12:00:00Z","archiveSha256":"a"*64,"artifactId":1,"evidence":p}
        current=project(payload(),src)
        cand=payload();cand["directOffers"][-1]["value"]=.5
        reg=encode({"sources":[{"id":RID,"countries":["FR"],"active":True,"adapter":"direct-offer-json","path":"data/v9/france-direct-offers.json"}]})
        receipt={**src,"state":"accepted","priceChannel":"Lidl Plus app","rulesSha256":sha(encode(exact_rules(current)))}
        a={DATA:encode(current),REGISTRY:reg,RENEWALS:encode({"sources":[{"id":RID,"componentReceipts":{COMPONENT:receipt}}]})}
        b={DATA:encode(cand),REGISTRY:reg,RENEWALS:encode({"sources":[{"id":RID}]})}
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            for k,v in b.items():
                target=root/k;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(v)
            changes=retain(root,{k:sha(v) for k,v in a.items()},{k:sha(v) for k,v in b.items()},a.__getitem__)
            self.assertEqual(set(changes),{DATA,RENEWALS})
            doc=json.loads((root/DATA).read_bytes())
            self.assertEqual(exact_rules(doc)["AC"]["pricing"]["rules"][0]["pricePerKwh"],.18)
            self.assertEqual(doc["directOffers"][-1]["value"],.5)
