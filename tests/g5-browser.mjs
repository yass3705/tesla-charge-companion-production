import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import zlib from 'node:zlib';
const review=JSON.parse(zlib.gunzipSync(fs.readFileSync('candidate/snapshot-inputs/FR/irve-source-review.json.gz')));
const moves=Object.values(review.platforms).flatMap(p=>p.verifiedRenumberings.map(r=>r.offerId));
const browser=await chromium.launch({channel:'chrome',args:['--no-sandbox']});
const fixed=new Date();
const scope=JSON.parse(fs.readFileSync('scripts/g5-fr-19.json')).electroverse.moves;
const targets=new Set(scope.map(r=>r[3]));
const rows=JSON.parse(zlib.gunzipSync(fs.readFileSync('live/runtime/data/v9/france-static/all.json.gz')));
const places=rows.filter(r=>targets.has(r[0])).map(r=>[r[0],r[3],r[4]]);
places.push(['FR-Leclerc',49.726,.366],['FR-BUMP',48.801,2.01083],['FR-Carrefour',49.75425,.37232]);
async function run(site,width){
 const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390,serviceWorkers:'block'});
 await page.clock.setFixedTime(fixed);
 await page.route('**/*',route=>route.request().url().startsWith('http://127.0.0.1:8791/'+site+'/')?route.continue():route.abort());
 await page.addInitScript(places=>{for(const [code,lat,lon] of places)sessionStorage.setItem('tcc-v9-country:'+lat.toFixed(3)+','+lon.toFixed(3),code.slice(0,2))},places);
 page.on('pageerror',e=>console.log('PAGE',e.message.slice(0,160)));
 await page.goto('http://127.0.0.1:8791/'+site+'/v9-production-shell/',{waitUntil:'domcontentloaded'});
 await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready,null,{timeout:30000});
 await page.locator('nav button[data-tab="compare"]').click();
 await page.evaluate(()=>{const run=window.compare;window.compare=async(...args)=>window.resultArea=await run(...args)});
 const data={};
 for(const [city,lat,lon] of places){
  await page.evaluate(()=>{window.resultArea=null;document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true)});
  for(const [k,v] of Object.entries({simOrigin:lat+', '+lon,simMaxDistance:'1',simNow:'20',simTarget:'80'}))await page.locator('#'+k).fill(v);
  await page.getByRole('button',{name:'Simuler',exact:true}).click();
  await page.waitForFunction(()=>window.resultArea?.stations);
  const proof=await page.evaluate(async city=>{
    const a=window.resultArea;
    const pages=[a];
    if(city==='CH-Geneve'){
      for(let i=1;i*160<a.mapRankingRows.length;i++)pages.push(await a.navigateToPage(i,20));
    }
    const stations=pages.flatMap(p=>p.stations);
    const quotes=stations.flatMap(s=>{
      const e=pages.find(p=>p.sessionEvaluations?.[s.id])?.sessionEvaluations[s.id];
      return [e?.best,...(e?.alternatives||[])].filter(q=>q?.result?.complete&&Number.isFinite(q.total)).map(q=>[s.id,q.kind==='emsp'?q.provider:q.kind,q.offerId,q.evseId,q.connectorId,q.total,q.currency,q.targetCurrency]);
    });
    return {pages:pages.length,map:[...new Set(a.mapStations.map(s=>s.countryCode))].sort(),countries:[...new Set(stations.map(s=>s.countryCode))].sort(),country:a.query.countryCode,ids:stations.map(s=>s.id).sort(),quotes,
      plans:[...document.querySelectorAll('#v9SubscriptionChoices input')].map(i=>i.value),
      cards:document.querySelectorAll('#results .v9-result-card').length,ranking:document.querySelector('#simRanking').value,overflow:document.documentElement.scrollWidth>innerWidth};
  },city);
  console.log(site,width,city,proof.countries,proof.ids.length,proof.quotes.length,proof.cards);
  assert.ok(proof.country===city.slice(0,2)&&proof.ids.length&&proof.cards&&!proof.overflow&&proof.ranking==='costPerKm');
  data[city]=proof;
 }

 await page.close();
 return data;
}
try{
 for(const width of [1280,390]){
  const [before,after]=await Promise.all(['baseline','candidate'].map(site=>run(site,width)));
  const priced=new Set(),allowed=new Set(scope.map(m=>m[1]));
  for(const [city,b] of Object.entries(after)){
   const a=before[city];
   const remaining=b.quotes.map(q=>JSON.stringify(q));
   for(const q of a.quotes){
    const idx=remaining.indexOf(JSON.stringify(q));
    assert.ok(idx>=0,'lost '+city+' '+q[2]);remaining.splice(idx,1);
   }
   for(const line of remaining){
    const q=JSON.parse(line);
    assert.ok(allowed.has(q[2])&&q[1]==='Electroverse'&&q[5]>0,city+' '+q[2]);
    priced.add(q[2]);
   }
   if(city==='FR-Leclerc')assert.equal(new Set(b.quotes.filter(q=>moves.includes(q[2])).map(q=>q[2])).size,52);
  }
  console.log('BROWSER',width,targets.size,priced.size,allowed.size);
  assert.equal(priced.size,allowed.size);
 }
}finally{await browser.close()}
