"""Validate the two archived Data Lab evidence files against a sealed cycle."""
import io
import json
import subprocess
import zipfile
from hashlib import sha256
from pathlib import Path

from ev_prep_guard import LAB, api, require


def proof(item, names):
    require(not item['expired'] and item['size_in_bytes']<100000,'invalid proof')
    raw=subprocess.check_output(['gh','api',f"repos/{LAB}/actions/artifacts/{item['id']}/zip"])
    require('sha256:'+sha256(raw).hexdigest()==item['digest'],'proof checksum')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        require(sorted(z.namelist())==sorted(names) and
                all(i.file_size<100000 for i in z.infolist()),'proof members')
        return [json.loads(z.read(name)) for name in names]


def validate(run, state, phase, result, admission, provenance):
    require(run['head_branch']=='main' and run['event']=='schedule' and
            run['path']=='.github/workflows/v9-scheduled.yml' and run['run_attempt']==1 and
            run['repository']['full_name']==run['head_repository']['full_name']==LAB,'origin')
    for item in (state,phase):
        require(item['workflow_run']['id']==run['id'] and
                item['workflow_run']['head_sha']==run['head_sha'],'mixed runs')
    require(all(doc['publication'] is False for doc in (result,admission,provenance)),'publication')
    require(provenance['producerRunId']==run['id'] and provenance['producerHeadSha']==run['head_sha']
            and provenance['producerArtifactId']==state['id'] and provenance['proofArtifactId']==phase['id'],
            'wrong parent')
    require(admission['producerStatus']==result['status'] and admission['rows']==provenance['rows'],
            'admission mismatch')
    require(result['phase']=='full' and result['state']['pending']['mode']=='full','not a full checkpoint')


def collect(rid):
    run=api(LAB,f'actions/runs/{rid}')
    items=api(LAB,f'actions/runs/{rid}/artifacts?per_page=100')
    require(items['total_count']==len(items['artifacts']),'truncated list')
    def one(name):
        item,=[a for a in items['artifacts'] if a['name']==name]
        require(item['workflow_run']['id']==rid and not item['expired'],'wrong run')
        return item
    state=one('tcc-v9-electroverse-cycle-state')
    phase=one('electroverse-cycle-proof')
    decision=one('tcc-v9-electroverse-admission-proof')
    result,=proof(phase,['result.json'])
    admission,provenance=proof(decision,['result/admission.json','provenance.json'])
    print('EVIDENCE',rid,result['status'],result.get('phase'),admission['phase'],list(admission['rows']),
          [a['id'] for a in (state,phase,decision)],sorted(result))
    validate(run,state,phase,result,admission,provenance)
    jobs=api(LAB,f'actions/runs/{rid}/jobs?per_page=100')['jobs']
    for name in ('electroverse-cycle','electroverse-admission'):
        job,=[j for j in jobs if j['name']==name]
        require(job['run_id']==rid and job['head_sha']==run['head_sha']
                and job['conclusion']=='success','failed evidence job')
        if name=='electroverse-cycle':
            require(job['id']==provenance['producerJobId'],'different producer job')
    require(result['status']=='checkpoint' and not admission['rows'],'not an unadmitted checkpoint')
    return dict(cycle=result['state'],status=result['status'],run=rid,head=run['head_sha'],
                job=provenance['producerJobId'],artifacts=[[a['id'],a['digest']] for a in (state,phase,decision)])


if __name__=='__main__':
    import sys
    for rid in map(int,sys.argv[1:]):
        Path(f'evidence-{rid}.json').write_text(json.dumps(collect(rid),sort_keys=True))
