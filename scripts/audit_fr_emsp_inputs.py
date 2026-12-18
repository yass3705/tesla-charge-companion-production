"""Download immutable TCC inputs and verify each file before replay."""
import concurrent.futures
import hashlib
import json
import pathlib
import sys
import urllib.request

root = pathlib.Path(sys.argv[1])
revision = '97fefac2234a3e908f0094d3c26166390aa05104'
url = f'https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/{revision}/'
def read(path, digest):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == digest:
        return target.read_bytes()
    for attempt in range(4):
        try:
            with urllib.request.urlopen(url + path, timeout=45) as response:
                raw = response.read()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(path)
            target.write_bytes(raw)
            return raw
        except Exception:
            if attempt == 3:
                raise

manifest = json.loads(read('data-manifest.json','42aa497a6aa1d782afa407c803b905b2de121fa6ae8125673717b9c18cc76cc7'))
paths = [p for p in manifest['files'] if p.startswith('snapshot-inputs/FR/platforms/') or p in (
    'runtime/data/v9/france-static/all.json.gz','runtime/data/v9/source-registry.json')]
with concurrent.futures.ThreadPoolExecutor(8) as pool:
    for job in [pool.submit(read,p,manifest['files'][p]) for p in paths]:
        job.result()
print(len(paths), 'SHA-256 OK')
