import assert from 'node:assert/strict';
import {createHash,webcrypto} from 'node:crypto';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
const require=createRequire(import.meta.url);
const {loadPrepared}=require('../runtime-owned/assets/v9/preproduction-candidate-loader.js');
const adapter=require('../runtime-owned/assets/v9/adapters/canonical-v9.js');
const bytes=readFileSync(new URL('./fixtures/g9-izivia-fecamp-exact-20261205.json',import.meta.url));
const hash=b=>createHash('sha256').update(b).digest('hex');
const source='FR:izivia_fast_fecamp_reviewed';
const acceptedHash='9c57b77669020daa792bed52106f0e9cd62e55ff351ac01595f50ea5653d3e5c';
assert.equal(hash(bytes),acceptedHash);

async function fixture({approved=true, tamper=false}={}){
 const raw=JSON.parse(bytes);
 const blob=Buffer.from(JSON.stringify(raw));
 const shard={path:'shards/FR__izivia_fast_fecamp_reviewed__0000.json',sha256:hash(blob),bytes:blob.length,
   stationCount:1,bbox:[49.75946,.37593,49.75946,.37593]};
 const nh='0'.repeat(64);
 const index=Buffer.from(JSON.stringify({schemaVersion:2,status:'prepared',bundleId:nh,rejected:[],joins:[],sources:[
   {source:'FR:irve_static',sourceSha256:nh,sourceArtifactSha256:nh,shards:[{...shard,path:'shards/FR__irve_static__0000.json'}]},
   {source,sourceSha256:approved?acceptedHash:nh,sourceArtifactSha256:raw.source.artifactSha256,shards:[shard]}
 ]}));
 const actualAdapter=tamper?{...adapter,toFragments(data){
   const f=adapter.toFragments(data);f[0].offers[0].provider='different provider';return f;
 }}:adapter;
 const prepared=await loadPrepared({baseUrl:'https://example.test/prepared-v9/',origin:'https://example.test/',
   adapter:actualAdapter,cryptoImpl:webcrypto,expectedIndexSha256:hash(index),
   fetchImpl:async url=>new Response(url.endsWith('/index.json')?index:blob)});
 return prepared.loaders['prepared:'+source]({origin:{lat:49.75946,lon:.37593},radiusKm:3});
}

test('prepared loader accepts the two independently reconstructed, exact Fécamp CCS offers',async()=>{
 const [f]=await fixture();
 assert.equal(f.offers.length,2);
 assert.deepEqual(f.evses.filter(e=>e.connectors.some(c=>f.offers.some(o=>o.connectorIds.includes(c.id))))
   .map(e=>e.officialEvseId).sort(),['FRIZFEFAST9711','FRIZFEFAST9713']);
});
test('prepared loader refuses an unreviewed source digest or substituted runtime tariff',async()=>{
 await assert.rejects(fixture({approved:false}),/candidate pricing isolation violated/);
 await assert.rejects(fixture({tamper:true}),/candidate pricing isolation violated/);
});
