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
