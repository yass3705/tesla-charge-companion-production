import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import zlib from 'node:zlib';
const review=JSON.parse(zlib.gunzipSync(fs.readFileSync('candidate/snapshot-inputs/FR/irve-source-review.json.gz')));
const moves=Object.values(review.platforms).flatMap(p=>p.verifiedRenumberings.map(r=>r.offerId));
const browser=await chromium.launch({channel:'chrome',args:['--no-sandbox']});
const places=[["ES-Irun",43.339,-1.789],["FR-Hendaye",43.358,-1.774],["CH-Geneve",46.2,6.14],
 ['FR',48.864,2.34],['NL',52.3676,4.9041],['BE',50.8503,4.3517],['DE',52.52,13.405],
 ['ES',40.4168,-3.7038],['IT',41.9028,12.4964],['CH',47.3769,8.5417],['GB',51.5072,-.1276],['MA',33.5731,-7.5898],
 ['FR-Leclerc',49.726,.366],['FR-M2108',49.4944,.1079],['FR-Honfleur',49.4197,.2324]];
const matrix=[];
const simulatedAt=new Date();
async function run(site,width,binding,cities){
 const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390,serviceWorkers:'block'});
 await page.clock.setFixedTime(simulatedAt);
 const raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
 const pointer=JSON.parse(fs.readFileSync('proof/bindings.json'))[binding].pointer;
 const file=binding==='baseline'?'proof/public.json':'proof/isolated.json';
 const files=JSON.parse(fs.readFileSync(file)).files;
 const fetched=new Set();
 // Stream immutable files via localhost. The 86 MB Italian JSON exceeds
 // Chrome DevTools message limits when base64-encoded by route.fulfill.
 const mirror='http://127.0.0.1:8791/live/';
 await page.addInitScript(({prefix,mirror})=>{
  const network=window.fetch.bind(window);
  window.fetch=(input,opts)=>{
   if(typeof input==='string'&&input.startsWith(prefix)&&input!==prefix+'data-manifest.json'){
    return network(mirror+input.slice(prefix.length),opts);
   }
   return network(input,opts);
  };
 },{prefix:raw+pointer.revision+'/',mirror});
 let selected=false;
 await page.route('**/*',route=>{
  const url=route.request().url();
  if(url.startsWith('http://127.0.0.1:8791/'+site+'/'))return route.continue();
  if(url.startsWith(mirror)){
   const key=url.slice(mirror.length);
   if(!Object.hasOwn(files,key))return route.abort();
   fetched.add(key);
   return route.continue();
  }
  const send=body=>route.fulfill({body,headers:{'access-control-allow-origin':'*','content-type':'application/json'}});
  if(url===raw+'v9-public-data/current.json')return send(JSON.stringify(pointer));
  if(!url.startsWith(raw+pointer.revision+'/'))return route.abort();
  const key=url.slice((raw+pointer.revision+'/').length);
  if(key==='data-manifest.json'){selected=true;return send(fs.readFileSync(file))}
  return route.abort();
 });
 await page.addInitScript(places=>{for(const [code,lat,lon] of places)sessionStorage.setItem('tcc-v9-country:'+lat.toFixed(3)+','+lon.toFixed(3),code.slice(0,2))},places);
 page.on('pageerror',e=>console.log('PAGE',e.message.slice(0,160)));
 await page.goto('http://127.0.0.1:8791/'+site+'/v9-production-shell/',{waitUntil:'domcontentloaded'});
 await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready,null,{timeout:30000});
 await page.locator('nav button[data-tab="compare"]').click();
 await page.evaluate(()=>{const run=window.compare;window.compare=async(...args)=>window.resultArea=await run(...args)});
 const data={};
 for(const [city,lat,lon] of cities){
  await page.evaluate(()=>{window.resultArea=null;document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true)});
  for(const [k,v] of Object.entries({simOrigin:lat+', '+lon,simMaxDistance:city.includes("-")&&!city.startsWith("FR-L")&&!city.startsWith("FR-M")&&!city.startsWith("FR-Hon")?"10":"5",simNow:'20',simTarget:'80'}))await page.locator('#'+k).fill(v);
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
 if(site==='candidate'&&data['ES-Irun']){
  for(const kind of ['Ac','Dc']){
   await page.evaluate(kind=>{
    window.resultArea=null;
    document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true);
    for(const k of ['Ac','Dc'])document.querySelector('#simPower'+k).checked=k===kind;
   },kind);
   await page.locator('#simOrigin').fill('43.339, -1.789');
   await page.locator('#simMaxDistance').fill('10');
   await page.getByRole('button',{name:'Simuler',exact:true}).click();
   await page.waitForFunction(()=>window.resultArea?.stations);
   const check=await page.evaluate(()=>[window.resultArea.query.filters.connectorKinds,window.resultArea.stations.length]);
   console.log('POWER',width,kind,check);
   assert.deepEqual(check[0],[kind.toUpperCase()]);
   assert.ok(check[1]>0&&check[1]<data['ES-Irun'].ids.length);
  }
 }
 if(site==='candidate'&&data['ES-Irun']){
  const id=await page.evaluate(()=>{
   const id=window.TCCV9DataEngine.operatorId(window.resultArea.stations[0].physicalOperator);
   window.resultArea=null;
   document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true);
   document.querySelector('#simPowerDc').checked=false;
   return id;
  });
  await page.locator('#simOperatorFilter').selectOption(id,{force:true});
  await page.getByRole('button',{name:'Simuler',exact:true}).click();
  await page.waitForFunction(()=>window.resultArea?.stations);
  const operators=await page.evaluate(()=>window.resultArea.stations.map(st=>window.TCCV9DataEngine.operatorId(st.physicalOperator)));
  console.log('NETWORK',width,id,operators.length);
  assert.deepEqual([...new Set(operators)],[id]);
 }
 assert.ok(selected);
 const remote=site===binding;
 assert.equal(fetched.has('runtime/data/v9/source-registry.json'),remote);
 assert.equal(fetched.has('runtime/data/v9/vehicle-profiles.json'),remote);
 if(!remote)assert.equal(fetched.size,0);
 const embedded=await page.evaluate(()=>document.body.textContent.includes('données embarquées dans le site'));
 assert.equal(embedded,!remote);
 matrix.push({width,site,binding,remote,embedded,fetched:fetched.size,places:Object.keys(data)});
 fs.writeFileSync('proof/matrix.json',JSON.stringify(matrix,null,2));
 console.log('MATRIX',width,site,binding,remote?'remote':'fallback',fetched.size);
 await page.close();
 return data;
}
const report=[];
function diff(a,b){const counts=new Map();for(const q of b)counts.set(JSON.stringify(q),(counts.get(JSON.stringify(q))||0)+1);
return a.filter(q=>{const k=JSON.stringify(q);if(!counts.get(k))return true;counts.set(k,counts.get(k)-1);return false})}
function stats(items){const out={};for(const [,name] of items)out[name]=(out[name]||0)+1;return out}
try{
 for(const width of [1280,390]){
  const results={};
  for(const binding of ['baseline','candidate']){
   const pair=await Promise.all(['baseline','candidate'].map(async site=>{
    const data={};
    for(let i=0;i<places.length;i+=5){
     Object.assign(data,await run(site,width,binding,places.slice(i,i+5)));
    }
    assert.equal(Object.keys(data).length,places.length);
    return data;
   }));
   results[binding]=pair;
  }
  for(let i=0;i<2;i++)for(const [city,a] of Object.entries(results.baseline[i])){
   const other=results.candidate[i][city];
   for(const k of Object.keys(a)){
    if(JSON.stringify(a[k])===JSON.stringify(other[k]))continue;
    if(Array.isArray(a[k]))console.log('MISMATCH',city,k,diff(a[k],other[k]).slice(0,2),diff(other[k],a[k]).slice(0,2));
    else console.log('MISMATCH',city,k,a[k],other[k]);
   }
   assert.deepEqual(a,other,'fallback differs '+city);
  }
  const [before,after]=results.candidate;
  for(const [city,a] of Object.entries(before)){
   const b=after[city],losses=diff(a.quotes,b.quotes);
   report.push({city,width,pages:b.pages,map:b.map,countries:b.countries,stations:b.ids.length,before:stats(a.quotes),after:stats(b.quotes),plans:b.plans,losses:stats(losses)});
   fs.writeFileSync('proof/comparison.json',JSON.stringify(report,null,2));
   console.log('DIFF',JSON.stringify(report.at(-1)));
   if(city==='CH-Geneve'){
     assert.deepEqual([...new Set(b.quotes.map(q=>q[6]))].sort(),['CHF','EUR']);
     assert.ok(b.quotes.every(q=>q[7]==='CHF'));
   }
   assert.equal(new Set(b.ids).size,b.ids.length);
   if(['ES-Irun','FR-Hendaye','CH-Geneve'].includes(city))assert.deepEqual(b.countries,city==='CH-Geneve'?['CH','FR']:['ES','FR']);
   else {assert.deepEqual(a.ids,b.ids);assert.deepEqual(a.plans,b.plans);assert.deepEqual(a.quotes,b.quotes)}
   if(['ES-Irun','FR-Hendaye','CH-Geneve'].includes(city)){
     assert.deepEqual(b.map,b.countries);
     assert.equal(losses.length,0);
   }
   if(city==='FR-Leclerc')assert.equal(new Set(b.quotes.filter(q=>moves.includes(q[2])).map(q=>q[2])).size,52);
  }
 }
}finally{await browser.close()}
