// No-publication browser recipe for the exact shared candidate (final embedded data).
import { chromium } from 'playwright';
import assert from 'node:assert/strict';
import siteFs from 'node:fs';

const root=process.env.TCC_LOCAL_ROOT || 'http://127.0.0.1:8791/';
assert.ok(root.startsWith('http://127.0.0.1:'));
const evidence=process.env.TCC_BORDER_PROOF || 'border-shared-proof.json';
const cities=[
 {name:'Irun',code:'ES',lat:43.339,lon:-1.789,radius:10,countries:['ES','FR']},
 {name:'Hendaye',code:'FR',lat:43.358,lon:-1.774,radius:10,countries:['ES','FR']},
 {name:'Paris',code:'FR',lat:48.864,lon:2.34,radius:5,countries:['FR']},
 {name:'Geneve',code:'CH',lat:46.2,lon:6.14,radius:10,countries:['CH','FR']}
];
const instant=new Date();
const browser=await chromium.launch({channel:'chrome',args:['--no-sandbox']});
async function run(path,width) {
 const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390,serviceWorkers:'block'});
 await page.clock.setFixedTime(instant);
 await page.route('**/*',route=>route.request().url().startsWith(root)?route.continue():route.abort());
 await page.addInitScript(cities=>{
  for(const {code,lat,lon} of cities)sessionStorage.setItem('tcc-v9-country:'+lat.toFixed(3)+','+lon.toFixed(3),code);
 },cities);
 const steps={};
 try {
  await page.goto(root+path+'/v9-production-shell/',{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready,null,{timeout:30000});
  await page.locator('nav button[data-tab="compare"]').click();
  await page.evaluate(()=>{const run=window.compare;window.compare=async(...args)=>window.resultArea=await run(...args)});
  for(const {name,code,lat,lon,radius} of cities) {
   await page.evaluate(()=>{window.resultArea=null;document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true)});
   for(const [k,v] of Object.entries({simOrigin:lat+', '+lon,simMaxDistance:String(radius),simNow:'20',simTarget:'80'}))await page.locator('#'+k).fill(v);
   await page.getByRole('button',{name:'Simuler',exact:true}).click();
   await page.waitForFunction(()=>window.resultArea?.stations,null,{timeout:60000});
   const proof=await page.evaluate(async name=>{
    const a=window.resultArea,pages=[a];
    if(name==='Geneve')for(let i=1;i*160<a.mapRankingRows.length;i++)pages.push(await a.navigateToPage(i,20));
    const stations=pages.flatMap(p=>p.stations);
    const quotes=stations.flatMap(s=>{
     const e=pages.find(p=>p.sessionEvaluations?.[s.id])?.sessionEvaluations[s.id];
     return [e?.best,...(e?.alternatives||[])].filter(q=>q?.result?.complete&&Number.isFinite(q.total)).map(q=>[
      s.id,s.countryCode,q.kind,q.provider,q.offerId,q.evseId,q.connectorId,q.total,q.currency,q.targetCurrency
     ]);
    });
    return {map:[...new Set(a.mapStations.map(s=>s.countryCode))].sort(),
      countries:[...new Set(stations.map(s=>s.countryCode))].sort(),
      country:a.query.countryCode,queried:a.query.countryCodes,
      stations:stations.map(s=>[s.id,s.countryCode,s.status?.state||'unknown']).sort(),
      plans:[...document.querySelectorAll('#v9SubscriptionChoices input')].map(i=>i.value),
      quotes,ranking:document.querySelector('#simRanking').value,cards:document.querySelectorAll('#results .v9-result-card').length,
      overflow:document.documentElement.scrollWidth>innerWidth};
   },name);
   assert.equal(proof.country,code);
   assert.equal(proof.ranking,'costPerKm');
   assert.ok(proof.cards>0&&!proof.overflow);
   steps[name]=proof;
  }
 } finally {await page.close();}
 return steps;
}
const results=[];
try {
 for(const width of [1280,390]) {
  const [before,after]=await Promise.all([run('before',width),run('candidate',width)]);
  for(const {name,code,countries} of cities) {
   const a=before[name],b=after[name];
   // The old Tesla catalogue may already surface foreign Superchargers in Geneva.
   if(name==='Geneve')assert.ok(a.countries.includes(code)&&a.countries.every(c=>countries.includes(c)));
   else assert.deepEqual(a.countries,[code],name+' baseline country');
   assert.deepEqual(b.countries,countries,name+' candidate country');
   assert.deepEqual(b.map,countries,name+' map countries');
   const newRows=new Map(b.stations.map(row=>[row[0],row]));
   assert.equal(newRows.size,b.stations.length,name+' duplicate ids');
   // The ranked first page can gain cross-border rows. Compare exact state of
   // every surviving station and retain exact old quotes wherever still visible.
   for(const row of a.stations)if(newRows.has(row[0]))assert.deepEqual(newRows.get(row[0]),row,name+' changed native status');
   const currentQuotes=new Set(b.quotes.map(q=>JSON.stringify(q)));
   for(const q of a.quotes)if(newRows.has(q[0]))assert.ok(currentQuotes.has(JSON.stringify(q)),name+' changed native tariff');
   if(name==='Paris'){
    assert.deepEqual(a.stations,b.stations);assert.deepEqual(a.quotes,b.quotes);assert.deepEqual(a.plans,b.plans); 
   }
   if(name==='Geneve'){
    assert.deepEqual([...new Set(b.quotes.map(q=>q[8]))].sort(),['CHF','EUR']);
    assert.ok(b.quotes.every(q=>q[9]==='CHF'));
   }
   if(name==='Irun'||name==='Hendaye'){
    assert.deepEqual([...new Set(b.quotes.map(q=>q[1]))].sort(),countries,name+' live-priced sides');
    assert.ok(b.quotes.every(q=>q[8]==='EUR'&&q[9]==='EUR'));
   }
   const count=Object.fromEntries(countries.map(country=>[country,b.quotes.filter(q=>q[1]===country).length]));
   results.push({name,width,before:a.stations.length,after:b.stations.length,countries:b.countries,quotesByCountry:count,nativeCurrencies:[...new Set(b.quotes.map(q=>q[8]))].sort()});
  }
 }
 siteFs.writeFileSync(evidence,JSON.stringify({instant:instant.toISOString(),results},null,2));
 console.log(JSON.stringify(results));
} finally {await browser.close();}
