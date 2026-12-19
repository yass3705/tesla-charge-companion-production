"""Offline qualification for the exact deployed France data, never publishes."""
import argparse
import json
from pathlib import Path
from package_v9_public_data import engine_fingerprint, include, sha

FR = 'snapshot-inputs/FR/irve-source-review.json.gz'
ES = ('runtime/data/v9/spain-reve-offers/', 'runtime/data/v9/spain-static/')

def qualify(old, pages, shell, review_hash):
    rows = {r['path']: r['sha256'] for r in pages['files']}
    if len(rows) != len(pages['files']) or pages['policy'] != 'fail-closed':
        raise ValueError('Invalid verified Pages manifest')
    if engine_fingerprint(pages) != shell['publicDataEngine'] or pages['snapshotId'] != shell['snapshotId']:
        raise ValueError('Mismatch between live shell and deployed manifest')
    if old.get('schemaVersion') != 1 or old['engine'] == shell['publicDataEngine']:
        raise ValueError('Expected previous-generation public pointer')
    before = old['files']
    after = {p: digest for p, digest in rows.items() if include(p)}
    if before.keys() != after.keys():
        raise ValueError('Public file added or removed')
    permitted = {p for p in after if any(p.startswith(prefix) for prefix in ES)}
    changes = {p for p in after if before[p] != after[p]}
    if FR not in changes or not changes <= {FR} | permitted or after[FR] != review_hash:
        raise ValueError('Unexpected public content change or wrong France bytes')
    prior_overlay = old.get('reveOverlay')
    if not prior_overlay or not all(any(p.startswith(prefix) for p in permitted) for prefix in ES):
        raise ValueError('No verified REVE generation to preserve')
    # The verified current public baseline is authoritative for Spain, never
    # transplant its offers over a different identity catalogue.
    if any(p.startswith(ES[1]) for p in changes):
        raise ValueError('Spain identity differs from deployed shell')
    for p in permitted:
        after[p] = before[p]
    return {**old, 'files': after, 'engine': shell['publicDataEngine'], 'snapshotId': shell['snapshotId']}

if __name__ == '__main__':
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument('--pages-sha', required=True)
    opt = arg.parse_args()
    pointer, old, pages, shell = (json.loads(Path(p).read_bytes()) for p in (
        'pointer.json','old-manifest.json','pages-manifest.json','shell-config.json'))
    if pointer['manifestSha256'] != sha(Path('old-manifest.json')) or opt.pages_sha != sha(Path('pages-manifest.json')):
        raise ValueError('Manifest integrity check failed')
    if next(r['sha256'] for r in pages['files'] if r['path'] == 'v9-production-shell/shell-config.json') != sha(Path('shell-config.json')):
        raise ValueError('Shell configuration integrity check failed')
    result = qualify(old, pages, shell, sha(Path('review') / FR))
    Path('qualified-data-manifest.json').write_text(json.dumps(result,sort_keys=True,separators=(',',':'))+'\n')
    print(json.dumps({'files':len(result['files']),'changed':[p for p in result['files'] if result['files'][p]!=old['files'][p]],
        'preservedSpain':{prefix:sum(p.startswith(prefix) for p in result['files']) for prefix in ES},
        'engine':result['engine'],'snapshot':result['snapshotId'],'overlay':result['reveOverlay']}))
