import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import stage_electra_current_review as w

class TestScope(unittest.TestCase):
    def make(self,p, *, eligible=("FRTEST1",), active=("FRTEST1",), excluded=(), previous=()):
        d={"enServicePdcIds":list(active),"records":[{"id_pdc_itinerance":k} for k in excluded]}
        index={"nativeHomogeneousScopeReceipts":list(previous)}
        files={}
        for path,v in [(w.DYNAMIC,d),(w.core.INDEX,index)]:
            p.joinpath(path).parent.mkdir(parents=True,exist_ok=True)
            data=w.core.encode(v)
            if path.endswith(".gz"): data=w.core.gzip.compress(data,mtime=0)
            p.joinpath(path).write_bytes(data);files[path]=w.core.sha(data)
        data=w.core.encode({"files":files}); p.joinpath(w.core.DATA).write_bytes(data);p.joinpath(w.core.POINTER).write_text(json.dumps({"manifestSha256":w.core.sha(data)}))
        return {"groups":[{"locationId":"e","eligibleMembers":list(eligible)}]}
    def test_inactive_refused_before_writer(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);q=self.make(p,active=())
            with patch.object(w.core,"apply") as a:
                with self.assertRaisesRegex(ValueError,"status changed"):w.qualify(p,q)
                a.assert_not_called()
    def test_contradiction_refused(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);q=self.make(p,excluded=("FRTEST1",))
            with patch.object(w.core,"apply") as a:
                with self.assertRaisesRegex(ValueError,"contradictory status"):w.qualify(p,q)
                a.assert_not_called()
    def test_overlap_refused(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);q=self.make(p,previous=({"locationId":"e","eligibleMembers":["other"]},))
            with patch.object(w.core,"apply") as a:
                with self.assertRaisesRegex(ValueError,"overlapping"):w.qualify(p,q)
                a.assert_not_called()
    def test_current_noop(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);q=self.make(p)
            with patch.object(w.core,"apply",return_value={"added":0,"held":[],"paths":[]}) as a:
                self.assertEqual(w.qualify(p,q)["added"],0)
                a.assert_called_once()
if __name__=="__main__":unittest.main()
