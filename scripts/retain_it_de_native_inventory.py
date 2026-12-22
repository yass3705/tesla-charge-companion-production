"""Preserve valid daily-country inventory during normal same-engine global refresh."""
from pathlib import Path
import hashlib

PORTFOLIO={
 'IT':('italy-pun',('runtime/data/v9/italy-static/',)),
 'DE':('germany-production-snapshot',('snapshot-inputs/DE/tiles/', 'snapshot-inputs/DE/all.json.gz')),
}
def allowed(c,k):
 return any(k==p if not p.endswith('/') else k.startswith(p) for p in PORTFOLIO[c][1])
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def retained(target,previous,candidate):
    receipts=previous.get('nativeDailyReceipts') or {}
    if not receipts:return set()
    if previous.get('engine')!=candidate.get('engine'):
        raise ValueError('Native national data requires qualification on new engine before full data publication')
    retained=set()
    for c,receipt in receipts.items():
        if c not in PORTFOLIO or receipt.get('sourceId')!=PORTFOLIO[c][0]:
            raise ValueError('Unknown native national source receipt')
        if (candidate.get('nativeDailyReceipts') or {}).get(c) not in (None,receipt):
            raise ValueError('Global refresh cannot replace native receipt; use scoped writer')
        previous_files={k:v for k,v in previous['files'].items() if allowed(c,k)}
        if not previous_files or not all(digest(target/k)==v for k,v in previous_files.items()):
            raise ValueError('Cannot preserve verified native country inventory')
        for k in list(candidate['files']):
            if allowed(c,k):del candidate['files'][k]
        candidate['files'].update(previous_files)
        candidate.setdefault('nativeDailyReceipts',{})[c]=receipt
        retained.update(previous_files)
    return retained
