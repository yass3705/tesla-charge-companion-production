"""Pure guards shared by preparation and any future, separately approved promotion."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
import subprocess
from pathlib import Path

REPO = 'yass3705/tesla-charge-companion-production'
LAB = 'yass3705/tesla-charge-companion-data-lab'
WORKFLOW = '.github/workflows/prepare-ev-fr.yml'
ARTIFACT = 'tcc-v9-electroverse-cycle-state'


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def fresh(stamp, now):
    try:
        checked = datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return False
    return checked.tzinfo is not None and now - timedelta(days=7) <= checked <= now


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def api(repository, path):
    return json.loads(subprocess.check_output(['gh','api',f'repos/{repository}/{path}']))


def observe():
    """Resolve upstream anew. Never fall back to an older checkpoint on error."""
    main = api(REPO,'branches/main')['commit']['sha']
    tip = api(REPO,'branches/v9-public-data')['commit']['sha']
    a = api(LAB,'actions/artifacts?per_page=1&name='+ARTIFACT)['artifacts'][0]
    origin = a['workflow_run']
    r = api(LAB,'actions/runs/'+str(origin['id']))
    require(not a['expired'] and a['name']==ARTIFACT and origin['repository_id']==1339783323
            and origin['head_branch']==r['head_branch']=='main' and r['workflow_id']==425938005
            and r['event']=='schedule' and r['display_title']=='V9 Electroverse renewal'
            and r['repository']['full_name']==r['head_repository']['full_name']==LAB
            and r['head_sha']==origin['head_sha'] and r['run_attempt']==1
            and r['status']=='completed' and r['conclusion']=='success'
            and re.fullmatch('sha256:[0-9a-f]{64}',a['digest']), 'unverified upstream')
    return dict(main=main,tip=tip,sourceRun=r['id'],sourceHead=r['head_sha'],
                artifact=a['id'],digest=a['digest'])


def recheck(receipt, observed, now):
    require(receipt['pins']==observed,'base or source moved')
    require(receipt['parent'] and re.fullmatch('[0-9a-f]{64}',receipt['parent']), 'parent missing')
    require(receipt['checks'] and all(fresh(t,now) for t in receipt['checks']), 'expired or missing evidence')


def before_promotion(run, artifact, reviewed, receipt, observed, now, rebuilt, downloaded_digest):
    """No writer. The caller must independently verify owner approval and downloaded bytes."""
    require(run['repository']['full_name']==run['head_repository']['full_name']==REPO
            and run['head_sha']==observed['main']==receipt['sha'] and run['head_branch']=='main'
            and run['event']=='workflow_dispatch' and run['path']==WORKFLOW
            and run['run_attempt']==1 and run['status']=='completed' and run['conclusion']=='success'
            and run['actor']['login']=='yass3705' and receipt['mode']=='prepare'
            and run['id']==receipt['run']==artifact['workflow_run']['id'], 'not main preparation')
    require(artifact['name']=='ev-fr-preparation-not-published' and not artifact['expired']
            and datetime.fromisoformat(artifact['expires_at'])>now
            and re.fullmatch('sha256:[0-9a-f]{64}',artifact['digest']), 'invalid artifact')
    require(downloaded_digest==artifact['digest'], 'artifact bytes changed')
    for field in ('pins','parent','manifest','base','engine','irve','reveOverlay','checks','changed'):
        require(rebuilt[field]==receipt[field], 'rebuild mismatch: '+field)
    require(receipt['publication'] is False and len(receipt['checks'])==receipt['changed'], 'invalid receipt')
    require(reviewed==(run['head_sha'],run['id'],artifact['id'],artifact['digest'],
                       receipt['manifest'],receipt['parent']), 'different approval')
    recheck(receipt,observed,now)


if __name__=='__main__':
    import sys
    if sys.argv[1]=='start':
        Path('pins.json').write_text(json.dumps(observe()))
    elif sys.argv[1]=='finish':
        receipt=json.loads(Path('proof/result.json').read_bytes())
        cycle=json.loads(Path('lab/state/cycle.json').read_bytes())
        require(cycle['baselineSetSha256']==receipt['parent'], 'different parent')
        require(sha('lab/qualified/data-manifest.json')==receipt['manifest'], 'manifest changed')
        require(json.loads(Path('lab/live/current.json').read_bytes())==receipt['base'], 'different pointer')
        recheck(receipt,observe(),datetime.now(timezone.utc))
    else:
        raise ValueError('invalid action')
