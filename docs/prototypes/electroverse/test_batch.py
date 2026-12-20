import unittest
from datetime import datetime, timezone, timedelta
from batch import pending, LOCK
from pathlib import Path


class Groups(unittest.TestCase):
    def test_resume(self):
        now=datetime.now(timezone.utc)
        expected={0:['a'],1:['b'],2:['c','d'],3:['e'],4:['f'],5:['g']}
        groups=dict(parent='parent',run=4,artifact=8,groups=[
            dict(offset=i,ids=keys[:1]) for i,keys in expected.items()])
        groups['groups'].append(groups['groups'][4])
        stamps={k:now.isoformat() for k in 'abcdef'}
        stamps['b']=(now-timedelta(days=7,microseconds=1)).isoformat()
        stamps['e']=(now-timedelta(days=7)).isoformat()
        def scan(seen):
            return list(pending(groups,stamps,expected,now,seen))
        events=scan(set())
        self.assertEqual([r for _,r,_ in events],['ready','expired-or-undated','incomplete',
                         'ready','ambiguous','expired-or-undated','ambiguous'])
        again=scan({events[0][0]})
        self.assertEqual(again[0][1],'duplicate')
        self.assertEqual(again[3],events[3])
        self.assertEqual(len(events[3][2]['groups']),1)

    def test_separation(self):
        source=Path('.github/workflows/rehearse-ev-scope-draft.yml').read_text()
        for forbidden in ('secrets.',': write','git push','schedule:', 'workflow_dispatch:', 'deploy-pages'):
            self.assertNotIn(forbidden,source)
        self.assertIn('group: '+LOCK,Path('.github/workflows/reve-spain-data-delta.yml').read_text())
