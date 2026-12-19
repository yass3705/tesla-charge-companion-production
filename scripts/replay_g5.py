import gzip,json,sys
from pathlib import Path
from qualify_v9_france_refresh import qualify,historical_scope
root=Path(sys.argv[1])
prior=json.loads(gzip.decompress((root/'snapshot-inputs/FR/irve-source-review.json.gz').read_bytes()))
result=qualify(prior['candidateReceipt'],root/'previous',root/'runtime/data/v9/france-static',root/'inputs')
proof=json.loads(Path(__file__).with_name('g5-fr-19.json').read_bytes())
for k,x in result['platforms'].items():
    old=prior['platforms'][k]
    assert "review" in x, (k,x)
    ids={r[1] for r in proof[k]['moves']}
    assert x['review']==[r for r in old['review'] if r['offerId'] not in ids]
    assert x['manifestSha256']==old['manifestSha256']
    assert {r['offerId'] for r in x['verifiedRenumberings']}==ids|{r['offerId'] for r in old['verifiedRenumberings']}
    print(k,len(old['review']),len(x['review']),len(ids))
assert not historical_scope('unknown','unknown','electroverse')
(root/'candidate.gz').write_bytes(gzip.compress(json.dumps(result).encode(),mtime=0))
