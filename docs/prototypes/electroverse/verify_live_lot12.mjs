import assert from 'node:assert/strict';
import {chromium} from 'playwright';
const root='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const start='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const expectDigest='fbb9af41c122663affd50b7d7a2cd650b0675d491abc82369d593c9b0e42d126';
const pointer=await fetch(root+'v9-public-data/current.json').then(r=>{assert(r.ok);return r.json();});
assert.equal(pointer.manifestSha256,expectDigest);
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true});
try{
 for(const width of [1280,390]){
 const c=await browser.newContext({viewport:{width,height:900},hasTouch:width<500,serviceWorkers:'block'});try{
 const page=await c.newPage(),read=new Set();
 page.on('response',x=>{if(x.ok())read.add(x.url());});
 await page.route('https://router.project-osrm.org/**',r=>r.abort());
 await page.route('https://nominatim.openstreetmap.org/**',r=>r.abort());
 const locations=[{country:'FR',lat:48.555516,lon:1.932888},{country:'CH',lat:47.3769,lon:8.5417}];
 await page.addInitScript(rows=>{for(const x of rows) sessionStorage.setItem('tcc-v9-country:'+x.lat.toFixed(3)+','+x.lon.toFixed(3),x.country);},locations);
 assert.equal((await page.goto(start,{waitUntil:'domcontentloaded',timeout:45000})).status(),200);
 await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready||window.__TCC_V9_SHELL__?.error,null,{timeout:100000});
 assert(await page.evaluate(()=>window.__TCC_V9_SHELL__?.ready&&!window.__TCC_V9_SHELL__?.error));
 await page.evaluate(()=>{document.querySelector('nav button[data-tab="compare"]')?.click();document.getElementById('compare')?.classList.add('active');document.querySelectorAll('details.v9-filter-group').forEach(g=>g.open=true);});
 const checks=[];
 for(const a of locations){
   await page.locator('#simOrigin').fill(a.lat+', '+a.lon);await page.locator('#simMaxDistance').fill(a.country==='FR'?'2':'5');
   await page.locator('#simNow').fill('20');await page.locator('#simTarget').fill('80');
   const result=await page.evaluate(async(a)=>{
      const area=await window.compare();const values={};let good=0;
      for(const x of area.stations.filter(z=>z.countryCode===a.country)){
        if(area.sessionEvaluations?.[x.id]?.best?.result?.complete)good++;
        for(const o of x.offers??[])if(['electroverse-evse:1640850:2205953','electroverse-evse:1640850:2205952'].includes(o.id)){
           const t=window.TCCV9PricingEngine.evaluateOffer(o,{startAt:'2026-12-21T10:00:00Z',energyKwh:20,
                durationMinutes:35,chargingMinutes:35,postChargeMinutes:0,timeZone:'Europe/Paris'});
           if(t.complete&&o.provider==='Electroverse')values[o.id]=t.totalEur;
        }
      }
      return {country:area.query.countryCode,values,good};
   },a);
   assert.equal(result.country,a.country);
   if(a.country==='FR'){assert.equal(Object.keys(result.values).length,2);assert(Object.values(result.values).every(v=>v===11.6));}
   else assert.equal(result.good,160);
   checks.push(result);
 }
 assert([...read].some(u=>u.includes('/'+pointer.revision+'/data-manifest.json')));
 assert([...read].some(u=>u.includes('/'+pointer.revision+'/snapshot-inputs/FR/platforms/electroverse/')));
 console.log(JSON.stringify({width,revision:pointer.revision,publicationVerified:true,currentDataIntercepted:false,checks}));
 }finally{await c.close();}
 }
}finally{await browser.close();}
