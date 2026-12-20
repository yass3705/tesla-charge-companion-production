"""Offline rehearsal only. Neither uploads files nor updates any remote ref."""
import datetime
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
from ev_freshness import checks, classify, AT
from write_v9_public_data import digest, writer

PREFIX = 'snapshot-inputs/FR/platforms/electroverse/'
MANIFEST = 'data-manifest.json'
REVIEW = 'snapshot-inputs/FR/irve-source-review.json.gz'


def load(p):
    return json.loads(p.read_bytes())


def save(p, obj):
    p.write_text(json.dumps(obj, sort_keys=True, separators=(',', ':'))+'\n')


def verify(root, expected):
    assert load(root/MANIFEST) == expected
    for name, sha in expected['files'].items():
        assert digest(root/name) == sha, name


def git(root, *args):
    return subprocess.check_output(['git','-C',str(root),*args], text=True).strip()


def main():
    live, stage = map(Path, ('live','scratch'))
    ref = load(Path('group-receipts/final.json'))
    assert ref['at']==AT.isoformat() and ref['withheld']==8
    assert ref['changed']+sum(ref['excluded'].values())==121
    ledger=checks()
    assert ref['base'] == load(live/'current.json')
    assert git(live,'rev-parse','HEAD') == os.environ['TIP']
    assert git(live,'rev-parse','HEAD^') == ref['base']['revision']
    assert digest(live/MANIFEST) == ref['base']['manifestSha256']
    old = load(live/MANIFEST)
    verify(live,old)
    assert old['reveOverlay']['runId']==50579096988
    assert load(live/'snapshot-inputs/FR/irve-renewal.json')['artifactId']==17355926405
    src = Path('qualified')
    assert digest(src/PREFIX/'manifest.json') == ref['manifest']
    copy = json.loads(json.dumps(old))
    count = 0
    stamps = []
    for tile in load(src/PREFIX/'manifest.json')['tiles']:
        f = PREFIX+tile['file']
        assert f in old['files'] and digest(src/f)==tile['sha256']
        if tile['sha256']==old['files'][f]:
            continue
        a,b = [json.loads(gzip.decompress((root/f).read_bytes())) for root in (live,src)]
        for prior,after in zip(a['emspOffers'],b['emspOffers'],strict=True):
            if prior == after:
                continue
            count += 1
            assert prior['provider']==after['provider']=='Electroverse'
            assert prior['evseIds']==after['evseIds'] and prior['id']==after['id']
            assert prior['pricing']!=after['pricing']
            meta=after['metadata']
            assert meta['sourceArtifact']==17349782019 and meta['sourceRun']==50583502505
            checked=ledger.get(meta['electroverseLocationPk'])
            assert classify(checked,AT)=='fresh' and checked==meta['checkedAt']
            stamp=datetime.datetime.fromisoformat
            assert stamp(meta['fetchedAt'])>stamp(prior['metadata']['fetchedAt'])
            stamps.append(checked)
        copy['files'][f]=tile['sha256']
    assert count==ref['changed'] and 0<count<=121
    print('VERIFIED',count,min(stamps),max(stamps))
    copy['files'][PREFIX+'manifest.json']=ref['manifest']
    # Keep the IRVE source and identity decisions intact. Bind only the derived review.
    review=json.loads(gzip.decompress((live/REVIEW).read_bytes()))
    section=review['platforms']['electroverse']
    assert section['manifestSha256']==old['files'][PREFIX+'manifest.json']
    section['manifestSha256']=ref['manifest']
    (src/REVIEW).write_bytes(gzip.compress(json.dumps(review).encode(),mtime=0))
    copy['files'][REVIEW]=digest(src/REVIEW)
    save(src/MANIFEST,copy)
    for name in old['files']:
        if not (src/name).exists():
            (src/name).parent.mkdir(parents=True,exist_ok=True)
            os.link(live/name,src/name)
    verify(src,copy)
    shutil.copytree(live,stage,ignore=shutil.ignore_patterns('.git'))
    writer(stage,src)
    verify(stage,copy)
    writer(stage,live)
    verify(stage,old)
    assert digest(stage/MANIFEST)==ref['base']['manifestSha256']
    print('ROLLBACK',len(old['files']),'verified; pointer untouched')


if __name__=='__main__':
    main()
