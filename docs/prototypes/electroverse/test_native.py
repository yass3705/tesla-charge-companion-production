from datetime import datetime, timezone, timedelta
from unittest import TestCase
from native import digest, verify, HEAD, RUN


class Native(TestCase):
    def test_native_only(self):
        now=datetime.now(timezone.utc)
        data=dict(count=6000,offset=12000,earliest=now.isoformat(),latest=now.isoformat())
        r=dict(data,issuedAt=now.isoformat(),schema='data-lab/ev-fr-batch/v1',country='FR',
               channel='Electroverse',decision='admit-for-offline-qualification',
               publication=False,issuerRun=RUN,issuerHead=HEAD)
        pin=digest(r)
        verify(r,data,now,pin)
        for diff in [dict(count=5999),dict(issuerRun=1),dict(schema='tcc-derived-ev-fr/1'),
                     dict(offset=6000),dict(publication=True),dict(country='ES')]:
            with self.assertRaises(ValueError):
                verify(dict(r,**diff),data,now,pin)
        with self.assertRaises(ValueError):
            verify(r,data,now+timedelta(days=7,seconds=1),pin)
        with self.assertRaises(ValueError):
            verify(r,data,now,'0'*64)
