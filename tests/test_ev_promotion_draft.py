from unittest import TestCase
from datetime import timedelta
from scripts.ev_freshness import AT
from scripts.ev_promotion_draft import check,REPO,PREP


class Gate(TestCase):
    def test_binding(self):
        repo=dict(full_name=REPO)
        run=dict(repository=repo,head_repository=repo,event='workflow_dispatch',head_branch='main',
                 head_sha='sha',run_attempt=1,status='completed',conclusion='success',path=PREP,id=1)
        art=dict(name='guarded-reve-ui-handoff-not-published',expired=False,expires_at='2027-01-30T00:00:00Z',
                 workflow_run=dict(id=1),digest='sha256:'+'a'*64,id=2)
        pins=dict(tip='tip',revision='rev',engine='engine',reveOverlay='es',irve='fr',sourceArtifact=3,sourceDigest='source')
        row=dict(id='offer',location='A',checkedAt=AT.isoformat())
        proof=dict(pins,rollbackManifest='old',mode='electroverse-only',rows=[row],candidateManifestSha256='new')
        live=dict(pins,main='sha',manifest='old',qualifiedIds={'offer'},checks={'A':AT.isoformat()})
        args=[run,art,proof,live,('sha',1,2,art['digest'],'new'),AT]
        check(*args)
        for index,change in [(0,dict(run,event='push')),(0,dict(run,run_attempt=2)),(0,dict(run,head_branch='test')),
                             (1,dict(art,expired=True)),(1,dict(art,id=4)),(2,dict(proof,rows=[row,row])),
                             (2,dict(proof,rows=[dict(row,id='added')])),(3,dict(live,main='different')),
                             (3,dict(live,reveOverlay='newer')),(3,dict(live,tip='advanced')),
                             (3,dict(live,manifest='moved')),(4,None),(5,AT+timedelta(days=8))]:
            bad=args.copy()
            bad[index]=change
            with self.assertRaises(ValueError):
                check(*bad)
