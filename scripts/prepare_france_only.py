"""Assemble a verified delta on the exact archived shell. Never publish."""
import json, gzip, shutil, os, re
from pathlib import Path
from qualify_v9_france_refresh import qualify
from package_v9_public_data import sha, engine_fingerprint, package
def put(p,obj):
    Path(p).write_text(json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'))+'\n')
live,base,dest=map(Path,['live','baseline','candidate'])
pointer=json.load(open('pointer.json'))
assert sha(live/'data-manifest.json')==pointer['manifestSha256']
public=json.load(open(live/'data-manifest.json'))
m=json.load(open(base/'manifest.json'))
assert engine_fingerprint(m)==public['engine']
for item in m['files']:
    assert sha(base/item['path'])==item['sha256'],item['path']
for f,h in public['files'].items():
    assert sha(live/f)==h
    (base/f).parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(live/f,base/f)
shutil.copytree(base,dest)
snapshot=os.environ["TCC_FR_PREP_SNAPSHOT"]
assert re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}-r[0-9]+", snapshot)
name='snapshot-inputs/FR/irve-source-review.json.gz'
prior=json.load(gzip.open(base/name))
for k,path in [('electra','electra/france'),('electroverse','electroverse/france-evse')]:
    p=Path('inputs/data/platforms')/path
    p.parent.mkdir(parents=True,exist_ok=True)
    p.symlink_to((live/'snapshot-inputs/FR/platforms'/k).resolve())
result=qualify(prior['candidateReceipt'],Path('old/data/national/france-irve-static-v9'),live/'runtime/data/v9/france-static',Path('inputs'))
for key,x in result['platforms'].items():
    moves=x['verifiedRenumberings']
    ids={r['offerId'] for r in moves}
    old=prior['platforms'][key]
    assert len(ids)==26 and old['manifestSha256']==x['manifestSha256']
    assert len(old['review'])==len(x['review'])+26 and [r for r in old['review'] if r['offerId'] not in ids]==x['review']
(dest/name).write_bytes(gzip.compress(json.dumps(result).encode(),mtime=0))
engine='runtime/assets/v9/session-engine.js'
shutil.copyfile('runtime-overrides/assets/v9/session-engine.js',dest/engine)
cfg='v9-production-shell/shell-config.json'
def refresh(folder):
    files=[]
    for p in sorted(folder.rglob('*')):
        if p.is_file() and p!=folder/'manifest.json':
            files.append(dict(path=p.relative_to(folder).as_posix(),sha256=sha(p),bytes=p.stat().st_size))
    obj={**m,'snapshotId':snapshot if folder == dest else m['snapshotId'],'files':files,'fileCount':len(files),'bytes':sum(f['bytes'] for f in files)}
    put(folder/'manifest.json',obj)
    return obj
refresh(base)
config=json.load(open(dest/cfg))
config['snapshotId']=snapshot
config['publicDataEngine']=engine_fingerprint(refresh(dest))
put(dest/cfg,config)
final=refresh(dest)
updated=package(dest,Path('export'))
delta={f for f in set(updated['files'])|set(public['files']) if updated['files'].get(f)!=public['files'].get(f)}
print('DELTA',len(delta),sorted(delta)[:5],flush=True)
assert delta=={name}
changed=[r['path'] for r in final['files'] if sha(base/r['path'])!=r['sha256']]
assert set(changed)=={name,cfg,engine}
put('proof/release.json',dict(commit=os.getenv('GITHUB_SHA'),tip=Path('tip').read_text().split()[0],pointer=pointer,
    fileHashes={e['path']:e['sha256'] for e in final['files']},engine=updated['engine'],manifest=sha(dest/'manifest.json'),reveOverlay=public['reveOverlay'],changed=changed,verified=len(public['files'])))
