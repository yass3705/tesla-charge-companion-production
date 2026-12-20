"""Private-runner, offline proposal only. No upload or write to either repository."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from batch import Sandbox, verify_members, encode, require
from ev_prep_guard import fresh, recheck
from native import RECEIPT, verify
from rehearse_ev_scope import plain, verify_tree

URL='https://github.com/yass3705/tesla-charge-companion-production.git'
LIVE=Path('live')
CODE=Path('production/scripts')


def git(path,*args):
    return subprocess.check_output(['git','-C',str(path),*args],text=True).strip()


def guard(tip, observed, baseline, pointer, times, now, seen, key):
    require(re.fullmatch('[0-9a-f]{40}',tip) and tip==observed and baseline==pointer,'moved pointer')
    require(key not in seen,'duplicate batch')
    require(times and all(fresh(t,now) for t in times),'no admissible group')


def now():
    return datetime.now(timezone.utc)


def save(path,value):
    with Path(path).open('xb') as f:
        f.write(encode(value))


def prepare():
    from restore_group import restore
    env=os.environ
    require(env.get('MODE')=='simulation' and not env.get('GH_TOKEN') and not env.get('GITHUB_TOKEN'),
            'isolated process only')
    tip=env['BASE_TIP']
    baseline=plain(LIVE/'current.json')
    require(git(LIVE,'rev-parse','HEAD')==tip and git(LIVE,'rev-parse','HEAD^')==baseline['revision']
            and baseline['revision']==env['EXPECTED_REVISION'],'base pin')
    require(git('bundle','rev-parse','HEAD')==env['ARCHIVE_COMMIT'],'archive pin')
    print('UTC',now().isoformat(),'BASE',tip,baseline)
    group=restore(Path('bundle'),env['INDEX'],RECEIPT,now())
    if not group:
        print('ZERO: no fresh complete group')
        return
    r,ids,checked,rows,mapping,excluded=group
    expected={k:r[k] for k in ('run','head','job','artifacts','cycle','offset','count','membership',
                                'records','earliest','latest')}
    verify(r,expected,now(),RECEIPT)
    key=hashlib.sha256(encode([r['cycle']['baselineSetSha256'],r['run'],r['artifacts'][0][0],r['offset']])).hexdigest()
    box=Sandbox('offline-destination',tip)
    def check():
        latest=git(LIVE,'ls-remote',URL,'refs/heads/v9-public-data').split()[0]
        guard(tip,latest,baseline,json.loads(box.git('show',box.head()+':current.json')),
              list(checked.values()),now(),box.consumed(),key)
    check()
    pins=dict(tip=tip,artifact=r['artifacts'][0][0],sourceRun=r['run'],
              archive=env['ARCHIVE_COMMIT'],index=env['INDEX'],native=RECEIPT)
    save('../pins.json',pins)
    selected=dict(run=r['run'],artifact=pins['artifact'],parent=r['cycle']['baselineSetSha256'],
                  groups=[dict(offset=r['offset'],ids=ids)])
    save('groups.json',selected)
    state=Path('state/pending/state')
    cache=state/'data/electroverse/tariff_cache'
    cache.mkdir(parents=True)
    for m in mapping:
        m['irvePdcIds']=[p for p in m['irvePdcIds'] if re.sub('[^A-Z0-9]','',str(p).upper()) not in excluded]
    save(cache.parent/'irve_location_mapping.json',dict(mappings=mapping))
    save(cache/'checked-at.json',dict(checkedAt=checked))
    save(cache/'shard-000.json',dict(stations=rows))
    save(cache/'manifest.json',dict(shards=[dict(file='shard-000.json')],totalStations=len(ids)))
    # National replacement must remain rejected for this small group.
    diag=subprocess.run(['node',str((CODE/'build_electroverse_r9_evse_overlay.mjs').resolve()),
                         str(Path('compiled').resolve())],cwd=state,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    require(diag.returncode==1 and b'Error: too few safe Electroverse EVSE offers: 2926' in diag.stderr,
            'unexpected compiler result')
    result=subprocess.run([sys.executable,CODE/'ev_select.py'],stderr=subprocess.PIPE)
    if result.returncode and result.stderr.rstrip().endswith(b'ValueError: empty or ambiguous delta'):
        print('ZERO: no isolated admissible change')
        return
    result.check_returncode()
    subprocess.run([sys.executable,CODE/'ev_stage.py'],check=True)
    receipt=plain(Path('proof/result.json'))
    recheck(receipt,pins,now())
    proof=verify_tree(LIVE,Path('qualified'),receipt,pins)
    require(verify_members(selected,checked,proof['changedFiles'])==receipt['changed'],'group membership')
    print('SCOPE',proof['expectedDiff'],'REVE',receipt['reveOverlay'])
    final=box.stage(receipt,proof,key)
    check()
    box.advance(tip,final)
    try:
        guard(tip,tip,baseline,baseline,list(checked.values()),now(),box.consumed(),key)
    except ValueError as error:
        require(str(error)=='duplicate batch','wrong guard')
    else:
        raise ValueError('replay accepted')
    subprocess.run(['git','clone','-q','--no-local','-b','rehearsal','offline-destination','consumer'],check=True)
    require(git('consumer','rev-parse','HEAD')==final and
            plain(Path('consumer/current.json'))['revision']==git('consumer','rev-parse','HEAD^'),'consumer pointer')
    Path('qualified').rename('prepared')
    Path('consumer').rename('qualified')
    subprocess.run(['node','production/docs/prototypes/electroverse/ev_scope_sharded_browser.mjs'],
                   env=dict(env,EV_DELIVERY='1',EV_SCOPE_SHARD='FR',EV_SCOPE_CLOCK=now().isoformat()),check=True)
    box.rollback(tip,final)
    require(git(LIVE,'ls-remote',URL,'refs/heads/v9-public-data').split()[0]==tip,'tip moved after test')
    guard(tip,tip,baseline,baseline,list(checked.values()),now(),set(),key)
    recheck(receipt,pins,now())
    proposal=dict(receipt,batch=key,scope=proof['expectedDiff'],requiresApproval=True,publishable=False)
    save('proof/proposal.json',proposal)
    print('PROPOSAL ONLY',receipt['changed'],receipt['manifest'],hashlib.sha256(encode(proposal)).hexdigest())
    with open(env['GITHUB_STEP_SUMMARY'],'a') as f:
        print('Offline only. Full qualification envelope, without tariff rows.\n\n    '+encode(proposal).decode(),file=f)


if __name__=='__main__':
    prepare()
