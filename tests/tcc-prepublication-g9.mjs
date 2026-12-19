import {chromium} from 'playwright';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import zlib from 'node:zlib';
const report=[];
const root='http://127.0.0.1:8791/';
const bundle='dist/v9-public-qualification/';
const proofs='prepublication/browser-g9/';
fs.mkdirSync(proofs,{recursive:true});
const leclerc=JSON.parse(fs.readFileSync('prepublication/france-published-renumberings.json'));
const simulatedAt=new Date();
const browser=await chromium.launch({channel:'chrome',args:['--no-sandbox']});
const places=[
 ['FR',48.864,2.34],['NL',52.3676,4.9041],['BE',50.8503,4.3517],['DE',52.52,13.405],
 ['ES',40.4168,-3.7038],['IT',41.9028,12.4964],['CH',47.3769,8.5417],['GB',51.5072,-.1276],['MA',33.5731,-7.5898],
 ['FR-Serris',48.8371,2.80079],['FR-Leclerc',49.726,.366],['FR-M2108',49.4944,.1079],['FR-Honfleur',49.4197,.2324],['FR-Venissieux',45.705,4.89],['FR-Fenestrelay',47.09,2.45],['FR-Chooz',50.103,4.806],['IT-AC',41.9028,12.4964]];
async function run(site,width){
 const page=await browser.newPage({viewport:{width,height:900},hasTouch:width===390,serviceWorkers:'block'});
 await page.clock.setFixedTime(simulatedAt);
 const raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
 const pointer=JSON.parse(fs.readFileSync('prepublication/browser-pointer.json'));
 const file=bundle+'data-manifest.json';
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
 for(const [city,lat,lon] of places){
  await page.evaluate(()=>{window.resultArea=null;document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true)});
  for(const [k,v] of Object.entries({simOrigin:lat+', '+lon,simMaxDistance:'5',simNow:'20',simTarget:'80'}))await page.locator('#'+k).fill(v);
  if(city==='IT-AC'){
   await page.locator('#simPowerAc').check();
   await page.locator('#simPowerDc').uncheck();
   await page.evaluate(()=>window.resultArea=null);
  }
  await page.getByRole('button',{name:'Simuler',exact:true}).click();
  await page.waitForFunction(()=>window.resultArea?.stations);
  const proof=await page.evaluate(()=>{
    const a=window.resultArea;
    const stations=a.stations.filter(s=>s.countryCode===a.query.countryCode);
    const quotes=stations.flatMap(s=>{
      const e=a.sessionEvaluations?.[s.id];
      return [e?.best,...(e?.alternatives||[])].filter(q=>q?.result?.complete&&Number.isFinite(q.total)).map(q=>[s.id,q.kind==='emsp'?q.provider:q.kind,q.offerId,q.evseId,q.connectorId,q.total]);
    });
    const eligible=Object.values(a.sessionEvaluations).flatMap(e=>[e.best,...e.alternatives]).filter(q=>q?.comparable);
    const fees=eligible.filter(q=>Object.entries(q.result.components||{}).some(([k,v])=>/fee|parking|idle|postCharge/i.test(k)&&(v?.costEur??v)>0)).length;
    const cards=[...document.querySelectorAll('#results .v9-result-card')];
    // Some national identifiers contain spaces. Never infer multiple sites
    // when the entire value is a known identifier.
    const known=new Set(a.stations.map(s=>s.id));
    const zones=cards.map(c=>{
      const raw=c.dataset.v9ZoneIds;
      if(known.has(raw))return [raw];
      const ids=raw.split(' ').filter(Boolean);
      if(!ids.length||ids.some(id=>!known.has(id)))throw Error('Unresolved zone '+raw);
      return ids;
    });
    const toggles=cards.filter(c=>c.querySelector('.v9-card-congestion')).length;
    const totals=[...document.querySelectorAll('#results [data-v9-included-total]')].map(n=>[Number(n.dataset.v9IncludedTotal),Number(n.dataset.v9ExcludedTotal)]);
    return {zones,toggles,totals,fees,country:a.query.countryCode,ids:stations.map(s=>s.id).sort(),quotes,
      plans:[...document.querySelectorAll('#v9SubscriptionChoices input')].map(i=>i.value),
      cards:document.querySelectorAll('#results .v9-result-card').length,ranking:document.querySelector('#simRanking').value,overflow:document.documentElement.scrollWidth>innerWidth};
  });
  console.log(site,width,city,proof.ids.length,proof.quotes.length,proof.cards);
  assert.ok(proof.country===city.slice(0,2)&&proof.ids.length&&(proof.cards||city==='FR-Chooz')&&!proof.overflow&&proof.ranking==='costPerKm');
  console.log('BASE',width,city,JSON.stringify({fees:proof.fees,unique:new Set(proof.ids).size,channels:stats(proof.quotes)}));
  assert.equal(new Set(proof.ids).size,proof.ids.length);
  if(city==='FR-Leclerc'){
    const ranked=new Set(proof.quotes.map(quote=>quote[2]));
    const retained=Object.fromEntries(Object.entries(leclerc).map(([k,ids])=>[k,ids.filter(id=>ranked.has(id)).length]));
    console.log('LECLERC_PUBLISHED_OFFER_PARITY',width,JSON.stringify(retained));
    assert.deepEqual(retained,{electra:26,electroverse:26});
  }
  const flat=proof.zones.flat();
  const duplicates=flat.length-new Set(flat).size;
  console.log('GROUPS',width,city,proof.cards,proof.zones.filter(a=>a.length>1).length,duplicates,proof.toggles,proof.totals.length);
  assert.equal(duplicates,0);
  if(city==='FR-Chooz'){
   const sites=JSON.parse(zlib.gunzipSync(fs.readFileSync(bundle+'runtime/data/v9/france-static/all.json.gz')));
   const park=new Map(sites.filter(s=>s[1].startsWith('CNPE CHOOZ')).map(s=>['FR:national:'+s[0],s[1]]));
   const seen=new Set();
   for(const group of proof.zones){
    const names=new Set(group.map(id=>park.get(id)).filter(Boolean));
    assert.ok(names.size<=1);
    if(names.size){assert.ok(group.every(id=>park.has(id)));seen.add([...names][0])}
   }
   console.log('CHOOZ',width,[...seen]);
  }
  assert.ok(proof.totals.every(([a,b])=>Number.isFinite(a)&&Number.isFinite(b)&&a>=b&&b>=0));
  if(proof.toggles){
   const toggle=page.locator('#results .v9-card-congestion:visible:not(:disabled)').first();
   if(await toggle.count()){
    const initial=await toggle.isChecked();
    await toggle.click();
    assert.notEqual(await toggle.isChecked(),initial);
    await toggle.click();
    assert.equal(await toggle.isChecked(),initial);
    console.log('FEE_ROUNDTRIP',width,city);
   }
  }
  report.push({width,city,proof});
  fs.writeFileSync(proofs+'base'+width+'.json',JSON.stringify(report));
  if(city==='IT-AC')assert.ok(proof.cards);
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
 assert.ok(selected&&fetched.has('runtime/data/v9/source-registry.json'));
 fs.writeFileSync(proofs+'plans'+width+'.json',JSON.stringify(data));
 await page.close();
 return data;
}

function stats(items){const out={};for(const [,name] of items)out[name]=(out[name]||0)+1;return out}
try{
 const [pc,mobile]=await Promise.all([1280,390].map(w=>run('candidate',w)));
 assert.deepEqual(pc,mobile);
 for(const a of report.filter(r=>r.width===1280)){
  const b=report.find(r=>r.width===390&&r.city===a.city);
  assert.deepEqual(a.proof.quotes,b.proof.quotes);
  assert.deepEqual(a.proof.zones,b.proof.zones);
 }
}finally{await browser.close()}
