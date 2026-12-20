"""Run from lab after a verified restore. No API calls, no push, no credentials."""
from datetime import datetime, timezone
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from batch import Sandbox, pending, encode, sha256, require, verify_members, LOCK
from contextlib import chdir
import fcntl
from rehearse_ev_scope import plain, rehearse


def read(name):
    return plain(Path(name))


def exercise(receipt, proof, key):
    tip = receipt['pins']['tip']
    with TemporaryDirectory() as work:
        box = Sandbox(Path(work)/'sandbox',tip)
        final = box.stage(receipt,proof,key)
        race = box.commit(tip,{},b'Concurrent update')
        box.advance(tip,race)
        try:
            box.advance(tip,final)
        except subprocess.CalledProcessError:
            require(box.head()==race,'stale update overwrote winner')
        else:
            raise AssertionError('CAS accepted old head')
        # The concurrent ref belongs to this disposable Git repository only.
        box.advance(race,tip)
        box.advance(tip,final)
        require(key in box.consumed(),'lost receipt')
        require(not box.git('remote'),'unexpected remote')
        box.rollback(tip,final)
        require(key in box.consumed(),'rollback lost receipt')
        print('OFFLINE CAS, journal and rollback OK',receipt['changed'],key)


def replay():
    require(os.environ.get('MODE')=='simulation' and not os.getenv('GH_TOKEN'),'offline only')
    groups=read('groups.json')
    pins=read('../pins.json')
    require(groups['run']==pins['sourceRun'] and groups['artifact']==pins['artifact'],'source moved')
    state=Path('state/pending/state/data/electroverse')
    checked=plain(state/'tariff_cache/checked-at.json')['checkedAt']
    ids=[str(m['electroverseLocationPk']) for m in plain(state/'irve_location_mapping.json')['mappings']]
    from scripts.v9_electroverse_cycle import ev
    import json
    ordered=json.loads(subprocess.check_output(['node','-e',
        "console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0)).sort((a,b)=>a.localeCompare(b))))"],input=encode(ids)))
    expected={i:ordered[i:i+ev.CHUNK_SIZE] for i in range(0,len(ids),ev.CHUNK_SIZE)}
    for key,status,single in pending(groups,checked,expected,datetime.now(timezone.utc),set()):
        print('REAL CLOCK',single['groups'][0]['offset'],status)
        if status!='ready':
            continue
        with TemporaryDirectory(dir='..') as temp:
            root=Path(temp).resolve()
            for name in ('live','compiled','state'):
                (root/name).symlink_to(Path(name).resolve())
            (root/'groups.json').write_bytes(encode(single))
            for script in ('ev_select','ev_stage'):
                job=subprocess.run([sys.executable,str(Path('../scripts',script+'.py').resolve())],
                                   cwd=root,stderr=subprocess.PIPE)
                if job.returncode and job.stderr.rstrip().endswith(b'ValueError: empty or ambiguous delta'):
                    print('HELD empty or ambiguous delta')
                    break
                if job.returncode:
                    raise RuntimeError(job.stderr.decode()[-500:])
            else:
                receipt=plain(root/'proof/result.json')
                receipt['batch']=key
                (root/'proof/result.json').write_bytes(encode(receipt))
                print('OFFLINE single group staged',key,receipt['changed'],receipt['manifest'],flush=True)
                browser=Path('scripts/ev_ui.mjs').resolve()
                with chdir(root):
                    subprocess.run(['node',str(browser)],check=True,timeout=300,
                                   env=dict(os.environ,EV_SCOPE_SHARD='FR',
                                            EV_SCOPE_CLOCK=datetime.now(timezone.utc).isoformat()))
                    with (Path(os.environ['RUNNER_TEMP'])/LOCK).open('a') as lock:
                        fcntl.flock(lock,fcntl.LOCK_EX)
                        live=read('live/data-manifest.json')
                        new=read('qualified/data-manifest.json')
                        from ev_scope_guard import validate, OVERLAY, REVIEW
                        import gzip
                        manifests=[read(name+'/'+OVERLAY) for name in ('live','qualified')]
                        reviews=[json.loads(gzip.decompress(Path(name,REVIEW).read_bytes()))
                                 for name in ('live','qualified')]
                        paths=[p for p,h in live['files'].items() if new['files'][p]!=h]
                        diff=sorted(paths+['current.json','data-manifest.json'])
                        digest=sha256(Path('qualified/data-manifest.json').read_bytes()).hexdigest()
                        changed=validate(pins['tip'],read('../pins.json')['tip'],receipt['manifest'],
                                         digest,live,new,*manifests,*reviews,diff)
                        require(verify_members(single,checked,changed)==receipt['changed'],'group mismatch')
                        require(any(k==key and s=='ready' for k,s,_ in
                                    pending(groups,checked,expected,datetime.now(timezone.utc),set())),
                                'expired during browser run')
                        exercise(receipt,dict(changedFiles=changed,expectedDiff=diff),key)
                        print('GROUP_BROWSER_AND_GIT_OK',key,receipt['changed'],flush=True)
    # Exercise Git plumbing independently on the exact historical multi-group fixture.
    r=read('../proof/result.json')
    archived=plain(Path(os.environ['RUNNER_TEMP'])/'exact-ev-receipt.json')
    proof=rehearse(Path('live'),Path('qualified'),archived,r,pins,
                   datetime.fromisoformat('2026-12-20T11:55:00+00:00'))
    exercise(r,proof,sha256(encode(['fixture',r['manifest']])).hexdigest())


if __name__=='__main__':
    replay()
