import assert from 'node:assert/strict';
import fs from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {prepare,select,remaining,priceBinding} from './ev_fr_national_checkpoint.mjs';
const parent='a'.repeat(40),next='b'.repeat(40),issuer='c'.repeat(40),generation='fr-live-national-20261222-01',binding='d'.repeat(64),nextBinding='e'.repeat(64),otherBinding='f'.repeat(64);
const receipts=Array.from({length:25},(_,i)=>(i+1).toString(16).padStart(64,'0'));
const plan={generation,parent,qualify:receipts.map((receipt,i)=>({receipt,lot:i+1})),held:[]};
const fresh=prepare({parent,generation,issuer,binding,plan});
assert.equal(select(plan,fresh).length,25);assert.deepEqual(select(plan,fresh,12).map(x=>x.lot),Array.from({length:12},(_,i)=>i+1));
fresh.decisions=[receipts[1]];fresh.retries={[receipts[0]]:1,[receipts[2]]:3};fresh.outcomes={[receipts[1]]:{reason:'no-change'}};
assert.equal(select(plan,fresh,12)[0].lot,4);assert(!select(plan,fresh,12).some(x=>x.lot===1||x.lot===2||x.lot===3));
assert.deepEqual(remaining(plan,fresh),{remaining:23,heldFailures:1});
const moved=prepare({previous:fresh,parent:next,generation,issuer,binding,plan:{...plan,parent:next}});
assert.deepEqual(moved.decisions,[receipts[1]]);assert.deepEqual(moved.retries,fresh.retries);
fresh.positive={receipt:receipts[4],nextBinding,candidateSha:'9'.repeat(64)};
const notPublished=prepare({previous:fresh,parent,generation,issuer,binding,plan});
assert(!notPublished.decisions.includes(receipts[4]));
const published=prepare({previous:fresh,parent:next,generation,issuer,binding:nextBinding,plan:{...plan,parent:next}});
assert.deepEqual(published.decisions,[receipts[1],receipts[4]]);
const changed=prepare({previous:fresh,parent:next,generation,issuer,binding:otherBinding,plan:{...plan,parent:next}});
assert.deepEqual(changed.decisions,[]);assert.deepEqual(changed.retries,{});
const newIssuer=prepare({previous:fresh,parent,generation,issuer:'0'.repeat(40),binding,plan});
assert.deepEqual(newIssuer.decisions,[]);
console.log(JSON.stringify({checkpointNoOpReuseOnlyExactBinding:true,priorPositiveNotMarkedWhenNotServed:true,positiveServedBindingOnly:true,untriedFirst:true,retryCap:3,queueCap:48,changedIRVEOrOverlayResets:true,changedIssuerResets:true,publication:false}));

const oldPolicy={...fresh};delete oldPolicy.policy;
assert.deepEqual(prepare({previous:oldPolicy,parent,generation,issuer,binding,plan}).decisions,[]);
const tmp=fs.mkdtempSync(join(tmpdir(),'ev-status-policy-'));
try{
 const prefix='snapshot-inputs/FR/platforms/electroverse/';
 const files=Object.fromEntries(['runtime/data/v9/france-static/all.json.gz','runtime/data/v9/france-static/manifest.json','runtime/data/v9/france-irve-dynamic-status.json.gz','snapshot-inputs/FR/irve-renewal.json','snapshot-inputs/FR/irve-source-review.json.gz',prefix+'manifest.json',...Array.from({length:301},(_,i)=>prefix+'t_'+i+'_0.json.gz')].map(k=>[k,'a'.repeat(64)]));
 const save=()=>{const b=JSON.stringify({files});fs.writeFileSync(join(tmp,'data-manifest.json'),b);fs.writeFileSync(join(tmp,'current.json'),JSON.stringify({manifestSha256:createHash('sha256').update(b).digest('hex')}));};
 save(); const old=priceBinding(tmp);
 for(const key of ['runtime/data/v9/france-static/manifest.json','runtime/data/v9/france-irve-dynamic-status.json.gz']){
   files[key]='b'.repeat(64);save();assert.notEqual(priceBinding(tmp),old);files[key]='a'.repeat(64);save();assert.equal(priceBinding(tmp),old);
 }
 delete files['runtime/data/v9/france-static/manifest.json'];save();assert.throws(()=>priceBinding(tmp));
}finally{fs.rmSync(tmp,{recursive:true,force:true});}
console.log('old status-policy checkpoints rejected, exact access and dynamic signed hashes independently invalidate binding');

const oldHints={...oldPolicy,positive:undefined,outcomes:{[receipts[19]]:{draftCounts:{'new:review_unknown_status':1}},[receipts[21]]:{scenarioChanged:2},[receipts[2]]:{draftCounts:{'new:review_unknown_status':0}}},decisions:[...receipts]};
const migration=prepare({previous:oldHints,parent,generation,issuer,binding:'e'.repeat(64),plan});
assert.deepEqual(migration.decisions,[]);assert.deepEqual(migration.retries,{});
assert.deepEqual(select(plan,migration).slice(0,3).map(x=>x.lot),[20,22,1]);
migration.decisions=[receipts[19],receipts[21]];
const resumed=prepare({previous:migration,parent,generation,issuer,binding:'e'.repeat(64),plan});
assert.deepEqual(resumed.priority,[]);assert.equal(select(plan,resumed)[0].lot,1);
assert.equal(remaining(plan,resumed).remaining,23);
console.log('finite prior-candidate hints only change order, all old decisions cleared, ordinary queue continues after hints');

// A lot that lost its parent is retried first, never treated as served.
const lost=prepare({previous:{...fresh,positive:{receipt:receipts[20],nextBinding,candidateSha:'9'.repeat(64)}},parent:next,generation,issuer,binding:otherBinding,plan:{...plan,parent:next}});
assert.equal(select(plan,lost)[0].lot,21);assert(!lost.decisions.includes(receipts[20]));
assert.equal(select({...plan,qualify:Array.from({length:60},(_,i)=>({receipt:(i+100).toString(16).padStart(64,'0'),lot:i+1}))},prepare({parent,generation,issuer,binding,plan})).length,48);

const {publication,decision}=await import('./ev_fr_native_relay_policy.mjs');
const main='Independently re-derive same native generation and lot under shared publication lock',confirm='Confirm exact native publication';
const job=(conclusion,...steps)=>({jobs:[{name:'publish',status:'completed',conclusion,steps:steps.map(([name,c])=>({name,status:'completed',conclusion:c}))}]});
assert.equal(publication(job('success',[main,'success'],[confirm,'success'])),'published');
assert.equal(publication(job('success',[main,'success'],[confirm,'skipped'])),'superseded');
assert.equal(publication(job('success',[main,'success'])),'published');
assert.equal(publication(job('skipped')),'none');assert.equal(publication(job('failure',[main,'failure'])),'none');
assert.throws(()=>publication(job('success',[confirm,'success'])));
const positive={schema:'tcc/ev-fr-native-auto-admission/v2',generation,publication:false,additions:1,replacements:0};
assert.equal(decision({admission:positive,published:true}),'successful-positive-check-next-backlog');
assert.equal(decision({admission:positive,published:false,superseded:true}),'superseded-positive-requalify');
assert.throws(()=>decision({admission:positive,published:false}),/RELAY_POSITIVE_NOT_PUBLISHED/);
assert.throws(()=>decision({admission:positive,published:true,superseded:true}));
console.log('superseded candidate is requalified first and never reported as published');
