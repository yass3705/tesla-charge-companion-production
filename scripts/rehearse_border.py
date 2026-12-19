"""Change only metadata on detached, remote-free public history. No push."""
import json
import subprocess
from pathlib import Path
from package_v9_public_data import sha

root=Path('live')
def git(*args):
    return subprocess.check_output(['git','-C',str(root),*args],text=True).strip()

def commit(path, message):
    git('add','--',path)
    assert git('diff','--cached','--name-only')==path
    git('-c','user.name=Rehearsal','-c','user.email=rehearsal@example.invalid','commit','-qm',message)
    return git('rev-parse','HEAD')

assert not git('remote') and git('rev-parse','--abbrev-ref','HEAD')=='HEAD'
tip=Path('tip').read_text().split()[0]
assert git('rev-parse','HEAD')==tip
manifest=root/'data-manifest.json'
pointer=root/'current.json'
original=manifest.read_bytes()
current=json.loads(pointer.read_bytes())
assert current['revision']==git('rev-parse','HEAD^') and current['manifestSha256']==sha(manifest)
assert git('diff','--name-only','HEAD^','HEAD')=='current.json'
candidate=Path('proof/isolated.json').read_bytes()
target=json.loads(candidate)
engine=json.loads(Path('candidate/v9-production-shell/shell-config.json').read_bytes())['publicDataEngine']
assert target==dict(json.loads(original),engine=engine) and engine!=json.loads(original)['engine']
records={}
for label,body in [('candidate',candidate),('baseline',original)]:
    manifest.write_bytes(body)
    rev=commit('data-manifest.json','Bind '+label)
    selected=dict(current,revision=rev,manifestSha256=sha(manifest))
    pointer.write_text(json.dumps(selected,separators=(',',':'))+'\n')
    head=commit('current.json','Select '+label)
    assert git('rev-parse',head+'^')==rev
    assert set(git('diff','--name-only',tip,head).splitlines())==({'current.json','data-manifest.json'} if label=='candidate' else {'current.json'})
    assert all(sha(root/key)==value for key,value in target['files'].items())
    records[label]=dict(pointer=selected,head=head)
    print('BINDING',label,head,rev,sha(manifest),len(target['files']))
assert manifest.read_bytes()==original
Path('proof/bindings.json').write_text(json.dumps(records,indent=2))
