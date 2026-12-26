import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {spawn} from 'node:child_process';
import {createReadStream} from 'node:fs';
import http from 'node:http';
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
 ['NL',52.3676,4.9041],['BE',50.8503,4.3517],['GB',51.5074,-0.1278],['MA',33.5731,-7.5898]];
const results=[];
const receipt=JSON.parse(await fs.readFile(path.join(out,'shell-only-receipt.json'),'utf8'));
// Stream already SHA-verified signed data directly from disk, avoiding an extra large Playwright/CDP body copy.
const dataServer=http.createServer(async(req,res)=>{
  const p=decodeURIComponent(req.url.slice(1));
  if(!Object.hasOwn(manifest.files,p)){res.writeHead(404,{'access-control-allow-origin':'*'});return res.end();}
  const file=path.join(site,p),size=(await fs.stat(file)).size;
  res.writeHead(200,{'access-control-allow-origin':'*','content-length':size,'content-type':'application/octet-stream'});
  createReadStream(file).pipe(res);
});
await new Promise(r=>dataServer.listen(8767,'127.0.0.1',r));
async function open(country,lat,lon,width,overlay,baseline=false){
  const files={...manifest.files};if(overlay&&directCandidate)files[OFFERS]=sha(directCandidate);
  const bytes=Buffer.from(JSON.stringify({...manifest,engine:baseline?receipt.oldEngine:manifest.engine,files}));
  let originalServer;
  if(baseline){originalServer=spawn('python3',['-m','http.server','8766','--bind','127.0.0.1','--directory','original/v9-global-preview'],{stdio:'ignore'});await new Promise(r=>setTimeout(r,1500));}
  const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
  const page=await browser.newPage({viewport:{width,height:width===390?844:900},timezoneId:'Europe/Paris',serviceWorkers:'block'});
  browser.on('disconnected',()=>console.error('Browser disconnected',country,width,baseline));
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
      if(overlay&&directCandidate&&p===OFFERS){assert.equal(sha(directCandidate),files[p]);return route.fulfill({headers,body:directCandidate});}
      if(country==='IT'){const size=(await fs.stat(path.join(site,p))).size;console.log('IT signed input',baseline,p,size);}
      // All input bytes were independently verified by the preparation step; final verification repeats that check.
      return route.fulfill({status:302,headers:{...headers,location:'http://127.0.0.1:8767/'+p}});
    });
    await page.route('https://nominatim.openstreetmap.org/**',r=>r.fulfill({json:{address:{country_code:country.toLowerCase()}}}));
    await page.route('https://router.project-osrm.org/**',r=>r.abort());
    await page.addInitScript(({country,lat,lon})=>sessionStorage.setItem('tcc-v9-country:'+lat.toFixed(3)+','+lon.toFixed(3),country),{country,lat,lon});
    await page.goto((baseline?'http://127.0.0.1:8766':origin)+'/v9-production-shell/',{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready===true,null,{timeout:60000});
    const bridge=await page.locator('script[src*="v9-production-shell/bridge.js"]').getAttribute('src');
    assert.equal(bridge,'v9-production-shell/bridge.js?v='+(baseline?receipt.oldEngine:manifest.engine));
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
    for(const [id,value] of Object.entries({simOrigin:lat+', '+lon,simMaxDistance:country==='MA'?'5':'1',simNow:'20',simTarget:'80',simDate:'2026-12-23',simTime:'22:14'}))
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
        assert.doesNotMatch(direct.text,/Frais de congestion non vérifiés/);
      }
      await page.locator('#simTarget').fill('95');
      await page.evaluate(async()=>{await window.compare();});
      const held=await witness();
      for(const id of ['FRELCE2EV6','FRELCE85DQ']){
        const d=held[id]?.find(x=>x.label==='Direct');
        assert.equal(d?.state,'priced');assert.ok(Number(d.total)>30.375+.005,'possible congestion fee counted above 80 %');
      }
      const global=page.locator('#v9GlobalCongestion');
      assert.ok(await global.isVisible());await global.uncheck();
      await page.waitForFunction(()=>{
        const point=[...document.querySelectorAll('#results .v9-pdc-detail')].find(el=>el.querySelector('summary')?.textContent.includes('FRELCE2EV6'));
        return Math.abs(Number(point?.querySelector('[data-v9-lane-label="Direct"]')?.dataset.v9EffectiveTotal)-30.375)<.005;
      },null,{timeout:60000});
      const excluded=await witness();
      assert.ok(Math.abs(Number(excluded.FRELCE2EV6.find(x=>x.label==='Direct').total)-30.375)<.005);
      result.actualDirect=24.3;result.actualSmart=15.3;result.congestionAbove80=Number(held.FRELCE2EV6.find(x=>x.label==='Direct').total);result.explicitCongestionExclusion=true;
    }
    console.log('Verified exact shell browser case',country,width,JSON.stringify(result));
    return result;
  }finally{await browser.close();if(originalServer)originalServer.kill();}
}
try{
  if(directCandidate)for(const width of [1280,390])results.push({viewport:width,...await open('FR',48.79956,2.03901,width,true)});
  for(const [country,lat,lon] of locations){
    try{results.push({viewport:1280,...await open(country,lat,lon,1280,false)});}
    catch(e){if(country==='IT'){console.error('Candidate IT failure; checking original exact shell on same signed data',String(e));try{console.log('Italy original baseline',await open(country,lat,lon,1280,false,true));}catch(b){console.error('Italy original baseline failed',String(b));}}throw e;}
  }
  console.log(JSON.stringify({exactPublicEngine:manifest.engine,results,publication:false}));
}finally{dataServer.close();}
