"""Apply a single previously verified IT/DE native candidate to exact parent for commit.
Caller must verify GitHub artifact origin and active shell engine, then CAS push.
"""
import argparse,gzip,hashlib,json,re,shutil
from pathlib import Path
from datetime import datetime
from it_de_daily_additions import corrected
from native_country_source_renewals import REPORT, annotate as native_footer
PROFILES={'IT':('runtime/data/v9/italy-static/','runtime/data/v9/italy-static/all.json.gz'),
          'DE':('snapshot-inputs/DE/tiles/','snapshot-inputs/DE/all.json.gz')}
def sha(b):return hashlib.sha256(b).hexdigest()
def decode(p):return json.loads(p.read_bytes())
def dataset(p):return json.loads(gzip.decompress(p.read_bytes()))
def canonical(o):return (json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'))+'\n').encode()
def ids(c,p):
    d=dataset(p)
    if c=='IT':
        return {s[0]:{i for g in s[8] for i in (g[6] or [g[0]])} for s in d}
    return {s['id']:set(s.get('sourceStationIds') or []) for s in d['sites']}
def immutable_rows(c,p):
    d=dataset(p)
    if c=='IT':
        # A slow point that the register called "DC" may become "AC" (it_de_daily_additions.current_of), and nothing else.
        same=lambda g:[*g[:2],'AC' if corrected(g[2],g[3],'AC') else g[2],*g[3:7]]
        return {s[0]:(s[:6],s[7],[same(g) for g in s[8]],s[9:]) for s in d}
    return {s['id']:{k:v for k,v in s.items() if k!='nationalObservation'} for s in d['sites']}
def iso(v):return datetime.fromisoformat(v.replace('Z','+00:00'))
def apply(base,candidate,c,active_engine):
    pointer=decode(base/'current.json');manifest_raw=(base/'data-manifest.json').read_bytes()
    if sha(manifest_raw)!=pointer['manifestSha256']:raise ValueError('parent manifest differs')
    baseline=json.loads(manifest_raw);proposed=decode(candidate/'data-manifest.json')
    proof=decode(candidate/'candidate-proof.json')
    got=decode(candidate/'current.json')
    if got['manifestSha256']!=sha((candidate/'data-manifest.json').read_bytes()) or got['revision']!=pointer['revision']:
        raise ValueError('candidate manifest handoff')
    if proof['publication'] is not False or proof['parent']!=pointer or list(proof['observations'])!=[c]:
        raise ValueError('candidate proof parent or country')
    origin=proof['observations'][c]['source']
    if origin['sourceId']!=('italy-pun' if c=='IT' else 'germany-production-snapshot') or not isinstance(origin['run'],int) or not re.fullmatch('[a-f0-9]{64}',origin['sourceSha']):
        raise ValueError('source evidence')
    if baseline['engine']!=active_engine or proposed['engine']!=active_engine:
        raise ValueError('shell compatibility differs')
    if {k:v for k,v in baseline.items() if k!='files'}!={k:v for k,v in proposed.items() if k!='files'}:
        raise ValueError('manifest metadata differs')
    old,new=baseline['files'],proposed['files']
    changed={k for k in new if old.get(k)!=new[k]}
    prefix,allpath=PROFILES[c]
    if old.keys()-new.keys() or changed!=set(proof['changed']) or allpath not in changed or any(
        k!=allpath and not (k.startswith(prefix) and re.fullmatch(r'(?:tile_|t_)-?\d+_-?\d+\.json\.gz|manifest\.json',k[len(prefix):]))
        for k in changed):
        raise ValueError('write outside country inventory')
    prev=baseline.get('nativeDailyReceipts',{}).get(c)
    if prev:
        # A fresh verified retrieval of identical bytes is still a new
        # observation; the source's effective register date remains unchanged.
        if iso(prev['checkedAt'])>=iso(origin['checkedAt']) or prev['run']>=origin['run']:
            return None
        if prev['sourceSha']==origin['sourceSha'] and prev.get('registerDate')!=origin.get('registerDate'):
            raise ValueError('unchanged archive has different effective register date')
    before,after=ids(c,base/allpath),ids(c,candidate/allpath)
    if before.keys()-after.keys() or any(keys-after[s] for s,keys in before.items()):
        raise ValueError('invented removal')
    rows=immutable_rows(c,candidate/allpath)
    for k,row in immutable_rows(c,base/allpath).items():
        other=rows[k]
        if (row!=other if c=='DE' else (row[0]!=other[0] or row[1]!=other[1] or row[2]!=other[2][:len(row[2])] or row[3]!=other[3])):
            raise ValueError('incumbent modified '+k)
    for k in changed:
        src=candidate/k
        if not src.is_file() or sha(src.read_bytes())!=new[k]:
            raise ValueError('candidate bytes '+k)
    for k in changed:
        target=base/k;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(candidate/k,target)
    baseline['files']=new
    baseline.setdefault('nativeDailyReceipts',{})[c]=origin
    if (base/REPORT).is_file():
        native_footer(base, baseline)
    (base/'data-manifest.json').write_bytes(canonical(baseline))
    return {'changedCount':len(changed),'source':origin,'country':c,'retainedStations':len(before),'newStations':len(after)-len(before)}
def main():
    p=argparse.ArgumentParser()
    p.add_argument('base',type=Path);p.add_argument('candidate',type=Path)
    p.add_argument('country',choices=sorted(PROFILES));p.add_argument('active_engine')
    a=p.parse_args()
    print(json.dumps(apply(a.base,a.candidate,a.country,a.active_engine)))
if __name__=='__main__':main()
