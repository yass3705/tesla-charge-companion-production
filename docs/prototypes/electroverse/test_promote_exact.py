"""Synthetic only. Real Git refs, no outbound network."""
import io
import unittest
import zipfile
from unittest.mock import patch
from datetime import timedelta
from promote_exact import (git, digest, encode, rebuild, promote, batch_key, META, PREFIX,
    OVERLAY, REVIEW, MANIFEST, Path, TemporaryDirectory, subprocess, deepcopy, gzip, json, datetime)
import dispatch_exact as dispatch


class TestPromotion(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=self.root=Path(tmp.name)/'seed'
        root.mkdir()
        git(root,'init','-q','-b','isolated')
        git(root,'config','user.name','Fixture')
        git(root,'config','user.email','fixture@example.invalid')
        stamp='2026-12-20T10:00:00+00:00'
        self.now=datetime.fromisoformat(stamp)
        a=dict(id='offer',provider='Electroverse',countries=['FR'],currency='EUR',
            verifiedScope='exact_evse',evseIds=['FRTEST'],metadata=dict(verified=True,
            connectorPks=['c'],fetchedAt='2026-12-10T10:00:00+00:00'),pricing=dict(rules=[dict(pricePerKwh=1)]))
        b=deepcopy(a)
        b['pricing']['rules'][0]['pricePerKwh']=2
        b['metadata'].update(checkedAt=stamp,fetchedAt=stamp,sourceArtifact=5,
            sourceRun=4,groupOffset=0,tariffHash='c'*64)
        def write(path,data):
            (root/path).parent.mkdir(parents=True,exist_ok=True)
            (root/path).write_bytes(data)
            return digest(data)
        tile=self.tile=PREFIX+'t_89_-2.json.gz'
        files={tile:write(tile,gzip.compress(encode(dict(emspOffers=[a]))))}
        files[OVERLAY]=write(OVERLAY,encode(dict(tiles=[dict(file='t_89_-2.json.gz',sha256=files[tile])])))
        files[REVIEW]=write(REVIEW,gzip.compress(encode(dict(platforms=dict(electroverse=dict(manifestSha256=files[OVERLAY]))))))
        for name in ['REVE','Direct','Electra','snapshot-inputs/FR/irve-renewal.json']:
            files[name]=write(name,encode(dict(artifactId=123)))
        sha=write(MANIFEST,encode(dict(engine='current',reveOverlay={'runId':9},files=files)))
        git(root,'add','.')
        git(root,'commit','-qm','data')
        base=dict(revision=git(root,'rev-parse','HEAD'),manifestSha256=sha)
        write('current.json',encode(base))
        git(root,'add','.')
        git(root,'commit','-qm','pointer')
        self.remote=root.parent/'remote.git'
        git(root,'clone','-q','--bare','.',str(self.remote))
        git(self.remote,'config','uploadpack.allowFilter','true')
        r=dict(schema='data-lab/ev-fr-batch/v1',country='FR',channel='Electroverse',
            decision='admit-for-protected-preparation',publication=False,count=6000,
            run=4,artifacts=[[5]],offset=0,cycle=dict(baselineSetSha256='e'*64),
            membership='a'*64,records='b'*64,earliest=stamp,latest=stamp,issuedAt=stamp,
            issuerRun=8,issuerHead='d'*40)
        pins=dict(tip=self.head(),main='b'*40,native=digest(encode(r)),sourceRun=4,artifact=5)
        rebuild(root,json.loads(encode([[a,b]])))
        p=dict(mode='prepare',purpose='exact-fr-promotion',publication=False,requiresApproval=True,
            pins=pins,run=9,sha='f'*40,base=base,parent='e'*64,batch=batch_key(r),engine='current',
            irve=123,reveOverlay={'runId':9},manifest=digest((root/MANIFEST).read_bytes()),
            changed=1,checks=[stamp],scope=sorted(META|{tile}))
        self.x=dict(native=r,proposal=p,quotes=[[a,b]])
        self.tip=pins['tip']

    def head(self):
        return git(self.remote,'rev-parse','refs/heads/isolated')

    def apply(self,**kwargs):
        data=encode(self.x)
        return promote(self.remote.as_uri(),'isolated',data,digest(data),clock=lambda:self.now,**kwargs)

    def advance(self):
        (self.root/'REVE').write_text('newer')
        git(self.root,'commit','-qm','concurrent REVE','--','REVE')
        git(self.root,'push','-q',str(self.remote),'HEAD:refs/heads/isolated')
        self.winner=git(self.root,'rev-parse','HEAD')

    def test_exact_and_replay(self):
        final=self.apply()
        self.assertEqual(self.apply(),'replay')
        self.assertEqual(self.head(),final)
        reader=self.root.parent/'reader'
        git(self.root,'clone','-q',str(self.remote),str(reader))
        pointer=json.loads((reader/'current.json').read_bytes())
        self.assertEqual(pointer['revision'],git(reader,'rev-parse','HEAD^'))
        self.assertEqual(pointer['manifestSha256'],digest((reader/MANIFEST).read_bytes()))
        price=json.loads(gzip.decompress((reader/self.tile).read_bytes()))['emspOffers'][0]['pricing']
        self.assertEqual(price,dict(rules=[dict(pricePerKwh=2)]))
        self.assertEqual(git(reader,'diff','--name-only',self.tip,final).splitlines(),sorted(META|{self.tile}))
        print('FIXTURE',self.tip,final,'replay unchanged; 5 paths; REVE Direct Electra IRVE unchanged')

    def test_git_rejects_race(self):
        with self.assertRaises(subprocess.CalledProcessError) as e:
            self.apply(race=self.advance)
        self.assertIn('push',e.exception.cmd)
        self.assertEqual(self.head(),self.winner)

    def test_moved_before_rebuild(self):
        self.advance()
        with patch('promote_exact.rebuild') as build,self.assertRaisesRegex(ValueError,'wrong served'):
            self.apply()
        build.assert_not_called()

    def test_expiry_under_lock(self):
        with self.assertRaisesRegex(ValueError,'expired'):
            self.apply(prewrite=lambda:setattr(self,'now',self.now+timedelta(days=8)))
        self.assertEqual(self.head(),self.tip)

    def test_reject(self):
        original=deepcopy(self.x)
        for change in [dict(publishable=False),dict(changed=0),dict(scope=['REVE']),dict(manifest='0'*64)]:
            self.x=deepcopy(original)
            self.x['proposal'].update(change)
            with self.assertRaises(ValueError):
                self.apply()
        self.x=original
        self.x['quotes'][0][1]['pricing']['rules'][0]['pricePerKwh']=0
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.head(),self.tip)

    def test_origin_to_git(self):
        responses={}
        self.x['native'].update(fixture=False,head='c'*40,origin=dict(archive='a'*40,index='b'*64,receipt='c'*64,sourceRun=4,sourceHead='c'*40,offset=0))
        self.x['proposal']['pins'].update(archive='a'*40,index='b'*64,native=digest(encode(self.x['native'])))
        p=self.x['proposal']
        spec=dict(receipt='c'*64,main='b'*40,tip=self.tip,manifest=p['manifest'])
        for key,repo,rid,run,sha,workflow,name,obj in [
            ('issuer',dispatch.LAB,1339783323,8,'d'*40,'ev-native-fr','ev-fr-native',self.x['native']),
            ('prep',dispatch.STORE,1482558092,9,'f'*40,'ev-fr-proposal','ev-fr-proposal',self.x)]:
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,'w') as z:
                z.writestr(name+'.json',encode(obj))
            raw=buf.getvalue()
            identity=dict(full_name=repo,id=rid)
            spec[key]=dict(run=run,artifact=1,zip=digest(raw),sha256=digest(encode(obj)))
            responses[repo,'actions/runs/'+str(run)]=encode(dict(repository=identity,head_repository=identity,
                id=run,head_sha=sha,head_branch='main',path='.github/workflows/'+workflow+'.yml',
                event='workflow_dispatch',run_attempt=1,actor=dict(login='yass3705'),conclusion='success'))
            responses[repo,'actions/artifacts/1']=encode(dict(id=1,workflow_run=dict(id=run,head_sha=sha),
                name=name,expired=False,size_in_bytes=len(raw),digest='sha256:'+digest(raw)))
            responses[repo,'actions/artifacts/1/zip']=raw
        env=dict(APPROVED_ORIGIN=json.dumps(self.x['native']['origin']),LAB_HEAD='d'*40,PREP_HEAD='f'*40,GITHUB_SHA='b'*40)
        with patch.object(dispatch,'read',side_effect=lambda *k:responses[k]):
            data=dispatch.load(spec,env)
            final=promote(self.remote.as_uri(),'isolated',data,spec['prep']['sha256'],clock=lambda:self.now)
            self.assertEqual(final,self.head())
            with self.assertRaises(ValueError):
                dispatch.load(spec,dict(env,LAB_HEAD='c'*40))
            responses[dispatch.LAB,'actions/artifacts/1/zip']+=b'x'
            with self.assertRaises(ValueError):
                dispatch.load(spec,env)
