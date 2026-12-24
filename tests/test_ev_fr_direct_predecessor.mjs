import assert from 'node:assert/strict';
import {checkpointOrigin} from '../scripts/ev_fr_native_relay_policy.mjs';
import {prepare,select} from '../scripts/ev_fr_national_checkpoint.mjs';
const repo=1389080856,id=51403460098,head='a'.repeat(40);
const run={id,repository:{id:repo},head_repository:{id:repo},workflow_id:464106426,path:'.github/workflows/ev-fr-native-auto.yml',head_branch:'main',head_sha:head,run_attempt:1,event:'workflow_dispatch',actor:{id:41898282,login:'github-actions[bot]'},triggering_actor:{id:41898282,login:'github-actions[bot]'},status:'in_progress',conclusion:null};
const names=['qualify','publish','environment-probe','native-relay'];
const jobs=names.map((name,i)=>({name,id:i+100,run_id:id,run_attempt:1,head_sha:head,status:i===3?'in_progress':'completed',conclusion:i===0?'success':i===3?null:'skipped'}));
jobs[0].steps=[{name:'Replay genuine saved source and qualify first admissible delta',status:'completed',conclusion:'success'},{name:'Run actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02',status:'completed',conclusion:'success'}];
const proof={total_count:4,jobs};
const a={id:17692649462,name:'ev-fr-auto-state',expired:false,size_in_bytes:19643,digest:'sha256:'+'1'.repeat(64),workflow_run:{id,repository_id:repo,head_repository_id:repo,head_branch:'main',head_sha:head}};
const assets={total_count:1,artifacts:[a]};
const expected={run:id,artifact:a.id,digest:'1'.repeat(64)};
assert.deepEqual(checkpointOrigin(run,proof,assets,String(id)),expected);
for (const part of [{actor:{id:100,login:'other'}},{run_attempt:2},{id:id+1},{workflow_id:1},{head_branch:'other'},{status:'completed',conclusion:'failure'}])assert.throws(()=>checkpointOrigin({...run,...part},proof,assets,String(id)));
for(const mutate of [j=>{j[0].run_id=id+1},j=>{j[0].conclusion='failure'},j=>{j[0].steps[1].conclusion='failure'},j=>{j[3].status='queued'}]){let p=structuredClone(proof);mutate(p.jobs);assert.throws(()=>checkpointOrigin(run,p,assets,String(id)));}
for(const x of [{total_count:0,artifacts:[]},{total_count:2,artifacts:[a,a]},{total_count:2,artifacts:[a]},{total_count:1,artifacts:[{...a,expired:true}]},{total_count:1,artifacts:[{...a,digest:'unknown'}]},{total_count:1,artifacts:[{...a,workflow_run:{...a.workflow_run,id:id+1}}]}])assert.equal(checkpointOrigin(run,proof,x,String(id)),null);
const parent='a'.repeat(40),issuer='c'.repeat(40),binding='d'.repeat(64),generation='fr-live-national-20261222-01';
const plan={generation,parent,qualify:Array.from({length:24},(_,i)=>({lot:i+1,receipt:(i+1).toString(16).padStart(64,'0')})),held:[]};
const initial=prepare({parent,issuer,binding,generation,plan});
const first=select(plan,initial,12);
assert.equal(first[0].lot,1);
initial.decisions=first.map(x=>x.receipt);
const next=prepare({previous:initial,parent,issuer,binding,generation,plan});
assert.equal(select(plan,next)[0].lot,13); // no repeated first twelve
const stale=prepare({previous:initial,parent,issuer,binding:'e'.repeat(64),generation,plan});
assert.equal(select(plan,stale)[0].lot,1); // changed exact IRVE/EV hashes must replay
console.log("authenticated predecessor, wrong-origin/step rejection, missing/duplicate artifact and next-12 progress verified");
