from tempfile import TemporaryDirectory
from unittest import TestCase
from scripts.ev_group_receipts import record, plan


class Offline(TestCase):
    def test_recovery(self):
        a=dict(source='FR:electroverse_full',state='complete',generation='g',offset=0,
               base='tip',engine='shell',groupDigest='a',run=1)
        b=dict(a,offset=6000,groupDigest='b')
        events=[b,a,dict(a,run=2),dict(a,offset=12000,state='pending')]
        def recover(receipts):
            return plan(events,receipts,'tip','shell')
        self.assertEqual(len(recover([])),2)
        receipt=dict(a,result='qualified',candidateDigest='abc')
        self.assertEqual(recover([receipt]),[b])
        self.assertEqual(recover([receipt,dict(b,result='qualified')]),[])
        with self.assertRaises(ValueError):
            recover([dict(receipt,groupDigest='x')])
        with self.assertRaises(ValueError):
            plan(events,[],'next','shell')
        with TemporaryDirectory() as d:
            self.assertEqual(record(d,receipt),record(d,receipt))
            with self.assertRaises(ValueError):
                record(d,dict(receipt,candidateDigest='other'))
