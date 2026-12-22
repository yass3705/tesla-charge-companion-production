import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const repo='yass3705/tesla-charge-companion-data-lab';
const fingerprint=b=>createHash('sha256').update(b).digest('hex');
const hex=(s,n)=>typeof s==='string'&&s.length===n&&/^[0-9a-f]+$/.test(s);
const validTime=s=>typeof s==='string'&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,3})?Z$/.test(s)&&Number.isFinite(Date.parse(s));
// Only a reviewed source change can register an actual issuer. Never accepts a dispatch input as authority.
export const OFFICIAL_ISSUER=Object.freeze({id:463025699,path:'.github/workflows/ev-fr-existing-admission.yml',head:'dc125c99e59d47f8fdfce11110932ee9ec94c57b',files:Object.freeze({".github/workflows/ev-fr-existing-admission.yml":"030d21944b2399b3a0516ea72a108d176c9b0b2e","scripts/ev_fr_incremental_rehearsal.mjs":"de7f86a41fff2045a69f479fb1759f6452e23edb","scripts/ev_fr_existing_replacement.mjs":"ac51ac4ec561b4db89240cf308fbe1db23422c36","scripts/ev_fr_existing_replacement_cas.mjs":"d6464a7c73244796edf8f19577a0d8d511038dd2"})});
// A later main commit is accepted only if it descends from the exact reviewed
// issuer and every mutable executable dependency has identical Git blob bytes.
// The remaining checkout and price compiler are themselves immutably pinned.
export function compatibleIssuer({allowlist,head,comparison,files}){
 assert(hex(head,40)&&allowlist);
 if(head===allowlist.head)return allowlist;
 assert(comparison?.status==='ahead'&&comparison.merge_base_commit?.sha===allowlist.head);
 assert(Object.keys(files).length===Object.keys(allowlist.files).length);
 for(const [name,sha] of Object.entries(allowlist.files)){
   assert.equal(files[name]?.type,'file');assert.equal(files[name]?.sha,sha);
 }
 return Object.freeze({...allowlist,head});
}
export function verifyAdmission({approval,allowlist,run,artifact,archiveBytes,receiptBytes,parent,now}){
 assert(allowlist,'No approved native Data Lab issuer registered');
 assert.equal(approval.publication,true);
 assert.equal(approval.evidence,'historical-exact-verified');
 assert(hex(parent,40)&&approval.parent===parent);
 assert(Number.isSafeInteger(approval.run)&&approval.run>0);
 assert(Number.isSafeInteger(approval.artifact)&&approval.artifact>0);
 for(const key of ['archiveSha','receiptSha','candidateSha'])assert(hex(approval[key],64));
 assert.equal(run.id,approval.run);assert.equal(run.repository?.full_name,repo);
 assert.equal(run.repository.id,1339783323);assert.equal(run.head_repository?.id,1339783323);
 assert.equal(run.workflow_id,allowlist.id);assert.equal(run.path,allowlist.path);
 assert.equal(run.head_sha,allowlist.head);assert.equal(run.head_branch,'main');
 assert.equal(run.actor?.id,302232195);assert.equal(run.triggering_actor?.id,302232195);
 assert.equal(run.event,'workflow_dispatch');assert.equal(run.run_attempt,1);
 assert.equal(run.status,'completed');assert.equal(run.conclusion,'success');
 assert.equal(artifact.id,approval.artifact);assert.equal(artifact.name,'ev-fr-native-existing-admission-v2');
 assert.equal(artifact.workflow_run?.id,run.id);assert.equal(artifact.workflow_run.head_sha,run.head_sha);
 assert.equal(artifact.expired,false);assert.equal(artifact.digest,'sha256:'+approval.archiveSha);
 assert.equal(fingerprint(archiveBytes),approval.archiveSha);
 assert.equal(fingerprint(receiptBytes),approval.receiptSha);
 const receipt=JSON.parse(receiptBytes);
 assert.equal(receipt.schema,'data-lab/ev-fr-exact-existing-admission/v2');
 assert.equal(receipt.decision,'admit-for-protected-publication');
 assert.equal(receipt.historicalClock,false);
 assert.equal(receipt.evidence,approval.evidence);assert.equal(receipt.country,'FR');assert.equal(receipt.provider,'Electroverse');
 assert.equal(receipt.run,run.id);assert.equal(receipt.issuerHead,run.head_sha);
 assert.equal(receipt.parent,parent);assert.equal(receipt.candidateSha,approval.candidateSha);
 assert.match(receipt.generation,/^fr-live-\d{8}-\d{2}$/);
 for(const key of ['journal','irveRevision'])assert(hex(receipt[key],40));
 for(const key of ['nativeChainSha','irveSha','lotReceipt'])assert(hex(receipt[key],64));
 for(const key of ['earliestObservedAt','latestObservedAt','issuedAt'])assert(validTime(receipt[key]));
 const [earliest,latest,issued]=['earliestObservedAt','latestObservedAt','issuedAt'].map(k=>Date.parse(receipt[k]));
 assert(Number.isFinite(now)&&earliest<=latest&&latest<=issued&&issued<=now&&now-earliest<=7*86400000);
 assert(validTime(run.run_started_at)&&validTime(run.updated_at));
 assert(Date.parse(run.run_started_at)<=issued&&issued<=Date.parse(run.updated_at)&&Date.parse(run.updated_at)<=now);
 assert(Number.isInteger(receipt.count)&&receipt.count>0&&receipt.count<=1000);
 assert(Number.isInteger(receipt.additions)&&receipt.additions>=0&&Number.isInteger(receipt.replacements)&&receipt.replacements>=0&&receipt.count===receipt.additions+receipt.replacements);
 assert(Number.isInteger(receipt.lot)&&receipt.lot>0&&receipt.lot===approval.lot);
 assert.equal(receipt.publication,false);
 assert.equal(receipt.evidenceByPdc.length,receipt.count);
 assert.equal(new Set(receipt.evidenceByPdc.map(x=>x.pdc)).size,receipt.count);
 for(const x of receipt.evidenceByPdc){
   assert(/^FR[A-Z0-9]+$/.test(x.pdc)&&validTime(x.observedAt)&&hex(x.rawSha256,64));
   assert(earliest<=Date.parse(x.observedAt)&&Date.parse(x.observedAt)<=latest);
 }
 assert.equal(Math.min(...receipt.evidenceByPdc.map(x=>Date.parse(x.observedAt))),earliest);
 assert.equal(Math.max(...receipt.evidenceByPdc.map(x=>Date.parse(x.observedAt))),latest);
 return Object.freeze(receipt);
}
