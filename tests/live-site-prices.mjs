// What a visitor of the public page really gets: the data revision it loads and the prices shown around several cities.
import assert from 'node:assert/strict';
import { chromium } from 'playwright';
const url='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
// [country, city, latitude, longitude, stations of other networks with a price, at least]
const cities=[['DE','Stuttgart',48.7758,9.1829,5],['DE','Berlin',52.52,13.405,5],['DE','Munich',48.1372,11.5755,5],['DE','Hambourg',53.5511,9.9937,5],
  ['CH','Zurich',47.3769,8.5417,3],['FR','Lille',50.6292,3.0573,3],['FR','Montpellier',43.6108,3.8767,3]];
const current=async()=>(await(await fetch(raw+'v9-public-data/current.json',{cache:'no-store'})).json()).revision;
const allowed=new Set([await current()]);
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
const failed=[];
try{
  const page=await(await browser.newContext({viewport:{width:1280,height:900},serviceWorkers:'block',locale:'fr-FR'})).newPage();
  const revisions=new Set();
  page.on('response',r=>{const m=r.url().startsWith(raw)&&/^([a-f0-9]{40})\/data-manifest/u.exec(r.url().slice(raw.length));if(m)revisions.add(m[1]);});
  await page.route('https://router.project-osrm.org/**',route=>route.abort());
  await page.route('https://nominatim.openstreetmap.org/**',route=>route.abort());
  await page.addInitScript(list=>{for(const [country,,lat,lon] of list)sessionStorage.setItem(`tcc-v9-country:${lat.toFixed(3)},${lon.toFixed(3)}`,country);},cities);
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:45_000});
  await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready||window.__TCC_V9_SHELL__?.error,null,{timeout:120_000});
  await page.evaluate(()=>document.querySelectorAll('details.v9-filter-group').forEach(group=>{group.open=true;}));
  for(const [country,city,lat,lon,least] of cities){
    try{
      for(const [field,value] of [['#simOrigin',`${lat}, ${lon}`],['#simMaxDistance','5'],['#simNow','20'],['#simTarget','80']])await page.locator(field).fill(value,{timeout:10_000});
      await page.evaluate(code=>{
        window.__TCC_LIVE_PROOF__=null;
        window.compare().then(area=>{
          const all=(area?.stations||[]).filter(s=>s.countryCode===code),priced=[],sources={};
          for(const s of all){
            const q=area.sessionEvaluations?.[s.id],best=q?.best;
            if(!best?.result?.complete||!Number.isFinite(best.total))continue;
            const offer=(s.offers||[]).find(o=>o.id===best.offerId),provider=best.provider||offer?.provider;
            if(/tesla/i.test(provider||''))continue;
            for(const o of s.offers||[]){const k=String(o.id).split(':').slice(0,2).join(':').replace(/[0-9a-f-]{12,}.*/u,'');sources[k]=(sources[k]||0)+1;}
            priced.push([s.name,provider,best.connectorPowerKw,Math.round(best.total*100)/100,Math.round(best.total/q.billedEnergyKwh*1000)/1000]);
          }
          window.__TCC_LIVE_PROOF__={stations:all.length,priced:priced.length,cards:document.querySelectorAll('#results .v9-result-card').length,sample:priced.slice(0,5),
            sources:Object.entries(sources).sort((a,b)=>b[1]-a[1]).slice(0,5),firstCard:(document.querySelector('#results .v9-result-card')?.innerText||'').replace(/\s+/gu,' ').slice(0,260)};
        }).catch(error=>{window.__TCC_LIVE_PROOF__={error:error.message};});
      },country);
      const seen=await(await page.waitForFunction(()=>window.__TCC_LIVE_PROOF__,null,{timeout:75_000})).jsonValue();
      console.log(JSON.stringify({city,...seen}));
      if(seen.error||!seen.cards||seen.priced<least)failed.push(city);
    }catch(error){console.log(JSON.stringify({city,error:error.message}));failed.push(city);}
  }
  allowed.add(await current());
  console.log(JSON.stringify({url,revisionLoaded:[...revisions],published:[...allowed]}));
  assert.ok(revisions.size>0&&[...revisions].every(r=>allowed.has(r)),'the public page does not read the published revision');
}finally{await browser.close();}
assert.deepEqual(failed,[],'cities without enough priced stations');
