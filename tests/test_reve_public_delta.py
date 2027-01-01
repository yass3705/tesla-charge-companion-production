import gzip
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from reve_partial_runtime import overlay_verified, historical_bindings, sha
from write_v9_public_data import writer, STATIC, OFFERS
from reve_source_receipt import FOOTER, update as update_reve_receipt, encode as encode_reve_footer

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

class TestSelection(unittest.TestCase):
    def test_runs_of_an_outage_give_way_to_the_last_verified_reading(self):
        import stage_reve_public_delta as stage
        from unittest.mock import patch
        row=lambda n,conclusion,title=stage.TITLE: {"id":n,"conclusion":conclusion,"display_title":title}
        def chosen(rows, proved=()):
            with patch.object(stage,"document",lambda path: {"workflow_runs":rows}), patch.object(stage,"prove_run",lambda n: n in proved or None):
                return stage.select_run()
        self.assertEqual(chosen([row(9,"success","other"),row(8,"failure"),row(7,"failure"),row(6,"success"),row(5,"success")]),6)
        self.assertEqual(chosen([row(8,"failure"),row(6,"success")],proved=(8,)),8)  # Another job failed, not the register's.
        self.assertEqual(chosen([row(8,"failure"),row(7,"failure")]),8)
        self.assertIsNone(chosen([row(9,"success","other")]))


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
    def test_renewed_spanish_points_survive_a_new_engine(self):
        points=lambda at:json.dumps({"schemaVersion":4,"country":"ES","generatedAt":at}).encode()
        with tempfile.TemporaryDirectory() as d:
            base,incoming=Path(d)/"base",Path(d)/"incoming"
            marker={"runId":12,"artifactId":42,"generation":"a"*64}
            self.install(base,{self.name:b"new",self.tile:b"new",self.static:points("2026-12-29"),self.fr:b"fr"},marker)
            self.install(incoming,{self.name:b"old",self.tile:b"old",self.static:points("2026-09-27"),self.fr:b"newer"})
            manifest=incoming/"data-manifest.json"
            manifest.write_text(manifest.read_text().replace('"engine": "engine"','"engine": "another"'))
            writer(base,incoming)
            self.assertEqual(((base/self.static).read_bytes(),(base/self.tile).read_bytes(),(base/self.fr).read_bytes()),(points("2026-12-29"),b"new",b"newer"))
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

    def footer(self):
        return {"sources":[
            {"id":"fr-other","countries":["FR"],"served":{"sourceRetrievedAt":"2026-12-01T10:00:00Z"}},
            {"id":"spain-reve-offers","countries":["ES"],"disposition":"partial",
             "served":{"source":"ES:reve_stream","runId":11,"artifactId":41,"generation":"b"*64,
                       "sourceRetrievedAt":"2026-12-15T12:00:00Z"}},
        ]}
    def receipt(self):
        return {**RECEIPT,"source":"ES:reve_stream","head":"c"*40,
                "complete":False,"state":"partial","archiveSha256":"d"*64,
                "cycleId":4,"published":False}
    def new_footer(self):
        return update_reve_receipt(self.footer(),self.receipt(),
                                   {"counts":{"identical_preserved":1}, "offersAfter":1})
    def test_receipt_only_backfill_then_idempotence(self):
        with tempfile.TemporaryDirectory() as d:
            base,patch=Path(d)/"base",Path(d)/"patch"
            marker={"runId":12,"artifactId":42,"generation":"a"*64}
            entries={self.name:b"same",self.tile:b"same",self.static:b"static",self.fr:b"fr",
                     FOOTER:encode_reve_footer(self.footer())}
            self.install(base,entries,marker)
            self.install(patch,{**entries,FOOTER:encode_reve_footer(self.new_footer())},marker)
            writer(base,patch,delta=True)
            self.assertEqual((base/self.tile).read_bytes(),b"same")
            self.assertEqual((base/self.fr).read_bytes(),b"fr")
            self.assertEqual(json.loads((base/FOOTER).read_bytes()),self.new_footer())
            with self.assertRaisesRegex(ValueError,"stale"):
                writer(base,patch,delta=True)
    def test_receipt_only_rejects_non_reve_change(self):
        with tempfile.TemporaryDirectory() as d:
            base,patch=Path(d)/"base",Path(d)/"patch"
            marker={"runId":12,"artifactId":42,"generation":"a"*64}
            entries={self.name:b"same",self.tile:b"same",self.static:b"static",self.fr:b"fr",
                     FOOTER:encode_reve_footer(self.footer())}
            self.install(base,entries,marker)
            bad=self.new_footer()
            bad["sources"][0]["served"]["sourceRetrievedAt"]="2026-12-16T13:00:00Z"
            self.install(patch,{**entries,FOOTER:encode_reve_footer(bad)},marker)
            with self.assertRaisesRegex(ValueError,"another source"):
                writer(base,patch,delta=True)
    def test_global_retention_preserves_exact_receipt_and_keeps_other_updates(self):
        with tempfile.TemporaryDirectory() as d:
            base,patch=Path(d)/"base",Path(d)/"patch"
            marker={"runId":12,"artifactId":42,"generation":"a"*64}
            prior=self.new_footer()
            self.install(base,{self.name:b"same",self.tile:b"same",self.static:b"static",self.fr:b"fr",
                               FOOTER:encode_reve_footer(prior)},marker)
            incoming=self.footer()
            incoming["sources"][0]["served"]["sourceRetrievedAt"]="2026-12-16T14:00:00Z"
            self.install(patch,{self.name:b"stale",self.tile:b"stale",self.static:b"static",self.fr:b"new fr",
                                FOOTER:encode_reve_footer(incoming)})
            writer(base,patch)
            result=json.loads((base/FOOTER).read_bytes())["sources"]
            self.assertEqual(result[0],incoming["sources"][0])
            self.assertEqual(result[1],prior["sources"][1])
            self.assertEqual((base/self.tile).read_bytes(),b"same")
            self.assertEqual((base/self.fr).read_bytes(),b"new fr")
