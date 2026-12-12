import gzip
import json
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from compile_v9_dotnl_country_preview import Boundaries, area_filter
from qualify_v9_dotnl import ROOT, RUNTIME
from stage_v9_collection import materialize, sha


def ring(a, b, c, d):
    return [[a,b],[c,b],[c,d],[a,d],[a,b]]


def boundary():
    return {"type":"FeatureCollection","features":[{"id":"official-test", "properties":{"identificatie":"LND6030"},
      "geometry":{"type":"MultiPolygon","coordinates":[[ring(4,51,7,54),ring(5,52,5.2,52.2)],[ring(3,53,3.2,53.2)]]}}]}


class CountryQualification(unittest.TestCase):
    def fixtures(self):
        stamp = "2026-12-10T12:00:00Z"
        rows, stations = [], []
        for id, lon, lat, country in [("A",6,52,"NLD"),("hole",5.1,52.1,"NLD"),
                                       ("foreign",6,50,"NLD"),("conflict",6,52,"BEL"),("island",3.1,53.1,"NLD")]:
            rows.append([id,"","",lat,lon,"Op",1,[],[["id","", "AC",22,1,[["rate",0.48]]]]])
            stations.append(dict(stationId=id,countryCode="NL",country=country,postalCode="1234",
                                 timeZone="Europe/Brussels",coordinates=dict(latitude=lat,longitude=lon)))
        compress = lambda v:gzip.compress(json.dumps(v).encode(),mtime=0)
        aggregate=compress(rows)
        manifest=dict(schemaVersion=3,dataset="netherlands-non-tesla-runtime",scope=dict(countryCode="NL",teslaExcluded=True),
                      generatedAt=stamp,effectiveTariffDate="2026-12-10",allFile="all.json.gz",allSha256=sha(aggregate),
                      allBytes=len(aggregate),stationCount=5,configurationCount=5,pricedConfigurationCount=5,tileCount=1,
                      tiles=[dict(file="t_0_0.json.gz",sha256=sha(aggregate),count=5,bytes=len(aggregate))])
        return {ROOT+"normalized.json.gz":compress(dict(generatedAt=stamp,stations=stations)),
                RUNTIME+"manifest.json":json.dumps(manifest),RUNTIME+"all.json.gz":aggregate,
                RUNTIME+"t_0_0.json.gz":aggregate},stamp,rows

    def test_islands_and_enclaves(self):
        geo=Boundaries(boundary())
        self.assertTrue(geo.contains(6,52))
        self.assertTrue(geo.contains(3.1,53.1))
        self.assertFalse(geo.contains(5.1,52.1))
        self.assertFalse(geo.contains(6,50))

    def test_filter_preserves_tariff_and_provenance(self):
        raw, time, rows = self.fixtures()
        b=json.dumps(boundary()).encode()
        files, report=area_filter(raw,time,b,sha(b))
        self.assertEqual(json.loads(gzip.decompress(files["all.json.gz"])),[rows[0],rows[-1]])
        self.assertEqual(json.loads(gzip.decompress(files["all.json.gz"])),json.loads(gzip.decompress(files["t_0_0.json.gz"])))
        self.assertEqual(report["stationCount"],2)
        self.assertEqual(report["pricedConfigurationCount"],2)
        self.assertEqual(report["source"]["stationCount"],5)
        self.assertEqual({h["stationId"]:h["reason"] for h in report["held"]},
                         {"hole":"outside_official_land_area","foreign":"outside_official_land_area",
                          "conflict":"country_of_station_conflicts_with_coordinates"})
        self.assertFalse(report["publication"])

    def test_stage_mounts_only_the_country_checked_runtime(self):
        raw, time, rows = self.fixtures()
        artifact = {"id": 20, "workflow_run": {"id": 10, "head_sha": "a" * 40}}
        boundary_bytes = json.dumps(boundary()).encode()
        with TemporaryDirectory() as work, patch("stage_v9_collection.verified_files", return_value=(
            {"created_at": time}, raw
        )):
            out = Path(work) / "checked"
            receipt = materialize(b"archive", "NL:dotnl", artifact, out, dotnl_boundary=boundary_bytes)
            runtime = out / "runtime"
            manifest = json.loads((runtime / "manifest.json").read_bytes())
            self.assertEqual(receipt["boundary"], manifest["countryFilter"])
            self.assertEqual(receipt["stationCount"], 2)
            served = (runtime / "all.json.gz").read_bytes()
            self.assertEqual(receipt["allSha256"], sha(served))
            self.assertEqual(json.loads(gzip.decompress(served)), [rows[0], rows[-1]])

    def test_refuse_unpinned_boundary_and_mismatched_runtime_coordinates(self):
        raw,time,_=self.fixtures()
        b=json.dumps(boundary()).encode()
        with self.assertRaisesRegex(ValueError,"checksum"):
            area_filter(raw,time,b,"0"*64)
        n=json.loads(gzip.decompress(raw[ROOT+"normalized.json.gz"]))
        n["stations"][0]["coordinates"]["latitude"]=49
        raw[ROOT+"normalized.json.gz"]=gzip.compress(json.dumps(n).encode())
        with self.assertRaisesRegex(ValueError,"coordinates differ"):
            area_filter(raw,time,b,sha(b))


if __name__=="__main__":
    unittest.main()
