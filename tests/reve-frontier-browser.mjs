import {chromium} from 'playwright';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';

const local='http://127.0.0.1:8793/', files='reve-frontier/';
const sha=b=>createHash('sha256').update(b).digest('hex');
const proof=JSON.parse(fs.readFileSync(files+'reve-frontier-proof.json'));
const raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});

async function evaluate(site,label){
 const prefix=local+site+'/';
 const manifestPath=site==='before'?files+'before-data-manifest.json':files+'after-data/data-manifest.json';
 const rawManifest=fs.readFileSync(manifestPath), manifest=JSON.parse(rawManifest);
 const rev='a'.repeat(40), remote=raw+rev+'/';
 const pointer={schemaVersion:1,revision:rev,manifestSha256:sha(rawManifest)};
 const page=await browser.newPage({viewport:{width:390,height:850},hasTouch:true,serviceWorkers:'block'});
 await page.clock.setFixedTime(new Date('2026-12-19T13:00:00Z'));
 await page.addInitScript(({prefix,remote})=>{
   const net=window.fetch.bind(window);
   window.fetch=(input,opts)=>{
     if(typeof input==='string'&&input.startsWith(remote)&&input!==remote+'data-manifest.json')
       return net(prefix+input.slice(remote.length),opts);
     return net(input,opts);
   };
 },{prefix,remote});
 await page.route('**/*',route=>{
   const url=route.request().url();
   if(url.startsWith(prefix))return route.continue();
   const headers={'access-control-allow-origin':'*','content-type':'application/json'};
   if(url===raw+'v9-public-data/current.json')return route.fulfill({headers,json:pointer});
   if(url===remote+'data-manifest.json')return route.fulfill({headers,body:rawManifest});
   return route.abort();
 });
 try{
   await page.goto(prefix+'v9-production-shell/',{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready===true,null,{timeout:60000});
   return await page.evaluate(async({prefix,paths,rows,label,dates})=>{
     const tiles={};
     for(const [path,digest] of Object.entries(paths)){
       const r=await fetch(prefix+path), bytes=await r.arrayBuffer();
       const got=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');
       if(got!==digest)throw Error('Different updated offer tile served: '+path);
       tiles[path]=await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).json();
     }
     return rows.map(({tile,before,after})=>{
       const expected=label==='before'?before:after;
       const offer=tiles[tile].directOffers.find(o=>o.id===expected.id);
       function ordered(v){return Array.isArray(v)?v.map(ordered):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,ordered(v[k])])):v;}
       if(!offer||JSON.stringify(ordered(offer.pricing))!==JSON.stringify(ordered(expected.pricing)))
         throw Error('Actual scoped tariff differs: '+expected.id);
       const scenarios=dates.map(startAt=>{
         const q=window.TCCV9PricingEngine.evaluateOffer(offer,{startAt,energyKwh:20,
           chargingMinutes:35,postChargeMinutes:10,durationMinutes:45,includePostCharge:true});
         if(q.complete&&(!Number.isFinite(q.totalEur)||q.totalEur<0))throw Error('Impossible quote '+offer.id);
         return {startAt,total:q.totalEur??null,complete:q.complete,reason:q.reason??null};
       });
       return {id:offer.id,evse:offer.evseIds,provider:offer.provider,scenarios};
     });
   },{prefix,paths:Object.fromEntries(proof.details.map(d=>[d.tile,manifest.files[d.tile]])),
      rows:proof.details,label,dates:['2026-12-19T08:30:00Z','2026-12-19T13:30:00Z','2026-12-19T23:30:00Z']});
 }finally{await page.close();}
}
try{
 const before=await evaluate('before','before'), after=await evaluate('candidate','after');
 const binding=rows=>rows.map(r=>[r.id,r.evse,r.provider]);
 assert.deepEqual(binding(before),binding(after));
 assert.equal(before.length,5);
 assert.ok(after.every(row=>row.scenarios.some(x=>x.complete)));
 fs.writeFileSync(files+'reve-frontier-browser-proof.json',JSON.stringify({before,after}));
 console.log('5 updated exact REVE offers loaded in real browser engine, 15 scoped scenarios per side');
}finally{await browser.close();}
