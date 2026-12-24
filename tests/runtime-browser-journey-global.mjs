import assert from 'node:assert/strict';
import { chromium } from 'playwright';
import { createHash } from 'node:crypto';
import { gunzipSync } from 'node:zlib';


async function checkSourceBoundFrance(browser){
  const origin='http://127.0.0.1:8765', proofFile='runtime/data/v9/france-display-proof.json.gz';
  const fetchBytes=async(path)=>{const response=await fetch(origin+'/'+path);return response.ok?Buffer.from(await response.arrayBuffer()):null;};
  const dist=JSON.parse(await fetchBytes('manifest.json'));
  const all=Object.fromEntries(dist.files.map(x=>[x.path,x.sha256]));
  if(!all[proofFile]){
    console.log('France display proof omitted: current build does not carry the reviewed exact generation.');
    return;
  }
  const sha=b=>createHash('sha256').update(b).digest('hex');
  const bytes=await fetchBytes(proofFile);
  assert.equal(sha(bytes),all[proofFile]);
  const proof=JSON.parse(gunzipSync(bytes));
  assert.ok(!proof.groups.some(g=>Object.hasOwn(g.members,'FROTHPIZIG80101')),'exclude conflicting Chooz access evidence');
  for(const [key,path] of [['staticSha256','runtime/data/v9/france-static/all.json.gz'],
    ['platformSha256','snapshot-inputs/FR/platforms/electra/source-locations.json.gz']])
    assert.equal(proof.evidence[key],all[path],key);
  const cfg=(await fetchBytes('v9-production-shell/shell-config.json')).toString();
  const engine=cfg.match(/"publicDataEngine"\s*:\s*"([a-f0-9]{64})"/)?.[1];
  assert.ok(engine,'candidate uses an exact public-data engine');
  const raw='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
  const rev='a'.repeat(40);
  async function replay(target,ids,includeProof){
    const files=Object.fromEntries(Object.entries(all).filter(([p])=>p==='data/exchange_rates.json'||
      (/^(runtime\/data\/|snapshot-inputs\/)/.test(p)&&/\.json(?:\.gz)?$/.test(p)&&
       !p.startsWith('snapshot-inputs/FR/platforms/electroverse-source/')&&!p.startsWith('snapshot-inputs/BASELINE/'))));
    if(!includeProof)delete files[proofFile];
    const manifest=Buffer.from(JSON.stringify({schemaVersion:1,snapshotId:dist.snapshotId,engine,files}));
    const page=await browser.newPage({viewport:{width:390,height:844},timezoneId:'Europe/Paris',serviceWorkers:'block'});
    let proofReads=0;
    try{
      await page.route(raw+'**',async(route)=>{
        const sub=route.request().url().slice(raw.length);
        const headers={'access-control-allow-origin':'*'};
        if(sub==='v9-public-data/current.json')return route.fulfill({headers,json:{schemaVersion:1,revision:rev,manifestSha256:sha(manifest)}});
        if(sub===rev+'/data-manifest.json')return route.fulfill({headers,body:manifest});
        const path=sub.startsWith(rev+'/')?sub.slice(rev.length+1):null;
        if(!path||!Object.hasOwn(files,path))return route.fulfill({headers,status:404});
        const body=await fetchBytes(path);
        assert.equal(sha(body),files[path],path);
        if(path===proofFile)proofReads++;
        return route.fulfill({headers,body});
      });
      await page.route('https://nominatim.openstreetmap.org/**',r=>r.fulfill({json:{address:{country_code:'fr'}}}));
      await page.route('https://router.project-osrm.org/**',r=>r.fulfill({json:{code:'Ok',routes:[{distance:2500,duration:300}]}}));
      await page.goto(origin+'/v9-production-shell/',{waitUntil:'domcontentloaded'});
      await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready===true,null,{timeout:60000});
      const bridge=await page.locator('script[src*="v9-production-shell/bridge.js"]').getAttribute('src');
      assert.equal(bridge,'v9-production-shell/bridge.js?v='+engine,'versioned bridge must match the candidate engine');
      await page.evaluate(()=>{
        document.querySelector('nav button[data-tab="compare"]')?.click();
        document.getElementById('compare')?.classList.add('active');
        for(const id of ['simNow','simTarget','simDate','simTime']){
          const details=document.getElementById(id)?.closest('details');
          if(details)details.open=true;
        }
      });
      await page.locator('#v9AllNetworks').click();
      for(const [id,value] of Object.entries({simOrigin:target.site[2]+', '+target.site[3],simMaxDistance:'1',simNow:'20',simTarget:'80',simDate:'2026-12-16',simTime:'14:30'}))
        await page.locator('#'+id).fill(value);
      const result=await page.evaluate(async(ids)=>{
        const area=await window.compare();
        while(document.querySelector('.v9-more-stations'))document.querySelector('.v9-more-stations').click();
        const match=id=>ids.some(x=>id?.endsWith(x));
        const rows=(area?.stations||[]).filter(s=>match(s.id)).map(s=>({
          id:s.id,points:[...new Set((s.evses||[]).flatMap(e=>e.pdcIds||[]))].sort(),
          offers:(s.offers||[]).map(o=>[o.id,[...(o.evseIds||[])].sort(),o.pricing]).sort((a,b)=>a[0].localeCompare(b[0]))
        })).sort((a,b)=>a.id.localeCompare(b.id));
        const map=(area?.mapRankingRows||[]).filter(r=>r.stationIds?.some(match)).map(r=>({ids:r.stationIds,key:r.station.sharedSiteKey,total:r.total}));
        const cards=[...document.querySelectorAll('#results .v9-result-card')].filter(e=>match(e.dataset.v9StationId)||(e.dataset.v9ZoneIds||'').split(' ').some(match));
        return {rows,map,cards:cards.map(e=>Number(e.querySelector('.small')?.textContent?.match(/(\d+) PDC/u)?.[1])),overflow:document.documentElement.scrollWidth>innerWidth};
      },ids);
      return {...result,proofReads};
    }finally{await page.close();}
  }
  let reduced=0;
  for(const anchor of ['FRIENP005001','FRDRVPEHQT50055643865555','FROTHPOTHR5411','FREBNPBCCFP','FRSE1PSE62BBRA']){
    const target=proof.groups.find(g=>g.members[anchor]);
    assert.ok(target,anchor);
    const ids=Object.keys(target.members).sort(),pointIds=Object.values(target.members).flatMap(Object.keys).sort();
    const before=await replay(target,ids,false),after=await replay(target,ids,true);
    if(anchor!=='FRIENP005001'&&before.rows.length!==ids.length){
      console.log('France proof anchor not fully returned by baseline search',anchor,before.rows.length,ids.length);
      continue;
    }
  assert.equal(before.proofReads,0);
  assert.ok(after.proofReads>=1);
  assert.equal(after.rows.length,ids.length);
  assert.deepEqual(after.rows,before.rows,'original EVSE, price scope and tariff rules unchanged');
  const norm=s=>s.toUpperCase().replace(/[\s*\-]/gu,'');
  assert.deepEqual([...new Set(after.rows.flatMap(s=>s.points.map(norm)))].sort(),pointIds);
  assert.equal(after.map.length,1);
  assert.ok(after.map[0].key.startsWith('FR|proof:'));
  assert.equal(after.map[0].ids.length,ids.length);
  assert.equal(after.cards.includes(pointIds.length),true);
  assert.equal(after.cards.length,1);
  assert.equal(after.overflow,false);
  const priorTotals=before.map.map(r=>r.total).filter(x=>x!=null);
  if(priorTotals.length)assert.equal(after.map[0].total,Math.min(...priorTotals));
    console.log('Exact 390px France proof replay',JSON.stringify({name:target.site[0],sourceRows:ids.length,points:pointIds.length,beforeCards:before.cards.length,afterCards:after.cards.length,beforeMap:before.map.length,afterMap:after.map.length,retainedPriceLanes:after.rows.reduce((n,r)=>n+r.offers.length,0),proofReads:after.proofReads}));
    reduced+=Math.max(0,before.cards.length-after.cards.length);
    if(reduced)break;
  }
  assert.ok(reduced>0,'at least one exact real site loses a duplicate card, not only a technical grouping key');
}

async function checkExactReleaseSites(page){
  const viewport=page.viewportSize();
  await page.setViewportSize({width:390,height:844});
  try {
    await page.locator('#v9AllNetworks').click();
    for(const [country,origin,match,codes] of [
      ['es','43.265143, -2.948088','Powy Spain Hotel ABBA Euskalduna, Bilbao',["ES*PWY*EL0110*01*01","ES*PWY*EL0110*01*02","ES*PWY*EL0110*02*01","ES*PWY*EL0110*02*02"]],
      ['it','41.881820, 12.500265','Via Gallia',['00294*1','00294*2','00295*1','00295*2']],
      ['fr','45.71582, 4.87730','136 Boulevard Joliot Curie',['9005491','9005492','9005551','9005552','9002501','9002502','9002503','9002131','9002132','9002141','9002142']]
    ]){
      await page.unroute('https://nominatim.openstreetmap.org/**');
      await page.route('https://nominatim.openstreetmap.org/**',route=>route.fulfill({json:{address:{country_code:country}}}));
      for(const [id,value] of Object.entries({simOrigin:origin,simMaxDistance:'2',simNow:'20',simTarget:'80',simDate:'2026-12-16',simTime:'14:30'}))
        await page.locator('#'+id).fill(value);
      const proof=await page.evaluate(async({match,codes,country})=>{
        const area=await window.compare();
        while(document.querySelector('.v9-more-stations'))document.querySelector('.v9-more-stations').click();
        const all=[...document.querySelectorAll('#results .v9-result-card')];
        const canonical=s=>s.toUpperCase().replace(/[^A-Z0-9]/g,'');
        const byName=all.filter(el=>el.textContent.toLowerCase().includes(match.toLowerCase()));
        const stationIds=country==='it'?['68035ebbbb24dd2c98ef511e','680360b0bb24dd2c98ef58e1']:
          country==='es'?["156e235b-94c4-4781-8540-79a3201c6df8","fece9215-dc74-49e3-80b8-b51bd143d7e8"]:['FRALLPEVCARSVNISX','FREVCP000165'];
        const sources=(area?.stations||[]).filter(s=>stationIds.some(id=>s.id?.endsWith(id)||s.sourceStationId===id));
        const sourcePoints=sources.flatMap(s=>(s.evses||[]).flatMap(e=>e.pdcIds?.length?e.pdcIds:[e.officialEvseId||e.sourceEvseId||e.id])).filter(Boolean);
        return {cards:byName.length,counts:byName.map(el=>el.querySelector('.small')?.textContent?.match(/(\d+) PDC/u)?.[1]||null),
          codes:codes.filter(code=>sourcePoints.some(entry=>canonical(entry).includes(canonical(code)))),
          headers:byName.map(el=>({name:el.querySelector('b')?.textContent, price:el.querySelector('.v9-station-best')?.innerText})),
          overflow:document.documentElement.scrollWidth>innerWidth, country:area?.query?.countryCode,
          area:sources.map(s=>s.id), status:document.querySelector('#routeStatus')?.textContent};
      },{match,codes,country});
      console.log('Exact 390px release replay',JSON.stringify({country,proof}));
      assert.equal(proof.area.length,2,match);
      assert.equal(proof.cards,1,match);
      assert.deepEqual(proof.counts,[String(codes.length)],match);
      assert.deepEqual(proof.codes,codes,match);
      assert.equal(proof.overflow,false,match);
    }
  }finally{await page.setViewportSize(viewport);}
}

async function checkRobRoyDisplay(page){
  const viewport=page.viewportSize();
  await page.setViewportSize({width:390,height:844});
  try {
    await page.locator('#v9AllNetworks').click();
    await page.unroute('https://nominatim.openstreetmap.org/**');
    await page.route('https://nominatim.openstreetmap.org/**',route=>route.fulfill({json:{address:{country_code:'gb'}}}));
    for(const [id,value] of Object.entries({simOrigin:'55.933678, -4.163337',simMaxDistance:'2',simNow:'20',simTarget:'80',simDate:'2026-12-16',simTime:'14:30'}))
      await page.locator('#'+id).fill(value);
    const proof=await page.evaluate(async()=>{
      const area=await window.compare();
      while(document.querySelector('.v9-more-stations'))document.querySelector('.v9-more-stations').click();
      const ids=['GB:ocpi:CPS:12343692','GB:ocpi:CPS:5326581'];
      const stations=(area?.stations||[]).filter(s=>ids.includes(s.id)).sort((a,b)=>a.id.localeCompare(b.id));
      const rows=stations.map(s=>({id:s.id,points:s.evses.map(e=>[e.officialEvseId||e.id,e.status]).sort((a,b)=>a[0].localeCompare(b[0])),
        offers:s.offers.map(o=>[o.evseIds,o.connectorIds,o.pricing]).sort((a,b)=>JSON.stringify(a).localeCompare(JSON.stringify(b)))}));
      const cards=[...document.querySelectorAll('#results .v9-result-card')];
      const target=cards.filter(e=>e.querySelector('b')?.textContent?.includes('Rob Roy Sports Centre'));
      return {rows, cards:target.map(e=>({zones:(e.dataset.v9ZoneIds||'').split(' ').sort(),points:Number(e.querySelector('.small')?.textContent?.match(/(\d+) PDC/u)?.[1]),price:e.querySelector('.v9-station-best')?.innerText})),
        neighbor:cards.some(e=>e.dataset.v9StationId==='GB:ocpi:CPS:612834'&&!e.dataset.v9ZoneIds?.split(' ').some(id=>ids.includes(id))),
        overflow:document.documentElement.scrollWidth>innerWidth};
    });
    console.log('Exact 390px Rob Roy replay',JSON.stringify({cards:proof.cards,neighbor:proof.neighbor,rows:proof.rows.map(x=>[x.id,x.points.length,x.offers.length])}));
    assert.equal(proof.rows.length,2);
    assert.deepEqual(proof.rows[0].points,proof.rows[1].points);
    assert.equal(proof.rows[0].points.length,4);
    assert.ok(proof.rows[0].offers.length);
    assert.deepEqual(proof.rows[0].offers,proof.rows[1].offers);
    assert.equal(proof.cards.length,1);
    assert.equal(proof.cards[0].points,4);
    assert.deepEqual(proof.cards[0].zones,proof.rows.map(x=>x.id).sort());
    assert.match(proof.cards[0].price,/Direct.*GBP/u);
    assert.equal(proof.neighbor,true);
    assert.equal(proof.overflow,false);
  }finally{await page.setViewportSize(viewport);}
}

async function checkReviewedItalyInventory(page){
  const viewport=page.viewportSize();
  await page.setViewportSize({width:390,height:844});
  try {
    await page.locator('#v9AllNetworks').click();
    await page.unroute('https://nominatim.openstreetmap.org/**');
    await page.route('https://nominatim.openstreetmap.org/**',route=>route.fulfill({json:{address:{country_code:'it'}}}));
    for(const fixture of [{"name":"Piazza Superga","origin":"45.0670567, 7.8505421","points":["56687*1","56687*2"],"ids":["686bba1b57b1843a36ab400e","686bc43657b1843a36ab631c"]},{"name":"Interporto Palazzina Doganale","origin":"44.61182, 11.375819","points":["IT*EWI*EEW047402*1","IT*EWI*EEW047402*2","IT*EWI*EEW047401*1","IT*EWI*EEW047401*2"],"ids":["66a2419054cad20541f52add","66a2432954cad20541f52d93"]},{"name":"Caponago","origin":"45.569398, 9.365862","points":["IT*EWI*EEW006301*1","IT*EWI*EEW006301*2","IT*EWI*EEW006302*1","IT*EWI*EEW006302*2","IT*EWI*EEW006303*1","IT*EWI*EEW006303*2"],"ids":["65fc0235794bc404aea8a0ef","65fc0238794bc404aea8a0f0","65fc023b794bc404aea8a0f1"],"requireVisible":true},{"name":"Ostiense Ewiva","origin":"41.866052, 12.480057","points":["IT*EWI*EEW092701*1","IT*EWI*EEW092701*2","IT*EWI*EEW092702*1","IT*EWI*EEW092702*2","IT*EWI*EEW092703*1","IT*EWI*EEW092703*2"],"ids":["66a2437954cad20541f52e0b","66a2437a54cad20541f52e0d","66a2437b54cad20541f52e10"],"requireVisible":true,"distinct":["66a2464b54cad20541f53100","68e382714b980e178a3b5292"]}]){
      for(const [id,value] of Object.entries({simOrigin:fixture.origin,simMaxDistance:'1',simNow:'20',simTarget:'80',simDate:'2026-12-16',simTime:'14:30'}))
        await page.locator('#'+id).fill(value);
      const proof=await page.evaluate(async({name,ids,distinct})=>{
        const area=await window.compare();
        while(document.querySelector('.v9-more-stations'))document.querySelector('.v9-more-stations').click();
        const shell=window.TCCV9ProductionShell;
        const stations=(area?.stations||[]).filter(s=>ids.some(id=>s.id?.endsWith(id)||s.sourceStationId===id));
        const points=stations.flatMap(s=>(s.evses||[]).flatMap(e=>e.pdcIds?.length?e.pdcIds:[e.officialEvseId||e.sourceEvseId||e.id])).filter(Boolean).sort();
        const cards=shell.stationCards(stations.map(station=>({station:{...station,sharedSiteKey:shell.sharedLocationKey(station)}})));
        const all=[...document.querySelectorAll('#results .v9-result-card')];
        const exact=new Set(stations.map(s=>s.id));
        const getIds=el=>[el.dataset.v9StationId,...(el.dataset.v9ZoneIds||'').split(' ')].filter(Boolean);
        const shown=all.filter(el=>getIds(el).some(id=>exact.has(id)));
        const shownIds=[...new Set(shown.flatMap(getIds))].sort();
        const sameLabel=all.filter(el=>el.textContent.toLowerCase().includes(name.toLowerCase())).length;
        return {sourceStations:stations.map(s=>s.id),points,cardPoints:cards.map(c=>c.pointCount),rendered:shown.length,shownIds,sameLabel,
          distinct:(distinct||[]).filter(id=>all.some(el=>el.dataset.v9StationId?.endsWith(id)&&!getIds(el).some(key=>exact.has(key)))),
          width:innerWidth,overflow:document.documentElement.scrollWidth>innerWidth};
      },fixture);
      console.log('Exact 390px Italian inventory replay',JSON.stringify({name:fixture.name,...proof}));
      assert.equal(proof.sourceStations.length,fixture.ids.length,fixture.name);
      assert.deepEqual(proof.points,[...fixture.points].sort(),fixture.name);
      assert.deepEqual(proof.cardPoints,[fixture.points.length],fixture.name);
      // A site may remain outside ranked results if no scoped offer exists.
      if(fixture.requireVisible)assert.equal(proof.rendered,1,fixture.name);
      else assert.ok(proof.rendered<=1,fixture.name);
      if(proof.rendered)assert.deepEqual(proof.shownIds,[...proof.sourceStations].sort(),fixture.name);
      if(fixture.distinct)assert.deepEqual(proof.distinct,fixture.distinct,fixture.name);
      assert.equal(proof.width,390);
      assert.equal(proof.overflow,false,fixture.name);
    }
  }finally{await page.setViewportSize(viewport);}
}

async function checkMennorode(page){
  const viewport=page.viewportSize();
  await page.setViewportSize({width:390,height:844});
  try {
    await page.unroute('https://nominatim.openstreetmap.org/**');
    await page.route('https://nominatim.openstreetmap.org/**',route=>route.fulfill({json:{address:{country_code:'nl'}}}));
    await page.locator('#v9AllNetworks').click();
    for(const [id,value] of Object.entries({simOrigin:'52.278978, 5.805931',simMaxDistance:'2',simNow:'20',simTarget:'80',simDate:'2026-12-16',simTime:'14:30'}))
      await page.locator('#'+id).fill(value);
    const proof=await page.evaluate(async()=>{
      const area=await window.compare();
      for(let i=0;i<30&&document.querySelector('.v9-more-stations');i++)document.querySelector('.v9-more-stations').click();
      const sites=[...document.querySelectorAll('.v9-result-card')].filter(el=>el.querySelector('b')?.textContent?.includes('Hotel Mennorode'));
      const exact=['62ce9bdb4fbf25847c00e495','62ceba7779bdf00aa52da7db','62cebb0a6042710825cb109d','62cebb89c2028df8e32662c6'];
      const sources=(area?.stations||[]).filter(s=>exact.some(x=>s.id?.endsWith(x)||s.sourceStationId?.endsWith(x)));
      return {cards:sites.length,points:sites.flatMap(el=>[...el.querySelectorAll('.v9-pdc-detail')]).length,
        counts:sources.map(s=>(s.evses||[]).length).sort((a,b)=>a-b), sourceOffers:sources.reduce((n,s)=>n+(s.offers||[]).length,0),
        overflow:document.documentElement.scrollWidth>innerWidth};
    });
    console.log('Hotel Mennorode 390px preview',JSON.stringify(proof));
    assert.deepEqual(proof.counts,[2,2,4,6]);
    assert.ok(proof.sourceOffers>=14);
    assert.equal(proof.cards,1);
    assert.equal(proof.points,14);
    assert.equal(proof.overflow,false);
  }finally{await page.setViewportSize(viewport);}
}

async function checkDole(page){
  await page.locator('#simOrigin').fill('47.10925, 5.51027');
  await page.locator('#simMaxDistance').fill('1');
  const result=await page.evaluate(async()=>{
    const area=await window.compare();
    while(document.querySelector('.v9-more-stations'))document.querySelector('.v9-more-stations').click();
    const site=station=>station?.id?.startsWith('FR:national:FROTHPOTHR686');
    const cards=[...document.querySelectorAll('#results .v9-result-card')].filter(el=>el.textContent.includes('9 RUE LEON BEL'));
    const points=cards.flatMap(el=>[...el.querySelectorAll('.v9-pdc-detail')]);
    return {cards:cards.length,map:(area.mapStations.length?area.mapStations:area.mapRankingRows.map(row=>row.station)).filter(site).length,
      ids:points.map(el=>el.querySelector('summary').textContent),
      states:points.map(el=>el.querySelector('[data-v9-lane-label="Electra"]')?.dataset.v9TariffState)};
  });
  console.error('Intermarché Dole',JSON.stringify(result));
  assert.equal(result.cards,1);
  assert.equal(result.map,1);
  assert.equal(new Set(result.ids).size,10);
  assert.equal(result.states.length,10);
  assert.ok(result.states.every(state=>state==='missing'));
  return result;
}

// Independent oracle for the signed native Electra energy scope (not an engine call).
const ELECTRA_BOIS_BASELINE={artifactId:17670985073,archiveSha256:'77cd881c2465a4504a2decc58954338166be5109c07a4e2d6f7c44c5645ac5f6'};
const ELECTRA_POLICY='electra_direct_energy_scope_v1';
const ELECTRA_IDS=['FRELCE2EV6','FRELCE85DQ'];
const HEX64=/^[a-f0-9]{64}$/;
function exactEnergyGrid(o){
  const p=o.pricing;
  assert.equal(p.type,'component_groups');assert.equal(p.priceSelectionBasis,'session_start_local_time');
  assert.equal(p.timeZone,'Europe/Paris');assert.equal(p.componentGroups.length,1);
  assert.equal(p.componentGroups[0].kind,'ENERGY');
  const cells=Array.from({length:7},()=>Array(1440).fill(null));
  const minute=t=>{assert.match(t,/^(?:[01][0-9]|2[0-3]):[0-5][0-9]$|^24:00$/);const [h,m]=t.split(':').map(Number);return h*60+m;};
  for(const rule of p.componentGroups[0].rules){
    assert.deepEqual(Object.keys(rule).sort(),['days','end','pricePerKwh','scope','start']);
    assert.ok(Number.isFinite(rule.pricePerKwh)&&rule.pricePerKwh>=0&&rule.pricePerKwh<=100);
    const a=minute(rule.start),b=minute(rule.end);
    assert.ok(b>a);assert.equal(rule.scope,a===0&&b===1440?'allDay':'timeWindow');
    assert.ok(Array.isArray(rule.days)&&rule.days.length&&new Set(rule.days).size===rule.days.length);
    for(const d of rule.days){assert.ok(Number.isInteger(d)&&d>=0&&d<=6);
      for(let m=a;m<b;m++){assert.equal(cells[d][m],null,'energy windows overlap');cells[d][m]=rule.pricePerKwh;}}
  }
  assert.ok(cells.every(d=>d.every(x=>x!==null)),'energy week incomplete');
  return cells;
}
function exactBoisScope(offers,served,id){
  const matching=offers.filter(o=>o.metadata?.electraDirectCongestionUnverified===true&&o.evseIds?.includes(id));
  assert.ok(matching.length<=1,'multiple exact native prices for '+id);
  if(!matching.length)return null;
  const o=matching[0],m=o.metadata,r=m.sourceReceipt;
  assert.equal(o.provider,'Electra');assert.equal(o.kind,'direct');assert.equal(o.currency,'EUR');
  assert.equal(o.sourceId,'france-electra-direct-exact');assert.equal(o.verifiedScope,'exact_evse');
  assert.deepEqual(o.connectorKinds,['DC']);assert.equal(o.directOperatorOnly,true);
  assert.equal(m.verified,true);assert.equal(m.energyQualificationPolicy,ELECTRA_POLICY);
  assert.equal(m.identityMode,'exact_national_irve_pdc_historical_public_station');
  assert.ok(m.panStationId&&m.tariffId&&m.sourceLocationId===m.publicLocationId);
  assert.ok(o.stationIds.includes(m.panStationId));
  assert.ok(Number.isSafeInteger(r.artifactId)&&r.artifactId>0&&HEX64.test(r.archiveSha256));
  assert.ok(Number.isSafeInteger(r.runId)&&r.runId>0&&Number.isSafeInteger(r.jobId)&&r.jobId>0);
  assert.equal(o.id,'electra-direct-exact:'+m.panStationId+':'+m.tariffId+':live-'+r.archiveSha256.slice(0,12));
  assert.equal(m.collectedAt,r.generatedAt);assert.ok(Date.parse(r.generatedAt)<=Date.parse(served.generatedAt));
  const latest=r.artifactId===served.artifactId;
  assert.equal(r.archiveSha256===served.archiveSha256,latest);
  if(latest)for(const k of ['runId','jobId','sourceCommit','generatedAt','partialSource'])assert.equal(r[k],served[k]);
  const cells=exactEnergyGrid(o),rate=cells[3][22*60+14];
  // The exact deployed bridge gives Smart a EUR 0.20 energy discount, only
  // where there is exactly one verified direct base for the entire station.
  const bases=offers.filter(b=>b.stationIds?.includes(m.panStationId)&&b.id.startsWith('electra-direct-exact:')&&b.kind==='direct'&&b.currency==='EUR'&&b.metadata?.verified===true&&!b.metadata?.tariffAmbiguous&&!b.metadata?.incompletePricingReason);
  const smart=bases.length===1&&cells.every(d=>d.every(x=>x>=.20))?Math.round((rate-.20)*1e6)/1e6:null;
  if(r.artifactId===ELECTRA_BOIS_BASELINE.artifactId){
    assert.equal(r.archiveSha256,ELECTRA_BOIS_BASELINE.archiveSha256);
    assert.equal(m.tariffId,'ce0656ed-0f55-44b5-93cf-b440fde363b0');
    assert.equal(rate,.54);if(smart!==null)assert.equal(smart,.34);
  }
  return {offerId:o.id,artifactId:r.artifactId,latest,rate,smart};
}
function testDynamicBoisOracle(offers,served){
  const current=offers.find(o=>o.metadata?.electraDirectCongestionUnverified===true&&o.evseIds?.includes(ELECTRA_IDS[0]));
  if(!current)return;
  const fixture=structuredClone(current),r=fixture.metadata.sourceReceipt;
  const next={...r,artifactId:Math.max(r.artifactId,served.artifactId)+1,archiveSha256:'b'.repeat(64),generatedAt:'2099-01-01T00:00:00Z'};
  fixture.metadata.sourceReceipt=next;fixture.metadata.collectedAt=next.generatedAt;
  fixture.id=fixture.id.replace(/:live-[a-f0-9]{12}$/ ,':live-'+next.archiveSha256.slice(0,12));
  for(const g of fixture.pricing.componentGroups)for(const q of g.rules)q.pricePerKwh=.61;
  const proof=exactBoisScope([fixture],next,ELECTRA_IDS[0]);
  assert.equal(proof.rate,.61);assert.equal(proof.smart,.41);assert.equal(proof.latest,true);
  assert.equal(exactBoisScope([fixture],{...next,artifactId:next.artifactId+1,archiveSha256:'c'.repeat(64)},ELECTRA_IDS[0]).latest,false);
  assert.throws(()=>exactBoisScope([fixture,fixture],next,ELECTRA_IDS[0]),/multiple exact/);
  const bad=structuredClone(fixture);bad.pricing.componentGroups[0].rules.pop();
  assert.throws(()=>exactBoisScope([bad],next,ELECTRA_IDS[0]),/incomplete/);
  assert.throws(()=>exactBoisScope([fixture],{...next,generatedAt:'2000-01-01T00:00:00Z'},ELECTRA_IDS[0]));
  assert.equal(exactBoisScope([],next,ELECTRA_IDS[0]),null);
}
async function checkFreshBois(page){
  // The new native tariff proof is exact-PDC, distinct from legacy station-wide and eMSP data.
  const origin='http://127.0.0.1:8765';
  const manifest=await (await fetch(origin+'/manifest.json')).json();
  const sha=b=>createHash('sha256').update(b).digest('hex');
  const bytes=async p=>{const r=await fetch(origin+'/'+p);assert.equal(r.status,200);const b=Buffer.from(await r.arrayBuffer());assert.equal(sha(b),manifest.files.find(x=>x.path===p)?.sha256);return b;};
  const sourcePath='snapshot-inputs/FR/direct/electra_exact_direct_offers.json';
  const sourceBytes=await bytes(sourcePath);
  const receipts=JSON.parse(await bytes('snapshot-inputs/source-renewals.json'));
  const r=receipts.sources.find(x=>x.id==='france-electra-direct-exact').served;
  assert.ok(Number.isSafeInteger(r.artifactId)&&r.artifactId>0&&HEX64.test(r.archiveSha256));
  assert.equal(r.state,'partial');assert.equal(r.derived.pricingCoverage,'energy_only_congestion_unverified');
  assert.equal(r.derived.policy,'electra_direct_energy_scope_v1');
  assert.equal(r.files[sourcePath],sha(sourceBytes));
  const source=JSON.parse(sourceBytes),offers=source.offers;
  assert.deepEqual(source.directOffers,offers);
  assert.ok(r.derived.stationScopes>0&&r.derived.pdcCount>0);
  assert.equal(source.stats.nativeExactEnergyScopes.receipt.artifactId,r.artifactId);
  assert.equal(source.stats.nativeExactEnergyScopes.receipt.archiveSha256,r.archiveSha256);
  assert.equal(source.stats.nativeExactEnergyScopes.pdcs,r.derived.pdcCount);
  assert.equal(source.stats.nativeExactEnergyScopes.stationScopes,r.derived.stationScopes);
  const exact=Object.fromEntries(ELECTRA_IDS.map(id=>[id,exactBoisScope(offers,r,id)]));
  testDynamicBoisOracle(offers,r);
  if(r.artifactId===ELECTRA_BOIS_BASELINE.artifactId)assert.ok(ELECTRA_IDS.every(id=>exact[id]?.latest),'baseline exact Bois PDC scope missing');
  assert.equal(await page.locator('.v9-search-location > #routeButton').isVisible(),true);
  assert.equal(await page.locator('#compare .card > button[onclick="compare()"]').isVisible(),true);
  await page.locator('#v9AllNetworks').click();
  for(const [id,value] of Object.entries({simOrigin:'48.79869, 2.03472',simMaxDistance:'1',simNow:'20',simTarget:'80',simDate:'2026-12-23',simTime:'22:14'}))
    await page.locator('#'+id).fill(value);
  await page.evaluate(()=>window.TCCV9ProductionShell.saveSelectedSubscriptions(window,['electra-plus-smart']));
  const quotes=await page.evaluate(async()=>{
    await window.compare();
    while(document.querySelector('.v9-more-stations'))document.querySelector('.v9-more-stations').click();
    const out={};
    for(const id of ['FRELCE2EV6','FRELCE85DQ']){
      const point=[...document.querySelectorAll('#results .v9-pdc-detail')].find(el=>el.querySelector('summary')?.textContent.includes(id));
      out[id]=[...(point?.querySelectorAll('[data-v9-lane-label]')||[])].map(e=>({label:e.dataset.v9LaneLabel,state:e.dataset.v9TariffState,total:+e.dataset.v9EffectiveTotal,text:e.textContent}));
    }
    return out;
  });
  const kwh=45+2.5*.15;
  for(const id of ELECTRA_IDS){
    const scope=exact[id];
    if(!scope){
      // No exact native offer: the old source may still legitimately price
      // this connector, but cannot be claimed as freshly qualified.
      assert.ok(!quotes[id].some(q=>['Direct','Electra+ Smart'].includes(q.label)&&/Frais de congestion non vérifiés/.test(q.text)));
      continue;
    }
    for(const [label,rate] of [['Direct',scope.rate],['Electra+ Smart',scope.smart]]){
      if(rate===null){assert.notEqual(quotes[id].find(x=>x.label===label)?.state,'priced');continue;}
      const q=quotes[id].find(x=>x.label===label);
      assert.equal(q?.state,'priced');
      assert.ok(Math.abs(q.total-kwh*rate)<.005,JSON.stringify(q));
      assert.match(q.text,/Frais de congestion non vérifiés/);
      assert.ok(q.text.includes(scope.offerId),'Displayed offer must match exact signed scope');
    }
    const emsp=quotes[id].find(x=>x.label==='Electra');
    if(emsp)assert.doesNotMatch(emsp.text,/electra-direct-exact:|Frais de congestion non vérifiés/);
  }
  const guardedId=ELECTRA_IDS.find(id=>exact[id]);
  if(guardedId){
  await page.locator('#simTarget').fill('90');
  await page.evaluate(async()=>{await window.compare();});
  const direct=page.locator('.v9-pdc-detail').filter({hasText:guardedId}).locator('[data-v9-lane-label="Direct"]').first();
  assert.notEqual(await direct.getAttribute('data-v9-tariff-state'),'priced');
  assert.match(await direct.textContent(),/Frais de congestion non vérifiés/);
  const global=page.locator('#v9GlobalCongestion');
  await global.uncheck();
  await page.waitForFunction(id=>[...document.querySelectorAll('.v9-pdc-detail')].find(e=>e.querySelector('summary')?.textContent.includes(id))?.querySelector('[data-v9-lane-label="Direct"]')?.dataset.v9TariffState==='priced',guardedId);
  await global.check();
  }
  await page.evaluate(()=>window.TCCV9ProductionShell.saveSelectedSubscriptions(window,[]));
  await page.locator('#simTarget').fill('80');
  console.log('Native Direct Bois signed scopes and browser results (retained is not fresh)',JSON.stringify({exact,quotes}));
}

async function checkBois(page){
  if(process.env.TCC_EXACT_FRESH_ELECTRA==='1')return checkFreshBois(page);
  assert.equal(await page.locator('.v9-search-location > #routeButton').isVisible(),true);
  assert.equal(await page.locator('#compare .card > button[onclick="compare()"]').isVisible(),true);
  await page.locator('#v9AllNetworks').click();
  for(const [id,value] of Object.entries({simOrigin:'48.79869, 2.03472',simMaxDistance:'1',simNow:'20',simTarget:'80',simDate:'2026-12-12',simTime:'09:45'}))
    await page.locator('#'+id).fill(value);
  const proof=await page.evaluate(async()=>{
    const area=await window.compare();
    while(document.querySelector('.v9-more-stations'))document.querySelector('.v9-more-stations').click();
    const quotes={};
    for(const evse of ['FRIZFEFAST40411','FRIZFEFAST40413','FRIZFEFAST40412','FRELCE2EV6']){
      const point=[...document.querySelectorAll('#results .v9-pdc-detail')].find(el=>el.querySelector('summary').textContent.includes(evse));
      quotes[evse]=[...(point?.querySelectorAll('[data-v9-lane-label]')||[])].map(el=>({
        label:el.dataset.v9LaneLabel,total:el.dataset.v9EffectiveTotal,days:el.textContent.includes('sam.'),platform:el.textContent.includes('electra-platform:')}));
    }
    return {quotes,country:area?.query?.countryCode,ids:(area?.stations||[]).map(s=>s.id).slice(0,12)};
  });
  console.log('Bois-d’Arcy',JSON.stringify(proof));
  for(const [id,rows] of Object.entries(proof.quotes)){
    const izivia=id.startsWith('FRIZ');
    for(const label of izivia?['Direct']:['Direct','Electra']){
      const row=rows.find(r=>r.label===label&&(label!=='Electra'||r.platform));
      // 75 kWh × 60% plus the mocked 2.5 km approach at 15 kWh / 100 km.
      const kwh=45+2.5*.15;
      const base=izivia?Math.ceil(kwh)*.30:kwh*.49;
      if(izivia&&id.endsWith('12'))assert.ok(Number(row?.total)>base);
      else assert.equal(Number(row?.total),Number(base.toFixed(6)),id+' '+label);
      if(!izivia)assert.ok(row.days);
    }
  }
  await page.locator('#simTarget').fill('95');
  await page.evaluate(async()=>{await window.compare();});
  const card=page.locator('.v9-result-card').filter({hasText:'FRELCE2EV6'});
  const toggle=card.locator('.v9-card-congestion');
  const lane=card.locator('.v9-pdc-detail').filter({hasText:'FRELCE2EV6'}).locator('[data-v9-lane-label="Direct"]').first();
  const totals=await lane.evaluate(el=>({...el.dataset}));
  assert.ok(+totals.v9IncludedTotal>+totals.v9ExcludedTotal,JSON.stringify(totals));
  for(const included of [false,true]){
    const previous=await toggle.elementHandle();
    await toggle.click();
    await previous.waitForElementState('hidden');
    assert.equal(await toggle.isChecked(),included);
    assert.equal(await lane.getAttribute('data-v9-effective-total'),included?totals.v9IncludedTotal:totals.v9ExcludedTotal);
  }
  await page.locator('#simUnplugTime').fill('12:00');
  assert.ok(await toggle.isDisabled());
  assert.ok(await page.locator('#v9GlobalCongestion').isDisabled());
  await page.evaluate(async()=>{await window.compare();});
  assert.equal(await page.locator('#results .v9-card-congestion,#results .v9-congestion-toggle').count(),0);
  await page.locator('#simUnplugTime').fill('');
  await page.locator('#simTarget').fill('80');
  // The card is a local preview. Only the battery control changes the zone.
  const kfc=await page.evaluate(async()=>{
    sessionStorage.setItem('tcc-v9-country:48.770,2.491','FR');
    document.getElementById('simOrigin').value='48.769933, 2.490658';
    document.getElementById('simMaxDistance').value='1';
    document.getElementById('simTarget').value='100';
    const global=document.getElementById('v9GlobalCongestion');
    const card=()=>document.querySelector('[data-v9-station-id="FR:national:FRELCP13642682"].v9-result-card');
    const state=area=>({
      rank:area.mapRankingRows.find(r=>r.station.id==='FR:national:FRELCP13642682').total,
      order:[...document.querySelectorAll('#results .v9-result-card')].map(c=>c.dataset.v9StationId),
      prices:['Direct','Electra'].map(l=>+card().querySelector('[data-v9-lane-label="'+l+'"]').dataset.v9EffectiveTotal),
      included:global.checked
    });
    let area=await window.compare();
    const before=state(area);
    card().querySelector('.v9-card-congestion').click();
    const local=state(area);
    async function switchAll(){
      const original=window.compare;
      let promise;
      window.compare=()=>promise=original.call(window);
      try{global.click();area=await promise;}finally{window.compare=original;}
      return state(area);
    }
    const without=await switchAll();
    card().querySelector('.v9-card-congestion').click();
    const preview=state(area);
    const restored=await switchAll();
    document.getElementById('simTarget').value='80';
    return {before,local,without,preview,restored};
  });
  console.log('BONNEUIL',JSON.stringify(kfc));
  assert.deepEqual(kfc.before.order,kfc.local.order);
  assert.deepEqual(kfc.without.order,kfc.preview.order);
  assert.equal(kfc.before.rank,kfc.local.rank);
  assert.equal(kfc.without.rank,kfc.preview.rank);
  assert.ok(kfc.before.rank>kfc.without.rank);
  assert.deepEqual(kfc.restored,kfc.before);
  for(const i of [0,1]){
    assert.ok(kfc.before.prices[i]>kfc.local.prices[i]);
    assert.equal(kfc.local.prices[i],kfc.without.prices[i]);
    assert.equal(kfc.preview.prices[i],kfc.before.prices[i]);
  }
  return proof;
}

const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
const page=await browser.newPage({timezoneId:'Europe/Paris',serviceWorkers:'block'});
await page.addInitScript(()=>{localStorage.setItem('tccDefaultOrigin','47.61764, 9.2688');localStorage.setItem('tccMaxDistanceKm','100');});
const failures=[],mockCalls={reverse:0,route:0},consoleMessages=[],requestFailures=[];
page.on('pageerror',e=>failures.push(e.message));
page.on('console',msg=>consoleMessages.push(msg.type()+': '+msg.text()));
page.on('requestfailed',req=>requestFailures.push(req.url()+' :: '+(req.failure()?.errorText||'unknown')));
page.on('response',r=>{
  // The shell probes these optional overlays and has explicit fallbacks.
  if(/\/runtime\/data\/v9\/(?:electra-direct-france|base-dates)\.json$/.test(new URL(r.url()).pathname))return;
  if(r.status()>=400&&new URL(r.url()).origin==='http://127.0.0.1:8765'&&/\/(?:runtime\/assets\/v9|runtime\/data\/v9|snapshot-inputs\/)/.test(r.url()))
    failures.push('critical local HTTP '+r.status()+': '+r.url());
});
await page.route('https://nominatim.openstreetmap.org/**',route=>{
  const url=new URL(route.request().url());
  if(url.pathname.endsWith('/reverse')){
    mockCalls.reverse++;
    return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({address:{country_code:'ch'},display_name:'Altnau, Schweiz'})});
  }
  return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify([{lat:'47.61764',lon:'9.2688',display_name:'Altnau, Schweiz'}])});
});
await page.route('https://router.project-osrm.org/**',route=>{
  mockCalls.route++;
  return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({code:'Ok',routes:[{distance:2500,duration:300}]})});
});
let shellState=null;
try{
  await page.goto('http://127.0.0.1:8765/v9-production-shell/',{waitUntil:'domcontentloaded',timeout:45000});
  await page.waitForFunction(()=>!!window.__TCC_V9_SHELL__,null,{timeout:30000});
  // Frozen RC1 still contains the stable PWA update checker, which may perform
  // one versioned self-reload shortly after pageshow. Let that settle, then
  // require the V9 shell and stable data bootstrap again before interacting.
  await page.waitForTimeout(1200);
  await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready===true||window.__TCC_V9_SHELL__?.error,null,{timeout:120000});
  shellState=await page.evaluate(()=>({marker:window.__TCC_V9_SHELL__,config:window.__TCC_V9_SHELL_CONFIG__,compareType:typeof window.compare,operatorFilter:!!document.querySelector('#simOperatorFilter')}));
  assert.equal(shellState.marker?.error,undefined,shellState);
  assert.equal(shellState.marker?.ready,true,shellState);
  assert.equal(shellState.operatorFilter,true,shellState);
  await page.evaluate(()=>{
    document.querySelector('nav button[data-tab="compare"]')?.click();
    document.getElementById('compare')?.classList.add('active');
    document.querySelectorAll('details.v9-filter-group').forEach(group=>{group.open=true;});
  });
  assert.equal(await page.locator('#v9TeslaOnly').textContent(),'Tesla uniquement');
  assert.equal(await page.locator('#v9AllNetworks').textContent(),'Tous les réseaux');
  assert.equal(await page.evaluate(()=>window.TCCV9ProductionShell.readInputs(window).operatorMode),'all','All networks are selected on first page load');
  assert.equal(await page.locator('#v9OperatorDropdown').count(),1,'operator dropdown is available');
  assert.equal(await page.locator('#v9OperatorDropdown > summary').isVisible(),true,'CPO multi-selection summary is visible');
  assert.equal(await page.locator('#v9OperatorDropdown').evaluate(el=>el.tagName.toLowerCase()),'details','CPO selection is a compact expandable menu');
  assert.equal(await page.locator('#simPowerAc').count(),1,'AC checkbox is beside power range');
  assert.equal(await page.locator('#simPowerDc').count(),1,'DC checkbox is beside power range');
  assert.equal(await page.locator('#simRanking').inputValue(),'costPerKm','First search ranks by cost per recovered km');
  assert.equal(await page.locator('header h1').textContent(),'⚡ Tesla Charge Companion');
  assert.equal(await page.locator('header #globalSyncBadge').isVisible(),false);
  for (const width of [320,390,1280]){
    const viewport=page.viewportSize();
    await page.setViewportSize({width,height:viewport.height});
    const layout=await page.evaluate(()=>{
      const a=document.querySelector('.v9-inline-filters .v9-power-filter'),b=document.querySelector('.v9-inline-filters #simRanking');
      if(!a||!b)return null;
      const left=a.getBoundingClientRect(),right=b.parentElement.getBoundingClientRect();
      return {inline:Math.abs(left.top-right.top)<=1&&left.right<=right.left,visible:left.width>0&&right.width>0,overflow:right.right>innerWidth};
    });
    assert.deepEqual(layout,{inline:true,visible:true,overflow:false},'Recharge and ranking stay side by side at '+width+'px');
    await page.setViewportSize(viewport);
  }
  assert.equal(await page.locator('details.v9-filter-group #simRanking').count(),0);
  assert.equal(await page.locator('details.v9-filter-group #simPowerAc').count(),0);

  assert.equal(await page.evaluate(()=>{
    const address=document.querySelector('#simOrigin')?.parentElement;
    const distance=document.querySelector('#simMaxDistance')?.parentElement;
    return !!distance && address?.nextElementSibling===distance;
  }),true,'Search radius is immediately beside the address');
  await page.waitForFunction(()=>document.querySelector('#results')?.textContent?.includes('Saisis une adresse'),null,{timeout:30000});
  await page.locator('#simOrigin').fill('47.61764, 9.2688');
  await page.locator('#v9TeslaOnly').click();
  await page.locator('#simMaxDistance').fill('100');
  await page.locator('#simNow').fill('20');
  await page.locator('#simTarget').fill('80');
  assert.equal(await page.locator('#simOrigin').inputValue(),'47.61764, 9.2688');
  await page.evaluate(()=>{ window.compare(); });
  await page.waitForFunction(()=>{
    const status=document.querySelector('#routeStatus')?.textContent||'';
    const list=document.querySelector('#results')?.textContent||'';
    return status.includes('Moteur V9 canary')&&list.length>30;
  },null,{timeout:120000,polling:1000});
  const result=await page.evaluate(()=>({
    status:document.getElementById('routeStatus')?.textContent,
    cards:document.querySelectorAll('#results .box').length,
    text:document.getElementById('results')?.innerText?.slice(0,500),
    diagnostics:JSON.parse(localStorage.getItem('tccV9ProductionShellDiagnosticsV1')||'[]').slice(0,2)
  }));
  // Issue #128: inspect tariff/PDC markup from the actual V9 engine result,
  // not an isolated fixture injected into the document.
  const integrated=await page.evaluate(()=>{
    const cards=[...document.querySelectorAll('#results .v9-result-card')];
    const powers=[...document.querySelectorAll('#results .v9-power-group')];
    const pdcDetails=[...document.querySelectorAll('#results .v9-pdc-detail')];
    const lanes=[...document.querySelectorAll('#results .v9-tariff-row')];
    return {cards:cards.length,powers:powers.length,pdcs:pdcDetails.length,
      tariffStates:lanes.reduce((counts,element)=>{const key=element.dataset.v9TariffState||'unspecified';counts[key]=(counts[key]||0)+1;return counts;},{}),
      overflow:document.documentElement.scrollWidth>innerWidth};
  });
  assert.ok(integrated.cards>0,'Integrated journey must render station cards');
  assert.ok(integrated.powers>0,'Integrated journey must retain power groups');
  assert.ok(integrated.pdcs>0,'Integrated journey must retain PDC details');
  assert.equal(integrated.overflow,false,'Integrated desktop journey must not overflow horizontally');
  const firstPower=page.locator('#results .v9-power-group').first();
  await firstPower.evaluate(el=>el.open=true);
  const firstPdc=firstPower.locator('.v9-pdc-detail').first();
  await firstPdc.evaluate(el=>el.open=true);
  const visibleTariffs=firstPdc.locator('.v9-tariff-row');
  assert.ok(await visibleTariffs.count()>=3,'Each integrated PDC must keep independent tariff lanes');
  for(const lane of ['Direct','Electra','Electroverse']){
    assert.ok(await firstPdc.locator('.v9-tariff-row').filter({has:page.locator('.v9-lane-heading').filter({hasText:lane})}).count()>0,
      'Integrated PDC is missing '+lane+' lane');
  }
  await page.locator('.v9-view-map').click();
  assert.ok(await page.locator('#v9MapZones img[src*="tile.openstreetmap.org"]').count()>0,'Geographic map must load OpenStreetMap tile images');
  assert.ok(await page.locator('#v9MapZones .v9-map-marker').count()>0,'Geographic map must retain station markers');
  assert.ok(await page.locator('#v9MapZones .v9-map-marker').filter({hasText:/\d+,\d{2} CHF/}).count()>0,
    'Swiss map markers must show the simulated session total in CHF');
  await page.locator('#v9MapZones .v9-map-marker').first().click();
  if(await page.locator('#v9MapSelected .v9-map-choice').count())await page.locator('#v9MapSelected .v9-map-choice').first().click();
  assert.equal(await page.locator('#v9MapSelected').isVisible(),true,'Selecting a marker reveals the charging station');
  assert.ok((await page.locator('#v9MapSelected').innerText()).length>20,'Selected map point includes tariff details');
  await page.locator('.v9-map-open-row').click();
  assert.equal(await page.locator('#results').isVisible(),true,'Map selection can open the station result');
  await page.locator('#v9AllNetworks').click();
  await page.evaluate(()=>window.compare());
  await page.waitForFunction(()=>document.querySelectorAll('#v9OperatorDropdown input[type=checkbox]').length>1,null,{timeout:120000});
  await page.locator('#v9OperatorDropdown > summary').click();
  assert.equal(await page.locator('#v9OperatorDropdown').evaluate(el=>el.open),true,'Operator menu opens before selection');
  const choices=page.locator('#v9OperatorDropdown input[type="checkbox"]');
  assert.ok(await choices.count()>1,'Network selector must expose multiple choices beside shortcut buttons');
  const networkSearch=page.locator('#v9OperatorDropdown input[type="search"]');
  await networkSearch.fill('aucun-opérateur-v9-test');
  assert.equal(await page.locator('.v9-operator-empty').isVisible(),true);
  assert.equal(await page.locator('#v9OperatorDropdown input[type="checkbox"]:visible').count(),0);
  await networkSearch.fill('');
  await choices.nth(0).check();await choices.nth(1).check();
  assert.equal(await page.evaluate(()=>window.TCCV9ProductionShell.readInputs(window).operatorMode),'selected','Network edits apply immediately');
  await choices.nth(0).uncheck();
  assert.equal(await choices.nth(0).isChecked(),false,'Network checkbox changes apply immediately');
  assert.equal(await page.locator('.v9-operator-apply,.v9-operator-cancel').count(),0);
  await page.evaluate(()=>{
    window.__subscriptionApplyCalls=0;
    window.TCCV9ProductionShell.renderSubscriptionSelector({
      document:window.document,localStorage:window.localStorage,
      setTimeout:window.setTimeout.bind(window),clearTimeout:window.clearTimeout.bind(window),
      compare:()=>{window.__subscriptionApplyCalls++;}
    },[
      {id:'fastned-gold',label:'Fastned Gold',provider:'Fastned',monthlyFeeEur:5.99},
      {id:'atlante-go',label:'Atlante Go',provider:'Atlante',monthlyFeeEur:9.99}
    ],'FR',[]);
  });
  const subscriptions=page.locator('#v9SubscriptionChoices input[type=checkbox]');
  assert.equal(await subscriptions.count(),2,'subscription plans appear in the compact multiple-choice list');
  await page.locator('.v9-subscription-list > summary').click();
  await subscriptions.nth(0).check();await subscriptions.nth(1).check();
  assert.deepEqual(await page.evaluate(()=>window.TCCV9ProductionShell.selectedSubscriptions(window)),['fastned-gold','atlante-go']);
  await page.waitForFunction(()=>window.__subscriptionApplyCalls>=1);
  await subscriptions.nth(0).uncheck();
  assert.deepEqual(await page.evaluate(()=>window.TCCV9ProductionShell.selectedSubscriptions(window)),['atlante-go']);
  await page.evaluate(()=>window.TCCV9ProductionShell.renderSubscriptionSelector({
    document:window.document,localStorage:window.localStorage,
    setTimeout:window.setTimeout.bind(window),clearTimeout:window.clearTimeout.bind(window),compare:()=>{}
  },window.TCCV9ProductionShell.subscriptionOptionsForArea({stations:[{physicalOperator:{id:'electra',name:'Electra'},offers:[]}]},'FR'),'FR',[]));
  await page.locator('.v9-subscription-list > summary').click();
  await page.locator('#v9SubscriptionChoices input[value="electra-plus-essential"]').check();
  await page.locator('#v9SubscriptionChoices input[value="electra-plus-smart"]').check();
  assert.equal(await page.locator('#v9SubscriptionChoices input[value="electra-plus-essential"]').isChecked(),false,'Electra+ plans are mutually exclusive');
  assert.equal(await page.locator('#v9SubscriptionChoices input[value="electra-plus-smart"]').isChecked(),true);
  assert.equal(await page.locator('.v9-sub-apply,.v9-sub-cancel').count(),0);
  // Verify the actual DOM toggle independently of other CPO/eMSP lanes.
  await page.evaluate(()=>{
    const ui=window.TCCV9ProductionShell;
    const st={id:'SOC80-BROWSER',physicalOperator:{name:'Electra'},evses:[{id:'EVSE-1',connectors:[{id:'CCS-1',kind:'DC',powerKw:150}]}],offers:[
      {id:'direct',provider:'Electra',kind:'direct',pricing:{type:'rules',rules:[{pricePerKwh:.5,congestionTimePerMinute:.1}]}},
      {id:'evr',provider:'Electroverse',kind:'roaming',pricing:{type:'rules',rules:[{pricePerKwh:.6}]}}
    ]};
    const quote={chargingConnectorId:'CCS-1',best:{offerId:'evr',provider:'Electroverse',kind:'roaming',total:9.5,currency:'EUR',targetCurrency:'EUR',comparable:true,result:{complete:true,totalEur:9.5}},
      alternatives:[{offerId:'direct',provider:'Electra',kind:'direct',total:10,currency:'EUR',targetCurrency:'EUR',comparable:true,result:{complete:true,totalEur:10},congestion:{available:true,totalWithoutCongestion:8,sourceCurrencyTotalWithout:8,thresholdSoc:80,thresholdSource:'default_soc80',minutes:10}}],incomplete:[]};
    const el=document.createElement('div');el.id='v9CongestionBrowserTest';el.innerHTML=ui.renderTariffs(quote,st,{EUR:1});document.body.appendChild(el);
    const direct=el.querySelector('[data-v9-lane-label="Direct"]'),other=el.querySelector('[data-v9-lane-label="Electroverse"]'),toggle=direct?.querySelector('.v9-congestion-toggle');
    if(!toggle||toggle.getAttribute('aria-pressed')!=='true'||direct.querySelector('.v9-lane-amount')?.textContent!=='Prix calculé · 10,00 €')throw Error('Congestion default UI missing');
    toggle.click();
    if(toggle.getAttribute('aria-pressed')!=='false'||direct.querySelector('.v9-lane-amount')?.textContent!=='Prix calculé · 8,00 €'||other.querySelector('.v9-lane-amount')?.textContent!=='Prix calculé · 9,50 €'||!direct.classList.contains('v9-best-tariff'))throw Error('Congestion toggle does not update the right lane');
    toggle.click();
    if(toggle.getAttribute('aria-pressed')!=='true'||direct.querySelector('.v9-lane-amount')?.textContent!=='Prix calculé · 10,00 €'||!other.classList.contains('v9-best-tariff'))throw Error('Congestion re-enable failed');
    el.remove();
  });
  assert.ok(result.cards>0,result);
  assert.equal(result.diagnostics[0]?.outcome,'v9-ok',result);
  assert.equal(result.diagnostics[0]?.countryCode,'CH',result);
  assert.ok(mockCalls.reverse>0);
  await page.route('https://nominatim.openstreetmap.org/**',route=>route.fulfill({json:{address:{country_code:'fr'}}}));
  if(process.env.GITHUB_EVENT_NAME==='pull_request'||process.env.TCC_CHECK_BOIS==='1'){await checkBois(page);await checkDole(page);await checkExactReleaseSites(page);
  await checkRobRoyDisplay(page);await checkReviewedItalyInventory(page);await checkMennorode(page);await checkSourceBoundFrance(browser);}
  assert.deepEqual(failures,[]);
  console.log(JSON.stringify({ok:true,scenario:'CH Altnau 20-80%, Tesla within 100km',...result,mockCalls,pageErrors:failures}));
}catch(err){
  const evidence=await page.evaluate(()=>({
    status:document.getElementById('routeStatus')?.textContent,
    results:document.getElementById('results')?.innerText?.slice(0,500),
    diagnostics:localStorage.getItem('tccV9ProductionShellDiagnosticsV1'),consoleMessages,requestFailures
  })).catch(()=>({consoleMessages,requestFailures}));
  evidence.shellState=shellState;
  console.error(JSON.stringify({scenarioFailure:err.message,evidence,mockCalls,pageErrors:failures}));
  throw err;
}finally{
  await browser.close();
}
