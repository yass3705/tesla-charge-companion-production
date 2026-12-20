"""Private scratch only. Reconstruct reviewed prices from source, never accept caller quotes."""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

from batch import verify_members
from issue_exact import calculate, context, group, head, output
from live_proposal import save, URL
from promote_exact import (batch_key, digest, encode, git, MANIFEST, META, rebuild, require,
                           utc, validate_package, verify_tree, plain, OVERLAY, PREFIX)
from rehearse_ev_scope import verify_bundle

LIVE=Path('live')
CODE=Path(__file__).resolve().parents[3]


def compile_group(restored):
    old,ids,checked,rows,mapping,excluded=restored
    selected=dict(run=old['run'],artifact=old['artifacts'][0][0],parent=old['cycle']['baselineSetSha256'],
                  groups=[dict(offset=old['offset'],ids=ids)])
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
    scripts=CODE/'scripts'
    dest=Path('compiled').absolute()
    require(not dest.exists() and not dest.is_symlink(),'dirty scratch')
    diag=subprocess.run(['node',scripts/'build_electroverse_r9_evse_overlay.mjs',dest],
                        cwd=state,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
    count=plain(dest/'manifest.json')['stats']['publishedOffers']
    require(0<count<5000 and diag.returncode==1 and
            f'Error: too few safe Electroverse EVSE offers: {count}\n'.encode() in diag.stderr,
            'unexpected compiler outcome')
    subprocess.run([sys.executable,scripts/'ev_select.py'],check=True)
    return selected,plain(Path('quotes.json'))


def main():
    env=os.environ
    fixture,prep=context('1482558092',Path('storage'))
    origin=json.loads(env['APPROVED_ORIGIN'])
    native=Path('ev-fr-native.json').read_bytes()
    require(digest(native)==env['NATIVE_SHA256'],'wrong receipt pin')
    r=json.loads(native)
    restored=group(Path('bundle'),origin,utc())
    issuer=dict(run=int(env['ISSUER_RUN']),head=env['LAB_HEAD'])
    issued=datetime.fromisoformat(r['issuedAt'])
    require(head(Path('lab'))==issuer['head'] and head(CODE)==env['PRODUCTION_HEAD']
            and datetime.fromisoformat(restored[0]['issuedAt'])<=issued<=utc()
            and native==encode(calculate(restored,origin,issuer,issued,fixture)),'unverified admission')
    tip=env['BASE_TIP']
    pointer=plain(LIVE/'current.json')
    key=batch_key(r)

    def check():
        require(head(LIVE)==tip and git(LIVE,'rev-parse','HEAD^')==pointer['revision']
                and pointer['revision']==env['EXPECTED_REVISION']
                and git(LIVE,'diff','--name-only','HEAD^','HEAD')=='current.json'
                and not git(LIVE,'status','--porcelain') and git(LIVE,'rev-parse','--is-shallow-repository')=='false'
                and key not in git(LIVE,'log','--format=%(trailers:key=EV-Batch,valueonly)').split(),
                'base moved or replay')
        if not fixture:
            for ref,expected in [('v9-public-data',tip),('main',env['PRODUCTION_HEAD'])]:
                name='refs/heads/'+ref
                require(git(LIVE,'ls-remote',URL,name).split()==[expected,name],'remote moved')
    check()
    base=plain(LIVE/MANIFEST)
    require(digest((LIVE/MANIFEST).read_bytes())==pointer['manifestSha256'],'wrong manifest')
    verify_bundle(LIVE,base)
    irve=plain(LIVE/'snapshot-inputs/FR/irve-renewal.json')
    require(irve['state']=='accepted' and irve['allSha256']==base['files']['runtime/data/v9/france-static/all.json.gz']
            and base['reveOverlay']['runId'] and base['engine']==env['APPROVED_ENGINE'],'source drift')
    selected,quotes=compile_group(restored)
    # Rebuild with the writer's canonical key order, independent of selection output.
    target=Path('rebuilt')
    shutil.copytree(LIVE,target,ignore=shutil.ignore_patterns('.git'))
    rebuild(target,json.loads(encode(quotes)))
    pins=dict(tip=tip,main=env['PRODUCTION_HEAD'],archive=origin['archive'],index=origin['index'],
              native=digest(native),sourceRun=r['run'],artifact=r['artifacts'][0][0])
    p=dict(mode='prepare',publication=False,requiresApproval=True,purpose='exact-fr-promotion',
           batch=key,pins=pins,run=prep['run'],sha=prep['head'],parent=selected['parent'],
           base=pointer,engine=base['engine'],irve=irve['artifactId'],reveOverlay=base['reveOverlay'],
           changed=len(quotes),checks=[b['metadata']['checkedAt'] for a,b in quotes],
           manifest=digest((target/MANIFEST).read_bytes()))
    proof=verify_tree(LIVE,target,p,pins)
    p['scope']=proof['expectedDiff']
    require(verify_members(selected,restored[2],proof['changedFiles'])==len(quotes),'group mismatch')
    for path in proof['changedFiles']:
        if path.startswith(PREFIX) and path!=OVERLAY:
            import gzip
            def content(root):
                return json.loads(gzip.decompress((root/path).read_bytes()))
            require(content(target)==content(Path('qualified')),'selector mismatch')
    package=dict(native=r,quotes=quotes,proposal=p)
    check()
    data=encode(package)
    validate_package(data,digest(data),utc)
    from promote_exact import ALLOWED
    require(META<set(p['scope'])<=META|ALLOWED,'outside pilot')
    output('ev-fr-proposal',package)


if __name__=='__main__':
    main()
