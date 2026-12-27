// A file that fails to load is asked again; if it still fails, the page says what is missing.
import test from 'node:test';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {createRequire} from 'node:module';
const bridge=createRequire(import.meta.url)('../v9-production-shell/bridge.js');
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const site='https://tcc.test/app/',E='a'.repeat(64),R='1'.repeat(40);
const bodies={'runtime/data/v9/source-registry.json':'{"sources":[]}','runtime/data/v9/vehicle-profiles.json':'[]','snapshot-inputs/DE/all.json.gz':'german stations'};
const manifest=JSON.stringify({schemaVersion:1,engine:E,snapshotId:'S',files:Object.fromEntries(Object.entries(bodies).map(([k,v])=>[k,sha(v)]))});
// answers: list of replies for one address, the last one repeated
async function data(answers={}){
  const asked={};
  const w={AbortSignal,crypto:crypto.webcrypto,document:{baseURI:site+'v9-production-shell/'},async fetch(url,opts){
    const file=url.split(R+'/')[1]||'current.json',turn=(asked[file]=asked[file]||[]).push(opts.cache||'')-1,list=answers[file];
    const reply=list?list[Math.min(turn,list.length-1)]:null;
    if(reply instanceof Error)throw reply;
    if(typeof reply==='number')return new Response(null,{status:reply});
    if(typeof reply==='string')return new Response(reply);
    return new Response(file==='current.json'?JSON.stringify({schemaVersion:1,revision:R,manifestSha256:sha(manifest)}):file==='data-manifest.json'?manifest:bodies[file]);
  }};
  return{asked,remote:await bridge.loadVerifiedPublicData(w,{publicDataEngine:E},'../runtime')};
}
const DE='snapshot-inputs/DE/all.json.gz',address=site+DE;
test('a file that answers is asked once',async()=>{
  const {asked,remote}=await data();
  assert.equal(await(await remote.fetchData(address)).text(),'german stations');assert.deepEqual(asked[DE],['']);
});
test('network error, server error, late 404 and damaged bytes are asked again',async()=>{
  for(const bad of [new TypeError('Failed to fetch'),503,429,404,'damaged']){
    const {asked,remote}=await data({[DE]:[bad,null]});
    assert.equal(await(await remote.fetchData(address)).text(),'german stations');assert.deepEqual(asked[DE],['','reload']);
  }
});
test('three tries at most, and damaged data never pass',async()=>{
  let t=await data({[DE]:[503]});assert.equal((await t.remote.fetchData(address)).status,503);assert.equal(t.asked[DE].length,3);
  t=await data({[DE]:['damaged']});await assert.rejects(t.remote.fetchData(address),/corrompues/u);assert.equal(t.asked[DE].length,3);
  t=await data({[DE]:[403]});assert.equal((await t.remote.fetchData(address)).status,403);assert.equal(t.asked[DE].length,1,'a refusal is not insisted upon');
  t=await data();assert.equal((await t.remote.fetchData(site+'snapshot-inputs/DE/unknown.json')).status,404);
});
test('the published version is also asked again, always fresh',async()=>{
  const {asked,remote}=await data({'current.json':[500,null],'data-manifest.json':['damaged',null]});
  assert.equal(remote.revision,R);assert.deepEqual(asked['current.json'],['no-store','no-store']);
});
test('the message names what is missing, and nothing else',()=>{
  const sources=new Map([['tesla-global',{capabilities:['inventory','tariff']}],['de',{capabilities:['inventory','connectors','tariff']}],['cards',{capabilities:['tariff']}],['plain',{}],['live',{capabilities:['status']}]]);
  const says=(...ids)=>bridge.missingSourcesText(ids.map(sourceId=>({sourceId})),sources,'DE');
  assert.equal(says(),'');assert.equal(says('live'),'','a status source hides neither a station nor a price');
  assert.match(says('de'),/: des bornes manquent \(Allemagne\)\.$/u);
  assert.match(says('cards'),/: des prix manquent\.$/u);assert.match(says('plain'),/des prix manquent/u);
  assert.match(says('tesla-global','de','cards'),/les stations Tesla manquent, des bornes manquent \(Allemagne\), des prix manquent/u);
});
