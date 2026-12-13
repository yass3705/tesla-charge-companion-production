import assert from 'node:assert/strict';
import { chromium } from 'playwright';

const url='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const locations=[['FR','Paris',48.8566,2.3522]];
const expected=process.env.TCC_EXPECTED_PUBLISH_RUN||'';
assert.match(expected,/^\d+$/u);
const expectedDataRevision=process.env.TCC_EXPECTED_DATA_REVISION||'';
if(expectedDataRevision)assert.match(expectedDataRevision,/^[a-f0-9]{40}$/u);
const dataRepository='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});

async function visit(width,height,touch){
  const context=await browser.newContext({viewport:{width,height},hasTouch:touch,serviceWorkers:'block'});
  try{
    const page=await context.newPage();
    const dataFilesByRevision=new Map();
    const bootstrapRequests=[];
    const isDataBootstrap=url=>url.startsWith(dataRepository)&&
      /(?:current|data-manifest|source-registry|vehicle-profiles)\.json(?:\?|$)/u.test(url);
    page.on('requestfailed',request=>{
      if(isDataBootstrap(request.url())){
        bootstrapRequests.push({url:request.url(),error:request.failure()?.errorText});
      }
    });
    page.on('response',response=>{
      if(isDataBootstrap(response.url())){
        bootstrapRequests.push({url:response.url(),status:response.status()});
      }
      if(!response.ok()||!response.url().startsWith(dataRepository))return;
      const path=response.url().slice(dataRepository.length).split('?')[0];
      const match=/^([a-f0-9]{40})\/(.+)$/u.exec(path);
      if(!match)return;
      const [,revision,file]=match;
      if(!dataFilesByRevision.has(revision))dataFilesByRevision.set(revision,new Set());
      dataFilesByRevision.get(revision).add(file);
    });
    // The test uses known coordinates and checks the published search/data path.
    // Avoid sending repeat routing batches to public OSRM from CI.
    await page.route('https://router.project-osrm.org/**',route=>route.abort());
    await page.route('https://nominatim.openstreetmap.org/**',route=>route.abort());
    await page.addInitScript(cities=>{
      for(const [country,,lat,lon] of cities){
        sessionStorage.setItem(`tcc-v9-country:${lat.toFixed(3)},${lon.toFixed(3)}`,country);
      }
    },locations);
    async function openSearch(){
      const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:45_000});
      assert.equal(response?.status(),200);
      await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready||window.__TCC_V9_SHELL__?.error,null,{timeout:120_000});
      const {snapshot,error}=await page.evaluate(()=>({snapshot:window.__TCC_V9_SHELL_CONFIG__?.snapshotId,
        error:window.__TCC_V9_SHELL__?.error}));
      assert.equal(error,undefined,'The deployed comparison could not start');
      assert.ok(snapshot?.endsWith('-r'+expected),`Pages serves unexpected snapshot ${snapshot}`);
      await page.evaluate(()=>{
        document.querySelector('nav button[data-tab="compare"]')?.click();
        document.getElementById('compare')?.classList.add('active');
        document.querySelectorAll('details.v9-filter-group').forEach(group=>{group.open=true;});
      });
      assert.equal(await page.locator('#simRanking').inputValue({timeout:10_000}),'costPerKm');
      assert.equal(await page.evaluate(()=>document.querySelector('#simOrigin')?.parentElement?.nextElementSibling
        ===document.querySelector('#simMaxDistance')?.parentElement),true);
      return snapshot;
    }
    const snapshot=await openSearch();
    const results=[];
    for(const [country,city,lat,lon] of locations){
      console.error(`Searching ${city} at ${width}px.`);
      try{
        await page.locator('#simOrigin').fill(`${lat}, ${lon}`,{timeout:10_000});
        await page.locator('#simMaxDistance').fill('50',{timeout:10_000});
        await page.locator('#simNow').fill('20',{timeout:10_000});
        await page.locator('#simTarget').fill('80',{timeout:10_000});
        await page.evaluate(code=>{
          window.__TCC_LIVE_PROOF__=null;
          document.querySelector('#simUnplugTime').value='';
          document.querySelector('#simTime').value='10:00';
          document.querySelector('#simDate').value='2026-12-14';
          const t=performance.now();
          window.compare().then(async area=>{
            const stations=(area?.stations||[]).filter(station=>station.countryCode===code);
            const sample=stations.flatMap(station=>{
              const evaluation=area.sessionEvaluations?.[station.id];
              const best=evaluation?.best;
              if(!best||!Number.isFinite(best.total)||!best.result?.complete)return[];
              const offer=(station.offers||[]).find(item=>item.id===best.offerId);
              return [{stationId:station.id,sourceStationId:station.sourceStationId,offerId:best.offerId,
                provider:best.provider||offer?.provider,kind:best.kind,
                total:best.total,currency:best.targetCurrency,sourceTotal:best.result.totalEur,
                sourceCurrency:best.currency,billedEnergyKwh:evaluation.billedEnergyKwh,
                evseId:best.evseId,connectorId:best.connectorId,powerKw:best.connectorPowerKw,
                evseIds:offer?.evseIds||[],connectorIds:offer?.connectorIds||[],
                components:best.result.components}];
            }).find(item=>item.evseIds.length);
            const ms=Math.round(performance.now()-t), cards=document.querySelectorAll('#results .v9-result-card').length;
            const start=performance.now(),next=await area.navigateToPage(1);
            const secondMs=Math.round(performance.now()-start);
            const page2=new Set(next.stations.map(st=>st.id));
            window.__TCC_LIVE_PROOF__={ms,secondMs,firstCards:cards,distinct:page2.size>0&&!stations.some(st=>page2.has(st.id)),ranked:area?.diagnostics.globallyRankedStationCount,
              top:area.mapRankingRows.slice(0,20).map(row=>[row.station.id,row.total]),country:area?.query?.countryCode,stations:stations.length,sample:sample||null,
              cards:document.querySelectorAll('#results .v9-result-card').length,
              sources:area?.diagnostics?.sources||{},sourceErrors:area?.diagnostics?.errors||[],
              overflow:document.documentElement.scrollWidth>innerWidth};
          }).catch(error=>{window.__TCC_LIVE_PROOF__={error:error.message};});
        },country);
        const observed=await page.waitForFunction(()=>window.__TCC_LIVE_PROOF__,null,{timeout:600_000})
          .then(result=>result.jsonValue());
        assert.equal(observed.error,undefined);
        assert.equal(observed.country,country,`Search failed in ${city}`);
        assert.ok(observed.stations>0&&observed.cards>0,`No local results in ${city}`);
        assert.equal(observed.overflow,false,`Horizontal overflow in ${city} at ${width}px`);
        console.error('BENCH '+JSON.stringify([width,observed.ms,observed.ranked,observed.cards,observed.top]));
        assert.ok(observed.ranked>160);
        assert.ok(observed.distinct);
        console.error('PAGE2 '+JSON.stringify([width,observed.secondMs]));
        await page.evaluate(()=>{
          sessionStorage.setItem('tcc-v9-country:48.799,2.035','FR');
          document.querySelector('#simOrigin').value='48.79869, 2.03472';
          document.querySelector('#simMaxDistance').value='1';
          document.querySelector('#simDate').value='2026-12-12';
          document.querySelector('#simTime').value='09:45';
        });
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
        console.error('FEES '+JSON.stringify([width,totals.v9IncludedTotal,totals.v9ExcludedTotal]));
        const access=await page.evaluate(async()=>{
          const proofs=[];
          for(const [lat,lon,site] of [[49.49532,.20282,'Safran'],[49.50396,.2063,'FRALNP25011075'],[49.49041,.15012,'FRALNP25011012'],[49.51379,.16025,'FRALNP25011034'],[49.60994,.77104,'FRALNP25011047']]){
            sessionStorage.setItem('tcc-v9-country:'+lat.toFixed(3)+','+lon.toFixed(3),'FR');
            document.getElementById('simOrigin').value=lat+', '+lon;
            document.getElementById('simMaxDistance').value='1';
            const area=await window.compare();
            while(document.querySelector('.v9-more-stations'))document.querySelector('.v9-more-stations').click();
            const cards=[...document.querySelectorAll('#results .v9-result-card')];
            if(site==='Safran'){
              proofs.push({site,held:area.held.filter(s=>/SAFRAN NACELLES/.test(s.name)).length,
                listed:cards.some(c=>c.textContent.includes('SAFRAN NACELLES')),
                mapped:area.mapRankingRows.some(r=>r.station.name.includes('SAFRAN NACELLES')),
                disclosed:document.querySelector('.v9-access-review')?.textContent.includes('SAFRAN NACELLES')});
            }else{
              const card=cards.find(c=>c.dataset.v9StationId.endsWith(site));
              const row=area.mapRankingRows.find(r=>r.station.id.endsWith(site));
              proofs.push({site,title:card?.querySelector('b')?.textContent,condition:card?.querySelector('.v9-site-access')?.textContent,
                map:row&&window.TCCV9ProductionShell.stationDisplayName(row.station),overflow:document.documentElement.scrollWidth>innerWidth});
            }
          }
          return proofs;
        });
        console.error('ACCESS '+JSON.stringify([width,access]));
        assert.ok(access[0].held>0&&access[0].disclosed&&!access[0].mapped&&!access[0].listed);
        for(const row of access.slice(1))assert.ok(row.title?.includes('ALDI ')&&row.title.endsWith(row.map)&&row.condition&&!row.overflow);
        assert.equal(new Set(access.slice(1).map(r=>r.map)).size,4);
        results.push({city,...observed});
      }catch(error){
        console.error(`${city} at ${width}px: ${error.message}`);
        results.push({city,country,error:error.message});
        await openSearch();
      }
    }
    const publicData=[...dataFilesByRevision].filter(([,files])=>files.has('data-manifest.json')
      &&files.has('runtime/data/v9/source-registry.json')
      &&files.has('runtime/data/v9/vehicle-profiles.json'));
    assert.ok(publicData.length<=1,'Search mixed immutable public data revisions');
    const [dataRevision,files]=publicData[0]||[null,new Set()];
    const searchFiles=[...files].filter(file=>file.startsWith('runtime/data/v9/')
      &&!['source-registry.json','vehicle-profiles.json'].includes(file.split('/').at(-1))).sort();
    if(expectedDataRevision){
      assert.equal(dataRevision,expectedDataRevision,`Pages selected an unexpected public data revision: ${JSON.stringify(bootstrapRequests)}`);
      assert.ok(searchFiles.length>0,'Pages searches did not read the public data revision');
    }
    return {snapshot,width,dataRevision,searchFiles,results};
  }finally{
    await context.close();
  }
}

try{
  const result=[];
  for(const viewport of [[1280,900,false],[390,844,true]]){
    result.push(await visit(...viewport));
  }
  console.log(JSON.stringify({url,routing:'public routing calls disabled',viewports:result},null,2));
  assert.ok(result.every(view=>view.results.every(search=>!search.error)),'At least one live search failed');
}finally{
  await browser.close();
}
