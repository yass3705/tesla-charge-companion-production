import {chromium} from 'playwright';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const local='http://127.0.0.1:8793/', root='reve-one/';
const sha=b=>createHash('sha256').update(b).digest('hex');
const proof=JSON.parse(fs.readFileSync(root+'reve-one-price-proof.json'));
const raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const id=proof.detail.after.id;
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});

async function test(site){
 const prefix=local+site+'/';
 const manifestPath=site==='before'?root+'before-data-manifest.json':root+'after-data/data-manifest.json';
 const manifestBytes=fs.readFileSync(manifestPath), manifest=JSON.parse(manifestBytes);
 const rev='a'.repeat(40), remote=raw+rev+'/';
 const pointer={schemaVersion:1,revision:rev,manifestSha256:sha(manifestBytes)};
 const fetched=new Set();
 const page=await browser.newPage({viewport:{width:390,height:850},hasTouch:true,serviceWorkers:'block'});
 await page.clock.setFixedTime(new Date('2026-12-19T13:00:00Z'));
 await page.addInitScript(({prefix,remote})=>{
   const net=window.fetch.bind(window);
   window.fetch=(input,opts)=>{
     if(typeof input==='string'&&input.startsWith(remote)&&input!==remote+'data-manifest.json')
       return net(prefix+input.slice(remote.length),opts);
     return net(input,opts);
   };
   sessionStorage.setItem('tcc-v9-country:43.265,-2.948','ES');
 },{prefix,remote});
 await page.route('**/*',route=>{
   const url=route.request().url();
   if(url.startsWith(prefix)){fetched.add(url.slice(prefix.length));return route.continue();}
   const headers={'access-control-allow-origin':'*','content-type':'application/json'};
   if(url===raw+'v9-public-data/current.json')return route.fulfill({headers,json:pointer});
   if(url===remote+'data-manifest.json')return route.fulfill({headers,body:manifestBytes});
   return route.abort();
 });
 try{
   await page.goto(prefix+'v9-production-shell/',{waitUntil:'domcontentloaded'});
   await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready===true,null,{timeout:60000});
   await page.locator('nav button[data-tab="compare"]').click();
   await page.locator('#v9AllNetworks').click();
   await page.evaluate(()=>{
     document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true);
     for(const id of ['simNow','simTarget','simDate','simTime']){
       const d=document.getElementById(id)?.closest('details');
       if(d)d.open=true;
     }
   });
   for(const [k,v] of Object.entries({simOrigin:'43.265143, -2.948088',simMaxDistance:'2',simNow:'20',simTarget:'80',simDate:'2026-12-19',simTime:'14:30'}))
     await page.locator('#'+k).fill(v);
   const report=await page.evaluate(async({prefix,tile,id,digest})=>{
     const area=await window.compare();
     const stations=area.stations.filter(row=>String(row.name).toLowerCase().includes('abba euskalduna'));
     const response=await fetch(prefix+tile);
     const bytes=await response.arrayBuffer();
     const hex=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(x=>x.toString(16).padStart(2,'0')).join('');
     if(hex!==digest)throw Error('Different Spain offer tile received');
     const decoded=await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).json();
     const offer=decoded.directOffers.find(o=>o.id===id);
     if(!offer)throw Error('Exact new/old Powy identity absent');
     const quote=startAt=>window.TCCV9PricingEngine.evaluateOffer(offer,{
       startAt,energyKwh:20,chargingMinutes:35,postChargeMinutes:10,durationMinutes:45,includePostCharge:true
     });
     return {country:area.query.countryCode,sites:stations.map(s=>s.id).sort(),point:offer.evseIds,
             noon:quote('2026-12-19T13:30:00Z'),night:quote('2026-12-19T23:30:00Z')};
   },{prefix,tile:proof.priceTile,id,digest:manifest.files[proof.priceTile]});
   assert.equal(report.country,'ES');
   assert.ok(report.sites.length);
   assert.deepEqual(report.point,['ES*PWY*EL0110*01*01']);
   assert.ok(fetched.has('runtime/data/v9/source-registry.json')&&fetched.has(proof.priceTile));
   return report;
 }finally{await page.close();}
}
try{
 const before=await test('before'), after=await test('candidate');
 assert.deepEqual(before.sites,after.sites);
 assert.equal(before.night.totalEur,after.night.totalEur);
 const parking=quote=>quote.components.componentGroups.find(g=>g.kind==='PARKING_TIME')?.costEur??0;
 assert.equal(parking(before.noon),0);
 assert.ok(Math.abs(parking(after.noon)-.90)<.00001);
 assert.ok(Math.abs(after.noon.totalEur-before.noon.totalEur-.90)<.00001);
 const doc={before,after};
 fs.writeFileSync(root+'reve-one-browser-proof.json',JSON.stringify(doc));
 console.log('Exact Powy night unchanged, daytime 10-minute parking difference €0.90',
             JSON.stringify([before.noon.totalEur,after.noon.totalEur,after.night.totalEur]));
}finally{await browser.close();}
