"""Exercise the private archive interface on a synthetic repository only."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile
import json
import sys
from ev_native_fr import admit
from native import verify_contract
from source_receipt import validate
from store import encode, recover, require, sha


def read_bundle(blobs, name, names):
    with ZipFile(BytesIO(blobs[name])) as z:
        require(sorted(z.namelist())==sorted(names) and z.testzip() is None,'bad envelope')
        return [json.loads(z.read(k)) for k in names]


def decode(blobs,anchor,at):
    lot,cycle=read_bundle(blobs,'cycle.zip',['state.json','cycle.json'])
    receipt,=read_bundle(blobs,'issuer.zip',['0.json'])
    phase,=read_bundle(blobs,'phase.zip',['result.json'])
    admission,origin=read_bundle(blobs,'admission.zip',['result/admission.json','provenance.json'])
    require(lot['fixture'] is True and encode(lot)==blobs['lot.json'],'payload mismatch')
    require(encode(receipt)==blobs['receipt.json'],'receipt mismatch')
    require(phase['state']==cycle and cycle['pending']['artifactSetSha256']==sha(encode(lot)),
            'unbound cycle')
    # Known synthetic provenance, never accepted by the operational issuer check.
    repo={'full_name':'yass3705/tesla-charge-companion-data-lab'}
    run=dict(id=1,head_sha='a'*40,head_branch='main',event='schedule',run_attempt=1,
             path='.github/workflows/v9-scheduled.yml',repository=repo,head_repository=repo)
    validate(run,dict(id=2,workflow_run=run),dict(id=3,workflow_run=run),phase,admission,origin)
    expected=dict(run=1,head='a'*40,job=5,cycle=cycle,
                  artifacts=[[2,'sha256:'+sha(blobs['cycle.zip'])],[3,'sha256:'+sha(blobs['phase.zip'])]])
    expected.update(admit(0,lot['ids'],lot['ledger'],lot['checked'],lot['rows'],at,2))
    verify_contract(receipt,expected,at,anchor['batch'],4,'b'*40)
    return lot


def main(base):
    anchor=json.loads((base/'anchor.json').read_bytes())
    repo=base/'archive.git'
    blobs=recover(repo,anchor)
    clock=datetime(2026,1,3,tzinfo=timezone.utc)
    lot=decode(blobs,anchor,clock)
    output=base/'restored-fixture.json'
    output.write_bytes(encode(lot))
    require(output.read_bytes()==blobs['lot.json'],'lossy restoration')
    for key in ('batch','index'):
        try:
            recover(repo,dict(anchor,**{key:'0'*64}))
        except ValueError:
            continue
        raise AssertionError('altered anchor accepted')
    later=recover(repo,anchor)
    require(later==blobs,'archive lost after expiration')
    try:
        decode(later,anchor,clock+timedelta(days=30))
    except ValueError as exc:
        require(str(exc)=='expired-or-future','unexpected rejection')
    else:
        raise AssertionError('price freshness was extended')
    require(output.read_bytes()==blobs['lot.json'],'previous good state lost')
    print('SYNTHETIC RESTORE OK',len(blobs),'objects',len(lot['ids']),
          'locations, two altered anchors rejected, readable at +30d, stale price refused')


if __name__=='__main__':
    main(Path(sys.argv[1]))
