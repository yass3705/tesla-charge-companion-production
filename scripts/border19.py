"""Assemble a verified delta on the exact archived shell. Never publish."""
import json, shutil, os, re
from pathlib import Path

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
for src,target in [('runtime-overrides/assets/v9/data-engine.js','runtime/assets/v9/data-engine.js'),('v9-production-shell/bridge.js','v9-production-shell/bridge.js')]:
    assert (dest/target).exists()
    shutil.copyfile(src,dest/target)
put('proof/base.json',pointer)
cfg="v9-production-shell/shell-config.json"
snapshot=os.environ['BORDER_SNAPSHOT']
assert re.fullmatch(r'\d{4}-\d{2}-\d{2}-r'+os.environ['GITHUB_RUN_ID'],snapshot)
def refresh(folder):
    files=[]
    for p in sorted(folder.rglob('*')):
        if p.is_file() and p!=folder/'manifest.json':
            files.append(dict(path=p.relative_to(folder).as_posix(),sha256=sha(p),bytes=p.stat().st_size))
    obj={**m,'snapshotId':snapshot if folder==dest else m['snapshotId'],'files':files,'fileCount':len(files),'bytes':sum(f['bytes'] for f in files)}
    put(folder/'manifest.json',obj)
    return obj
refresh(base)
config=json.load(open(dest/cfg))
config['snapshotId']=snapshot
config['publicDataEngine']=engine_fingerprint(refresh(dest))
put(dest/cfg,config)
final=refresh(dest)
updated=package(dest,Path('export'))
assert updated['files']==public['files']
assert updated['engine']!=public['engine']
assert updated['engine']=='7f1fa132080780638339e59f7e64da9210e4d99274f1fa617a1ec86550988602'
updated=dict(public,engine=updated['engine'])
put('export/data-manifest.json',updated)
before=json.load(open(base/'manifest.json'))
def hashes(obj):return {i['path']:i['sha256'] for i in obj['files']}
a,b=hashes(before),hashes(final)
assert a.keys()==b.keys()
diff=sorted(f for f in a if a[f]!=b[f])
assert diff==sorted([cfg,'runtime/assets/v9/data-engine.js','v9-production-shell/bridge.js']),diff
assert {**json.load(open(base/cfg)),'snapshotId':snapshot,'publicDataEngine':updated['engine']}==config
assert all(a[f]==b[f]==h for f,h in public['files'].items())
for file,label in [(base/'manifest.json','before'),(dest/'manifest.json','after'),(live/'data-manifest.json','public'),(Path('export/data-manifest.json'),'isolated')]:
    shutil.copyfile(file,'proof/'+label+'.json')
ma=json.load(open(dest/'snapshot-inputs/MA/sources/evgo-production.json'))['stations']
report=dict(commit=os.environ['GITHUB_SHA'],pointer=pointer,tip=Path('tip').read_text().split()[0],
    changes=diff,dataChanges=0,verified=len(public['files']),total=len(a),engine=updated['engine'],
    manifest=sha(dest/'manifest.json'),reve=public['reveOverlay'],evgo=[len(ma),sum(len(s['evses']) for s in ma)])
print('VERIFIED',json.dumps(report))
put('proof/report.json',report)
