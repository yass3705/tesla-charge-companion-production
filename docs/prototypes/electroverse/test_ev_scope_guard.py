import copy
import unittest
from ev_scope_guard import validate, OVERLAY, REVIEW, PREFIX

class Scope(unittest.TestCase):
    def setUp(self):
        old = {"files": {OVERLAY:"m", REVIEW:"r", PREFIX+"a.json.gz":"a", "es":"z", "irve":"i"},
               "engine":"e", "reveOverlay":{"runId":12}}
        new=copy.deepcopy(old)
        new["files"].update({OVERLAY:"newm",REVIEW:"newr",PREFIX+"a.json.gz":"b"})
        before={"tiles":[{"file":"a.json.gz","sha256":"a","count":1}]}
        after=copy.deepcopy(before)
        after["tiles"][0]["sha256"]="b"
        review={"platforms":{"electroverse":{"manifestSha256":"m","identity":1},"electra":{"x":2}}}
        updated=copy.deepcopy(review)
        updated["platforms"]["electroverse"]["manifestSha256"]="newm"
        self.args=["a"*40,"a"*40,"a"*64,"a"*64,old,new,before,after,review,updated,
                   [OVERLAY,REVIEW,PREFIX+"a.json.gz","current.json","data-manifest.json"]]
    def rejects(self, match):
        with self.assertRaisesRegex(ValueError,match):
            validate(*self.args)
    def test_exact(self): self.assertEqual(len(validate(*self.args)),3)
    def test_moved_tip(self):
        self.args[1] = "b"*40
        self.rejects("tip moved")
    def test_changed_receipt(self):
        self.args[3] = "b"*64
        self.rejects("reviewed bytes")
    def test_reve_file(self):
        self.args[5]["files"]["es"]="changed"
        self.rejects("Unexpected")
    def test_reve_marker(self):
        self.args[5]["reveOverlay"]["runId"]=13
        self.rejects("REVE")
    def test_irve_file(self):
        self.args[5]["files"]["irve"]="changed"
        self.rejects("Unexpected")
    def test_irve_nested(self):
        self.args[9]["platforms"]["electroverse"]["identity"]=23
        self.rejects("IRVE review")
    def test_git_extra_file(self):
        self.args[10].append("es")
        self.rejects("git diff")
