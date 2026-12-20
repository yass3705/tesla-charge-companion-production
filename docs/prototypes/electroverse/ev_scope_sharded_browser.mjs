import {chromium} from 'playwright';
import {gunzipSync,gzipSync} from 'node:zlib';
import fs from 'node:fs';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const site='https://yass3705.github.io/tesla-charge-companion-production/',raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const hash=b=>createHash('sha256').update(b).digest('hex'),read=p=>fs.readFileSync(p),json=p=>JSON.parse(read(p));
const sites=json('sites.json'),all=sites.flatMap(x=>x[2]),browser=await chromium.launch({channel:'chrome',args:['--no-sandbox']});
try{
const allowed=json('allow.json'), targets=sites.filter(x=>x[2].some(k=>allowed.includes(k)));
console.log('TARGETS',targets.length);
const result={};
const cities=[['GB',51.5072,-.1276],['NL',52.3676,4.9041],['BE',50.8503,4.3517],['DE',52.52,13.405],['ES',40.4168,-3.7038],['IT',41.9028,12.4964],['CH',47.3769,8.5417],['MA',33.5731,-7.5898]];
const checks={},eligible=new Set(allowed), now=new Date(process.env.EV_SCOPE_CLOCK);
const shard=process.env.EV_SCOPE_SHARD;
assert(['FR',...cities.map(c=>c[0])].includes(shard));assert(!Number.isNaN(now.valueOf()));
console.log('PARITY_SHARD',shard,now.toISOString());
const probes=shard==='FR'?null:cities.filter(([c])=>c===shard).map(([c,a,b])=>[a,b,[],c]);
browser.on('disconnected',()=>console.log('BROWSER_DISCONNECTED',shard));
for(const width of [1366,390])for(const mode of ['live','qualified']){
 const observed=checks[width+mode]={};
 const totals=result[width+mode]={};
 const delivered=process.env.EV_DELIVERY==='1'&&mode==='qualified';
 const ptr=json((delivered?'qualified':'live')+'/current.json'),m=json(mode+'/data-manifest.json'),files=new Map();
 for(const [k,h] of Object.entries(m.files)){
 if(k!=='snapshot-inputs/FR/irve-source-review.json.gz'&&!k.startsWith('snapshot-inputs/FR/platforms/electroverse/'))continue;
 const b=read(mode+'/'+k);files.set(k,b);assert.equal(h,hash(b));
 }
 const body=read(mode+'/data-manifest.json');
 if(delivered)assert.equal(ptr.manifestSha256,hash(body));
 else ptr.manifestSha256=hash(body);
 const page=await browser.newPage({serviceWorkers:'block',viewport:{width,height:900}});
 const start=Date.now();let last='';page.on('response',r=>{last=[r.status(),new URL(r.url()).pathname];});page.on('close',()=>console.log('CLOSE',width,mode,last,Date.now()-start,process.memoryUsage().rss));
 await page.clock.setFixedTime(now);
 // Avoid transporting 86 MB through a single DevTools fulfillment message.
 // Both builds must read the same immutable file, checked before use.
 if(shard==='IT')await page.addInitScript(({url,digest})=>{
   const original=window.fetch.bind(window);
   window.fetch=async (...args)=>{
     const response=await original(...args);
     if(response.url.split('?')[0]===url){
       const bytes=await response.clone().arrayBuffer();
       const actual=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),
         b=>b.toString(16).padStart(2,'0')).join('');
       if(actual!==digest)throw Error('Italy digest mismatch');
       window.__verifiedIT=actual;
     }
     return response;
   };
 },{url:raw+ptr.revision+'/runtime/data/v9/italy-offers.json',digest:m.files['runtime/data/v9/italy-offers.json']});
 await page.route('**/*',async r=>{
 const u=r.request().url().split('?')[0];
 if(u.startsWith(site))return r.continue();
 if(!u.startsWith(raw))return r.abort();
 const key=u.slice(raw.length).split('/').slice(1).join('/');
 if(key!=='current.json'&&key!=='data-manifest.json'&&!Object.hasOwn(m.files,key)){
 if(delivered)return r.abort();
 if(!u.startsWith(raw+ptr.revision+'/'))return r.abort();
 return r.continue();
 }
 if(shard==='IT'&&key==='runtime/data/v9/italy-offers.json'){
   assert.equal(u,raw+ptr.revision+'/'+key);
   assert.equal(m.files[key],hash(read('live/'+key)));
   return r.continue();
 }
 const b=key==='current.json'?Buffer.from(JSON.stringify(ptr)):key==='data-manifest.json'?body:files.get(key)|| (m.files[key]?read((delivered?'qualified':'live')+'/'+key):null);
 if(!b)return r.abort();
 if(m.files[key])assert.equal(hash(b),m.files[key]);
 return r.fulfill({body:b,headers:{'access-control-allow-origin':'*','content-type':key.endsWith('.gz')?'application/octet-stream':'application/json'}});
 });
 page.on('crash',()=>console.log('BROWSER_PAGE_CRASH',shard,width,mode));
 page.on('pageerror',e=>console.log('PAGE',e.message.slice(0,100)));
 await page.addInitScript(s=>{for(const [a,b] of s)sessionStorage.setItem('tcc-v9-country:'+a.toFixed(3)+','+b.toFixed(3),'FR')},sites);
 await page.addInitScript(s=>{for(const [c,a,b] of s)sessionStorage.setItem('tcc-v9-country:'+a.toFixed(3)+','+b.toFixed(3),c)},cities);
 await page.goto(site+'v9-production-shell/',{waitUntil:'domcontentloaded'});
 await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready);
 await page.locator('nav button[data-tab="compare"]').click();
 await page.evaluate(()=>{const run=window.compare;window.compare=async(...args)=>window.resultArea=await run(...args)});
 const controls=json('controls.json');
 for(const [lat,lon,ids,country] of probes??[...targets,...controls]){
 await page.evaluate(()=>{window.resultArea=null;document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true)});
 for(const [k,v] of Object.entries({simOrigin:lat+', '+lon,simMaxDistance:country?'5':'1',simNow:'20',simTarget:'80'}))await page.locator('#'+k).fill(v);
 await page.getByRole('button',{name:'Simuler',exact:true}).click();
 console.log('CLICK',width,mode,Date.now()-start,last);
 await page.waitForFunction(()=>window.resultArea?.stations,null,{timeout:60000});
 if(country){
 const stats=await page.evaluate(()=>[resultArea.query.countryCode,resultArea.stations.length,Object.values(resultArea.sessionEvaluations||{}).filter(e=>e.best).length]);
 assert.equal(stats[0],country);assert(stats[1]>0);
 if(country==='IT'){
   const proof=await page.evaluate(()=>window.__verifiedIT);
   assert(proof && proof===m.files['runtime/data/v9/italy-offers.json']);
   console.log('ITALY_DIGEST',proof);
 }
 observed[country]=stats;
 console.log('COUNTRY',width,mode,...stats);
 continue;
 }
 const rows=await page.evaluate(all=>{
 for(let i=0;i<10&&document.querySelector('#results .v9-more-stations');i++)document.querySelector('#results .v9-more-stations').click();
 const rows=[...document.querySelectorAll('#results .v9-pdc-detail')],out=rows.filter(d=>all.includes(d.querySelector('summary b').textContent.trim()));
 return out.map(d=>[d.querySelector('summary b').textContent.trim(),...['Electroverse','Direct','Electra'].map(l=>d.querySelector('[data-v9-lane-label="'+l+'"]')?.dataset.v9EffectiveTotal||null)]);
 },ids);
 console.log('UI',width,mode,ids.length,rows.length,rows.filter(r=>r[1]).length);
 for(const [k,...t] of rows){assert(!totals[k]);totals[k]=t;}
 }
 await page.close();
 const displayed=Object.keys(totals).filter(k=>allowed.includes(k));
 console.log('SUMMARY',width,mode,displayed.length,displayed.filter(k=>totals[k][0]).length,Object.keys(totals).length);
 if(mode==='qualified'){
 assert.deepEqual(observed,checks[width+'live']);
 if(probes){console.log('SHARDED_COUNTRY_PARITY',shard,width,JSON.stringify(observed));continue;}
 const old=result[width+'live'];
 assert.deepEqual(Object.keys(totals).sort(),Object.keys(old).sort());
 let gain=0,change=0;
 for(const [k,t] of Object.entries(totals)){
 assert.deepEqual(t.slice(1),old[k].slice(1));
 if(old[k][0])assert(t[0]);
 if(t[0]!==old[k][0]){assert(eligible.has(k)&&Number(t[0])>0,'unexpected PDC change '+hash(k).slice(0,12));old[k][0]?change++:gain++;}
 }
 console.log('DIFF',width,Object.keys(totals).length,gain,change,displayed.filter(k=>eligible.has(k)&&old[k][0]).length,displayed.filter(k=>eligible.has(k)&&totals[k][0]).length);
 assert.equal(displayed.length,allowed.length);assert.equal(gain+change,allowed.length);
 fs.mkdirSync('proof',{recursive:true});
 fs.writeFileSync('proof/ui-'+width+'.json',JSON.stringify({width,gain,change,examined:displayed.length,eligible:eligible.size}));
 }
}
}finally{await browser.close()}