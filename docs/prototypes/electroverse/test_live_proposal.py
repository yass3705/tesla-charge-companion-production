from datetime import datetime, timedelta, timezone
from unittest import TestCase
from live_proposal import guard


class Proposal(TestCase):
    def test_preconditions(self):
        now=datetime.now(timezone.utc)
        ptr=dict(revision='c'*40,manifestSha256='d'*64)
        ok=['a'*40,'a'*40,ptr,ptr,[now.isoformat()],now,set(),'id']
        guard(*ok)
        for i,value in [(1,'b'*40),(3,dict(ptr,revision='e'*40)),(4,[]),
                        (4,[(now-timedelta(days=8)).isoformat()]),(6,{'id'})]:
            args=ok.copy()
            args[i]=value
            with self.assertRaises(ValueError):
                guard(*args)

    def test_output(self):
        import hashlib
        from review_proposal import validate_result, OVERLAY, PREFIX, REVIEW, encode
        paths=sorted(['current.json','data-manifest.json',OVERLAY,REVIEW,PREFIX+'t_89_-2.json.gz'])
        proposal=dict(mode='simulation',publication=False,publishable=False,requiresApproval=True,
                      scope=paths,changed=1,checks=['test'])
        digest=hashlib.sha256(encode(proposal)).hexdigest()
        ui=[dict(width=w,gain=0,change=1,examined=1) for w in (1366,390)]
        item=dict(id='test',evseIds=['FR1'],provider='Electroverse',countries=['FR'])
        def check(rate,files=paths,seal=digest):
            validate_result(proposal,seal,ui,[(item,dict(item,pricing=dict(rules=[dict(pricePerKwh=rate)])))],files)
        check(.3)
        for bad in (None,0,-1,True,float('nan')):
            with self.assertRaises(ValueError): check(bad)
        with self.assertRaises(ValueError): check(.3,paths+['other-source'])
        with self.assertRaises(ValueError): check(.3,seal='wrong')
