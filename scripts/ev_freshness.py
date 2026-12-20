"""Offline receipt gate. The reference is frozen for this rehearsal only."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

AT = datetime(2026, 12, 20, 9, 40, 56, tzinfo=timezone.utc)


def classify(value, at):
    if at.tzinfo is None:
        raise ValueError('reference timezone required')
    try:
        checked = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return 'undated'
    if checked.tzinfo is None:
        return 'undated'
    if checked > at:
        return 'future'
    return 'fresh' if at - checked <= timedelta(days=7) else 'stale'


def checks():
    raw = Path('state/pending/state/data/electroverse/tariff_cache/checked-at.json')
    return json.loads(raw.read_bytes())['checkedAt']


if __name__ == '__main__':
    ledger = checks()
    data = {}
    for _, offer in json.loads(Path('quotes.json').read_bytes()):
        checked = ledger.get(offer['metadata']['electroverseLocationPk'])
        data[offer['id']] = dict(checkedAt=checked, status=classify(checked, AT))
    Path('eligibility.json').write_text(json.dumps(dict(at=AT.isoformat(), offers=data)))
