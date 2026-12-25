// Native relay authority and bounded decision, no network or publication.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const repo=1389080856,workflow=464106426,path='.github/workflows/ev-fr-native-auto.yml';
const generation=x=>typeof x==='string'&&/^fr-live-national-20\d{6}-\d{2}$/.test(x);
const hex=x=>typeof x==='string'&&/^[a-f0-9]{40}$/.test(x);
export function verifyUpstream(run,proof,{id,mode}){
 assert(String(run.id)===String(id)&&run.repository.id===repo&&run.head_repository.id===repo&&run.workflow_id===workflow&&run.path===path&&run.head_branch==='main'&&hex(run.head_sha)&&run.run_attempt===1&&['push','schedule','workflow_dispatch'].includes(run.event),'RELAY_UPSTREAM_ORIGIN');
 if(run.event==='workflow_dispatch')assert((run.actor?.id===302232195&&run.actor?.login==='yass3705'||run.actor?.id===41898282&&run.actor?.login==='github-actions[bot]')&&run.triggering_actor?.id===run.actor.id&&run.triggering_actor?.login===run.actor.login,'RELAY_DISPATCH_ACTOR');
 assert(proof.total_count===proof.jobs.length&&proof.jobs.length>0&&new Set(proof.jobs.map(x=>x.id)).size===proof.jobs.length&&new Set(proof.jobs.map(x=>x.name)).size===proof.jobs.length&&proof.jobs.every(x=>x.run_id===run.id&&x.run_attempt===1&&x.head_sha===run.head_sha),'RELAY_JOB_ORIGIN');
 const jobs=new Map(proof.jobs.map(x=>[x.name,x])),q=jobs.get('qualify'),p=jobs.get('publish'),e=jobs.get('environment-probe'),r=jobs.get('native-relay');
 assert(q?.status==='completed'&&q.conclusion==='success'&&q.steps?.some(x=>x.name==='Replay genuine saved source and qualify first admissible delta'&&x.status==='completed'&&x.conclusion==='success'),'RELAY_QUALIFICATION_NOT_SUCCESSFUL');
 assert(p?.status==='completed'&&['success','skipped'].includes(p.conclusion)&&e?.status==='completed'&&['success','skipped'].includes(e.conclusion),'RELAY_PUBLICATION_OR_ENVIRONMENT_NOT_RESOLVED');
 if(mode==='self'){
   assert(run.status==='in_progress'&&run.conclusion==null&&r?.status==='in_progress','RELAY_SELF_NOT_CURRENT_JOB');
   return 'continue';
 }
 if(mode==='origin'){
   assert((run.status==='in_progress'&&r?.status==='in_progress')||(run.status==='completed'&&run.conclusion==='success'&&r?.status==='completed'&&r.conclusion==='success'),'RELAY_SELF_ORIGIN_NOT_VERIFIED');
   return 'continue';
 }
 assert(mode==='external'&&run.status==='completed','RELAY_EXTERNAL_NOT_COMPLETE');
 if(run.conclusion==='success'){
   if(r?.status==='completed'&&r.conclusion==='success')return 'skip-native-relay-already-completed';
   assert(!r||r.conclusion==='skipped','RELAY_EXTERNAL_UNEXPECTED_STATUS');
   return 'continue';
 }
 // A failed self-relay can use the fallback if qualification/publication succeeded;
 // no other failed/cancelled job may be treated as a successful upstream.
 assert(run.conclusion==='failure'&&r?.status==='completed'&&r.conclusion==='failure'&&proof.jobs.every(x=>x.name==='native-relay'||(x.status==='completed'&&['success','skipped'].includes(x.conclusion))),'RELAY_EXTERNAL_FAILURE_NOT_RELAY_ONLY');
 return 'continue';
}
// A checkpoint is only a scheduling optimization, never publication authority.
export function checkpointOrigin(run,proof,artifacts,id){
 verifyUpstream(run,proof,{id,mode:'origin'});
 const q=proof.jobs.find(x=>x.name==='qualify');
 assert(q.steps?.some(x=>x.name==='Run actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02'&&x.status==='completed'&&x.conclusion==='success'),'RELAY_CHECKPOINT_UPLOAD_UNPROVED');
 if(!Array.isArray(artifacts?.artifacts)||artifacts.total_count!==artifacts.artifacts.length)return null;
 const matches=artifacts.artifacts.filter(x=>x.name==='ev-fr-auto-state'&&x.expired===false);
 if(matches.length!==1)return null;
 const a=matches[0],w=a.workflow_run;
 if(!Number.isSafeInteger(a.id)||a.id<=0||!Number.isSafeInteger(a.size_in_bytes)||a.size_in_bytes<=0||!/^sha256:[a-f0-9]{64}$/.test(a.digest??'')||
    w?.id!==run.id||w.repository_id!==repo||w.head_repository_id!==repo||w.head_branch!=='main'||w.head_sha!==run.head_sha)return null;
 return {run:run.id,artifact:a.id,digest:a.digest.slice(7)};
}
// 'published' needs the read-back step of the successful publish job; a successful job without it wrote nothing.
export function publication(proof){
 const p=proof.jobs.filter(x=>x.name==='publish'&&x.status==='completed'&&x.conclusion==='success');
 if(p.length!==1)return 'none';
 const named=n=>p[0].steps?.filter(x=>x.name===n&&x.status==='completed')??[];
 assert(named('Independently re-derive same native generation and lot under shared publication lock').map(x=>x.conclusion).join()==='success','RELAY_PUBLICATION_STEP');
 const done=named('Confirm exact native publication');
 // Runs from before this contract have no confirmation step and only succeeded after publishing.
 if(!done.length)return 'published';
 assert(done.length===1&&['success','skipped'].includes(done[0].conclusion),'RELAY_PUBLICATION_STEP');
 return done[0].conclusion==='success'?'published':'superseded';
}
export function decision({admission,national,published,superseded=false,current=null,terminal=false}){
 assert(admission?.publication===false&&['tcc/ev-fr-native-auto-admission/v1','tcc/ev-fr-native-auto-admission/v2'].includes(admission.schema));
 if(admission.schema==='tcc/ev-fr-native-auto-admission/v2'&&generation(admission.generation)&&(admission.additions+admission.replacements)>0){
   if(superseded){assert(published===false);return 'superseded-positive-requalify';}
   assert(published===true,'RELAY_POSITIVE_NOT_PUBLISHED');
   return 'successful-positive-check-next-backlog';
 }
 if(!national)return 'no-national-checkpoint';
 assert(national.schema==='tcc/ev-fr-native-auto-admission/v2'&&generation(national.generation)&&national.publication===false&&national.decision==='no-change'&&hex(national.journal));
 if(national.remaining!=null){assert(Number.isSafeInteger(national.remaining)&&national.remaining>=0);if(national.remaining>0)return 'bounded-verified-backlog';}
 if(current!=null){assert(hex(current));if(current!==national.journal)return 'new-official-verified-event';}
 return terminal?'terminal-no-new-event':'wait';
}
if(process.argv[1]&&pathToFileURL(process.argv[1]).href===import.meta.url){
 const [mode,...a]=process.argv.slice(2);
 if(mode==='verify'){const [kind,id,run,jobs]=a;console.log(verifyUpstream(JSON.parse(fs.readFileSync(run)),JSON.parse(fs.readFileSync(jobs)),{mode:kind,id}));}
 else if(mode==='checkpoint'){const [id,run,jobs,artifacts]=a;const read=p=>JSON.parse(fs.readFileSync(p));console.log(JSON.stringify(checkpointOrigin(read(run),read(jobs),read(artifacts),id))); }
 else if(mode==='decision'){const [admission,national,published,current,terminal]=a;const read=p=>JSON.parse(fs.readFileSync(p));console.log(decision({admission:read(admission),national:national&&fs.existsSync(national)?read(national):null,published:published==='true'||published==='published',superseded:published==='superseded',current:current||null,terminal:terminal==='true'}));}
 else if(mode==='publication')console.log(publication(JSON.parse(fs.readFileSync(a[0]))));
 else throw Error('Unsupported relay policy mode');
}
