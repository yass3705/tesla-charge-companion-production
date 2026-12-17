"""Rebind reviewed display-only groups to the exact IRVE and Electra generation."""
import csv
import gzip
import hashlib
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict

from irve_site_access import classify


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def evse(value):
    return re.sub(r'[\s*-]', '', str(value or '').upper())


def fold(value):
    return ' '.join(unicodedata.normalize('NFKC', str(value or '')).casefold().split())


def profiles(row):
    result, spellings = defaultdict(set), {}
    for _, label, current, power, *tail in row[8]:
        for raw in tail[-1]:
            key = evse(raw)
            if not key or spellings.setdefault(key, raw) != raw or not math.isfinite(float(power)) or float(power) <= 0:
                raise ValueError('ambiguous point')
            result[key].add((str(label), str(current), float(power)))
    return {key: [list(p) for p in sorted(values)] for key, values in result.items()}


def revalidate(reviewed, static_path, platform_path, raw_path, source_manifest, fingerprints):
    """No new group or altered reviewed membership is admitted automatically."""
    source = json.loads(source_manifest.read_bytes())
    raw_sha = digest(raw_path)
    if source.get('allSha256') != fingerprints['staticSha256'] or source.get('sourceSha256') != raw_sha:
        raise ValueError('unbound IRVE access evidence')
    with gzip.open(static_path, 'rt', encoding='utf-8') as stream:
        rows = json.load(stream)
    counts = Counter(r[0] for r in rows)
    sites = {r[0]: r for r in rows if counts[r[0]] == 1}
    owners = defaultdict(set)
    for row in rows:
        for lane in row[8]:
            for point in lane[-1]:
                owners[evse(point)].add(row[0])
    with gzip.open(platform_path, 'rt', encoding='utf-8') as stream:
        locations = json.load(stream)['locations']
    by_location, locations_by_point = defaultdict(list), defaultdict(set)
    for loc in locations:
        if loc.get('country') != 'FR' or not loc.get('id'):
            continue
        by_location[loc['id']].append(loc)
        for point in loc.get('evses', []):
            locations_by_point[evse(point.get('evseId'))].add(loc['id'])

    wanted = {sid for group in reviewed['groups'] for sid in group['members']}
    raw_facts = defaultdict(lambda: defaultdict(set))
    with raw_path.open(encoding='utf-8-sig', newline='') as stream:
        sample = stream.readline()
        stream.seek(0)
        reader = csv.DictReader(stream, delimiter=max(',;\t|', key=sample.count))
        if not {'id_station_itinerance', 'id_station_local', 'id_pdc_itinerance',
                'condition_acces', 'implantation_station', 'horaires'}.issubset(reader.fieldnames or []):
            raise ValueError('missing access fields')
        for row in reader:
            sid = (row['id_station_itinerance'] or row['id_station_local']).strip()
            if sid in wanted:
                raw_facts[sid][evse(row['id_pdc_itinerance'])].add(
                    (fold(row['condition_acces']), fold(row['implantation_station']),
                     fold(row['horaires']), classify(row)))

    groups = []
    for group in reviewed['groups']:
        ids = set(group['members'])
        group_points = set()
        site_facts = set()
        ok = len(ids) >= 2
        for sid, expected in group['members'].items():
            current = sites.get(sid)
            if not current or current[1:6] != group['site'] or current[7] != group['hours']:
                ok = False
                break
            try:
                points = profiles(current)
            except ValueError:
                ok = False
                break
            facts = raw_facts[sid]
            if (not points or points != expected or group_points.intersection(points)
                    or set(facts) != set(points) or any(owners[e] != {sid} for e in points)):
                ok = False
                break
            site_facts.update(fact for values in facts.values() for fact in values)
            group_points.update(points)
        if not ok or len(site_facts) != 1:
            continue
        access, layout, hours, code = next(iter(site_facts))
        if access != 'accès libre' or not layout or not hours or code != 'open':
            continue
        records = by_location[group['id']]
        if len(records) != 1:
            continue
        loc = records[0]
        provider_points = {evse(e.get('evseId')) for e in loc.get('evses', [])}
        if provider_points != group_points or any(locations_by_point[e] != {group['id']} for e in group_points):
            continue
        coords = loc.get('coordinates') or {}
        lat, lon = group['site'][2:4]
        p_lat, p_lon = coords.get('latitude'), coords.get('longitude')
        if not all(type(v) in (float, int) and math.isfinite(v) for v in (lat, lon, p_lat, p_lon)):
            continue
        if math.hypot((lat - p_lat) * 111195,
                      (lon - p_lon) * 111195 * math.cos(math.radians(lat))) <= 25:
            groups.append(group)
    return {**reviewed, 'groups': groups, 'evidence': {**fingerprints,
            'ingestedIrveCsvSha256': raw_sha}}
