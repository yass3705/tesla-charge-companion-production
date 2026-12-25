import assert from 'node:assert/strict';
import test from 'node:test';
import {createRequire} from 'node:module';
import {gzipSync} from 'node:zlib';
const extension=createRequire(import.meta.url)('../runtime-overrides/assets/v9/production-loader-extension.js');
const page=(name,lat,lon,bounds)=>[{canonicalPath:'data/belgium/pages/'+name,...bounds},{locations:[{id:name,latitude:lat,longitude:lon}]}];
const read=async(pages,query)=>{
  const seen=[],files=new Map(pages.map(([p,body])=>[p.canonicalPath.split('/').pop(),body]));
  const fetchImpl=async url=>{const name=String(url).split('/').pop().split('?')[0];if(name!=='manifest.json')seen.push(name);
    const body=JSON.stringify(name==='manifest.json'?{pages:pages.map(([p])=>p)}:files.get(name));
    const raw=name.endsWith('.gz')?gzipSync(body):Buffer.from(body);
    return new Response(raw,{status:200,headers:{'content-type':'application/json'}});};
  const target=extension.install({baseLoaders:{createRegistryLoaders:()=>({})},adapters:{belgiumNap:{normalizeLocation:r=>r}}});
  const loaders=target.createRegistryLoaders({fetchImpl,basePath:'https://x.test',registry:{sources:[{id:'be',adapter:'belgium-nap-v1',manifest:'BE/manifest.json',pageRoot:'BE/pages/'}]}});
  return {rows:(await loaders.be(query)).map(r=>r.id),seen:seen.sort()};
};
const box=(a,b,c,d)=>({minLat:a,maxLat:b,minLon:c,maxLon:d});
const query={origin:{lat:50.85,lon:4.35},radiusKm:20};

test('only the pages around the driver are read',async()=>{
  const pages=[page('a.json.gz',50.86,4.36,box(50.7,51,4.2,4.5)),page('b.json.gz',50.6,5.5,box(50.5,50.7,5.3,5.7))];
  assert.deepEqual(await read(pages,query),{rows:['a.json.gz'],seen:['a.json.gz']});
  assert.equal((await read(pages,{})).seen.length,2);
});
test('pages without a zone are all read, as before',async()=>{
  const pages=[page('a.json.gz',50.86,4.36),page('b.json.gz',50.6,5.5,box(50.5,50.7,5.3,5.7)),page('c.json.gz',50.84,4.3)];
  const found=await read(pages,query);
  assert.deepEqual([found.rows,found.seen],[['a.json.gz','c.json.gz'],['a.json.gz','c.json.gz']]);
});
