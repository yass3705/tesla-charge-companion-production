"""Offline only. Caller must authenticate upstream evidence before planning."""
import hashlib
import json
from pathlib import Path


def key(event):
    # Repeated cumulative checkpoints can have distinct GitHub run IDs.
    return tuple(event[k] for k in ('generation','offset','base','engine'))


def plan(events, receipts, base, engine):
    seen = {}
    for event in events:
        if event['source'] != 'FR:electroverse_full' or event['state'] != 'complete':
            continue
        if event['base'] != base or event['engine'] != engine:
            raise ValueError('requalify latest base')
        k = key(event)
        if k in seen and seen[k]['groupDigest'] != event['groupDigest']:
            raise ValueError('conflicting completed group')
        seen[k] = event
    for receipt in receipts:
        if receipt['result'] != 'qualified':
            continue
        k = key(receipt)
        if k in seen:
            if receipt['groupDigest'] != seen[k]['groupDigest']:
                raise ValueError('conflicting receipt')
            del seen[k]
    return [seen[k] for k in sorted(seen)]


def record(folder, receipt):
    if receipt['result'] != 'qualified' or not receipt['candidateDigest']:
        raise ValueError('unqualified')
    content = json.dumps(receipt, sort_keys=True, separators=(',',':')).encode()
    name = hashlib.sha256(json.dumps(key(receipt)).encode()).hexdigest()
    target = Path(folder)/(name+'.json')
    try:
        with target.open('xb') as f:
            f.write(content)
    except FileExistsError:
        if target.read_bytes() != content:
            raise ValueError('receipt already sealed')
    return target
