import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from reve_partial_runtime import overlay_verified, historical_bindings, sha
from write_v9_public_data import writer, STATIC, OFFERS
from stage_reve_public_delta import renewable_bridge, filter_open_history

RECEIPT={"sourceRetrievedAt":"2026-12-16T13:00:00Z","runId":12,"artifactId":42,"generation":"a"*64}
class Mem:
    def __init__(self, data, name=None):
        self.data,self.name=data,name
    def __truediv__(self, name):
        return Mem(self.data,name)
    def read_bytes(self):
        return self.data[self.name]

class TestOverlay(unittest.TestCase):
    def setUp(self):
        self.o={"id":"stable","evseIds":["national"],"stationId":"station",
                "pricing":{"type":"component_groups","componentGroups":[{"kind":"ENERGY","rules":[{"scope":"allDay","pricePerKwh":.4}]}],"timeZone":"Europe/Madrid"},
                "metadata":{"reveConnectorId":"connector","sourceTariffUpdatedAt":"2026-12-14T12:00:00Z","sourceRetrievedAt":"2026-12-15T12:00:00Z"}}
        self.s={"s":{"id":"internal","evse_id":"national"}}
        self.tar={"connector":{"connector_id":"connector","evse_id":"internal","last_tariff_updated":"2026-12-16T12:00:00Z",
                 "tariffs":[{"currency":"EUR","elements":[{"price_components":[{"type":"ENERGY","price":.5}]}]}]}}
    def baseline(self, rows):
        name="offers_40_-4.json.gz"
        body=gzip.compress(json.dumps({"directOffers":rows}).encode(),mtime=0)
        tile={"file":name,"sha256":sha(body),"count":len(rows),"minLat":40,"maxLat":41,"minLon":-4,"maxLon":-3}
        return Mem({"manifest.json":json.dumps({"offerCount":len(rows),"tiles":[tile]}).encode(),name:body})
    def test_patch_material_update_idempotent(self):
        original=self.baseline([self.o])
        delta,receipt=overlay_verified(original,self.tar,self.s,RECEIPT)
        self.assertEqual(receipt["offersAfter"],1)
        self.assertEqual(receipt["counts"],{"material_updated":1})
        self.assertEqual(overlay_verified(Mem(delta),self.tar,self.s,RECEIPT)[0],{})
    def test_noop_preserves_missing_and_observation_date(self):
        original=self.baseline([self.o])
        self.assertEqual(overlay_verified(original,{},self.s,RECEIPT)[0],{})
        self.tar["connector"]["tariffs"][0]["elements"][0]["price_components"][0]["price"]=.4
        self.assertEqual(overlay_verified(original,self.tar,self.s,RECEIPT)[0],{})
    def test_reject_conflict_stale_and_unknown(self):
        original=self.baseline([self.o])
        self.s["s2"]={"id":"internal","evse_id":"other"}
        self.assertEqual(overlay_verified(original,self.tar,self.s,RECEIPT)[0],{})
        self.del_conflict_and_stale(original)
    def test_exact_historical_binding_never_supplies_a_price(self):
        original=self.baseline([self.o])
        old={"connector":{"connector_id":"connector","evse_id":"internal",
                          "tariffs":[{"currency":"EUR"}]}}
        bridge=historical_bindings(old,self.s)
        self.assertEqual(overlay_verified(original,self.tar,{},RECEIPT)[0],{})
        delta,receipt=overlay_verified(original,self.tar,{},RECEIPT,bridge=bridge)
        self.assertEqual(receipt["counts"],{"material_updated":1})
        payload=json.loads(gzip.decompress(delta["offers_40_-4.json.gz"]))
        self.assertEqual(payload["directOffers"][0]["pricing"]["componentGroups"][0]["rules"][0]["pricePerKwh"],.5)
        for contradiction in ({"changed":{"id":"internal","evse_id":"other"}},
                              {"reverse":{"id":"other","evse_id":"national"}}):
            self.assertEqual(overlay_verified(original,self.tar,contradiction,RECEIPT,bridge=bridge)[0],{})
        self.tar["connector"]["evse_id"]="moved"
        self.assertEqual(overlay_verified(original,self.tar,{},RECEIPT,bridge=bridge)[0],{})
        self.tar["connector"]["evse_id"]="internal"
        self.tar["connector"]["operator_id"]="new-operator"
        self.assertEqual(overlay_verified(original,self.tar,{},RECEIPT,bridge=bridge)[0],{})
        duplicate={"s":{"id":"internal","evse_id":"national"},
                   "duplicate":{"id":"same-national-other","evse_id":"national"}}
        self.assertFalse(historical_bindings(old,duplicate))

    def del_conflict_and_stale(self, original):
        self.s.pop("s2")
        self.tar["connector"]["last_tariff_updated"]="2026-12-14T12:00:00Z"
        self.assertEqual(overlay_verified(original,self.tar,self.s,RECEIPT)[0],{})
        self.tar["connector"]["last_tariff_updated"]="2026-12-16T12:00:00Z"
        self.tar["connector"]["tariffs"][0]["end_date_time"]="2026-12-16T12:30:00Z"
        self.assertEqual(overlay_verified(original,self.tar,self.s,RECEIPT)[0],{})

class TestWriter(unittest.TestCase):
    def setUp(self):
        self.name=OFFERS+"manifest.json"
        self.tile=OFFERS+"offers_40_-4.json.gz"
        self.static=STATIC+"manifest.json"
        self.fr="runtime/data/v9/france.json"
    def install(self, root, entries, marker=None, snapshot="live"):
        for k,b in entries.items():
            dest=root / k
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(b)
        m={"engine":"engine","snapshotId":snapshot,"files":{k:sha(b) for k,b in entries.items()}}
        if marker:
            m["reveOverlay"]=marker
        (root/"data-manifest.json").write_text(json.dumps(m))
    def test_unrelated_global_publish_preserves_current_spain(self):
        with tempfile.TemporaryDirectory() as d:
            base,incoming=Path(d)/"base",Path(d)/"incoming"
            marker={"runId":12,"artifactId":42,"generation":"a"*64}
            self.install(base,{self.name:b"new",self.tile:b"new",self.static:b"static",self.fr:b"fr"},marker)
            self.install(incoming,{self.name:b"old",self.tile:b"old",self.static:b"static",self.fr:b"updated"},snapshot="another")
            writer(base,incoming)
            self.assertEqual((base/self.tile).read_bytes(),b"new")
            self.assertEqual((base/self.fr).read_bytes(),b"updated")
            self.assertEqual(json.loads((base/"data-manifest.json").read_bytes())["reveOverlay"],marker)
            self.install(incoming,{self.name:b"old",self.tile:b"old",self.static:b"new static",self.fr:b"newer"})
            writer(base,incoming)
            self.assertEqual((base/self.fr).read_bytes(),b"newer")
            self.assertEqual((base/self.tile).read_bytes(),b"new")
            self.assertEqual((base/self.static).read_bytes(),b"static")
            self.install(incoming,{self.name:b"old",self.tile:b"old",self.static:b"new static",self.fr:b"bad"})
            manifest = incoming / "data-manifest.json"
            doc=json.loads(manifest.read_bytes()); doc["engine"]="different";manifest.write_text(json.dumps(doc))
            with self.assertRaisesRegex(ValueError,"data engine changed"):
                writer(base,incoming)
            self.assertEqual((base/self.fr).read_bytes(),b"newer")
    def test_delta_scope_and_stale_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            base,patch=Path(d)/"base",Path(d)/"patch"
            self.install(base,{self.name:b"old",self.tile:b"old",self.static:b"static",self.fr:b"fr"})
            self.install(patch,{self.name:b"new",self.tile:b"new",self.static:b"static",self.fr:b"fr"},
                         {"runId":12,"artifactId":42,"generation":"a"*64})
            (patch/self.static).unlink()
            (patch/self.fr).unlink()
            writer(base,patch,delta=True)
            self.assertEqual((base/self.fr).read_bytes(),b"fr")
            with self.assertRaisesRegex(ValueError,"stale"):
                writer(base,patch,delta=True)
            self.install(patch,{self.name:b"newer",self.tile:b"newer",self.static:b"static",self.fr:b"bad"},
                         {"runId":13,"artifactId":42,"generation":"a"*64})
            with self.assertRaisesRegex(ValueError,"not strictly Spain"):
                writer(base,patch,delta=True)

    def test_exact_changed_price_flows_through_full_data_writer(self):
        fixture=TestOverlay();fixture.setUp()
        with tempfile.TemporaryDirectory() as d:
            base,patch=Path(d)/"base",Path(d)/"candidate"
            original=fixture.baseline([fixture.o]).data
            entries={OFFERS+k:v for k,v in original.items()}
            entries.update({self.static:b"trusted static",self.fr:b"France byte-for-byte"})
            self.install(base,entries)
            delta,receipt=overlay_verified(base/OFFERS,fixture.tar,fixture.s,RECEIPT)
            self.assertEqual(receipt["counts"],{"material_updated":1})
            self.install(patch,{**entries,**{OFFERS+name:v for name,v in delta.items()}},
                         {"runId":12,"artifactId":42,"generation":"a"*64})
            (patch/self.static).unlink()
            (patch/self.fr).unlink()
            writer(base,patch,delta=True)
            data=json.loads(gzip.decompress((base/self.tile).read_bytes()))
            offer=data["directOffers"][0]
            self.assertEqual(offer["pricing"]["componentGroups"][0]["rules"][0]["pricePerKwh"],.5)
            self.assertEqual([offer["id"],offer["evseIds"],offer["stationId"]],
                             ["stable",["national"],"station"])
            self.assertEqual((base/self.fr).read_bytes(),b"France byte-for-byte")
            self.assertEqual((base/self.static).read_bytes(),b"trusted static")

class TestRenewable(unittest.TestCase):
    def setUp(self):
        self.mark={"runId":10,"artifactId":42,"generation":"a"*64}
        self.curr={"runId":13,"parentRunId":12,"parentGeneration":"b"*64}
        self.direct={"runId":12,"generation":"b"*64,"parentRunId":10,"parentGeneration":"a"*64}
        self.older={"runId":10,"generation":"a"*64}
        self.tar={"key":{"connector_id":"key","evse_id":"internal","operator":"A"}}
        self.status={"s":{"id":"internal","evse_id":"national"}}
        self.nodes={10:(self.older,42,self.tar,self.status),12:(self.direct,44,{},{})}
    def test_partial_exact_active_ancestor_is_renewable(self):
        clean,history=renewable_bridge(self.mark,self.curr,fetch=self.nodes.get)
        self.assertIn("key",filter_open_history(clean,history))
    def test_expired_unrelated_or_untrusted_ancestor_not_renewed(self):
        for nodes in ({12:self.nodes[12]}, {10:self.nodes[10]},
                      {10:({**self.older,"generation":"c"*64},42,self.tar,self.status),12:self.nodes[12]},
                      {10:(self.older,99,self.tar,self.status),12:self.nodes[12]}):
            self.assertFalse(renewable_bridge(self.mark,self.curr,fetch=nodes.get)[0])
        self.assertFalse(renewable_bridge(self.mark,self.curr,fetch=self.nodes.get,maximum_hops=1)[0])
    def test_intermediate_conflicting_status_or_profile_invalidates_old_proof(self):
        prior=historical_bindings(self.tar,self.status)
        for t,s in (({},{"s":{"id":"internal","evse_id":"other"}}),
                    ({},{"s":{"id":"different","evse_id":"national"}}),
                    ({"key":{**self.tar["key"],"operator":"B"}},{})):
            self.assertFalse(filter_open_history(prior,[(t,s)]))
        self.assertIn("key",filter_open_history(prior,[(self.tar,self.status)]))
