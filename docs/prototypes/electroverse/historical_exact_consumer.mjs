import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {gunzipSync,gzipSync} from 'node:zlib';
const [base,stage,summaryPath] = process.argv.slice(2);
assert(base && stage && summaryPath && process.env.EV_PUBLICATION === 'false');
const repo='https://github.com/yass3705/tesla-charge-companion-production.git';
const ref='refs/heads/v9-public-data', expected='e8943fc3e317b649aea4b99d937b2f73101c08ee';
const git=(...args)=>execFileSync('git',['-C',base,...args],{encoding:'utf8'}).trim();
const checkTip=()=>assert.equal(git('ls-remote','--exit-code',repo,ref).split(/\s/)[0],expected,'public parent changed');
const hash=x=>createHash('sha256').update(x).digest('hex');
const bytes=(name)=>fs.readFileSync(name);
const json=(name)=>JSON.parse(bytes(name));
const put=(name,v)=>fs.writeFileSync(name,typeof v==='string'||Buffer.isBuffer(v)?v:JSON.stringify(v));
const e=JSON.parse(bytes(summaryPath));
const delivery=process.env.EV_ASSEMBLY_MODE==='protected-candidate-format';
if(delivery)assert.equal(e.liveClock,true,'publication-shaped artifact requires real clock');
const prefix='snapshot-inputs/FR/platforms/electroverse/';
const reviewPath='snapshot-inputs/FR/irve-source-review.json.gz';
const load=p=>JSON.parse(gunzipSync(bytes(p)));
assert(e.historicalDraft && !e.officialAdmission && !e.publication && e.stagedCount===87 && e.changedTileCount===6);
assert.equal(git('rev-parse','HEAD'),expected);
assert.equal(git('status','--porcelain'),'');
checkTip();
const original=json(base+'/data-manifest.json'), revised=json(stage+'/outer.json');
const pointer=json(base+'/current.json');
assert.equal(hash(bytes(base+'/data-manifest.json')),pointer.manifestSha256);
assert.equal(hash(bytes(stage+'/outer.json')),json(stage+'/current.json').manifestSha256);
assert.deepEqual({...original,files:null},{...revised,files:null});
assert.deepEqual(Object.keys(original.files).sort(),Object.keys(revised.files).sort());
const norm=s=>s.toUpperCase().replace(/[^A-Z0-9]/g,'');
const inner=json(base+'/'+prefix+'manifest.json'), innerNew=json(stage+'/inner.json');
assert.equal(hash(bytes(base+'/'+prefix+'manifest.json')),original.files[prefix+'manifest.json']);
assert.equal(hash(bytes(stage+'/inner.json')),revised.files[prefix+'manifest.json']);
assert.deepEqual({...inner,tiles:null},{...innerNew,tiles:null});
assert.deepEqual(inner.tiles.map(t=>t.file),innerNew.tiles.map(t=>t.file));
const baseIds=new Set(), newIds=new Set();
let stored=0;
const patches=new Map();
const finalInner=structuredClone(innerNew);
for(const t of inner.tiles){
 assert(/^t_\d+_-?\d+\.json\.gz$/.test(t.file));
 const path=prefix+t.file, before=bytes(base+'/'+path);
 assert.equal(hash(before),t.sha256); assert.equal(original.files[path],t.sha256);
 const old=JSON.parse(gunzipSync(before));
 stored+=old.emspOffers.length;
 for(const o of old.emspOffers)for(const id of o.evseIds)baseIds.add(norm(id));
 if(original.files[path]===revised.files[path])continue;
 const after=bytes(stage+'/tiles/'+t.file), candidate=JSON.parse(gunzipSync(after));
 const t2=innerNew.tiles.find(v=>v.file===t.file);
 assert.equal(hash(after),t2.sha256); assert.equal(t2.sha256,revised.files[path]);
 assert.equal(after.length,t2.bytes);
 assert.deepEqual({...candidate,emspOffers:null},{...old,emspOffers:null});
 assert.deepEqual(candidate.emspOffers.slice(0,old.emspOffers.length),old.emspOffers);
 const additions=candidate.emspOffers.slice(old.emspOffers.length);
 assert(additions.length>0); assert.equal(t2.count,t.count+additions.length);
 for(const o of additions){
   assert.equal(o.provider,'Electroverse');
   assert.deepEqual(o.countries,['FR']);
   assert(o.metadata.previewOnly===true && o.evseIds.length===1 && /^FR[A-Z0-9]+$/.test(norm(o.evseIds[0])));
   const id=norm(o.evseIds[0]); assert(!newIds.has(id));newIds.add(id);
   assert(Number.isInteger(o.previewSessionCents)&&o.previewSessionCents>0);
 }
 if(!delivery)patches.set(path,after);
 else {
   const rows=additions.map(({previewSessionCents,...o})=>{
     const {previewOnly,...metadata}=o.metadata;
     return {...o,metadata:{...metadata,identityEvidence:'historical-exact-verified'}};
   });
   const release=gzipSync(JSON.stringify({...old,emspOffers:[...old.emspOffers,...rows]}));
   patches.set(path,release);
   const target=finalInner.tiles.find(v=>v.file===t.file);
   target.sha256=hash(release);target.bytes=release.length;
 }
}
assert.equal(stored,89991); assert.equal(newIds.size,87); assert.equal(patches.size,6);
for(const id of newIds)assert(!baseIds.has(id));
const expectedChanged=[...patches.keys(),prefix+'manifest.json'].sort();
assert.deepEqual(Object.keys(revised.files).filter(p=>revised.files[p]!==original.files[p]).sort(),expectedChanged);
const manifestBytes=delivery?Buffer.from(JSON.stringify(finalInner)):bytes(stage+'/inner.json');
if(delivery)for(const [path,data] of patches)revised.files[path]=hash(data);
patches.set(prefix+'manifest.json',manifestBytes);
revised.files[prefix+'manifest.json']=hash(manifestBytes);
assert.equal(hash(bytes(base+'/'+reviewPath)),original.files[reviewPath]);
const review=load(base+'/'+reviewPath);
assert.equal(review.platforms.electroverse.manifestSha256,original.files[prefix+'manifest.json']);
review.platforms.electroverse.manifestSha256=revised.files[prefix+'manifest.json'];
patches.set(reviewPath,gzipSync(JSON.stringify(review)));
revised.files[reviewPath]=hash(patches.get(reviewPath));
patches.set('data-manifest.json',Buffer.from(JSON.stringify(revised)));
patches.set('current.json',Buffer.from(JSON.stringify({...pointer,manifestSha256:hash(patches.get('data-manifest.json'))})));
for(const [path,data] of patches)put(base+'/'+path,data);
git('add','--',...patches.keys());
assert.deepEqual(git('diff','--cached','--name-only').split('\n').sort(),[...patches.keys()].sort());
const commit=(tree,parent,message)=>git('-c','user.name=local rehearsal','-c','user.email=rehearsal@example.invalid','commit-tree',tree,'-p',parent,'-m',message);
// Production points to the immutable data commit, not the later pointer commit.
git('restore','--staged','--','current.json');
const content=commit(git('write-tree'),expected,'Electroverse FR data only in validation');
const finalPointer={...pointer,revision:content,manifestSha256:hash(patches.get('data-manifest.json'))};
put(base+'/current.json',finalPointer);
git('add','--','current.json');
const key=hash(JSON.stringify({country:'FR',provider:'Electroverse',journal:'313b109b2b68558766de941fa3c567b33e959670',base:expected,
  manifest:finalPointer.manifestSha256,ids:[...newIds].sort()}));
const candidate=commit(git('write-tree'),content,'Electroverse FR local validation only\n\nEV-Validation-Key: '+key);
const local='refs/tcc-local/ev-fr-validation';
git('update-ref',local,expected,'0000000000000000000000000000000000000000');
const apply=()=>{
 const tip=git('rev-parse',local);
 if(tip===candidate)return 'unchanged';
 assert.equal(tip,expected);
 git('update-ref',local,candidate,expected);
 return 'applied';
};
assert.equal(apply(),'applied');
assert.equal(apply(),'unchanged');
assert.throws(()=>git('update-ref',local,expected,expected)); // stale compare-and-set cannot overwrite a concurrent tip
assert.equal(git('rev-parse',local),candidate);
const readback=JSON.parse(git('show',local+':current.json'));
assert.deepEqual(readback,finalPointer);
assert.equal(readback.revision,git('rev-parse',local+'^'));
assert.equal(hash(execFileSync('git',['-C',base,'show',content+':data-manifest.json'])),readback.manifestSha256);
assert.equal(git('diff','--name-only',content,candidate),'current.json');
assert(git('log','-1','--format=%B',local).endsWith('EV-Validation-Key: '+key));
for(const [path,data] of patches)if(path!=='current.json')assert.equal(hash(execFileSync('git',['-C',base,'show',content+':'+path],{maxBuffer:32*1024*1024})),hash(data));
assert.deepEqual(git('diff','--name-only',expected,candidate).split('\n').sort(),[...patches.keys()].sort());
git('update-ref',local,expected,candidate);
assert.equal(git('rev-parse',local+'^{tree}'),git('rev-parse',expected+'^{tree}'));
for(const [dest,path] of [['current.json','current.json'],['outer.json','data-manifest.json'],['inner.json',prefix+'manifest.json'],['review.json.gz',reviewPath],...[...patches.keys()].filter(p=>p.startsWith(prefix+'t_')).map(p=>['tiles/'+p.slice(prefix.length),p])]){
 put(stage+'/'+dest,execFileSync('git',['-C',base,'show',candidate+':'+path],{maxBuffer:32*1024*1024}));
}
checkTip();
console.log(JSON.stringify({publication:false,officialAdmission:false,publicParent:expected,reconstructed:87,retained:89991,files:patches.size,rollback:'exact_git_tree',source:'historical-exact-verified',scope:'FR:Electroverse',key,content,candidateSha:finalPointer.manifestSha256,pointerCommit:candidate,deliveryFormat:delivery}));
