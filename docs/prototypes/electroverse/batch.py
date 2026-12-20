"""Local, non-networked promotion rehearsal. No remote writer or dispatch."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import gzip
from ev_scope_guard import PREFIX

from ev_prep_guard import before_promotion, fresh, require
from rehearse_ev_scope import body, rehearse

LOCK = "v9-public-data-publication"
REF = "refs/heads/rehearsal"


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def pending(groups, checked, expected, now, consumed):
    """expected is the independently reconstructed producer order, keyed by offset."""
    offsets = Counter(g['offset'] for g in groups['groups'])
    members = Counter(k for g in groups['groups'] for k in g['ids'])
    for g in groups['groups']:
        ids, offset = g['ids'], g['offset']
        key = sha256(encode([groups['parent'], groups['run'], groups['artifact'], offset])).hexdigest()
        if key in consumed:
            reason = 'duplicate'
        elif not ids or ids != expected.get(offset):
            reason = 'incomplete'
        elif offsets[offset] != 1 or any(members[k] != 1 for k in ids):
            reason = 'ambiguous'
        elif not all(fresh(checked.get(k), now) for k in ids):
            reason = 'expired-or-undated'
        else:
            reason = 'ready'
        yield key, reason, dict(groups, groups=[g])


class Sandbox:
    """Local Git only. The pointer commit itself journals the receipt atomically."""
    def __init__(self, directory, tip):
        self.path = Path(directory)
        require(not self.path.exists(), 'new sandbox required')
        subprocess.run(['git','init','-q',str(self.path)],check=True)
        self.git('config','user.name','Offline rehearsal')
        self.git('config','user.email','test@example.invalid')
        self.git('fetch','-q','--depth=2',str(Path('live').resolve()),tip)
        self.git('update-ref',REF,tip)

    def git(self,*args,data=None):
        return subprocess.check_output(['git','-C',str(self.path),*args],input=data).decode().strip()

    def head(self):
        return self.git('rev-parse',REF)

    def consumed(self):
        return set(self.git('log',REF,'--format=%(trailers:key=EV-Batch,valueonly)').split())

    def commit(self, parent, changes, message):
        self.git('read-tree',parent)
        for path, raw in changes.items():
            oid = self.git('hash-object','-w','--stdin',data=raw)
            self.git('update-index','--cacheinfo','100644',oid,path)
        return self.git('commit-tree',self.git('write-tree'),'-p',parent,data=message)

    def stage(self, receipt, proof, key):
        tip = receipt['pins']['tip']
        require(self.head()==tip and key not in self.consumed(),'moved or duplicate')
        require(json.loads(self.git('show',tip+':current.json'))==receipt['base'],'served revision moved')
        changes = {p:body(Path('qualified'),p) for p in proof['changedFiles']+['data-manifest.json']}
        payload = self.commit(tip,changes,b'Offline EV payload')
        pointer = dict(receipt['base'],revision=payload,manifestSha256=receipt['manifest'])
        note = dict(receipt,offline=True,batch=key,payload=payload)
        final = self.commit(payload,{'current.json':encode(pointer)+b'\n'},
                            b'Offline receipt\n\n'+encode(note)+b'\n\nEV-Batch: '+key.encode()+b'\n')
        diff = self.git('diff','--name-only',tip,final).splitlines()
        require(sorted(diff)==proof['expectedDiff'],'actual Git diff differs')
        return final

    def advance(self, tip, final):
        # Atomic expected-old check, including changes between review and update.
        self.git('update-ref',REF,final,tip)

    def rollback(self, tip, final):
        require(self.head()==final,'intervening update; rebuild inverse on new tip')
        restored=self.git('commit-tree',self.git('rev-parse',tip+'^{tree}'),'-p',final,
                          data=('Rollback offline '+final).encode())
        self.advance(final,restored)
        require(not self.git('diff','--name-only',tip,self.head()),'rollback mismatch')


def verify_members(group, checked, paths):
    batch, = group['groups']
    changed = set()
    for path in paths:
        if not path.startswith(PREFIX) or not path.endswith('.gz'):
            continue
        old, new = [json.loads(gzip.decompress(body(Path(root),path))) for root in ('live','qualified')]
        prior, after = old.pop('emspOffers'), new.pop('emspOffers')
        require(old==new,'non-offer data changed')
        for a,b in zip(prior,after,strict=True):
            if a==b:
                continue
            m=b['metadata']
            loc=m['electroverseLocationPk']
            require(loc in batch['ids'] and m['groupOffset']==batch['offset']
                    and m['sourceRun']==group['run'] and m['sourceArtifact']==group['artifact']
                    and checked[loc]==m['checkedAt'],'offer outside selected group')
            require(a['id']==b['id'] and b['id'] not in changed and a['evseIds']==b['evseIds']
                    and a['provider']==b['provider']=='Electroverse' and b['countries']==['FR']
                    and a['pricing']!=b['pricing'],'wrong or duplicate offer')
            changed.add(b['id'])
    return len(changed)


def reviewed_batch(box, key, group, approval, receipt, rebuilt, observe, clock,
                   sealed, checked, expected):
    """For a separately prepared single batch. Approval supplied by a trusted caller."""
    if key in box.consumed():
        return 'duplicate'
    require(receipt['batch']==rebuilt['batch']==key and len(group['groups'])==1,'wrong batch')
    require(group['parent']==receipt['parent'] and group['run']==receipt['pins']['sourceRun']
            and group['artifact']==receipt['pins']['artifact'],'different source')
    run, artifact, reviewed, digest = approval
    def guard():
        pins, now = observe(), clock()
        require(any(k==key and state=='ready' and single==group
                    for k,state,single in pending(sealed,checked,expected,now,box.consumed())),
                'batch no longer admissible')
        before_promotion(run,artifact,reviewed,receipt,pins,now,rebuilt,digest)
        return pins,now
    proof = rehearse(Path('live'),Path('qualified'),receipt,rebuilt,*guard())
    require(verify_members(group,checked,proof['changedFiles'])==receipt['changed'],'count mismatch')
    final = box.stage(receipt,proof,key)
    guard()
    box.advance(receipt['pins']['tip'],final)
    return final
