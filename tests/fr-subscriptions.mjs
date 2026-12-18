import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import zlib from 'node:zlib';
const report=[];
const review=JSON.parse(zlib.gunzipSync(fs.readFileSync('candidate/snapshot-inputs/FR/irve-source-review.json.gz')));
const moves=Object.values(review.platforms).flatMap(p=>p.verifiedRenumberings.map(r=>r.offerId));
const browser=await chromium.launch({channel:'chrome',args:['--no-sandbox']});
const places=[
 ['FR',48.864,2.34],['NL',52.3676,4.9041],['BE',50.8503,4.3517],['DE',52.52,13.405],
 ['ES',40.4168,-3.7038],['IT',41.9028,12.4964],['CH',47.3769,8.5417],['GB',51.5072,-.1276],['MA',33.5731,-7.5898],
 ['FR-Serris',48.8371,2.80079],['FR-Leclerc',49.726,.366],['FR-M2108',49.4944,.1079],['FR-Honfleur',49.4197,.2324]];
async function run(site,width){
 const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390,serviceWorkers:'block'});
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
  for(const [k,v] of Object.entries({simOrigin:lat+', '+lon,simMaxDistance:'5',simNow:'20',simTarget:'80'}))await page.locator('#'+k).fill(v);
  await page.getByRole('button',{name:'Simuler',exact:true}).click();
  await page.waitForFunction(()=>window.resultArea?.stations);
  const proof=await page.evaluate(()=>{
    const a=window.resultArea;
    const stations=a.stations.filter(s=>s.countryCode===a.query.countryCode);
    const quotes=stations.flatMap(s=>{
      const e=a.sessionEvaluations?.[s.id];
      return [e?.best,...(e?.alternatives||[])].filter(q=>q?.result?.complete&&Number.isFinite(q.total)).map(q=>[s.id,q.kind==='emsp'?q.provider:q.kind,q.offerId,q.evseId,q.connectorId,q.total]);
    });
    return {country:a.query.countryCode,ids:stations.map(s=>s.id).sort(),quotes,
      plans:[...document.querySelectorAll('#v9SubscriptionChoices input')].map(i=>i.value),
      cards:document.querySelectorAll('#results .v9-result-card').length,ranking:document.querySelector('#simRanking').value,overflow:document.documentElement.scrollWidth>innerWidth};
  });
  console.log(site,width,city,proof.ids.length,proof.quotes.length,proof.cards);
  assert.ok(proof.country===city.slice(0,2)&&proof.ids.length&&proof.cards&&!proof.overflow&&proof.ranking==='costPerKm');
  for(const id of proof.plans){
    async function select(active){
      await page.evaluate(()=>{window.resultArea=null;document.querySelectorAll('details.v9-subscription-list').forEach(d=>d.open=true)});
      if(active)await page.locator('#v9SubscriptionChoices input').nth(proof.plans.indexOf(id)).check();
      else await page.locator('.v9-sub-none').click();
      await page.waitForFunction(expected=>window.resultArea?.selectedSubscriptions?.join('|')===expected,active?id:'');
    }
    await select(true);
    const result=await page.evaluate(id=>{
      const a=window.resultArea;
      const quotes=a.stations.flatMap(s=>{
        const e=a.sessionEvaluations[s.id];
        return [e?.best,...(e?.alternatives||[])].filter(q=>q?.result?.complete&&Number.isFinite(q.total)).map(q=>[s.id,q.kind==='emsp'?q.provider:q.kind,q.offerId,q.evseId,q.connectorId,q.total,q.subscriptionId||'']);
      });
      const label={'electra-plus-essential':'Electra+ Essentiel','electra-plus-smart':'Electra+ Smart'}[id];
      const rendered=label?[...document.querySelectorAll('#results [data-v9-lane-label][data-v9-tariff-state="priced"]')].filter(e=>e.dataset.v9LaneLabel===label).length:null;
      return {rendered,active:quotes.filter(q=>q[6]===id),other:quotes.filter(q=>q[6]&&q[6]!==id).length,
        belib:quotes.filter(q=>!q[6]&&/belib/i.test(q[2])).length,publicRows:quotes.filter(q=>!q[6]).map(q=>q.slice(0,6))};
    },id);
    console.log('PLAN',site,width,city,id,result.active.length,result.belib,result.other,result.rendered);
    assert.equal(result.other,0);
    if(city==='FR')assert.ok(result.belib);
    data[city+' '+id]=result;
    await select(false);
  }
 }
 await page.close();
 return data;
}
function diff(a,b){const counts=new Map();for(const q of b)counts.set(JSON.stringify(q),(counts.get(JSON.stringify(q))||0)+1);
return a.filter(q=>{const k=JSON.stringify(q);if(!counts.get(k))return true;counts.set(k,counts.get(k)-1);return false})}
function stats(items){const out={};for(const [,name] of items)out[name]=(out[name]||0)+1;return out}

try{
 for(const width of [1280,390]){
  const [before,after]=await Promise.all(['baseline','candidate'].map(site=>run(site,width)));
  assert.deepEqual(Object.keys(before),Object.keys(after));
  assert.ok(Object.keys(after).length>=9);
  for(const [key,a] of Object.entries(before)){
   const b=after[key];
   const removed=diff(a.publicRows,b.publicRows);
   assert.ok(removed.every(q=>q[1]==='Electroverse'&&q[5]===0));
   assert.equal(a.rendered,b.rendered);
   assert.deepEqual(a.active.map(q=>JSON.stringify(q)).sort(),b.active.map(q=>JSON.stringify(q)).sort());
   report.push({width,key,priced:b.active.length,rendered:b.rendered,publicBelib:b.belib,excludedZeros:removed.length,public:stats(b.publicRows)});
   fs.writeFileSync('proof/plans.json',JSON.stringify(report,null,2));
   console.log('MATRIX',JSON.stringify(report.at(-1)));
  }
 }
}finally{await browser.close()}
