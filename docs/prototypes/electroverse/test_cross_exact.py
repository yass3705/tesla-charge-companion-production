"""Exercise both actual CLIs and a bare Git consumer on synthetic data only."""
import os
import sys
import unittest
from unittest.mock import patch
from promote_exact import (Path, TemporaryDirectory, datetime, timezone, subprocess, git,
    gzip, encode, digest, json, PREFIX, OVERLAY, REVIEW, MANIFEST, promote, plain, META)
import dispatch_exact

ROOT=Path(__file__).resolve().parents[3]


@unittest.skipUnless(os.getenv('EXACT_LAB'),'cross-repository checkout required')
class Cross(unittest.TestCase):
    def test_cli(self):
        import test_issue_exact
        lab=Path(os.environ['EXACT_LAB']).resolve()
        self.assertEqual(git(lab,'rev-parse','HEAD'),'c2fb7682db594a118931a90d13000ba716125af5')
        with TemporaryDirectory() as tmp:
            work=Path(tmp)
            (work/'lab').symlink_to(lab)
            origin=test_issue_exact.seed(work/'bundle',datetime.now(timezone.utc))
            live=work/'live'
            live.mkdir()
            git(live,'init','-q','-b','isolated')
            git(live,'config','user.name','Synthetic')
            git(live,'config','user.email','fixture@example.invalid')
            def write(path,data):
                (live/path).parent.mkdir(parents=True,exist_ok=True)
                (live/path).write_bytes(data)
                return digest(data)
            rule=dict(scope='allDay',start='00:00',end='24:00',billing='kwh',currency='EUR',
                      pricePerKwh=1,chargePerMinute=0,connectionFee=0,idlePerMinute=0,afterMinutesRate=0,
                      afterMinutesThreshold=0,days=None,ocpiDurationBands=[])
            a=dict(id='electroverse-evse:0:e',provider='Electroverse',countries=['FR'],currency='EUR',
                   verifiedScope='exact_evse',evseIds=['FRTEST'],pricing=dict(type='rules',rules=[rule]),
                   metadata=dict(electroverseLocationPk='0',electroverseEvsePk='e',connectorPks=['c'],
                                 verified=True,physicalReference='FRTEST',fetchedAt='2020-01-01T00:00:00+00:00'))
            tile=PREFIX+'t_89_-2.json.gz'
            files={tile:write(tile,gzip.compress(encode(dict(emspOffers=[a]))))}
            files[OVERLAY]=write(OVERLAY,encode(dict(tiles=[dict(file='t_89_-2.json.gz',sha256=files[tile])])))
            files[REVIEW]=write(REVIEW,gzip.compress(encode(dict(platforms=dict(electroverse=dict(manifestSha256=files[OVERLAY]))))))
            path='runtime/data/v9/france-static/all.json.gz'
            row=['FRSITE',0,0,44.7,-0.8,'op',0,0,[[0,'Type 2','AC',22,0,0,['FRTEST']]],0,'op']
            files[path]=write(path,gzip.compress(encode([row])))
            name='snapshot-inputs/FR/irve-renewal.json'
            files[name]=write(name,encode(dict(state='accepted',allSha256=files[path],artifactId=123)))
            for name in ('REVE','Electra','Direct'):
                files[name]=write(name,b'unchanged')
            sha=write(MANIFEST,encode(dict(files=files,engine='test',reveOverlay=dict(runId=7))))
            git(live,'add','.')
            git(live,'commit','-qm','data')
            rev=git(live,'rev-parse','HEAD')
            write('current.json',encode(dict(revision=rev,manifestSha256=sha)))
            git(live,'add','.')
            git(live,'commit','-qm','pointer')
            remote=work/'remote.git'
            git(live,'clone','-q','--bare','.',str(remote))
            git(remote,'config','uploadpack.allowFilter','true')
            tip=git(live,'rev-parse','HEAD')
            env=dict(PATH=os.environ['PATH'],PYTHONPATH=os.pathsep.join(map(str,[ROOT/'scripts',lab/'scripts',lab/'draft_storage'])),
                     EV_MODE='fixture',APPROVED_ORIGIN=json.dumps(origin),GIT_ALLOW_PROTOCOL='file',
                     GITHUB_RUN_ID='8',GITHUB_SHA=git(lab,'rev-parse','HEAD'))
            subprocess.run([sys.executable,lab/'draft_storage/issue_exact.py'],env=env,cwd=work,check=True)
            native=(work/'ev-fr-native.json').read_bytes()
            env.update(ISSUER_RUN='8',LAB_HEAD=env['GITHUB_SHA'],PRODUCTION_HEAD=git(ROOT,'rev-parse','HEAD'),
                       BASE_TIP=tip,EXPECTED_REVISION=rev,APPROVED_ENGINE='test',NATIVE_SHA256=digest(native),
                       GITHUB_RUN_ID='9',GITHUB_SHA='f'*40)
            cmd=[sys.executable,Path(__file__).with_name('propose_exact.py').resolve()]
            bad=subprocess.run(cmd,env=dict(env,NATIVE_SHA256='0'*64),cwd=work,capture_output=True)
            self.assertIn(b'wrong receipt pin',bad.stderr)
            subprocess.run(cmd,env=env,cwd=work,check=True)
            data=(work/'ev-fr-proposal.json').read_bytes()
            x=json.loads(data)
            self.assertEqual(x['native']['count'],6000)
            self.assertTrue(x['native']['fixture'])
            self.assertEqual(x['proposal']['changed'],1)
            with patch.object(dispatch_exact,'artifact',side_effect=[native,data]),self.assertRaisesRegex(ValueError,'fixture'):
                dispatch_exact.load(dict(issuer={},prep={}),env|dict(PREP_HEAD='f'*40))
            args=(remote.as_uri(),'isolated',data,digest(data))
            final=promote(*args)
            self.assertEqual(promote(*args),'replay')
            git(live,'clone','-q',str(remote),str(work/'consumer'))
            reader=work/'consumer'
            self.assertEqual(git(reader,'rev-parse','HEAD'),final)
            self.assertEqual(plain(reader/'current.json')['manifestSha256'],x['proposal']['manifest'])
            self.assertEqual(git(reader,'diff','--name-only',tip,final).splitlines(),sorted(META|{tile}))
            price=json.loads(gzip.decompress((reader/tile).read_bytes()))['emspOffers'][0]['pricing']['rules'][0]['pricePerKwh']
            self.assertEqual(price,2)
            print('SYNTHETIC EXACT 6000 members; one change; five files; independent readback + replay',final)
