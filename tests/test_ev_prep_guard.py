from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import TestCase
from scripts.ev_prep_guard import fresh, before_promotion, REPO, WORKFLOW


class Guard(TestCase):
    def test_no_writer(self):
        text=Path(WORKFLOW).read_text()
        for forbidden in ('write','git push','deploy-pages','schedule:', 'workflow_run:', 'secrets.'):
            self.assertNotIn(forbidden,text)
        self.assertIn("github.ref == 'refs/heads/main'",text)
        self.assertIn('ev-fr-simulation-only',text)

    def test_approval(self):
        now=datetime.now(timezone.utc)
        self.assertTrue(fresh((now-timedelta(days=7)).isoformat(),now))
        for v in (None,'invalid',now.date().isoformat(),(now+timedelta(seconds=1)).isoformat()):
            self.assertFalse(fresh(v,now))
        pins=dict(main='head',tip='tip',digest='digest',sourceHead='lab')
        receipt=dict(pins=pins,checks=[now.isoformat()],parent='b'*64,manifest='c'*64,
                     sha='head',run=7,mode='prepare')
        repo=dict(full_name=REPO)
        run=dict(repository=repo,head_repository=repo,head_sha='head',head_branch='main',
                 event='workflow_dispatch',path=WORKFLOW,run_attempt=1,status='completed',
                 conclusion='success',actor=dict(login='yass3705'),id=7)
        art=dict(workflow_run=dict(id=7),name='ev-fr-preparation-not-published',expired=False,
                 expires_at=(now+timedelta(days=30)).isoformat(),digest='sha256:'+'a'*64,id=8)
        args=[run,art,('head',7,8,art['digest'],receipt['manifest'],receipt['parent']),receipt,pins,now]
        before_promotion(*args)
        for i,value in [(0,dict(run,event='push')),(0,dict(run,head_branch='other')),
                        (0,dict(run,run_attempt=2)),(1,dict(art,expired=True)),
                        (1,dict(art,name='ev-fr-simulation-only')),(2,None),
                        (3,dict(receipt,parent='c'*64)),(3,dict(receipt,mode='simulation')),
                        (4,dict(pins,tip='next')),(4,dict(pins,sourceHead='next')),
                        (5,now+timedelta(days=7,microseconds=1))]:
            bad=args.copy()
            bad[i]=value
            with self.assertRaises(ValueError):
                before_promotion(*bad)
