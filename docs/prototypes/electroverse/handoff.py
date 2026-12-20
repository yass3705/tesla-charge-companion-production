"""TCC receipt v1: separate prepare and isolated promotion processes, no site writer."""
import argparse
from contextlib import chdir
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from batch import LOCK, REF, Sandbox, encode, pending, require, sha256, verify_members
from ev_prep_guard import recheck
from rehearse_ev_scope import plain, verify_tree

ROOT=Path(__file__).resolve().parents[3]
LAB=ROOT/'lab'
TARGET=LAB/'delivery-test'
PINS=ROOT/'pins.json'


def now():
    return datetime.now(timezone.utc)


def digest(raw):
    return sha256(raw).hexdigest()


def resolve(offset, pins):
    """Read the restored producer ledger again, independently of groups.json."""
    from scripts.v9_electroverse_cycle import ev
    from scripts.v9_electroverse_cycle_history import validate
    evidence=plain(ROOT/f"evidence-{pins['sourceRun']}.json")
    cycle=validate(LAB/'state')
    require(evidence['cycle']==cycle and evidence['status']=='checkpoint'
            and evidence['head']==pins['sourceHead'] and evidence['run']==pins['sourceRun']
            and evidence['artifacts'][0]==[pins['artifact'],pins['digest']], 'proof/state mismatch')
    state=LAB/'state/pending/state'
    ledger=plain(state/ev.LEDGER)
    ids=[str(x['electroverseLocationPk']) for x in plain(state/ev.MAPPING)['mappings']]
    require(len(set(ids))==len(ids),'ambiguous source mapping')
    order=json.loads(subprocess.check_output(['node','-e',
        "console.log(JSON.stringify(JSON.parse(require('fs').readFileSync(0)).sort((a,b)=>a.localeCompare(b))))"],input=encode(ids)))
    expected={i:order[i:i+ev.CHUNK_SIZE] for i in range(0,len(ids),ev.CHUNK_SIZE)}
    sealed=plain(LAB/'groups.json')
    require(sealed['parent']==cycle['baselineSetSha256'] and sealed['run']==pins['sourceRun']
            and sealed['artifact']==pins['artifact'] and ledger['mode']=='full'
            and [g['offset'] for g in sealed['groups']]==ledger['completed'],'incomplete producer ledger')
    checked=plain(state/'data/electroverse/tariff_cache/checked-at.json')['checkedAt']
    event,=[row for row in pending(sealed,checked,expected,now(),set())
            if row[2]['groups'][0]['offset']==offset]
    key,status,group=event
    require(status=='ready','group '+status)
    members=group['groups'][0]['ids']
    require(not set(members).intersection((ledger.get('pending') or {}).get('pks',[])),'partial group')
    from native import bind
    source=bind(ROOT/'native.json',evidence,offset,members,checked,
                state/'data/electroverse/tariff_cache',now())
    return key,group,source,checked


def build(offset,pins):
    key,group,source,checked=resolve(offset,pins)
    for name in ('state','compiled','live'):
        Path(name).symlink_to(LAB/name)
    Path('groups.json').write_bytes(encode(group))
    for name in ('ev_select','ev_stage'):
        subprocess.run([sys.executable,str(ROOT/'scripts'/f'{name}.py')],check=True)
    r=plain(Path('proof/result.json'))
    require(r['mode']=='simulation' and r['publication'] is False,'test destination only')
    r.update(batch=key,source=source)
    recheck(r,pins,now())
    scope=verify_tree(Path('live'),Path('qualified'),r,pins)
    require(verify_members(group,checked,scope['changedFiles'])==r['changed'],'unexpected offer count')
    return r,scope


class Destination(Sandbox):
    """Reopen a fixed disposable test service. Never accept a URL or a branch argument."""
    def __init__(self,tip):
        if not TARGET.exists():
            with chdir(LAB):
                super().__init__(TARGET,tip)
        else:
            self.path=TARGET
        require(TARGET.resolve()==TARGET and not self.git('remote') and
                self.git('rev-parse','--show-toplevel')==str(TARGET),'non-isolated repository')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['prepare','promote-test'])
    parser.add_argument('offset',type=int)
    parser.add_argument('--reviewed-sha256')
    args=parser.parse_args()
    require(os.environ.get('MODE')=='simulation' and not os.getenv('GH_TOKEN') and
            not os.getenv('GITHUB_TOKEN') and not os.getenv('GIT_DIR'),'isolated process only')
    pins=plain(PINS)
    path=LAB/f'batch-{args.offset}.json'
    with (LAB/LOCK).open('a') as lock, TemporaryDirectory(dir=ROOT) as tmp, chdir(tmp):
        fcntl.flock(lock,fcntl.LOCK_EX)
        if args.action=='prepare':
            receipt,proof=build(args.offset,pins)
            for name in ('allow.json','sites.json','controls.json'):
                (LAB/name).write_bytes(Path(name).read_bytes())
            with path.open('xb') as out:
                out.write(encode(receipt))
            print('NATIVE BATCH',args.offset,receipt['source']['native']['count'],receipt['batch'],digest(path.read_bytes()))
            return
        raw=path.read_bytes()
        require(digest(raw)==args.reviewed_sha256,'different receipt')
        receipt=json.loads(raw)
        require(receipt['source']['native']['offset']==args.offset and receipt['pins']==pins,'wrong pins')
        box=Destination(pins['tip'])
        if receipt['batch'] in box.consumed():
            print('DUPLICATE no write',box.head())
            return
        require(box.head()==pins['tip'],'target moved')
        rebuilt,proof=build(args.offset,pins)
        require(encode(rebuilt)==raw,'independent reconstruction failed')
        final=box.stage(receipt,proof,receipt['batch'])
        require(resolve(args.offset,pins)[2]==receipt['source'],'changed evidence')
        recheck(receipt,plain(PINS),now())
        box.advance(pins['tip'],final)
        require(box.head()==final and receipt['batch'] in box.consumed(),'receipt lost')
        print('DELIVERED TEST ONLY',final,receipt['changed'],proof['expectedDiff'])


if __name__=='__main__':
    main()
