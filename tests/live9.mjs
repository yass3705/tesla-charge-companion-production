import {chromium} from 'playwright';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const site='https://yass3705.github.io/tesla-charge-companion-production/';
const raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const rev='d83df8eafea383366da0c35a7eb159f551be1a99';
const root=raw+rev+'/';
const browser=await chromium.launch({channel:'chrome',args:['--no-sandbox']});
const page=await browser.newPage({serviceWorkers:'block'});
const watched=['data/exchange_rates.json','runtime/data/v9/france-irve-dynamic-status.json.gz',
'runtime/data/v9/france-ionity-offers.json','snapshot-inputs/FR/direct/ionity_exact_france.json',
'snapshot-inputs/UK/sources/uk_source_ev_pcpr_v9.json.gz','snapshot-inputs/UK/sources/uk_eco_movement_pcpr_v9.json.gz',
'runtime/data/v9/source-registry.json','runtime/data/v9/france-static/manifest.json'];
const seen=new Map(),tasks=[],evicted=new Set();
await page.addInitScript(()=>{
 window.observedDigests=[];
 const digest=crypto.subtle.digest.bind(crypto.subtle);
 crypto.subtle.digest=async(...args)=>{
  const d=await digest(...args);
  window.observedDigests.push([...new Uint8Array(d)].map(n=>n.toString(16).padStart(2,'0')).join(''));
  return d;
 };
});
const hash=b=>createHash('sha256').update(b).digest('hex');
try{
 await page.route('**/*',r=>[site,raw].some(p=>r.request().url().startsWith(p))?r.continue():r.abort());
 page.on('response',res=>{
  const url=res.url().split('?')[0];
  if(!res.ok()||!(url===raw+'v9-public-data/current.json'||url===root+'data-manifest.json'||url.startsWith(root)))return;
  tasks.push(res.body().then(b=>{seen.set(url,b);console.log('READ',new Date().toISOString(),url.slice(raw.length),hash(b))}).catch(()=>evicted.add(url)));
 });
 page.on('pageerror',e=>console.log('PAGE',e.message.slice(0,180)));
 page.on('requestfailed',r=>{if(r.url().startsWith(raw))console.log('FAILED',r.url().split('?')[0],r.failure())});
 page.on('response',r=>{if(!r.ok()&&r.url().startsWith(raw))console.log('HTTP',r.status(),r.url().split('?')[0])});
 const places=[['FR',48.864,2.34],['GB',51.5072,-.1276],['NL',52.3676,4.9041],['BE',50.8503,4.3517],['DE',52.52,13.405],['ES',40.4168,-3.7038],['IT',41.9028,12.4964],['CH',47.3769,8.5417],['MA',33.5731,-7.5898]];
 const results=[];
 await page.addInitScript(places=>{for(const [code,lat,lon] of places)sessionStorage.setItem('tcc-v9-country:'+lat.toFixed(3)+','+lon.toFixed(3),code)},places);
 await page.goto(site+'v9-production-shell/',{waitUntil:'domcontentloaded'});
 await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready);
 await page.locator('nav button[data-tab="compare"]').click();
 await page.evaluate(()=>{const run=window.compare;window.compare=async(...args)=>window.resultArea=await run(...args)});
 for(const [city,lat,lon] of places){
  await page.evaluate(()=>{window.resultArea=null;document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true)});
  for(const [k,v] of Object.entries({simOrigin:lat+', '+lon,simMaxDistance:'5',simNow:'20',simTarget:'80'}))await page.locator('#'+k).fill(v);
  await page.getByRole('button',{name:'Simuler',exact:true}).click();
  try{await page.waitForFunction(()=>window.resultArea?.stations,null,{timeout:90000})}
  catch{console.log('NO RESULT',city,(await page.locator('body').innerText()).slice(-450));continue}
  const counts=await page.evaluate(()=>{
    const a=window.resultArea;
    const offers=a.stations.flatMap(s=>s.offers||[]);
    return [a.query.countryCode,a.stations.length,offers.length, Object.values(a.sessionEvaluations||{}).filter(e=>e.best).length];
  });
  console.log('RESULT',city,counts);results.push(counts);
  assert.equal(counts[0],city);assert.ok(counts[1]>0);
 }
 await Promise.all(tasks);
 const pointer=JSON.parse(seen.get(raw+'v9-public-data/current.json'));
 assert.equal(pointer.revision,rev);
 const body=seen.get(root+'data-manifest.json');
 assert.equal(hash(body),pointer.manifestSha256);
 const m=JSON.parse(body);
 for(const k of watched){
  if(seen.has(root+k))assert.equal(hash(seen.get(root+k)),m.files[k]);
  else console.log('NOT OBSERVED',k,m.files[k]);
 }
 const files={};
 for(const [url,b] of seen)if(url.startsWith(root)&&!url.endsWith('data-manifest.json')){
  const path=url.slice(root.length);
  assert.equal(hash(b),m.files[path],path);files[path]=hash(b)
 }
 const hashes=await page.evaluate(()=>window.observedDigests);
 for(const url of evicted){
  const k=url.slice(root.length);
  assert.ok(hashes.includes(m.files[k]),k);
  files[k]=m.files[k];console.log('ENGINE HASH',k,m.files[k]);
 }
 console.log('VERIFIED',Object.keys(files).length,m.reveOverlay);
 (await import('node:fs')).writeFileSync('reads.json',JSON.stringify({pointer,files,results},null,2));
 assert.equal(results.length,9);
 assert.ok(seen.has(root+'runtime/data/v9/source-registry.json'));
 assert.ok(seen.has(root+watched[1])&&seen.has(root+watched[4]));
}finally{await browser.close()}
