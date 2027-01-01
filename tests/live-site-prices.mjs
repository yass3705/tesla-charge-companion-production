// What a visitor of the public page really gets: the data revision it loads and the prices shown around several cities.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { chromium } from 'playwright';
const url='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
// [country, city, latitude, longitude, stations of other networks with a price, at least]
const cities=[['DE','Stuttgart',48.7758,9.1829,5],['DE','Berlin',52.52,13.405,5],['DE','Munich',48.1372,11.5755,5],['DE','Hambourg',53.5511,9.9937,5],
  ['CH','Zurich',47.3769,8.5417,3],['FR','Lille',50.6292,3.0573,3],['FR','Montpellier',43.6108,3.8767,3],
  ['BE','Bruxelles',50.8467,4.3525,3],['NL','Utrecht',52.0907,5.1214,3],['IT','Milan',45.4642,9.19,3],['ES','Madrid',40.4168,-3.7038,3],['GB','Londres',51.5074,-.1278,3],['LU','Luxembourg',49.6117,6.1319,3],['PT','Lisbonne',38.7369,-9.1427,3]];
// Countries where the Electra application gives its own prices.
const electraIn=new Set(['BE','CH','DE','ES','FR','IT','NL']);
const current=async(tries=4)=>{
  // GitHub sometimes answers with an error page: ask again before judging the site.
  try{const r=await fetch(raw+'v9-public-data/current.json',{cache:'no-store'});if(!r.ok)throw new Error('current.json '+r.status);return(await r.json()).revision;}
  catch(error){if(tries<=1)throw error;await new Promise(done=>setTimeout(done,5000));return current(tries-1);}
};
const allowed=new Set([await current()]);
// Countries where Electroverse gives prices: France, and each other country once its first reading is finished.
const electroverseIn=new Set(['FR']);
for(const country of new Set(cities.map(c=>c[0]))){
  const r=await fetch(`${raw}${[...allowed][0]}/runtime/data/v9/electroverse-abroad/${country}/manifest.json`);
  if(r.ok&&(await r.json()).summary?.wholeReading)electroverseIn.add(country);
  if((await fetch(`${raw}${[...allowed][0]}/runtime/data/v9/electra-abroad/${country}/manifest.json`)).ok)electraIn.add(country);  // A country added later, once read.
}
console.log(JSON.stringify({electroverseIn:[...electroverseIn]}));
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
const failed=[],proposed=process.env.GITHUB_EVENT_NAME==='pull_request';
// A pull request is judged on its own page script, with the public site and its data around it.
const ownScript=page=>proposed?page.route('**/v9-production-shell/bridge.js*',route=>route.fulfill({contentType:'text/javascript',body:readFileSync(new URL('../v9-production-shell/bridge.js',import.meta.url),'utf8')})):null;
try{
  const page=await(await browser.newContext({viewport:{width:1280,height:900},serviceWorkers:'block',locale:'fr-FR'})).newPage();
  await ownScript(page);
  const revisions=new Set();
  page.on('response',r=>{const m=r.url().startsWith(raw)&&/^([a-f0-9]{40})\/data-manifest/u.exec(r.url().slice(raw.length));if(m)revisions.add(m[1]);});
  await page.route('https://router.project-osrm.org/**',route=>route.abort());
  await page.route('https://nominatim.openstreetmap.org/**',route=>route.abort());
  await page.addInitScript(list=>{for(const [country,,lat,lon] of list)sessionStorage.setItem(`tcc-v9-country:${lat.toFixed(3)},${lon.toFixed(3)}`,country);},cities);
  await page.goto(url,{waitUntil:'domcontentloaded',timeout:45_000});
  await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready||window.__TCC_V9_SHELL__?.error,null,{timeout:120_000});
  await page.evaluate(()=>document.querySelectorAll('details.v9-filter-group').forEach(group=>{group.open=true;}));
  // The two single-value sorts must say so; a pull request only prints what the live page says.
  const sorts=await page.locator('#simRanking option').evaluateAll(list=>list.map(o=>[o.value,o.textContent.trim()]));
  console.log(JSON.stringify({sorts}));
  const says=Object.fromEntries(sorts);
  if(!proposed&&!(says.price==='Prix uniquement'&&says.distance==='Distance uniquement'))failed.push('sort labels');
  const scope=await page.evaluate(()=>window.__TCC_V9_SHELL__?.engineScopeCountries||[]);
  for(const [country,city,lat,lon,least] of cities){
    if(proposed&&!scope.includes(country)){console.log(JSON.stringify({city,skipped:'a country that the public page does not know yet'}));continue;}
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
          // Same name, operator and address on two cards: a station that should have been grouped. And prices the page cannot work out.
          const heads=[...document.querySelectorAll('#results .v9-result-card')].map(c=>(c.innerText||'').split('Base source')[0].replace(/^\s*\d+\.\s*/u,'').replace(/\d+ PDC/u,'').replace(/\s+/gu,' ').trim());
          const lanes=[...document.querySelectorAll('#results [data-v9-tariff-state]')];
          window.__TCC_LIVE_PROOF__={stations:all.length,...Object.fromEntries(['Electra','Electroverse'].map(name=>[name.toLowerCase(),lanes.filter(l=>(l.dataset.v9LaneLabel||'').startsWith(name)&&/\d[.,]\d\d/u.test(l.innerText||l.textContent)).length])),twins:heads.length-new Set(heads).size,twin:heads.find((h,i)=>heads.indexOf(h)!==i)||null,lanes:lanes.length,unworkable:lanes.filter(l=>/Tarif incalculable/u.test(l.innerText||l.textContent)).length,priced:priced.length,cards:document.querySelectorAll('#results .v9-result-card').length,missing:document.querySelector('#v9MissingSources p')?.textContent||null,sample:priced.slice(0,5),
            sources:Object.entries(sources).sort((a,b)=>b[1]-a[1]).slice(0,5),firstCard:(document.querySelector('#results .v9-result-card')?.innerText||'').replace(/\s+/gu,' ').slice(0,260)};
        }).catch(error=>{window.__TCC_LIVE_PROOF__={error:error.message};});
      },country);
      const seen=await(await page.waitForFunction(()=>window.__TCC_LIVE_PROOF__,null,{timeout:75_000})).jsonValue();
      console.log(JSON.stringify({city,...seen}));
      if(seen.error||seen.missing||!seen.cards||seen.priced<least)failed.push(city);
      else if(!proposed)for(const [name,where] of [['electra',electraIn],['electroverse',electroverseIn]])if(where.has(country)&&!seen[name])failed.push(`${city}: no ${name} price`);
    }catch(error){console.log(JSON.stringify({city,error:error.message}));failed.push(city);}
  }
  // Bump, 4 rue de Lobau in Paris: 215 records of the national register, one car park, one card.
  try{
    for(const [field,value] of [['#simOrigin','48.85644, 2.35385'],['#simMaxDistance','1']])await page.locator(field).fill(value,{timeout:10_000});
    const lobau=await page.evaluate(async()=>{
      sessionStorage.setItem('tcc-v9-country:48.856,2.354','FR');
      await window.compare();
      for(let i=0;i<20&&document.querySelector('.v9-more-stations');i++)document.querySelector('.v9-more-stations').click();
      return [...document.querySelectorAll('#results .v9-result-card')].filter(c=>/Bump.*Lobau/iu.test(c.querySelector('b')?.textContent||'')).map(c=>(c.innerText||'').replace(/\s+/gu,' ').slice(0,160));
    });
    console.log(JSON.stringify({lobau}));
    if(lobau.length!==1)failed.push('Paris Lobau: one card per station');
  }catch(error){console.log(JSON.stringify({lobau:error.message}));failed.push('Paris Lobau');}
  // Charging points the French register holds under two operator codes: one plug, one block, the prices of both codes.
  const joined=proposed||(await(await fetch(url+'bridge.js',{cache:'no-store'})).text()).includes('mergeTwinPoints');
  for(const [place,lat,lon] of [['Carrefour Fécamp',49.75425,.37233],['Carrefour Vénissieux',45.71582,4.8773],['Aigurande Chargelec 36',46.43405,1.82589],['Chasseneuil Alterna',46.63162,.35642]])try{
    for(const [field,value] of [['#simOrigin',`${lat}, ${lon}`],['#simMaxDistance','5']])await page.locator(field).fill(value,{timeout:10_000});
    const plugs=await page.evaluate(async([lat,lon])=>{
      sessionStorage.setItem(`tcc-v9-country:${lat.toFixed(3)},${lon.toFixed(3)}`,'FR');
      await window.compare();
      for(let i=0;i<20&&document.querySelector('.v9-more-stations');i++)document.querySelector('.v9-more-stations').click();
      const blocks=[...document.querySelectorAll('#results .v9-pdc-detail')],numbers={};
      for(const block of blocks){const id=block.querySelector('summary b').textContent.trim(),m=/^(?:FRALLEGO|FRGSPPE?(?=\d)|[A-Z]{2}[A-Z0-9]{3}E)([A-Z0-9]+)$/u.exec(id);if(m&&m[1].replace(/\D/gu,'').length>5)(numbers[m[1]]||=new Set()).add(id);}
      const both=blocks.filter(b=>/aussi déclarée/u.test(b.textContent));
      return{cards:document.querySelectorAll('#results .v9-result-card').length,plugs:blocks.length,joined:both.length,still:Object.values(numbers).filter(ids=>ids.size>1).map(ids=>[...ids].join(' = ')).slice(0,6),
        example:(both[0]?.closest('.v9-result-card').querySelector('b').textContent||'')+' | '+(both[0]?.textContent||'').replace(/\s+/gu,' ').slice(0,420)};
    },[lat,lon]);
    console.log(JSON.stringify({place,...plugs}));
    if(joined&&(!plugs.joined||plugs.still.length))failed.push(place+': one plug under two codes');
  }catch(error){console.log(JSON.stringify({place,error:error.message}));failed.push(place);}
  // Around a border, each station shows the money it is paid in: euros in France, francs in Switzerland with their worth in euros.
  const moneyKnown=proposed||(await(await fetch(url+'bridge.js',{cache:'no-store'})).text()).includes('inStationCurrency');
  const across=proposed||(await(await fetch(url+'bridge.js',{cache:'no-store'})).text()).includes('countriesInReach');
  for(const [place,lat,lon,country] of [['Genève',46.2044,6.1432,'CH'],['Annemasse',46.1934,6.2342,'FR'],['Tarifa',36.0143,-5.6044,'ES'],['Strasbourg',48.5839,7.7455,'FR'],['Bâle',47.5596,7.5886,'CH'],['Luxembourg',49.6117,6.1319,'LU'],['Monaco',43.7384,7.4246,'MC']])try{
    for(const [field,value] of [['#simOrigin',`${lat}, ${lon}`],['#simMaxDistance',country==='ES'?'60':country==='LU'?'35':country==='FR'||country==='CH'?'20':'12']])await page.locator(field).fill(value,{timeout:10_000});
    const money=await page.evaluate(async([lat,lon,country])=>{
      sessionStorage.setItem(`tcc-v9-country:${lat.toFixed(3)},${lon.toFixed(3)}`,country);
      const begun=performance.now(),area=await window.compare(),ms=Math.round(performance.now()-begun),lands=new Map((area?.stations||[]).map(s=>[String(s.id),s.countryCode]));
      for(let i=0;i<20&&document.querySelector('.v9-more-stations');i++)document.querySelector('.v9-more-stations').click();
      const seen={};
      for(const card of document.querySelectorAll('#results .v9-result-card')){
        const land=lands.get(card.dataset.v9StationId),best=card.querySelector('.v9-best-amount')?.textContent;if(!land||!best)continue;
        const each=seen[land]||={cards:0,others:0,francs:0,example:best+' | '+card.querySelector('b')?.textContent+' | '+(card.querySelector('.v9-station-cost b')?.textContent||'')+' | '+([...card.querySelectorAll('.v9-station-facts .small')].map(x=>x.textContent).find(t=>/ km/u.test(t))||'')};
        each.cards++;if(!/^\s*\d+\.\s*Tesla /u.test(card.querySelector('b')?.textContent||''))each.others++;if([best,...[...card.querySelectorAll('.v9-power-lane')].map(l=>l.textContent)].some(t=>(land==='MA'?/MAD/u:/CHF/u).test(t)))each.francs++;
      }
      const pins=[...document.querySelectorAll('.v9-map-marker')].map(p=>p.textContent.trim());
      // The search button never slides over the page header.
      const header=document.querySelector('header'),run=document.querySelector('#compare .v9-run');let covered=null;
      if(header&&run){run.scrollIntoView({block:'start',behavior:'instant'});const box=header.getBoundingClientRect();covered=run.contains(document.elementFromPoint(box.left+box.width/2,box.top+box.height/2));}
      return{ms,countries:area?.query?.countryCodes||null,missing:document.getElementById('v9MissingSources')?.textContent||null,covered,seen,euroPins:pins.filter(t=>/€/u.test(t)).length,francPins:pins.filter(t=>/CHF/u.test(t)).length};
    },[lat,lon,country]);
    console.log(JSON.stringify({place,...money}));
    const named={'Genève':['FR','CH'],'Annemasse':['FR','CH'],'Tarifa':['ES','MA'],'Strasbourg':['FR','DE'],'Bâle':['CH','DE','FR'],'Luxembourg':['LU','FR','DE','BE'],'Monaco':['FR']}[place],worth={CH:'francs',MA:'francs'};
    const border=!['Tarifa'].includes(place);  // The sea is not a border one drives across.
    if(moneyKnown&&(money.covered||money.missing||named.some(land=>{const own=money.seen[land];return own?own.francs!==(worth[land]?own.cards:0)||across&&border&&!own.others:across;})))failed.push(place+': the stations or the money of a country at the border');
  }catch(error){console.log(JSON.stringify({place,error:error.message}));failed.push(place);}
  // Each E.Leclerc store sets its own prices, and other networks declare theirs point by point: their plugs show them.
  for(const [place,lat,lon,provider] of [['E.Leclerc Harly',49.84268,3.32358,'E.Leclerc'],['Saint-Aubin-de-Médoc',44.90715,-.74448,'ENGIE Vianeo'],['Brebières',50.33924,3.01526,'R3'],
    ['Guipavas',48.41886,-4.44448,'DRIVECO'],['Châteaubernard',45.68891,-.30707,'e-Totem'],['Meyreuil',43.49364,5.52407,'GEEVE'],['Epagny',45.93772,6.11987,'SOWATT'],['Grand Frais Laxou',48.69308,6.13735,'IZIVIA (pass gratuit ou application)']])try{
    for(const [field,value] of [['#simOrigin',`${lat}, ${lon}`],['#simMaxDistance','1']])await page.locator(field).fill(value,{timeout:10_000});
    const cards=await page.evaluate(async([lat,lon,provider])=>{
      sessionStorage.setItem(`tcc-v9-country:${lat.toFixed(3)},${lon.toFixed(3)}`,'FR');
      await window.compare();
      return [...document.querySelectorAll('#results .v9-result-card')].map(c=>[(c.innerText||'').replace(/\s+/gu,' ').slice(0,200),(c.textContent||'').replace(/\s+/gu,' ').split(provider.endsWith(')')?provider:provider+' direct')[1]?.slice(0,40)||null]);
    },[lat,lon,provider]);
    console.log(JSON.stringify({place,cards:cards.slice(0,4)}));
    if(!cards.some(([,price])=>price)){
      failed.push(place+': no direct price of '+provider);
      // What the page says instead, station by station.
      console.log(JSON.stringify({place,instead:await page.evaluate(()=>[...document.querySelectorAll('#results .v9-result-card')].slice(0,4).map(c=>(c.textContent||'').replace(/\s+/gu,' ').slice(0,1800)))}));
    }
  }catch(error){console.log(JSON.stringify({place,error:error.message}));failed.push(place);}
  // IONITY: the plans are in the list, and a ticked one lowers the price of the fast plugs. Electroverse gives its own price there too.
  try{
    for(const [field,value] of [['#simOrigin','47.27196, 5.04563'],['#simMaxDistance','1']])await page.locator(field).fill(value,{timeout:10_000});
    const seen=await page.evaluate(async key=>{
      sessionStorage.setItem('tcc-v9-country:47.272,5.046','FR');
      const read=()=>{const card=[...document.querySelectorAll('#results .v9-result-card')].find(c=>/IONITY/u.test(c.querySelector('b')?.textContent||''));
        return card&&{best:card.querySelector('.v9-best-amount')?.textContent,lanes:[...card.querySelectorAll('[data-v9-tariff-state]')].map(l=>(l.dataset.v9LaneLabel||'')+' '+(l.textContent||'').replace(/\s+/gu,' ').slice(0,90))};};
      await window.compare();const without=read(),plans=[...document.querySelectorAll('#v9SubscriptionChoices label')].map(l=>l.textContent.replace(/\s+/gu,' ').slice(0,160)).filter(t=>/^\s*IONITY/u.test(t));
      const box=document.querySelector('#v9SubscriptionChoices input[value="ionity-motion"]');if(box){box.checked=true;box.dispatchEvent(new Event('change',{bubbles:true}));}
      await window.compare();const ticked=read();localStorage.removeItem(key);await window.compare();return{without,plans,ticked};
    },'tccV9SelectedSubscriptionsV1');
    console.log(JSON.stringify({place:'IONITY Dijon Sud',...seen}));
    // The 50 kW plugs have no plan price: the lanes of the fast ones say it, not the best price of the card.
    const shows=(view,name)=>view?.lanes.some(l=>l.startsWith(name)&&/Prix calculé · \d+[.,]\d\d/u.test(l));
    if(seen.plans.length!==3||!shows(seen.ticked,'IONITY Motion')||shows(seen.without,'IONITY Motion')||!shows(seen.without,'Electroverse'))failed.push('IONITY plans and Electroverse price');
  }catch(error){console.log(JSON.stringify({place:'IONITY Dijon Sud',error:error.message}));failed.push('IONITY plans');}
  // A plan bought in France is ticked once and counts in every country: its lane stands beside the others, and only once ticked.
  for(const [place,lat,lon,country,ticks] of [['IONITY San Salvo',42.069291,14.774,'IT',{'ionity-power':'IONITY Power','pluginn-chargepass-intense':'Plug Inn Charge Pass Intense','electra-plus-smart':'Electra+ Smart'}],
    ['IONITY Cazalegas',39.984033,-4.731859,'ES',{'ionity-motion':'IONITY Motion','atlante-go':'Atlante Go'}],['IONITY Aberdeen',57.148279,-2.268362,'GB',{'ionity-motion':'IONITY Motion'}],
    ['Electra Pforzheim',48.910913,8.71974,'DE',{'electra-plus-essential':'Electra+ Essentiel'}],['Allego Dornstadt',48.463714,9.947807,'DE',{'allego-plus':'Allego Plus'}],
    ['Fastned Swentibold',51.01059,5.80057,'NL',{'fastned-gold':'Fastned Gold'}],['Galp Albufeira',37.11872,-8.22682,'PT',{'atlante-go-portugal':'Atlante Go Portugal'}],
    ['ENGIE Vianeo Beaune Merceuil',46.96163,4.83848,'FR',{'engie-vianeo-max':'ENGIE Vianeo Max'}]])try{
    for(const [field,value] of [['#simOrigin',`${lat}, ${lon}`],['#simMaxDistance','1']])await page.locator(field).fill(value,{timeout:10_000});
    const seen=await page.evaluate(async([lat,lon,country,ticks])=>{
      sessionStorage.setItem(`tcc-v9-country:${lat.toFixed(3)},${lon.toFixed(3)}`,country);
      const key='tccV9SelectedSubscriptionsV1',out={};
      const lanes=()=>[...document.querySelectorAll('#results .v9-result-card [data-v9-tariff-state]')].map(l=>(l.dataset.v9LaneLabel||'')+' '+(l.textContent||'').replace(/\s+/gu,' ').slice(0,90));
      localStorage.removeItem(key);await window.compare();
      for(const [id,name] of Object.entries(ticks)){
        const before=lanes().some(l=>l.startsWith(name)),box=document.querySelector(`#v9SubscriptionChoices input[value="${id}"]`),label=box?.closest('label')?.textContent.replace(/\s+/gu,' ').slice(0,200)||null;
        if(box){box.checked=true;box.dispatchEvent(new Event('change',{bubbles:true}));}
        await window.compare();out[id]={label,before,lane:lanes().find(l=>l.startsWith(name))||null};
        localStorage.removeItem(key);await window.compare();
      }
      return out;
    },[lat,lon,country,ticks]);
    console.log(JSON.stringify({place,plans:seen}));
    for(const [id,x] of Object.entries(seen))if(!x.label||x.before||!/Prix calculé · \d+[.,]\d\d/u.test(x.lane||''))failed.push(place+': plan '+id);
  }catch(error){console.log(JSON.stringify({place,error:error.message}));failed.push(place+': plans');}
  // Tesla publishes the hours of its stations, in every country: its own card says them.
  for(const [place,lat,lon,country] of [['Tesla Carpiquet',49.194382,-.453684,'FR'],['Tesla Sarrebruck',49.208043,7.027138,'DE']])try{
    for(const [field,value] of [['#simOrigin',`${lat}, ${lon}`],['#simMaxDistance','1']])await page.locator(field).fill(value,{timeout:10_000});
    const hours=await page.evaluate(async([lat,lon,country])=>{
      sessionStorage.setItem(`tcc-v9-country:${lat.toFixed(3)},${lon.toFixed(3)}`,country);
      await window.compare();
      const card=[...document.querySelectorAll('#results .v9-result-card')].find(c=>/Tesla /u.test(c.querySelector('b')?.textContent||''));
      return card&&[...card.querySelectorAll('.v9-opening')].map(o=>[o.dataset.v9Opening||null,o.textContent.trim()]);
    },[lat,lon,country]);
    console.log(JSON.stringify({place,hours}));
    if(!hours?.some(([kind])=>kind==='hours'))failed.push(place+': no opening hours on the card');
  }catch(error){console.log(JSON.stringify({place,error:error.message}));failed.push(place);}
  // Next Sunday afternoon in Le Havre: car dealers are closed, their cards say so and come after every open station.
  try{
    const day=new Date();day.setUTCDate(day.getUTCDate()+(7-day.getUTCDay()||7));
    for(const [field,value] of [['#simOrigin','49.4956, 0.1505'],['#simMaxDistance','5'],['#simDate',day.toISOString().slice(0,10)],['#simTime','15:00']])await page.locator(field).fill(value,{timeout:10_000});
    const hours=await page.evaluate(async()=>{
      sessionStorage.setItem('tcc-v9-country:49.495,0.150','FR');sessionStorage.setItem('tcc-v9-country:49.496,0.150','FR');sessionStorage.setItem('tcc-v9-country:49.496,0.151','FR');
      await window.compare();
      for(let i=0;i<20&&document.querySelector('.v9-more-stations');i++)document.querySelector('.v9-more-stations').click();
      return [...document.querySelectorAll('#results .v9-result-card')].map(c=>[c.querySelector('b').textContent,c.querySelector('.v9-opening-line')?.textContent||null]);
    });
    const shut=hours.map(([,line])=>/^Fermé à ton arrivée/u.test(line||'')),first=shut.indexOf(true);
    console.log(JSON.stringify({place:'Le Havre, dimanche 15 h',cards:hours.length,closed:shut.filter(Boolean).length,unknown:hours.filter(([,l])=>/non précisés/u.test(l||'')).length,examples:hours.filter((_,i)=>shut[i]).slice(0,6)}));
    // The French register gives these hours from its reading of 29/12/2026 on.
    if(first<0?new Date()>=new Date('2026-12-30'):shut.slice(first).includes(false))failed.push('opening hours');
  }catch(error){console.log(JSON.stringify({place:'Le Havre',error:error.message}));failed.push('opening hours');}
  // A postal code alone: this one also exists in Finland, Mexico and Texas.
  try{
    for(const [field,value] of [['#simOrigin','78210'],['#simMaxDistance','2']])await page.locator(field).fill(value,{timeout:10_000});
    await page.unroute('https://nominatim.openstreetmap.org/**');
    const found=await page.evaluate(async()=>{await window.compare();return{note:document.getElementById('v9OriginNote')?.textContent,cards:document.querySelectorAll('#results .v9-result-card').length};});
    console.log(JSON.stringify({postal:'78210',...found}));
    if(!/Saint-Cyr-l.École, France/u.test(found.note||'')||!found.cards)failed.push('postal code');
  }catch(error){console.log(JSON.stringify({postal:'78210',error:error.message}));failed.push('postal code');}
  // The list of German tiles fails: once, the page asks again by itself; for good, it says so and the button repairs the search.
  for(const outage of ['short','long'])try{
    const other=await(await browser.newContext({viewport:{width:390,height:844},serviceWorkers:'block',locale:'fr-FR'})).newPage();let down=true,refused=0;
    await ownScript(other);
    await other.route('https://router.project-osrm.org/**',route=>route.abort());
    await other.route(address=>address.href.startsWith(raw)&&address.pathname.endsWith('/snapshot-inputs/DE/tiles/manifest.json'),route=>{
      if(!down)return route.continue();
      refused++;if(outage==='short')down=false;
      return route.fulfill({status:503,headers:{'access-control-allow-origin':'*'}});
    });
    await other.addInitScript(()=>sessionStorage.setItem('tcc-v9-country:48.776,9.183','DE'));
    await other.goto(url,{waitUntil:'domcontentloaded',timeout:45_000});
    await other.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready||window.__TCC_V9_SHELL__?.error,null,{timeout:120_000});
    const look=async run=>other.evaluate(async start=>{
      document.querySelectorAll('details.v9-filter-group').forEach(group=>{group.open=true;});
      if(start){
        for(const [id,value] of [['simOrigin','48.7758, 9.1829'],['simMaxDistance','5'],['simNow','20'],['simTarget','80']])document.getElementById(id).value=value;
        await window.compare();
      }else{
        const before=window.compare;await new Promise((done,fail)=>{window.compare=()=>before().then(done,fail);document.querySelector('#v9MissingSources button').click();});window.compare=before;
      }
      const box=document.getElementById('v9MissingSources'),place=box?.getBoundingClientRect();
      return{cards:document.querySelectorAll('#results .v9-result-card').length,missing:box?.querySelector('p').textContent||null,fits:!box||place.width>0&&place.right<=innerWidth};
    },run);
    const first=await look(true);let repaired=null;
    if(outage==='long'){if(process.env.SHOT)await other.screenshot({path:process.env.SHOT,fullPage:false});down=false;if(first.missing)repaired=await look(false);}
    console.log(JSON.stringify({outage,refused,first,repaired}));
    if(outage==='short'?refused!==1||first.missing||first.cards<5:!/bornes manquent \(Allemagne\)/u.test(first.missing||'')||!first.fits||repaired?.missing||!(repaired?.cards>=5))failed.push('outage '+outage);
    await other.context().close();
  }catch(error){console.log(JSON.stringify({outage,error:error.message}));failed.push('outage '+outage);}
  allowed.add(await current());
  console.log(JSON.stringify({url,revisionLoaded:[...revisions],published:[...allowed]}));
  assert.ok(revisions.size>0&&[...revisions].every(r=>allowed.has(r)),'the public page does not read the published revision');
}finally{await browser.close();}
assert.deepEqual(failed,[],'cities without enough priced stations');
