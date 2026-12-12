import assert from 'node:assert/strict';
import { chromium } from 'playwright';

const url='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const locations=[
  ['FR','Paris',48.8566,2.3522],
  ['FR','Fécamp',49.757,0.3793],
  ['NL','Amsterdam',52.3676,4.9041],
  ['BE','Bruxelles',50.8503,4.3517],
  ['DE','Berlin',52.5200,13.4050],
  ['ES','Madrid',40.4168,-3.7038],
  ['IT','Rome',41.9028,12.4964],
  ['CH','Zurich',47.3769,8.5417],
  ['GB','Londres',51.5072,-0.1276],
  ['MA','Casablanca',33.5731,-7.5898],
];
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
    page.on('response',response=>{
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
        await page.locator('#simMaxDistance').fill('5',{timeout:10_000});
        await page.locator('#simNow').fill('20',{timeout:10_000});
        await page.locator('#simTarget').fill('80',{timeout:10_000});
        await page.evaluate(({code,city})=>{
          window.__TCC_LIVE_PROOF__=null;
          window.compare().then(area=>{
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
            let fecamp=null;
            if(city==='Fécamp'){
              let more=document.querySelector('.v9-more-stations');
              while(more){more.click();more=document.querySelector('.v9-more-stations');}
              const cards=[...document.querySelectorAll('#results .v9-result-card')];
              const named=pattern=>cards.filter(card=>pattern.test(card.querySelector(':scope > b')?.textContent||''));
              const direct=card=>[...card.querySelectorAll('[data-v9-lane-label="Direct"]')];
              const aldi=named(/ALDI Fécamp/u),mcdonalds=named(/McDonald’s Fécamp/u);
              fecamp={aldi:aldi.length,carrefour:named(/Carrefour Fécamp/u).length,
                ibis:named(/ibis budget Fécamp/u).length,leclerc:named(/E\.Leclerc Fécamp/u).length,
                mcdonalds:mcdonalds.length,lidl:named(/Lidl/u).map(card=>card.querySelector(':scope > b').textContent),
                aldiDirect:aldi.flatMap(direct).map(row=>row.dataset.v9TariffState),
                mcdonaldsDirect:mcdonalds.flatMap(direct).filter(row=>row.dataset.v9TariffState==='priced')
                  .map(row=>({price:row.querySelector('.v9-lane-amount')?.textContent,
                    evse:row.closest('.v9-pdc-detail')?.querySelector(':scope > .small')?.textContent})),
                subscriptions:document.querySelectorAll('#v9SubscriptionChoices input').length};
            }
            window.__TCC_LIVE_PROOF__={country:area?.query?.countryCode,stations:stations.length,sample:sample||null,fecamp,
              cards:document.querySelectorAll('#results .v9-result-card').length,
              overflow:document.documentElement.scrollWidth>innerWidth};
          }).catch(error=>{window.__TCC_LIVE_PROOF__={error:error.message};});
        },{code:country,city});
        const observed=await page.waitForFunction(()=>window.__TCC_LIVE_PROOF__,null,{timeout:75_000})
          .then(result=>result.jsonValue());
        assert.equal(observed.error,undefined);
        assert.equal(observed.country,country,`Search failed in ${city}`);
        assert.ok(observed.stations>0&&observed.cards>0,`No local results in ${city}`);
        assert.equal(observed.overflow,false,`Horizontal overflow in ${city} at ${width}px`);
        results.push({city,...observed});
        if(observed.fecamp){
          const evidence=observed.fecamp;
          console.error('Fécamp '+JSON.stringify(evidence));
          for(const name of ['aldi','carrefour','ibis','leclerc','mcdonalds'])assert.equal(evidence[name],1,`Fécamp: ${name}`);
          assert.ok(evidence.lidl.length,'Fécamp Lidl is missing');
          assert.ok(evidence.aldiDirect.length&&!evidence.aldiDirect.includes('priced'),'ALDI has an unsupported Direct price');
          assert.ok(evidence.mcdonaldsDirect.some(offer=>offer.evse&&offer.price),'No scoped McDonald’s Direct price');
        }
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
      assert.equal(dataRevision,expectedDataRevision,'Pages selected an unexpected public data revision');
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
