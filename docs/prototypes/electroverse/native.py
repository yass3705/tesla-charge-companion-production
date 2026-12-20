"""Only the pinned Data Lab test issuer is accepted in this isolated branch."""
from hashlib import sha256
from datetime import datetime, timezone
import json
from pathlib import Path

from ev_prep_guard import LAB, api, fresh, require
from source_receipt import proof

RUN=50641489600
HEAD='275604dbd4ceee28eda49e1059ffbc90c8a74a22'
ARTIFACT=17372790248
ZIP='sha256:70dd96127b0a17d60dbbbcb9bbac003ea0f40b8038ff75ac3768197ce901cb22'
RECEIPT='3343f2d1db21bfce8d24b80835388c6a2f6c5b7b7a17eb51495edad9941e51d2'


def digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def fetch():
    run=api(LAB,f'actions/runs/{RUN}')
    require(run['repository']['full_name']==run['head_repository']['full_name']==LAB
            and run['id']==RUN and run['head_sha']==HEAD and run['head_branch']=='draft/ev-native-fr-admission'
            and run['path']=='.github/workflows/ev-native-fr.yml' and run['run_attempt']==1
            and run['event']=='push' and run['conclusion']=='success','untrusted native issuer')
    a=api(LAB,f'actions/artifacts/{ARTIFACT}')
    require(a['workflow_run']['id']==RUN and a['workflow_run']['head_sha']==HEAD
            and a['name']=='ev-fr-native-test' and a['id']==ARTIFACT and a['digest']==ZIP,'untrusted artifact')
    receipt,=proof(a,['12000.json'])
    require(digest(receipt)==RECEIPT,'native receipt digest')
    Path('native.json').write_text(json.dumps(receipt,sort_keys=True))
    print('NATIVE VERIFIED',RUN,ARTIFACT,RECEIPT)


def verify(r, expected, now, pin):
    verify_contract(r, expected, now, pin, RUN, HEAD)


def verify_contract(r, expected, now, pin, issuer_run, issuer_head):
    require(r==dict(expected,schema='data-lab/ev-fr-batch/v1',country='FR',channel='Electroverse',
                    decision='admit-for-offline-qualification',publication=False,
                    issuerRun=issuer_run,issuerHead=issuer_head,issuedAt=r.get('issuedAt')),'native contract mismatch')
    require(digest(r)==pin,'modified native receipt')
    require(all(fresh(r[k],now) for k in ('issuedAt','earliest','latest'))
            and datetime.fromisoformat(r['latest'])<=datetime.fromisoformat(r['issuedAt']),
            'expired or future native receipt')


def bind(path,evidence,offset,members,checked,cache,now):
    receipt=json.loads(path.read_bytes())
    wanted=set(members)
    rows={}
    for shard in cache.glob('shard-*.json'):
        for k,v in json.loads(shard.read_bytes())['stations'].items():
            if k in wanted:
                require(k not in rows,'duplicate tariff record')
                rows[k]=v
    require(set(rows)==wanted and len(wanted)==len(members),'incomplete native group')
    stamps=[datetime.fromisoformat(checked[k]) for k in members]
    expected=dict(run=evidence['run'],head=evidence['head'],job=evidence['job'],
                  artifacts=evidence['artifacts'][:2],cycle=evidence['cycle'],offset=offset,
                  count=len(members),membership=digest([[k,checked[k]] for k in members]),
                  records=digest([[k,rows[k]] for k in members]),
                  earliest=min(stamps).isoformat(),latest=max(stamps).isoformat())
    verify(receipt,expected,now,RECEIPT)
    return dict(native=receipt,issuerArtifact=ARTIFACT,issuerDigest=ZIP,
                admissionProof=evidence['artifacts'][2])


if __name__=='__main__':
    fetch()
