import {chromium} from 'playwright';
import fs from 'node:fs';
const browser=await chromium.launch({channel:'chrome',args:['--no-sandbox']});
const root='http://127.0.0.1:8791/candidate/',rows=[],blocked=new Set(),delay=ms=>new Promise(r=>setTimeout(r,ms));
let last=0;
for(const [city,cc,target,lat,lon] of [['Irun, España','ES','FR',43.339,-1.789],['Hendaye, France','FR','ES',43.358,-1.774],['Genève, Suisse','CH','FR',46.2,6.14],['Paris, France','FR','FR',48.864,2.34]].slice(0,1)){
 const row={city,cc,target,events:[]};rows.push(row);
 const page=await browser.newPage({serviceWorkers:'block',userAgent:'TeslaChargeCompanionV9/1.0 (+https://github.com/yass3705/tesla-charge-companion-production)'});
 const requested=new Set();let phase='lookup',dest='',sent=false;
 page.on('response',resp=>{
   const u=new URL(resp.url());
   if(!['nominatim.openstreetmap.org','router.project-osrm.org'].includes(u.host))return;
   row.events.push([u.pathname,resp.status()]);
   if([401,403,429].includes(resp.status()))blocked.add(u.host);
 });
 await page.route('**/*',async r=>{
  const url=r.request().url(),u=new URL(url);
  if(url.startsWith(root))return r.continue();
  if(blocked.has(u.host))return r.abort();
  if(u.host==='router.project-osrm.org'&&u.pathname.startsWith('/route/v1/driving/')){
   const end=decodeURIComponent(u.pathname).split(';')[1];
   if(phase==='inventory')requested.add(end);
   if(!dest||sent||end!==dest)return r.abort();
   sent=true;
  }else if(u.host!=='nominatim.openstreetmap.org'||!['/search','/reverse'].includes(u.pathname)||phase==='inventory')return r.abort();
  await delay(Math.max(0,last+1300-Date.now()));last=Date.now();return r.continue();
 });
 async function open(){
  await page.goto(root+'v9-production-shell/',{waitUntil:'domcontentloaded'});
  await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready);
  await page.locator('nav button[data-tab="compare"]').click();
  await page.evaluate(()=>{const run=window.compare;window.compare=async(...args)=>{try{return window.area19=await run(...args)}finally{window.done19=true}}});
 }
 async function simulate(origin){
  await page.evaluate(()=>document.querySelectorAll('details.v9-filter-group').forEach(d=>d.open=true));
  for(const [k,v] of Object.entries({simOrigin:origin,simMaxDistance:'10',simNow:'20',simTarget:'80'}))await page.locator('#'+k).fill(v);
  await page.getByRole('button',{name:'Simuler',exact:true}).click();
  await page.waitForFunction(()=>window.done19,null,{timeout:50000});
 }
 try{
  await open();
  row.lookup=await page.evaluate(async q=>{try{return await window.resolveOrigin(q)}catch(e){return {error:e.message}}},city);
  const origin=Number.isFinite(row.lookup.lat)&&Math.hypot(row.lookup.lat-lat,row.lookup.lon-lon)<.1?row.lookup:{lat,lon};
  row.geocoded=origin===row.lookup;
  phase='inventory';
  await page.evaluate(([o,c])=>sessionStorage.setItem('tcc-v9-country:'+o.lat.toFixed(3)+','+o.lon.toFixed(3),c),[origin,cc]);
  await simulate(origin.lat+', '+origin.lon);
  const points=await page.evaluate(t=>window.area19.mapStations.filter(s=>s.countryCode===t).map(s=>({id:s.id,lat:s.latitude,lon:s.longitude})),target);
  const key=p=>p.lon+','+p.lat;
  const distance=p=>Math.hypot((p.lat-43.3641518)*111,(p.lon+1.7616499)*81);
  row.destination=points.filter(p=>requested.has(key(p))).sort((a,b)=>distance(a)-distance(b))[0];
  row.kmFromHendaye=distance(row.destination);
  if(row.kmFromHendaye>2)throw Error('No routed target near Hendaye');
  dest=key(row.destination);
  await page.evaluate(()=>sessionStorage.clear());
  phase='real';
  await open();
  if(row.geocoded){
   await simulate(city);
   row.ui=await page.evaluate(id=>({country:window.area19?.query?.countryCode,route:window.area19?.routes?.byStationId[id],cards:document.querySelectorAll('#results .v9-result-card').length}),row.destination.id);
  }
  if(!sent)row.providerOnly=await page.evaluate(async ([origin,destination])=>{
    try{return await window.TCCV9BrowserRouting.osrmProvider()({origin,destination,stationId:destination.id})}catch(e){return {error:e.message}}
  },[origin,row.destination]);
 }catch(e){row.error=e.message.slice(0,180)}
 row.sent=sent;row.pass=Boolean(row.geocoded&&row.ui?.country===cc&&row.ui.cards&&row.ui.route?.provider==='osrm-public'&&row.ui.route.distanceKm>0&&row.ui.route.driveMinutes>0);
 await page.close();console.log('REAL',JSON.stringify(row));fs.writeFileSync('routes.json',JSON.stringify(rows,null,2));
}
await browser.close();
if(!rows.every(r=>r.pass))process.exitCode=1;
