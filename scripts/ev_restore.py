"""Run from the reviewed Data Lab checkout, with read-only Actions access."""
import json
import subprocess
from pathlib import Path
from scripts.v9_global_closure import gh, REPO_ID
from scripts import v9_electroverse_cycle_history as history
from scripts.v9_electroverse_cycle import validate_baseline, checked, read, ev
from ev_prep_guard import require, observe

pins = read(Path('../pins.json'))
require(observe()==pins,'inputs changed before restore')
rid = pins['sourceRun']
run = gh(f'actions/runs/{rid}')
require(history.identity(run,425938005,REPO_ID),'producer identity')
job, = [j for j in history.all_items(gh,f'actions/runs/{rid}/jobs?per_page=100','jobs')
        if j['name']==history.JOB]
require(job['run_id']==rid and job['head_sha']==pins['sourceHead']
        and job['conclusion']=='success','producer job')
a, = [x for x in history.all_items(gh,f'actions/runs/{rid}/artifacts?per_page=100','artifacts')
      if x['name']==history.ARTIFACT]
require(a['id']==pins['artifact'] and a['digest']==pins['digest'] and not a['expired'],'artifact changed')
root=Path('state')
history.restore((run,job,a),root,gh)
_,base,parent=validate_baseline(root/'baseline')
state=root/'pending/state'
ledger=read(state/ev.LEDGER)
require(ledger['mode']=='full','only completed groups of a sealed full checkpoint')
ids=[str(r['electroverseLocationPk']) for r in read(state/ev.MAPPING)['mappings']]
require(len(set(ids))==len(ids),'duplicate locations')
# Match the producer ordering exactly.
sort="let s='';process.stdin.on('data',x=>s+=x).on('end',()=>console.log(JSON.stringify(JSON.parse(s).sort((a,b)=>a.localeCompare(b)))))"
ids=json.loads(subprocess.check_output(['node','-e',sort],input=json.dumps(ids).encode()))
groups=[]
old,new=checked(base),checked(state)
for offset in ledger['completed']:
    keys=ids[offset:offset+ev.CHUNK_SIZE]
    require(keys and not set(keys).intersection((ledger.get('pending') or {}).get('pks',[])), 'partial group')
    groups.append(dict(offset=offset,ids=keys))
require(groups,'no completed group')
Path('groups.json').write_text(json.dumps(dict(parent=parent,groups=groups,run=rid,artifact=a['id'])))
