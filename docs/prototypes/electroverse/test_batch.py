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

    def test_commit_boundary(self):
        from unittest.mock import Mock, patch
        from batch import reviewed_batch
        from ev_prep_guard import REPO, WORKFLOW
        now=datetime.now(timezone.utc)
        stamps={'a':now.isoformat()}
        group=dict(parent='b'*64,run=4,artifact=8,groups=[dict(ids=['a'],offset=0)])
        expected={0:['a']}
        key,_,single=next(pending(group,stamps,expected,now,set()))
        pins=dict(main='head',tip='tip',sourceRun=4,artifact=8)
        receipt=dict(pins=pins,checks=list(stamps.values()),parent=group['parent'],manifest='c'*64,
                     sha='head',run=7,mode='prepare',base='rev',engine='engine',batch=key,
                     irve=3,reveOverlay='es',publication=False,changed=1)
        repo=dict(full_name=REPO)
        run=dict(repository=repo,head_repository=repo,head_sha='head',head_branch='main',
                 event='workflow_dispatch',path=WORKFLOW,run_attempt=1,status='completed',
                 conclusion='success',actor=dict(login='yass3705'),id=7)
        art=dict(workflow_run=dict(id=7),name='ev-fr-preparation-not-published',expired=False,
                 expires_at=(now+timedelta(days=30)).isoformat(),digest='sha256:'+'a'*64,id=8)
        approved=(run,art,('head',7,8,art['digest'],receipt['manifest'],receipt['parent']),art['digest'])
        box=Mock()
        box.consumed.return_value=set()
        box.stage.return_value='new'
        def apply(last):
            return reviewed_batch(box,key,single,approved,receipt,dict(receipt),
                                  Mock(side_effect=[pins,last]),lambda: now,group,stamps,expected)
        with patch('batch.rehearse',return_value={'changedFiles':[]}),patch('batch.verify_members',return_value=1):
            with self.assertRaises(ValueError):
                apply(dict(pins,tip='concurrent'))
            box.advance.assert_not_called()
            self.assertEqual(apply(pins),'new')
            box.consumed.return_value={key}
            self.assertEqual(apply(pins),'duplicate')
            box.advance.assert_called_once_with('tip','new')
