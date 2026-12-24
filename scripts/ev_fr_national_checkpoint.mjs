// Checkpoint optimization only. It never authorizes or constructs a public write.
// Keep prior no-op decisions only when the exact relevant signed FR input bytes are identical.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {pathToFileURL} from 'node:url';
const sha=x=>createHash('sha256').update(x).digest('hex');
const hex=(x,n)=>typeof x==='string'&&x.length===n&&/^[a-f0-9]+$/.test(x);
export function priceBinding(root){
 const bytes=fs.readFileSync(join(root,'data-manifest.json')),pointer=JSON.parse(fs.readFileSync(join(root,'current.json')));
 assert.equal(pointer.manifestSha256,sha(bytes));
 const files=JSON.parse(bytes).files;
 const inputs=['runtime/data/v9/france-static/manifest.json','runtime/data/v9/france-irve-dynamic-status.json.gz','runtime/data/v9/france-static/all.json.gz','snapshot-inputs/FR/irve-renewal.json','snapshot-inputs/FR/irve-source-review.json.gz'];
 const prefix='snapshot-inputs/FR/platforms/electroverse/';
 const keys=[...inputs,...Object.keys(files).filter(k=>k.startsWith(prefix))].sort();
 assert(keys.includes(prefix+'manifest.json')&&keys.filter(x=>x.endsWith('.json.gz')).length>300&&new Set(keys).size===keys.length);
 assert(keys.every(k=>hex(files[k],64)));
 return sha(JSON.stringify({policy:POLICY,inputs:keys.map(k=>[k,files[k]])}));
}
const POLICY='tcc/ev-fr-unknown-national-active-exact/v1';
const valid=(s,g,issuer)=>s?.schema==='tcc/ev-fr-national-checkpoint/v2'&&s.policy===POLICY&&s.generation===g&&s.issuer===issuer&&hex(s.parent,40)&&hex(s.binding,64)&&Array.isArray(s.decisions)&&s.decisions.every(x=>hex(x,64))&&s.retries&&typeof s.retries==='object'&&!Array.isArray(s.retries)&&Object.entries(s.retries).every(([k,v])=>hex(k,64)&&Number.isSafeInteger(v)&&v>0&&v<=3);
export function prepare({previous,parent,generation,issuer,binding,plan}){
 assert(hex(parent,40)&&hex(issuer,40)&&hex(binding,64));
 assert(/^fr-live-national-[a-z0-9-]+$/.test(generation)&&plan.generation===generation&&plan.parent===parent);
 const known=new Set([...plan.qualify,...plan.held].map(x=>x.receipt));
 const base={schema:'tcc/ev-fr-national-checkpoint/v2',policy:POLICY,generation,issuer,parent,binding,decisions:[],retries:{},outcomes:{},priority:[]};
 // Migration-only scheduling hints from prior genuine receipt outcomes. Never
 // retain a decision across changed input/issuer/policy. Finite hints only
 // affect order; new qualification and publication proof are unchanged.
 if(previous?.schema===base.schema&&previous.generation===generation&&hex(previous.binding,64)&&hex(previous.parent,40)&&hex(previous.issuer,40)){
   const positive=x=>Number.isSafeInteger(x)&&x>0;
   const hinted=Object.entries(previous.outcomes??{}).filter(([r,o])=>hex(r,64)&&known.has(r)&&(positive(o?.draftCounts?.['new:review_unknown_status'])||positive(o?.scenarioChanged))).map(([r])=>r);
   // A qualified lot whose publication lost its parent is only reconsidered first; it is never assumed served.
   if(known.has(previous.positive?.receipt))hinted.unshift(previous.positive.receipt);
   base.priority=[...new Set([...(Array.isArray(previous.priority)?previous.priority.filter(r=>hex(r,64)&&known.has(r)):[]),...hinted])];
 }
 if(!valid(previous,generation,issuer))return base;
 const same=previous.binding===binding;
 const applied=hex(previous.positive?.receipt,64)&&hex(previous.positive?.nextBinding,64)&&hex(previous.positive?.candidateSha,64)&&known.has(previous.positive.receipt)&&previous.positive.nextBinding===binding&&previous.binding!==binding;
 if(!same&&!applied)return base;
 base.decisions=[...new Set(previous.decisions.filter(x=>known.has(x)))];
 base.retries=Object.fromEntries(Object.entries(previous.retries).filter(([k])=>known.has(k)));
 base.outcomes=Object.fromEntries(Object.entries(previous.outcomes??{}).filter(([k])=>known.has(k)));
 if(applied){base.decisions.push(previous.positive.receipt);delete base.retries[previous.positive.receipt];}
 base.decisions=[...new Set(base.decisions)].sort();
 const done=new Set(base.decisions);base.priority=base.priority.filter(r=>!done.has(r)&&(base.retries[r]??0)<3);
 return base;
}
export const LOT_CAP=48; // each reuses one verified journal view, so a lot costs seconds
export function select(plan,state,cap=LOT_CAP){
 assert(Number.isSafeInteger(cap)&&cap>0&&cap<=LOT_CAP);
 const done=new Set(state.decisions);
 const pending=plan.qualify.filter(x=>!done.has(x.receipt)&&(state.retries[x.receipt]??0)<3);
 const priority=new Set(Array.isArray(state.priority)?state.priority:[]);
 return pending.sort((a,b)=>(state.retries[a.receipt]??0)-(state.retries[b.receipt]??0)||Number(priority.has(b.receipt))-Number(priority.has(a.receipt))||a.lot-b.lot).slice(0,cap);
}
export function remaining(plan,state){
 const done=new Set(state.decisions);
 const pending=plan.qualify.filter(x=>!done.has(x.receipt));
 return {remaining:pending.filter(x=>(state.retries[x.receipt]??0)<3).length,heldFailures:pending.filter(x=>(state.retries[x.receipt]??0)>=3).length};
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url){
 const [mode,...a]=process.argv.slice(2);
 if(mode==='binding')console.log(priceBinding(a[0]));
 else if(mode==='prepare'){
   const [file,parent,generation,issuer,binding,plan]=a;
   let previous;try{previous=JSON.parse(fs.readFileSync(file));}catch{}
   console.log(JSON.stringify(prepare({previous,parent,generation,issuer,binding,plan:JSON.parse(fs.readFileSync(plan))})));
 }else if(mode==='select'||mode==='remaining'){
   const [plan,file]=a,p=JSON.parse(fs.readFileSync(plan)),s=JSON.parse(fs.readFileSync(file));
   if(mode==='select')for(const x of select(p,s))console.log(JSON.stringify(x));
   else console.log(JSON.stringify(remaining(p,s)));
 }else throw Error('unsupported checkpoint mode');
}
