from unittest import TestCase
from source_receipt import LAB, validate


class Evidence(TestCase):
    def test_binding(self):
        repo=dict(full_name=LAB)
        run=dict(id=1,head_sha='rev',repository=repo,head_repository=repo,head_branch='main',
                 event='schedule',path='.github/workflows/v9-scheduled.yml',run_attempt=1)
        state=dict(id=2,workflow_run=dict(id=1,head_sha='rev'))
        phase=dict(state,id=3)
        result=dict(publication=False,phase='full',state=dict(pending=dict(mode='full')),status='checkpoint')
        admission=dict(publication=False,producerStatus='checkpoint',rows={})
        origin=dict(publication=False,producerRunId=1,producerHeadSha='rev',
                    producerArtifactId=2,proofArtifactId=3,rows={})
        args=[run,state,phase,result,admission,origin]
        validate(*args)
        for i,value in [(0,dict(run,run_attempt=2)),(1,dict(state,id=4)),(2,dict(phase,id=4)),
                        (3,dict(result,publication=True)),(4,dict(admission,rows={'FR':'ok'})),
                        (5,dict(origin,producerHeadSha='other'))]:
            invalid=args.copy()
            invalid[i]=value
            with self.assertRaises(ValueError):
                validate(*invalid)
