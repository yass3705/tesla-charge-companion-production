// Isolated browser route of reviewed candidate bytes. Never deploys or calls a supplier.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {chromium} from 'playwright';
const [candidate,proofPath]=process.argv.slice(2);
assert.ok(candidate&&proofPath);
const proof=JSON.parse(fs.readFileSync(proofPath));
const ptr=JSON.parse(fs.readFileSync(path.join(candidate,'current.json')));
const base='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const site='https://yass3705.github.io/tesla-charge-companion-production/';
const target=proof.reviewOnlyMobidataDirectOffers[0];
assert.equal(proof.publicationEligible,false);
assert.equal(target.evseId,'DEWLNEP000709');
const localFiles=new Map([
 ['v9-public-data/current.json','current.json'],
 [ptr.revision+'/data-manifest.json','data-manifest.json'],
 [ptr.revision+'/snapshot-inputs/DE/all.json.gz','snapshot-inputs/DE/all.json.gz'],
 [ptr.revision+'/snapshot-inputs/DE/tiles/manifest.json','snapshot-inputs/DE/tiles/manifest.json'],
 [ptr.revision+'/snapshot-inputs/DE/tiles/t_104_21.json.gz','snapshot-inputs/DE/tiles/t_104_21.json.gz']
]);
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
const results=[];
try{
 for(const [width,height,touch] of [[1280,900,false],[390,844,true]]){
  const ctx=await browser.newContext({viewport:{width,height},hasTouch:touch,serviceWorkers:'block'});
  try{
   const page=await ctx.newPage(),read=new Set(),adapterHits=[];
   await page.route(base+'**',async route=>{
     const relative=route.request().url().slice(base.length).split('?')[0];const file=localFiles.get(relative);
     if(!file){await route.continue();return;}
     read.add(file);const bytes=fs.readFileSync(path.join(candidate,file));
     await route.fulfill({status:200,body:bytes,headers:{'access-control-allow-origin':'*',
       'content-type':file.endsWith('.gz')?'application/gzip':'application/json','cache-control':'no-store'}});
   });
   await page.route(site+'**/assets/v9/adapters/germany-national.js*',async route=>{
     adapterHits.push(route.request().url());
     await route.fulfill({status:200,body:fs.readFileSync('runtime-overrides/assets/v9/adapters/germany-national.js'),contentType:'application/javascript'});
   });
   await page.route('https://router.project-osrm.org/**',r=>r.abort());
   await page.route('https://nominatim.openstreetmap.org/**',r=>r.abort());
   await page.addInitScript(()=>sessionStorage.setItem('tcc-v9-country:52.168,10.538','DE'));
   const response=await page.goto(site+'v9-production-shell/',{waitUntil:'domcontentloaded',timeout:45000});
   assert.equal(response.status(),200);
   await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready||window.__TCC_V9_SHELL__?.error,null,{timeout:120000});
   await page.evaluate(()=>{
     if(window.__TCC_V9_SHELL__?.error)throw Error(window.__TCC_V9_SHELL__.error);
     document.querySelector('nav button[data-tab="compare"]')?.click();
     document.getElementById('compare')?.classList.add('active');
     document.querySelectorAll('details.v9-filter-group').forEach(g=>{g.open=true})
   });
   await page.locator('#simOrigin').fill('52.167753, 10.537871');
   await page.locator('#simMaxDistance').fill('2');
   await page.locator('#simNow').fill('20');
   await page.locator('#simTarget').fill('80');
   const observed=await page.evaluate(async target=>{
     const area=await window.compare();
     const stations=area.stations||[];
     const exact=stations.filter(s=>s.sourceStationId===target.siteId||s.id==='DE:national:'+target.siteId);
     const s=exact[0];
     const offers=s?.offers?.filter(o=>String(o.id).startsWith('mobidata-de:'))||[];
     const o=offers[0];
     const priceProof=o?window.TCCV9PricingEngine.evaluateOffer(o,{startAt:'2026-12-24T10:00:00Z',durationMinutes:60,chargingMinutes:60,energyKwh:20,postChargeMinutes:10}):null;
     return {country:area?.query?.countryCode,exact:exact.length,stations:stations.length,
       cards:document.querySelectorAll('#results .v9-result-card').length,
       offers:offers.map(x=>({id:x.id,evseIds:x.evseIds,provider:x.provider,price:x.pricing.rules[0].pricePerKwh})),
       evses:s?.evses?.map(e=>({id:e.id,connectors:e.connectors})),priceProof,overflow:document.documentElement.scrollWidth>innerWidth};
   },target);
   console.log(JSON.stringify({width,observed,read:[...read],adapterHits}));
   assert.equal(observed.country,'DE');
   assert.equal(observed.exact,1);
   assert.ok(observed.cards>0);
   assert.equal(observed.overflow,false);
   assert.equal(observed.offers.length,1);
   assert.deepEqual(observed.offers[0].evseIds,[target.evseId]);
   assert.equal(observed.offers[0].price,target.pricePerKwh);
   // Exact connector proof in the actual comparison, no rate propagation to sibling 710.
   assert.equal(observed.evses.length,2);
   assert.ok(observed.evses.every(e=>e.connectors?.some(c=>c.kind==='AC'&&c.powerKw===22)));
   assert.equal(observed.priceProof.complete,true);
   assert.ok(Math.abs(observed.priceProof.totalEur-20*target.pricePerKwh)<1e-8);
   assert.ok(adapterHits.length===1,'isolated candidate adapter not used');
   assert.ok(read.has('current.json')&&read.has('data-manifest.json')&&read.has('snapshot-inputs/DE/tiles/t_104_21.json.gz'),'candidate signed bytes not used');
   results.push({width,price:observed.offers[0].price,offers:observed.offers.length,evses:observed.evses.length});
  }finally{await ctx.close();}
 }
 console.log(JSON.stringify({publication:false,isolatedCandidate:true,results}));
}finally{await browser.close();}
