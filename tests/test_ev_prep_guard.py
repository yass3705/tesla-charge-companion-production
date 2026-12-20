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
                     sha='head',run=7,mode='prepare',base='rev',engine='engine',
                     irve=3,reveOverlay='es',publication=False,changed=1)
        repo=dict(full_name=REPO)
        run=dict(repository=repo,head_repository=repo,head_sha='head',head_branch='main',
                 event='workflow_dispatch',path=WORKFLOW,run_attempt=1,status='completed',
                 conclusion='success',actor=dict(login='yass3705'),id=7)
        art=dict(workflow_run=dict(id=7),name='ev-fr-preparation-not-published',expired=False,
                 expires_at=(now+timedelta(days=30)).isoformat(),digest='sha256:'+'a'*64,id=8)
        args=[run,art,('head',7,8,art['digest'],receipt['manifest'],receipt['parent']),receipt,pins,now,dict(receipt),art['digest']]
        before_promotion(*args)
        for i,value in [(0,dict(run,event='push')),(0,dict(run,head_branch='other')),
                        (0,dict(run,run_attempt=2)),(1,dict(art,expired=True)),
                        (1,dict(art,name='ev-fr-simulation-only')),(2,None),
                        (3,dict(receipt,parent='c'*64)),(3,dict(receipt,mode='simulation')),
                        (4,dict(pins,tip='next')),(4,dict(pins,sourceHead='next')),
                        (5,now+timedelta(days=7,microseconds=1)),(6,dict(receipt,manifest='new')),
                        (6,dict(receipt,parent='other')),(7,'bad')]:
            bad=args.copy()
            bad[i]=value
            with self.assertRaises(ValueError):
                before_promotion(*bad)

    def test_reversible_writer(self):
        import json
        from tempfile import TemporaryDirectory
        from scripts.write_v9_public_data import writer, digest
        with TemporaryDirectory() as d:
            old,new,scratch=(Path(d)/k for k in ('old','new','scratch'))
            scratch.mkdir()
            for root in (old,new):
                root.mkdir()
                files={}
                for name in ('ev','irve','es'):
                    (root/name).write_text(root.name if name=='ev' else name)
                    files[name]=digest(root/name)
                (root/'data-manifest.json').write_text(json.dumps(dict(files=files,engine='same')))
            writer(scratch,old)
            baseline={p.name:digest(p) for p in scratch.iterdir()}
            writer(scratch,new)
            self.assertEqual({p.name for p in scratch.iterdir() if baseline[p.name]!=digest(p)},
                             {'ev','data-manifest.json'})
            writer(scratch,old)
            self.assertEqual(baseline,{p.name:digest(p) for p in scratch.iterdir()})
            (new/'ev').write_text('changed after verification')
            with self.assertRaises(ValueError):
                writer(scratch,new)
            self.assertEqual(baseline,{p.name:digest(p) for p in scratch.iterdir()})
