"""Protected main only. Read two independently pinned artifacts before granting Git a credential."""
import io
import os
import subprocess
import json
import zipfile
from promote_exact import promote, digest, require, encode
from ev_prep_guard import LAB, REPO

STORE='yass3705/tesla-charge-companion-private-storage'


def read(repo, path):
    return subprocess.check_output(['gh','api',f'repos/{repo}/{path}'],
        env={'PATH':os.environ['PATH'],'GH_TOKEN':os.environ['READ_TOKEN']})


def artifact(repo, rid, workflow, name, spec, head):
    run, aid = int(spec['run']), int(spec['artifact'])
    obj=json.loads(read(repo,f'actions/runs/{run}'))
    require(all(obj[k]['full_name']==repo and obj[k]['id']==rid for k in ('repository','head_repository'))
        and obj['id']==run and obj['head_sha']==head and obj['head_branch']=='main'
        and obj['path']==f'.github/workflows/{workflow}.yml' and obj['event']=='workflow_dispatch'
        and obj['run_attempt']==1 and obj['actor']['login']=='yass3705'
        and obj['conclusion']=='success','untrusted issuer')
    a=json.loads(read(repo,f'actions/artifacts/{aid}'))
    require(a['id']==aid and a['workflow_run']['id']==run and a['workflow_run']['head_sha']==head
        and a['name']==name and not a['expired'] and a['size_in_bytes']<=16000000
        and a['digest']=='sha256:'+spec['zip'],'artifact origin')
    raw=read(repo,f'actions/artifacts/{aid}/zip')
    require(digest(raw)==spec['zip'],'archive mismatch')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entry,=z.infolist()
        require(entry.filename==name+'.json' and entry.file_size<=32000000,'wrong member')
        data=z.read(entry)
        require(digest(data)==spec['sha256'],'unapproved bytes')
        return data


def load(spec,env):
    native=json.loads(artifact(LAB,1339783323,'ev-native-fr','ev-fr-native',spec['issuer'],env['LAB_HEAD']))
    data=artifact(STORE,1482558092,'ev-fr-proposal','ev-fr-proposal',spec['prep'],env['PREP_HEAD'])
    package=json.loads(data)
    p=package['proposal']
    require(native.get('fixture') is False and native['origin']==json.loads(env['APPROVED_ORIGIN']) and native['origin']['archive']==p['pins']['archive']
            and native['origin']['index']==p['pins']['index'] and native['origin']['receipt']==spec['receipt']
            and native['origin']['sourceRun']==native['run'] and native['origin']['sourceHead']==native['head']
            and native['origin']['offset']==native['offset'],'fixture or wrong archive')
    require(encode(package['native'])==encode(native) and native['issuerRun']==spec['issuer']['run']
        and native['issuerHead']==env['LAB_HEAD'] and p['run']==spec['prep']['run']
        and p['sha']==env['PREP_HEAD'] and p['pins']['main']==env['GITHUB_SHA']==spec['main']
        and p['pins']['tip']==spec['tip'] and p['manifest']==spec['manifest'],'approval binding')
    return data


def main():
    env=os.environ
    require(env['GITHUB_REPOSITORY']==REPO and env['GITHUB_REF']=='refs/heads/main'
            and env['GITHUB_EVENT_NAME']=='workflow_dispatch' and env['GITHUB_RUN_ATTEMPT']=='1'
            and env['GITHUB_ACTOR']==env['GITHUB_TRIGGERING_ACTOR']=='yass3705','unauthorized dispatch')
    spec=json.loads(env['APPROVED'])
    data=load(spec,env)
    def recheck():
        require(load(spec,env)==data,'origin changed')
        api=json.loads(subprocess.check_output(['gh','api',f'repos/{REPO}/git/ref/heads/main']))
        require(api['object']['sha']==spec['main'],'main changed')
    recheck()
    env.update(GIT_CONFIG_COUNT='1',GIT_CONFIG_KEY_0='credential.helper',
               GIT_CONFIG_VALUE_0='!gh auth git-credential')
    print(promote('https://github.com/'+REPO+'.git','v9-public-data',data,
                  spec['prep']['sha256'],prewrite=recheck))


if __name__=='__main__':
    main()
