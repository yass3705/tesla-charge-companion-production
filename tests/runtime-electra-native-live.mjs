import assert from 'node:assert/strict';
import {chromium} from 'playwright';
const repo='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const url='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const read=async p=>{const r=await fetch(repo+p);assert.equal(r.status,200);return r.json()};
import fs from 'node:fs/promises';
const report=JSON.parse(await fs.readFile(process.argv[2],'utf8'));
assert.equal(report.publication,true);
const groups=new Map();
for(const r of [...report.added,...report.released,...(report.repriced||[])]){
  const key=JSON.stringify([r.station,r.location,r.price]);
  if(!groups.has(key))groups.set(key,{id:r.station,latitude:r.latitude,longitude:r.longitude,country:'FR',rate:r.price,keys:[],location:r.location});
  const group=groups.get(key);if(!group.keys.includes(r.pdc))group.keys.push(r.pdc);
}
const all=[...groups.values()];assert.ok(all.length);
const cases=[...new Set([all[0],all[Math.floor(all.length/2)],all.at(-1)])];
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
try {
 for(const [width,height,touch] of [[1280,900,false],[390,844,true]]){
  const ctx=await browser.newContext({viewport:{width,height},hasTouch:touch,serviceWorkers:'block'});
  try {
   const page=await ctx.newPage();const files=new Map();
   page.on('response',r=>{if(!r.ok()||!r.url().startsWith(repo))return;const m=/^([a-f0-9]{40})\/(.+)$/.exec(r.url().slice(repo.length).split('?')[0]);if(m){if(!files.has(m[1]))files.set(m[1],new Set());files.get(m[1]).add(m[2]);}});
   await page.route('https://router.project-osrm.org/**',r=>r.abort());
   await page.route('https://nominatim.openstreetmap.org/**',r=>r.abort());
   await page.addInitScript(xs=>{for(const t of xs)sessionStorage.setItem(`tcc-v9-country:${t.latitude.toFixed(3)},${t.longitude.toFixed(3)}`,t.country)},cases);
   const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:45000});assert.equal(response.status(),200);
   await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready||window.__TCC_V9_SHELL__?.error,null,{timeout:120000});
   await page.evaluate(()=>{if(window.__TCC_V9_SHELL__?.error)throw Error(window.__TCC_V9_SHELL__.error);document.querySelector('nav button[data-tab="compare"]')?.click();document.getElementById('compare')?.classList.add('active');document.querySelectorAll('details.v9-filter-group').forEach(g=>{g.open=true});});
   for(const t of cases){
    await page.locator('#simOrigin').fill(`${t.latitude}, ${t.longitude}`);await page.locator('#simMaxDistance').fill('2');
    await page.locator('#simNow').fill('20');await page.locator('#simTarget').fill('80');
    await page.evaluate(x=>{window.__TCC_ELECTRA_GROUP_PROOF__=null;const compact=id=>String(id??'').toUpperCase().replace(/[^A-Z0-9]/g,'');
      window.compare().then(area=>{const stations=(area?.stations||[]).filter(s=>s.countryCode==='FR');const hits=[];
        for(const s of stations)if(String(s.sourceStationId)===x.id||String(s.id).includes(x.id))for(const o of s.offers||[]){
         if(o.provider!=='Electra'||!String(o.id).includes(x.location))continue;
         const rate=o.pricing?.rules?.[0]?.pricePerKwh;for(const k of o.evseIds||[])if(x.keys.includes(compact(k)))hits.push({key:compact(k),rate});
        }
        window.__TCC_ELECTRA_GROUP_PROOF__={country:area?.query?.countryCode,stations:stations.length,cards:document.querySelectorAll('#results .v9-result-card').length,hits};
      }).catch(e=>{window.__TCC_ELECTRA_GROUP_PROOF__={error:e.message}});
    },t);
    const observed=await page.waitForFunction(()=>window.__TCC_ELECTRA_GROUP_PROOF__,null,{timeout:120000}).then(x=>x.jsonValue());
    assert.equal(observed.error,undefined);assert.equal(observed.country,'FR');assert.ok(observed.cards>0);assert.deepEqual([...new Set(observed.hits.map(x=>x.key))].sort(),[...t.keys].sort());assert.ok(observed.hits.every(x=>x.rate===t.rate));
    console.log(JSON.stringify({width,station:t.id,price:t.rate,...observed}));
   }
   assert.ok([...files.values()].some(list=>list.has('snapshot-inputs/FR/platforms/electra/manifest.json')),'actual Electra source not read');
  }finally{await ctx.close()}
 }
}finally{await browser.close()}

