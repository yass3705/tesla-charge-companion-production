"""Offline only. Compare the two bindings of one immutable public payload."""
from copy import deepcopy
import json
import re
from pathlib import Path
import sys


def check(current, proposed, expected, observed, old, new):
    if expected != observed or not re.fullmatch('[0-9a-f]{40}',expected):
        raise ValueError('Changed public tip')
    if old == new or not all(re.fullmatch('[0-9a-f]{64}', x) for x in (old,new)):
        raise ValueError('Invalid engine pair')
    if current['engine'] != old or proposed['engine'] != new:
        raise ValueError('Unexpected engine')
    if current['schemaVersion'] != 1 or not current['files'] or not current['reveOverlay']:
        raise ValueError('Incomplete data')
    if proposed != dict(current,engine=new):
        raise ValueError('Unexpected data or provenance change')


if __name__=='__main__':
    tip, observed, old, new, src = sys.argv[1:]
    data=json.loads(Path(src).read_bytes())
    target=dict(data,engine=new)
    check(data,target,tip,observed,old,new)
    check(target,data,tip,observed,new,old)
    cases=[]
    for key in ('files','reveOverlay','snapshotId','engine'):
        bad=deepcopy(target)
        del bad[key]
        cases.append((bad,observed))
    cases.append((target,'0'*40))
    for bad,head in cases:
        try:
            check(data,bad,tip,head,old,new)
        except (KeyError,ValueError):
            continue
        raise RuntimeError('Unsafe transition accepted')
    print('Forward and reverse metadata valid, 5 unsafe transitions refused, files:',len(data['files']))
