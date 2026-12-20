"""Exact two-commit EV promotion. Only derived, already reviewed public rows enter Git."""
from copy import deepcopy
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from batch import encode
from ev_prep_guard import fresh, require
from ev_scope_guard import PREFIX, OVERLAY, REVIEW
from rehearse_ev_scope import MANIFEST, plain, verify_tree

ALLOWED = {PREFIX+f't_{tile}.json.gz' for tile in ('89_-2','94_-3','95_1')}
META = {'current.json', MANIFEST, REVIEW, OVERLAY}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def utc():
    return datetime.now(timezone.utc)


def git(repo, *args):
    return subprocess.check_output(['git','-C',str(repo),*args],text=True).strip()


def batch_key(r):
    return digest(encode([r['cycle']['baselineSetSha256'],r['run'],r['artifacts'][0][0],r['offset']]))


def validate_package(data, seal, clock):
    require(digest(data)==seal,'unapproved package')
    x=json.loads(data)
    p,r,quotes=x['proposal'],x['native'],x['quotes']
    pins=p['pins']
    require(p['mode']=='prepare' and p['publication'] is False and p['requiresApproval'] is True
            and p['purpose']=='exact-fr-promotion' and 'publishable' not in p,'not protected preparation')
    require(r['schema']=='data-lab/ev-fr-batch/v1' and r['country']=='FR' and r['channel']=='Electroverse'
            and r['decision']=='admit-for-protected-preparation' and r['publication'] is False
            and r['count']==6000 and all(re.fullmatch('[a-f0-9]{64}',r[k]) for k in ('membership','records')) and p['batch']==batch_key(r) and pins['native']==digest(encode(r))
            and pins['sourceRun']==r['run'] and pins['artifact']==r['artifacts'][0][0]
            and p['parent']==r['cycle']['baselineSetSha256'],'wrong native receipt')
    require(re.fullmatch('[0-9a-f]{40}',pins['tip']) and len(quotes)==len(p['checks'])==p['changed']>0,
            'invalid base or empty proposal')
    dates=[datetime.fromisoformat(r[k]) for k in ('earliest','latest','issuedAt')]
    now=clock()
    require(dates==sorted(dates) and all(fresh(s,now) for s in [r['earliest'],r['issuedAt'],*p['checks']]),
            'expired or future')
    require(sorted(p['checks'])==sorted(b['metadata']['checkedAt'] for _,b in quotes),'wrong dates')
    seen=set()
    for a,b in quotes:
        meta=b['metadata']
        require(a['provider']=='Electroverse' and a['countries']==['FR'] and a['currency']=='EUR'
                and a['verifiedScope']=='exact_evse' and len(a['evseIds'])==1 and a['metadata']['verified']
                and a['metadata']['connectorPks'] and not a['metadata'].get('incompletePricingReason')
                and a['id'] not in seen and a['evseIds'][0] not in seen,'ambiguous or unsupported scope')
        seen.update([a['id'],a['evseIds'][0]])
        checked=datetime.fromisoformat(meta['checkedAt'])
        require(meta['sourceArtifact']==pins['artifact'] and meta['sourceRun']==r['run']
                and meta['groupOffset']==r['offset'] and dates[0]<=checked<=dates[1]
                and datetime.fromisoformat(a['metadata']['fetchedAt'])<datetime.fromisoformat(meta['fetchedAt'])<=checked
                and (not a['metadata'].get('checkedAt') or datetime.fromisoformat(a['metadata']['checkedAt'])<checked),
                'wrong origin or older offer')
        expected=deepcopy(a)
        for k in ('tariffHash','checkedAt','fetchedAt','sourceRun','sourceArtifact','groupOffset'):
            expected['metadata'][k]=meta[k]
        for old,new in zip(expected['pricing']['rules'],b['pricing']['rules'],strict=True):
            for price in (old['pricePerKwh'],new['pricePerKwh']):
                require(type(price) in (float,int) and math.isfinite(price) and price>0,'unproven price')
            old['pricePerKwh']=new['pricePerKwh']
        require(expected==b and b['pricing']!=a['pricing'],'identity or contract changed')
    return p,quotes


def rebuild(root, quotes):
    """Recompute all derived bytes from the checked out tip, never accept supplied paths."""
    overlay=plain(root/OVERLAY)
    manifest=plain(root/MANIFEST)
    requested={a['id']:(a,b) for a,b in quotes}
    found=set()
    for tile in overlay['tiles']:
        path=PREFIX+tile['file']
        if path not in ALLOWED:
            continue
        src=root/path
        payload=json.loads(gzip.decompress(src.read_bytes()))
        changed=False
        for i,row in enumerate(payload['emspOffers']):
            if row['id'] not in requested:
                continue
            old,new=requested[row['id']]
            require(row==old and row['id'] not in found,'incorrect or duplicate preimage')
            found.add(row['id'])
            payload['emspOffers'][i]=new
            changed=True
        if changed:
            raw=gzip.compress(json.dumps(payload).encode(),mtime=0)
            src.write_bytes(raw)
            tile['sha256']=manifest['files'][path]=digest(raw)
    require(found==set(requested),'incomplete patch')
    (root/OVERLAY).write_text(json.dumps(overlay))
    binding=manifest['files'][OVERLAY]=digest((root/OVERLAY).read_bytes())
    review=json.loads(gzip.decompress((root/REVIEW).read_bytes()))
    review['platforms']['electroverse']['manifestSha256']=binding
    (root/REVIEW).write_bytes(gzip.compress(json.dumps(review).encode(),mtime=0))
    manifest['files'][REVIEW]=digest((root/REVIEW).read_bytes())
    (root/MANIFEST).write_bytes(encode(manifest)+b'\n')


def promote(remote, ref, data, seal, *, clock=utc, prewrite=lambda:None, race=lambda:None):
    p,quotes=validate_package(data,seal,clock)
    tip=p['pins']['tip']
    with TemporaryDirectory() as tmp:
        root=Path(tmp)/'candidate'
        base=Path(tmp)/'base'
        subprocess.run(['git','clone','-q','--single-branch','--branch',ref,'--no-tags',
                        '--filter=blob:none',remote,str(root)],check=True)
        require(git(root,'rev-parse','--is-shallow-repository')=='false','incomplete journal')
        consumed=git(root,'log','--format=%(trailers:key=EV-Batch,valueonly)').split()
        if p['batch'] in consumed:
            return 'replay'
        target='refs/heads/'+ref

        def compare():
            validate_package(data,seal,clock)
            require(git(root,'ls-remote','--refs','origin',target).split()==[tip,target],'moved pointer')

        require(git(root,'rev-parse','HEAD')==tip and plain(root/'current.json')==p['base']
                and git(root,'rev-parse','HEAD^')==p['base']['revision'],'wrong served revision')
        require(not git(root,'ls-files','-s').startswith('120000 ') and
                not any(path.is_symlink() for path in root.rglob('*')),'unexpected symlink')
        require(git(root,'diff','--name-only','HEAD^','HEAD')=='current.json','unexpected pointer commit')
        git(root,'worktree','add','--quiet','--detach',str(base),tip)
        compare()
        rebuild(root,quotes)
        proof=verify_tree(base,root,p,p['pins'])
        paths=set(proof['expectedDiff'])
        require(META<paths<=META|ALLOWED and sorted(paths)==p['scope'],'unapproved paths')
        git(root,'config','user.name','TCC promotion')
        git(root,'config','user.email','41898282+github-actions[bot]@users.noreply.github.com')
        git(root,'add','--',*sorted(paths-{'current.json'}))
        git(root,'commit','-qm','Update reviewed Electroverse FR rates')
        payload=git(root,'rev-parse','HEAD')
        (root/'current.json').write_bytes(encode(dict(p['base'],revision=payload,manifestSha256=p['manifest']))+b'\n')
        git(root,'add','--','current.json')
        git(root,'commit','-qm',f"Select exact FR delta\n\nEV-Batch: {p['batch']}\nEV-Approval: {seal}")
        final=git(root,'rev-parse','HEAD')
        require(git(root,'rev-parse','HEAD^^')==tip and
                git(root,'diff','--name-only',tip,final).splitlines()==sorted(paths),'unexpected Git diff')
        for path in paths:
            require(git(root,'rev-parse',final+':'+path)==git(root,'hash-object','--no-filters',path),
                    'changed staged bytes')
        prewrite()
        compare()
        race()  # tests can advance the remote after the final read
        git(root,'push','--atomic','--force-with-lease='+target+':'+tip,'origin',final+':'+target)
        require(git(root,'ls-remote','--refs','origin',target).split()==[final,target],'readback mismatch')
        return final
