import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {OFFICIAL_ISSUER,compatibleIssuer,verifyAdmission} from './native_existing_admission.mjs';
const ENABLE_PUBLICATION=true; // caller remains gated by protected workflow
const API='https://api.github.com/repos/yass3705/tesla-charge-companion-data-lab';
const PUBLIC='https://github.com/yass3705/tesla-charge-companion-production.git';
const ref='refs/heads/v9-public-data';
const fail=()=>{
 assert(ENABLE_PUBLICATION && OFFICIAL_ISSUER && process.env.EV_PUBLICATION==='true',
 'Publication disabled: no official issuer has been registered. Dry-run evidence cannot be promoted.');
};
const query=(url,auth,accept='application/vnd.github+json')=>fetch(url,{redirect:'manual',signal:AbortSignal.timeout(30000),headers:{
 accept,'x-github-api-version':'2022-11-28',...(auth?{authorization:'Bearer '+auth}:{})
}});
const json=async(s,auth)=>{const r=await query(API+s,auth);assert.equal(r.status,200,`Official receipt metadata ${s} (rate remaining: ${r.headers.get('x-ratelimit-remaining')??'unknown'})`);return r.json();};
const run=(bin,args,opts={})=>{
 const r=spawnSync(bin,args,{...opts,maxBuffer:2*1024*1024,timeout:60000});
 assert(!r.error&&r.status===0,'Failed '+bin+' verification');return r.stdout;
};
export async function main(){
 fail(); // Before any input parsing, network, token lookup or filesystem access.
 assert.equal(process.env.GITHUB_REPOSITORY,'yass3705/tesla-charge-companion-production');
 assert.equal(process.env.GITHUB_REF,'refs/heads/main');
 assert.equal(process.env.GITHUB_ACTOR,'yass3705');assert.equal(process.env.GITHUB_TRIGGERING_ACTOR,'yass3705');
 const a=JSON.parse(process.env.APPROVED);
 assert(Number.isSafeInteger(a.run)&&a.run>0&&Number.isSafeInteger(a.artifact)&&a.artifact>0);
 const tok=process.env.GH_TOKEN;
 assert(typeof tok==='string'&&tok.length>0,'Expected same-workflow GitHub read token');
 const parent=run('git',['-c','credential.helper=','ls-remote','--exit-code',PUBLIC,ref],{encoding:'utf8'}).split(/\s/)[0];
 assert.equal(parent,a.parent,'public parent changed');
 const rr=await json('/actions/runs/'+a.run,tok);
 assert(/^[a-f0-9]{40}$/.test(rr.head_sha));
 let issuer=OFFICIAL_ISSUER;
 if(rr.head_sha!==issuer.head){
   const comparison=await json('/compare/'+issuer.head+'...'+rr.head_sha,tok);
   const files=Object.fromEntries(await Promise.all(Object.keys(issuer.files).map(async p=>[p,await json('/contents/'+p+'?ref='+rr.head_sha,tok)])));
   issuer=compatibleIssuer({allowlist:issuer,head:rr.head_sha,comparison,files});
 }
 const ar=await json('/actions/artifacts/'+a.artifact,tok);
 assert.equal(ar.size_in_bytes>0&&ar.size_in_bytes<=1024*1024,true);
 assert.equal(ar.workflow_run?.id,a.run);
 // The owner forwards the already downloaded official ZIP bytes; only GitHub's independently
 // retrieved artifact digest can authenticate those bytes. Never consume a JSON-only assertion.
 assert(typeof a.archiveBase64==='string' && a.archiveBase64.length<=3000 && /^[A-Za-z0-9+/]+={0,2}$/.test(a.archiveBase64));
 const archiveBytes=Buffer.from(a.archiveBase64,'base64');
 assert.equal(archiveBytes.toString('base64'),a.archiveBase64);
 assert.equal(archiveBytes.length,ar.size_in_bytes);
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'tcc-native-admission-'));
 try{
   const archive=path.join(dir,'admission.zip');await fs.writeFile(archive,archiveBytes,{mode:0o600});
   assert.equal(run('unzip',['-Z1',archive],{encoding:'utf8'}).trim(),'admission.json');
   const receiptBytes=run('unzip',['-p',archive,'admission.json']);
   assert(receiptBytes.length<=64*1024);
   const receipt=verifyAdmission({approval:a,allowlist:issuer,run:rr,artifact:ar,archiveBytes,receiptBytes,parent,now:Date.now()});
   // The official issuer and protected writer remain disabled until a real main artifact and live-clock compiler can be reviewed.
   // Do not hand historical-clock branch fixtures to a publisher.
   console.log(JSON.stringify(receipt));
 }finally{await fs.rm(dir,{force:true,recursive:true});}
}
if(process.argv[1]&&path.resolve(process.argv[1])===new URL(import.meta.url).pathname)main().catch(e=>{console.error(e.message);process.exitCode=1;});
