import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {chromium} from 'playwright';
const out=path.resolve(process.argv[2]),site=path.join(out,'v9-global-preview');
const origin='http://127.0.0.1:8765';
const raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const rev='a'.repeat(40);
const manifest=JSON.parse(await fs.readFile(path.join(out,'public-data-rebind.json'),'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const OFFERS='snapshot-inputs/FR/direct/electra_exact_direct_offers.json';
const directCandidate=process.argv[3]?await fs.readFile(process.argv[3]):null;
const locations=[['FR',48.79956,2.03901],['IT',42.288761,14.007062],['DE',48.698,9.017],['ES',40.4168,-3.7038],['CH',47.3769,8.5417],
 ['NL',52.3676,4.9041],['BE',50.8503,4.3517],['GB',51.5074,-0.1278],['MA',34.0209,-6.8416]];
const results=[];
async function open(country,lat,lon,width,overlay){
  const files={...manifest.files};if(overlay&&directCandidate)files[OFFERS]=sha(directCandidate);
  const bytes=Buffer.from(JSON.stringify({...manifest,files}));
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
  const page=await browser.newPage({viewport:{width,height:width===390?844:900},timezoneId:'Europe/Paris',serviceWorkers:'block'});
  page.on('crash',()=>console.error('Chrome renderer crashed',country,width,overlay));
  page.on('pageerror',err=>console.error('Local shell page error',country,width,String(err)));
  page.on('console',msg=>{if(msg.type()==='error')console.error('Local shell console',country,width,msg.text().slice(0,350));});
  console.log('Start exact shell browser case',country,width,overlay?'direct overlay':'unchanged signed data');
  try{
    await page.route(raw+'**',async route=>{
      const sub=route.request().url().slice(raw.length).split('?')[0];const headers={'access-control-allow-origin':'*'};
      if(sub==='v9-public-data/current.json')return route.fulfill({headers,json:{schemaVersion:1,revision:rev,manifestSha256:sha(bytes)}});
      if(sub===rev+'/data-manifest.json')return route.fulfill({headers,body:bytes});
      const p=sub.startsWith(rev+'/')?sub.slice(rev.length+1):null;
      if(!p||!Object.hasOwn(files,p))return route.fulfill({headers,status:404});
      const body=overlay&&directCandidate&&p===OFFERS?directCandidate:await fs.readFile(path.join(site,p));
      assert.equal(sha(body),files[p],p);
      return route.fulfill({headers,body});
    });
    await page.route('https://nominatim.openstreetmap.org/**',r=>r.fulfill({json:{address:{country_code:country.toLowerCase()}}}));
    await page.route('https://router.project-osrm.org/**',r=>r.abort());
    await page.addInitScript(({country,lat,lon})=>sessionStorage.setItem('tcc-v9-country:'+lat.toFixed(3)+','+lon.toFixed(3),country),{country,lat,lon});
    await page.goto(origin+'/v9-production-shell/',{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready===true,null,{timeout:60000});
    const bridge=await page.locator('script[src*="v9-production-shell/bridge.js"]').getAttribute('src');
    assert.equal(bridge,'v9-production-shell/bridge.js?v='+manifest.engine);
    await page.evaluate(({country,lat,lon,overlay})=>{
      document.querySelector('nav button[data-tab="compare"]')?.click();
      document.getElementById('compare')?.classList.add('active');
      sessionStorage.setItem('tcc-v9-country:'+lat.toFixed(3)+','+lon.toFixed(3),country);
      window.TCCV9ProductionShell.saveSelectedSubscriptions(window,overlay?['electra-plus-smart']:[]);
      for(const id of ['simNow','simTarget','simDate','simTime']){
        const details=document.getElementById(id)?.closest('details');if(details)details.open=true;
      }
    },{country,lat,lon,overlay});
    await page.locator('#v9AllNetworks').click();
    for(const [id,value] of Object.entries({simOrigin:lat+', '+lon,simMaxDistance:'1',simNow:'20',simTarget:'80',simDate:'2026-12-23',simTime:'22:14'}))
      await page.locator('#'+id).fill(value);
    console.log('Start bounded comparison',country,width);
    await page.evaluate(()=>{
      window.__EXACT_SHELL_PROOF__=null;
      window.compare().then(area=>{
        window.__EXACT_SHELL_PROOF__={country:area?.query?.countryCode,count:area?.stations?.length,
          cards:document.querySelectorAll('#results .v9-result-card').length,overflow:document.documentElement.scrollWidth>innerWidth};
      }).catch(e=>{window.__EXACT_SHELL_PROOF__={error:String(e)}});
    });
    const result=await page.waitForFunction(()=>window.__EXACT_SHELL_PROOF__,null,{timeout:90000}).then(h=>h.jsonValue());
    assert.equal(result.error,undefined);
    assert.ok(result.cards>0,country+' empty displayed results');
    assert.equal(result.country,country);
    assert.ok(result.count>0,country+' empty local region');
    assert.equal(result.overflow,false,country+' overflow');
    if(overlay){
      function witness(){return page.evaluate(()=>{
        const ids=['FRELCE2EV6','FRELCE85DQ','FRELCEQBQD','FRELCEOTHER'];
        const result={};
        for(const id of ids){
          const point=[...document.querySelectorAll('#results .v9-pdc-detail')].find(el=>el.querySelector('summary')?.textContent.includes(id));
          if(point)result[id]=[...point.querySelectorAll('[data-v9-lane-label]')].map(e=>({
            label:e.dataset.v9LaneLabel,state:e.dataset.v9TariffState,total:e.dataset.v9EffectiveTotal,text:e.textContent}));
        }
        return result;
      });}
      const q=await witness();
      for(const id of ['FRELCE2EV6','FRELCE85DQ']){
        assert.ok(q[id],id+' active exact PDC missing');
        const direct=q[id].find(x=>x.label==='Direct'),smart=q[id].find(x=>x.label.includes('Electra+ Smart'));
        assert.equal(direct?.state,'priced');assert.equal(smart?.state,'priced');
        assert.ok(Math.abs(Number(direct.total)-24.3)<.005,JSON.stringify(direct));assert.ok(Math.abs(Number(smart.total)-15.3)<.005,JSON.stringify(smart));
        assert.match(direct.text,/Frais de congestion non vérifiés/);
      }
      await page.locator('#simTarget').fill('90');
      await page.evaluate(async()=>{await window.compare();});
      const held=await witness();
      for(const id of ['FRELCE2EV6','FRELCE85DQ']){
        const d=held[id]?.find(x=>x.label==='Direct');
        assert.notEqual(d?.state,'priced');assert.match(d?.text||'',/Frais de congestion non vérifiés/);
      }
      const global=page.locator('#v9GlobalCongestion');
      assert.ok(await global.isVisible());await global.uncheck();
      await page.waitForFunction(()=>{
        const point=[...document.querySelectorAll('#results .v9-pdc-detail')].find(el=>el.querySelector('summary')?.textContent.includes('FRELCE2EV6'));
        return point?.querySelector('[data-v9-lane-label="Direct"]')?.dataset.v9TariffState==='priced';
      },null,{timeout:60000});
      const excluded=await witness();
      assert.ok(Math.abs(Number(excluded.FRELCE2EV6.find(x=>x.label==='Direct').total)-28.35)<.005);
      result.actualDirect=24.3;result.actualSmart=15.3;result.heldAbove80=true;result.explicitCongestionExclusion=true;
    }
    console.log('Verified exact shell browser case',country,width,JSON.stringify(result));
    return result;
  }finally{await browser.close();}
}
{
  if(directCandidate)for(const width of [1280,390])results.push({viewport:width,...await open('FR',48.79956,2.03901,width,true)});
  for(const [country,lat,lon] of locations){
    results.push({viewport:1280,...await open(country,lat,lon,1280,false)});
  }
  console.log(JSON.stringify({exactPublicEngine:manifest.engine,results,publication:false}));
}
