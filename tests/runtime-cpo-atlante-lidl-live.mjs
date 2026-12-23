import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {gunzipSync} from 'node:zlib';
const repo='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const url='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const read=async p=>{const r=await fetch(repo+p);assert.equal(r.status,200);return r.json()};
const pointer=await read('v9-public-data/current.json');
const renewals=await read(pointer.revision+'/snapshot-inputs/source-renewals.json');
const atlanteFR=renewals.sources.find(s=>s.id==='atlante-direct-france')?.served;
const atlanteIT=renewals.sources.find(s=>s.id==='italy-atlante-r8')?.served;
const lidl=renewals.sources.find(s=>s.id==='france-canonical-direct-offers')?.componentReceipts?.['lidl-plus-fr'];
const belib=renewals.sources.find(s=>s.id==='france-belib-offers')?.served;
assert.ok(atlanteFR?.derived?.nationalProof?.admittedSample&&atlanteIT?.derived?.nationalProof?.admittedSample&&lidl?.rates&&belib?.charging?.rows);
const zephyre=renewals.sources.find(s=>s.id==='france-zephyre-offers')?.served;
const zewatt=renewals.sources.find(s=>s.id==='france-zewatt-offers')?.served;
assert.ok(zephyre?.derived?.nationalProof?.sample&&zewatt?.derived?.nationalProof?.sample);
const nationalReply=await fetch(repo+pointer.revision+'/runtime/data/v9/france-static/all.json.gz');
assert.equal(nationalReply.status,200);
const nationalRows=JSON.parse(gunzipSync(Buffer.from(await nationalReply.arrayBuffer())));
const exactCase=(title,receipt,source)=>{
 const sample=receipt.derived.nationalProof.sample;
 const row=nationalRows.find(r=>String(r[0])===String(sample.stationId));assert.ok(row);
 return {id:title,country:'FR',...sample,latitude:Number(row[3]),longitude:Number(row[4]),source,pricePerKwhEur:sample.pricing.rules?.[0]?.pricePerKwh};
};
const cases=[
 {id:'Atlante FR',country:'FR',...atlanteFR.derived.nationalProof.admittedSample,source:'snapshot-inputs/FR/direct/atlante_direct_stations_france_latest.json.gz'},
 {id:'Atlante IT',country:'IT',...atlanteIT.derived.nationalProof.admittedSample,source:'snapshot-inputs/IT/direct/atlante_direct_stations_italy_latest.json.gz'},
 {id:'Lidl Plus',country:'FR',latitude:48.800,longitude:2.060,source:'runtime/data/v9/france-direct-offers.json',rates:lidl.rates},
 {id:'Bélib',country:'FR',latitude:48.8566,longitude:2.3522,source:'runtime/data/v9/france-belib-offers.json',grid:belib.charging.rows},
 exactCase('Zephyre direct',zephyre,'runtime/data/v9/france-zephyre-offers.json'),
 exactCase('Ze-Watt direct',zewatt,'runtime/data/v9/france-zewatt-offers.json')
];
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
function checkRate(value,expected){assert.ok(Math.abs(value-expected)<1e-8, 'actual rate differs from accepted receipt')}
try{
 const results=[];
 for(const [width,height,touch] of [[1280,900,false],[390,844,true]]){
  const context=await browser.newContext({viewport:{width,height},hasTouch:touch,serviceWorkers:'block'});
  try{
   const page=await context.newPage();
   const files=new Map();
   page.on('response',r=>{
    if(!r.ok()||!r.url().startsWith(repo))return;
    const m=/^([a-f0-9]{40})\/(.+)$/.exec(r.url().slice(repo.length).split('?')[0]);
    if(m){if(!files.has(m[1]))files.set(m[1],new Set());files.get(m[1]).add(m[2]);}
   });
   await page.route('https://router.project-osrm.org/**',r=>r.abort());
   await page.route('https://nominatim.openstreetmap.org/**',r=>r.abort());
   await page.addInitScript(xs=>{for(const t of xs)sessionStorage.setItem(`tcc-v9-country:${t.latitude.toFixed(3)},${t.longitude.toFixed(3)}`,t.country)},cases);
   const r=await page.goto(url,{waitUntil:'domcontentloaded',timeout:45000});assert.equal(r.status(),200);
   await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready||window.__TCC_V9_SHELL__?.error,null,{timeout:120000});
   await page.evaluate(()=>{
    if(window.__TCC_V9_SHELL__?.error)throw Error(window.__TCC_V9_SHELL__.error);
    document.querySelector('nav button[data-tab="compare"]')?.click();
    document.getElementById('compare')?.classList.add('active');
    document.querySelectorAll('details.v9-filter-group').forEach(g=>{g.open=true})
   });
   for(const t of cases){
    await page.locator('#simOrigin').fill(`${t.latitude}, ${t.longitude}`);
    await page.locator('#simMaxDistance').fill(t.id==='Lidl Plus'?'8':'2');
    await page.locator('#simNow').fill('20');
    await page.locator('#simTarget').fill('80');
    await page.evaluate(x=>{
     window.__TCC_CPO_PROOF__=null;
     const compact=id=>String(id??'').toUpperCase().replace(/[^A-Z0-9]/g,'');
     const price=o=>o?.pricing?.rules?.[0]?.pricePerKwh??o?.pricing?.componentGroups?.[0]?.rules?.[0]?.pricePerKwh;
     window.compare().then(area=>{
       const stations=(area?.stations||[]).filter(s=>s.countryCode===x.country);
       const matches=[];const diagnostics=[];
       for(const s of stations){
         if(x.stationId&&!(String(s.sourceStationId)===String(x.stationId)||String(s.id).includes(String(x.stationId))))continue;
         if(x.id==='Zephyre direct'||x.id==='Ze-Watt direct')diagnostics.push({station:s.sourceStationId??s.id,name:s.name,evse:s.evses?.map(e=>[e.id,e.sourceEvseId,e.status]),offers:s.offers?.filter(o=>/zephyre|ze-watt/i.test(o.provider??'')).map(o=>[o.id,o.provider,o.evseIds,o.pricing])});
         for(const o of s.offers||[]){
           const rate=price(o);if(!Number.isFinite(rate))continue;
           if(x.id.startsWith('Atlante')){
             if(!/^atlante direct$/i.test(o.provider??'')||!([o.metadata?.sourceEvseId,...(o.evseIds||[])].some(id=>compact(id)===compact(x.evse))))continue;
           }else if(x.id==='Zephyre direct'||x.id==='Ze-Watt direct'){
             if(o.provider!==x.id||!([o.metadata?.sourceEvseId,...(o.evseIds||[])].some(id=>compact(id)===compact(x.evse))))continue;
           }else if(x.id==='Bélib'){
             if(!/^belib-visitor-flex/.test(String(o.id)))continue;
           }else if(!/^Lidl Plus$/i.test(o.provider??'')||!String(o.id).includes('lidl-plus-ac'))continue;
           matches.push({stationId:s.sourceStationId??s.id,name:s.name,offerId:o.id,provider:o.provider,pricePerKwh:rate,evse:o.metadata?.sourceEvseId??o.evseIds?.[0],components:o.pricing.type,pricing:o.pricing,timeBlock:o.pricing.rules?.[0]?.connectedTimeBlockEur,blockMinutes:o.pricing.rules?.[0]?.connectedTimeBlockMinutes});
         }
       }
       window.__TCC_CPO_PROOF__={country:area?.query?.countryCode,stations:stations.length,cards:document.querySelectorAll('#results .v9-result-card').length,match:matches[0]??null,diagnostics};
     }).catch(e=>{window.__TCC_CPO_PROOF__={error:e.message}});
    },t);
    const observed=await page.waitForFunction(()=>window.__TCC_CPO_PROOF__,null,{timeout:120000}).then(x=>x.jsonValue());
    console.log(JSON.stringify({width,case:t.id,...observed}));
    assert.equal(observed.error,undefined);
    assert.equal(observed.country,t.country);
    assert.ok(observed.stations>0&&observed.cards>0,'no visible candidate stations');
    if(!observed.match&&(t.id==='Zephyre direct'||t.id==='Ze-Watt direct')){results.push({width,case:t.id,...observed});continue;}assert.ok(observed.match,'specific newly verified tariff not present in the actual served comparison');
    checkRate(observed.match.pricePerKwh,t.id==='Lidl Plus'?t.rates.AC:t.id==='Bélib'?t.grid.visitor.flex.eurPerKwh:t.pricePerKwhEur);
    if(t.id==='Bélib'){checkRate(observed.match.timeBlock,t.grid.visitor.flex.eurPer15MinConnected);assert.equal(observed.match.blockMinutes,15);}
    if(t.id==='Zephyre direct'||t.id==='Ze-Watt direct')assert.deepEqual(observed.match.pricing,t.pricing);
    results.push({width,case:t.id,...observed});
   }
   const actual=[...files].find(([,list])=>list.has('data-manifest.json')&&list.has('runtime/data/v9/source-registry.json'));
   assert.ok(actual,'no current immutable data manifest read in browser');
   const [rev,used]=actual;
   for(const t of cases)assert.ok(used.has(t.source),'browser did not load expected exact source '+t.source);
   const proof=await read(rev+'/snapshot-inputs/source-renewals.json');
   assert.equal(proof.sources.find(s=>s.id==='atlante-direct-france').served.artifactId,atlanteFR.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='italy-atlante-r8').served.artifactId,atlanteIT.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-canonical-direct-offers').componentReceipts['lidl-plus-fr'].artifactId,lidl.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-belib-offers').served.artifactId,belib.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-zephyre-offers').served.artifactId,zephyre.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-zewatt-offers').served.artifactId,zewatt.artifactId);
   console.log(JSON.stringify({width,revision:rev,selectedSources:cases.map(x=>x.source),complete:true}));
  }finally{await context.close()}
 }
 console.log(JSON.stringify({result:results}));
}finally{await browser.close()}
