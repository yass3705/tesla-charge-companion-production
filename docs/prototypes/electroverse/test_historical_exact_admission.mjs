import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {OFFICIAL_ISSUER,verifyAdmission} from './historical_exact_admission.mjs';
import {main} from './historical_exact_dispatch.mjs';
const a='a'.repeat(40), b='b'.repeat(64), hash=x=>createHash('sha256').update(x).digest('hex');
const now=Date.parse('2026-12-21T18:00:00Z'), when='2026-12-21T17:30:00Z';
function fixture(){
 const allowlist={id:1234,path:'.github/workflows/test-fixture.yml',head:a};
 const r={schema:'data-lab/ev-fr-native-admission/v1',decision:'admit-for-protected-publication',historicalClock:false,
  evidence:'historical-exact-verified',country:'FR',provider:'Electroverse',run:111,issuerHead:a,parent:a,candidateSha:b,
  generation:'fr-live-20261221-01',journal:a,irveRevision:a,nativeChainSha:b,irveSha:b,additionsSha:b,
  earliestObservedAt:when,latestObservedAt:when,issuedAt:when,count:87};
 const approval={publication:true,evidence:r.evidence,parent:a,run:111,artifact:222,candidateSha:b};
 const run={id:111,repository:{full_name:'yass3705/tesla-charge-companion-data-lab',id:1339783323},head_repository:{id:1339783323},
 workflow_id:1234,path:allowlist.path,head_sha:a,head_branch:'main',actor:{id:302232195},triggering_actor:{id:302232195},
 event:'workflow_dispatch',run_attempt:1,status:'completed',conclusion:'success',run_started_at:when,updated_at:when};
 const archiveBytes=Buffer.from('local fixture bytes');
 const artifact={id:222,name:'ev-fr-native-admission-v1',workflow_run:{id:111,head_sha:a},expired:false,digest:'sha256:'+hash(archiveBytes)};
 approval.archiveSha=hash(archiveBytes);
 const reencode=()=>{const buf=Buffer.from(JSON.stringify(r)); approval.receiptSha=hash(buf);return buf;};
 return {approval,run,allowlist,artifact,archiveBytes,receiptBytes:reencode(),parent:a,now,r,reencode};
}
test('inert dispatch refuses even before reading approval or looking up GitHub',async()=>{
 assert.equal(OFFICIAL_ISSUER,null);
 await assert.rejects(main(),/disabled/);
});
test('admission contract shape positive only with UNIT TEST injected authority',()=>{
 assert.equal(verifyAdmission(fixture()).count,87);
 assert.throws(()=>verifyAdmission({...fixture(),allowlist:OFFICIAL_ISSUER}),/No approved/);
});
test('reject wrong owner, repo, workflow, branch, head, triggered actor, attempt and run status',()=>{
 for(const patch of [{workflow_id:999},{path:'other.yml'},{head_sha:'0'.repeat(40)},{head_branch:'draft/test'},
 {repository:{id:1339783323,full_name:'other/repo'}},{head_repository:{id:1}},{triggering_actor:{id:1}},{run_attempt:2},
 {event:'push'},{conclusion:'failure'},{id:333}]){
  const f=fixture();Object.assign(f.run,patch);assert.throws(()=>verifyAdmission(f));
 }
});
test('reject wrong artifact, archive, receipt, current pointer and unapproved dispatch',()=>{
 for(const change of [f=>{f.artifact.workflow_run.id=3;}, f=>{f.artifact.id=3;}, f=>{f.artifact.expired=true;},
 f=>{f.archiveBytes=Buffer.from('bad zip');}, f=>{f.receiptBytes=Buffer.from('{}');},
 f=>{f.parent='4'.repeat(40);}, f=>{f.approval.publication=false;}]){
 const f=fixture();change(f);assert.throws(()=>verifyAdmission(f));
 }
});
test('even correctly hashed previews, stale or future source and non-FR imports fail',()=>{
 for(const patch of [{count:88},{historicalClock:true},{decision:'admit-for-offline-qualification'},{country:'CH'},
   {earliestObservedAt:'2026-12-10T12:00:00Z'},{latestObservedAt:'2026-12-21T20:00:00Z'},{issuedAt:'2026-12-21T18:01:00Z'}]){
   const f=fixture();Object.assign(f.r,patch);f.receiptBytes=f.reencode();assert.throws(()=>verifyAdmission(f));
 }
});
