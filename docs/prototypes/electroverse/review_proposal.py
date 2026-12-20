"""Second-process readback on a test target. Never confers publication authority."""
import hashlib
import math
import os
from pathlib import Path
import sys

from batch import encode, require, verify_members
from ev_prep_guard import recheck
from ev_scope_guard import OVERLAY, PREFIX, REVIEW
from live_proposal import LIVE, URL, git, guard, now
from native import RECEIPT
from rehearse_ev_scope import plain, verify_tree


def validate_result(p, expected, ui, quotes, paths):
    require(hashlib.sha256(encode(p)).hexdigest()==expected,'changed proposal')
    require(p['mode']=='simulation' and p['publication'] is False and p['publishable'] is False
            and p['requiresApproval'] is True,'not an offline proposal')
    required={'current.json','data-manifest.json',OVERLAY,REVIEW}
    allowed={PREFIX+f't_{tile}.json.gz' for tile in ('89_-2','94_-3','95_1')}
    require(sorted(paths)==p['scope'] and required<set(paths)<=required|allowed,'unreviewed scope')
    require(len(quotes)==len(p['checks'])==p['changed']>0,'empty or incomplete proposal')
    for before,after in quotes:
        require(before['id']==after['id'] and before['evseIds']==after['evseIds']
                and after['provider']=='Electroverse' and after['countries']==['FR'],'reassignment')
        rates=[r.get('pricePerKwh') for r in after['pricing']['rules']]
        require(rates and all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in rates),
                'unsupported zero or missing price')
    require([v['width'] for v in ui]==[1366,390] and all(
        v['examined']==v['gain']+v['change']==p['changed'] for v in ui),'UI proof missing')


def review(expected):
    from restore_group import restore
    p=plain(Path('proof/proposal.json'))
    pins=plain(Path('../pins.json'))
    require(pins['native']==RECEIPT and pins['archive']==os.environ['ARCHIVE_COMMIT']
            and pins['index']==os.environ['INDEX'],'receipt moved')
    group=restore(Path('bundle'),pins['index'],RECEIPT,now())
    require(group is not None,'expired group')
    r,ids,times,*_=group
    selected=dict(run=r['run'],artifact=r['artifacts'][0][0],parent=r['cycle']['baselineSetSha256'],
                  groups=[dict(offset=r['offset'],ids=ids)])
    key=hashlib.sha256(encode([selected['parent'],selected['run'],selected['artifact'],r['offset']])).hexdigest()
    require(p['batch']==key and p['parent']==selected['parent'],'batch mismatch')
    target=Path('qualified')
    proof=verify_tree(LIVE,target,p,pins)
    head=git(target,'rev-parse','HEAD')
    require(git(target,'rev-parse','HEAD^^')==pins['tip'] and
            git(target,'rev-parse','HEAD^')==plain(target/'current.json')['revision'] and
            plain(target/'current.json')['manifestSha256']==p['manifest'],'bad destination')
    paths=git(target,'diff','--name-only',pins['tip'],head).splitlines()
    require(sorted(paths)==proof['expectedDiff'] and
            verify_members(selected,times,proof['changedFiles'])==p['changed'],'target differs')
    ui=[plain(Path(f'proof/ui-{w}.json')) for w in (1366,390)]
    validate_result(p,expected,ui,plain(Path('quotes.json')),paths)
    recheck(p,pins,now())
    guard(pins['tip'],git(LIVE,'ls-remote',URL,'refs/heads/v9-public-data').split()[0],
          p['base'],plain(LIVE/'current.json'),list(times.values()),now(),
          set(git(LIVE,'log','--format=%(trailers:key=EV-Batch,valueonly)').split()),key)
    print('QUALIFIED TEST ONLY',p['changed'],'new zeros 0','files',len(paths),'UI',ui,'proposal',expected)
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as summary:
        print('Verified test proposal. Owner approval and protected reconstruction required.\n\n    '+
              encode(p).decode(),file=summary)


if __name__=='__main__':
    review(sys.argv[1])
