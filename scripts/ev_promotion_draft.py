"""Additional offline checks only. No workflow, approvals, I/O or deployment."""
from datetime import datetime
import re
from scripts.ev_freshness import classify

REPO = 'yass3705/tesla-charge-companion-production'
PREP = '.github/workflows/deploy-v9-global-mac-preview.yml'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(run, artifact, receipt, live, reviewed, now):
    """Inputs must come from authenticated GitHub and rehashed files under lock."""
    require(run['repository']['full_name'] == run['head_repository']['full_name'] == REPO
            and run['event']=='workflow_dispatch' and run['head_branch']=='main'
            and run['head_sha']==live['main'] and run['run_attempt']==1
            and run['status']=='completed' and run['conclusion']=='success'
            and run['path']==PREP, 'unqualified prep')
    require(artifact['name']=='guarded-reve-ui-handoff-not-published'
            and not artifact['expired'] and datetime.fromisoformat(artifact['expires_at'])>now
            and artifact['workflow_run']['id']==run['id']
            and re.fullmatch('sha256:[0-9a-f]{64}',artifact['digest']), 'invalid artifact')
    key = (run['head_sha'],run['id'],artifact['id'],artifact['digest'],receipt['candidateManifestSha256'])
    require(key==reviewed, 'different reviewed tuple')
    for field in ('tip','revision','engine','reveOverlay','irve','sourceArtifact','sourceDigest'):
        require(receipt[field]==live[field] and bool(live[field]),'requalify '+field)
    require(receipt['rollbackManifest']==live['manifest'] and receipt['mode']=='electroverse-only',
            'unexpected scope')
    rows=receipt['rows']
    require(rows and len({r['id'] for r in rows})==len(rows),'empty or duplicated')
    for r in rows:
        require(r['id'] in live['qualifiedIds'] and r['checkedAt']==live['checks'][r['location']]
                and classify(r['checkedAt'],now)=='fresh','not currently qualified')
