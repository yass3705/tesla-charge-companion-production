import assert from 'node:assert/strict';
import { chromium } from 'playwright';

const url='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const locations=[
  ['FR','Fécamp',49.757,0.3793],
  ['FR','Paris',48.85485,2.35053],
  ['FR',"Saint-Cyr-l’École",48.80772,2.05469],
  ['FR','Champs-sur-Marne',48.84254,2.586],
  ['ES','Madrid — Telpark Serrano',40.4283301,-3.6875494],
];
const expected=process.env.TCC_EXPECTED_PUBLISH_RUN||'';
assert.match(expected,/^\d+$/u);
const expectedDataRevision=process.env.TCC_EXPECTED_DATA_REVISION||'';
if(expectedDataRevision)assert.match(expectedDataRevision,/^[a-f0-9]{40}$/u);
const dataRepository='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});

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

async function checkBois(page,date,time,dc,energy){
  assert.equal(await page.locator('.v9-search-location > #routeButton').isVisible(),true);
  assert.equal(await page.locator('#compare .card > button[onclick="compare()"]').isVisible(),true);
  await page.locator('#v9AllNetworks').click();
  for(const [id,value] of Object.entries({simOrigin:'48.79869, 2.03472',simMaxDistance:'1',simNow:'20',simTarget:'80',simDate:date,simTime:time}))
    await page.locator('#'+id).fill(value);
  await page.locator('#routeButton').click();
  await page.waitForFunction(()=>!document.querySelector('#routeButton').classList.contains('loading')&&document.querySelector('.v9-result-card'),null,{timeout:90000});
  const proof=await page.evaluate(()=>{
    const area=null;
    while(document.querySelector('.v9-more-stations'))document.querySelector('.v9-more-stations').click();
    const quotes={};
    for(const evse of ['FRIZFEFAST40411','FRIZFEFAST40413','FRIZFEFAST40412','FRELCE2EV6']){
      const point=[...document.querySelectorAll('#results .v9-pdc-detail')].find(el=>el.querySelector('summary').textContent.includes(evse));
      quotes[evse]=[...(point?.querySelectorAll('[data-v9-lane-label]')||[])].map(el=>({
        label:el.dataset.v9LaneLabel,total:el.dataset.v9EffectiveTotal,days:el.textContent.includes('sam.'),platform:el.textContent.includes('electra-platform:')}));
    }
    return {quotes,country:area?.query?.countryCode,ids:(area?.stations||[]).map(s=>s.id).slice(0,12)};
  });
  console.error('Bois-d’Arcy',JSON.stringify(proof));
  for(const [id,rows] of Object.entries(proof.quotes)){
    const izivia=id.startsWith('FRIZ');
    for(const label of izivia?['Direct']:['Direct','Electra']){
      const row=rows.find(r=>r.label===label&&(label!=='Electra'||r.platform));
      if(izivia&&id.endsWith('12'))assert.ok(Number(row?.total)>13.5);else assert.equal(Number(row?.total),izivia?dc:energy,id+' '+label);
      if(!izivia)assert.ok(row.days);
    }
  }
  return proof;
}

async function visit(width,height,touch){
  const context=await browser.newContext({timezoneId:'Europe/Paris',viewport:{width,height},hasTouch:touch,serviceWorkers:'block'});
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
      sessionStorage.setItem('tcc-v9-country:47.109,5.510','FR');
      sessionStorage.setItem('tcc-v9-country:48.799,2.035','FR');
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
        await page.locator('#simMaxDistance').fill(city==='Fécamp'?'5':'1',{timeout:10_000});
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
                    total:Number(row.dataset.v9EffectiveTotal),
                    pdc:row.closest('.v9-pdc-detail')?.querySelector(':scope > summary')?.textContent,
                    evse:row.closest('.v9-pdc-detail')?.querySelector(':scope > .small')?.textContent})),
                subscriptions:document.querySelectorAll('#v9SubscriptionChoices input').length};
            }
            let platforms=null;
            if(city==='Paris'){
              platforms={};
              let more=document.querySelector('.v9-more-stations');
              while(more){more.click();more=document.querySelector('.v9-more-stations');}
              const offers=stations.flatMap(station=>station.offers||[]);
              for(const label of ['Electra','Electroverse']){
                const rows=[...document.querySelectorAll(`[data-v9-lane-label="${label}"][data-v9-tariff-state="priced"]`)];
                platforms[label]=rows.map(row=>{
                  const card=row.closest('[data-v9-station-id]');
                  const id=card?.dataset.v9StationId;
                  const text=[...row.querySelectorAll('.v9-tariff-detail > div')].map(item=>item.textContent).find(line=>line.startsWith('Offre : '));
                  const offer=offers.find(item=>item.id===text?.slice(8));
                  return {stationId:id,offerId:offer?.id,evseIds:offer?.evseIds||[],pricing:offer?.pricing,
                    total:Number(row.dataset.v9EffectiveTotal),sourceId:offer?.sourceId,
                    pdc:row.closest('.v9-pdc-detail')?.querySelector(':scope > summary')?.textContent,
                    label:row.querySelector('.v9-lane-amount')?.textContent};
                }).find(offer=>offer.evseIds.length&&offer.pdc&&offer.total>0)
                  ||{pricedRows:rows.length,firstRow:rows[0]?.textContent?.trim().slice(0,350)};
              }
            }
            let reveNew=null;
            if(code==='ES'){
              let more=document.querySelector('.v9-more-stations');
              while(more){more.click();more=document.querySelector('.v9-more-stations');}
              const offerId='es:reve:direct:dba7f385-6b8d-4498-a177-83feb7d70941';
              const targetId='ES:national:db498c11-3b1e-406b-87b9-6abca4467b81';
              const cards=[...document.querySelectorAll('#results .v9-result-card')].filter(row=>
                row.dataset.v9StationId===targetId||/Telpark.*Serrano 41/iu.test(row.querySelector(':scope > b')?.textContent||''));
              const rows=cards.flatMap(card=>[...card.querySelectorAll('[data-v9-lane-label="Direct"]')]);
              const row=rows.find(item=>item.dataset.v9TariffState==='priced'&&item.querySelector('.v9-tariff-detail')?.textContent.includes(offerId));
              const variants=stations.filter(item=>item.id===targetId||item.offers?.some(offer=>offer.id===offerId));
              const station=variants.find(item=>item.offers?.some(offer=>offer.id===offerId))||variants[0];
              const offer=station?.offers?.find(item=>item.id===offerId);
              const evaluation=area.sessionEvaluations?.[station?.id];
              const choices=[evaluation?.best,...evaluation?.alternatives||[],...evaluation?.incomplete||[]].filter(Boolean);
              const quote=choices.find(item=>item.offerId===offerId);
              reveNew={foundCard:cards.length>0,foundExactOffer:!!row,total:Number(row?.dataset.v9EffectiveTotal),
                pdc:row?.closest('.v9-pdc-detail')?.querySelector(':scope > summary')?.textContent,
                station:station?.id,offer:offer&&{id:offer.id,pricing:offer.pricing},
                provider:area.diagnostics?.sources?.['spain-reve-offers'],
                errors:area.diagnostics?.errors||[],
                variants:variants.map(item=>({ids:(item.evses||[]).map(evse=>evse.id),offers:(item.offers||[]).map(offer=>offer.id)})).slice(0,20),
                quote:quote&&{total:quote.total,reason:quote.result?.reason},
                rows:rows.map(item=>({state:item.dataset.v9TariffState,total:item.dataset.v9EffectiveTotal,pdc:item.closest('.v9-pdc-detail')?.querySelector(':scope > summary')?.textContent,
                  offer:item.querySelector('.v9-tariff-detail > div:last-child')?.textContent})).slice(0,8)};
            }
            window.__TCC_LIVE_PROOF__={country:area?.query?.countryCode,stations:stations.length,sample:sample||null,fecamp,platforms,reveNew,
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
          assert.ok(evidence.aldiDirect.length&&!evidence.aldiDirect.includes('priced'),'ALDI has an unsupported Direct price');
          const scoped=Array.from(new Set(evidence.mcdonaldsDirect.flatMap(offer=>[offer.pdc,offer.evse].join(' ').match(/FRIZFEFAST971[123]/gu)||[]))).sort();
          assert.deepEqual(scoped,['FRIZFEFAST9711','FRIZFEFAST9713']);
          assert.ok(evidence.mcdonaldsDirect.every(offer=>[13.5,15.75].includes(offer.total)&&
            /150 kW/u.test(offer.pdc||'')&&/€/u.test(offer.price||'')),'McDonald’s price should be displayed for the 150 kW CCS connectors');
        }
        if(city==='Paris'){
          console.error('Paris '+JSON.stringify(observed.platforms));
          for(const label of ['Electra','Electroverse']){
            assert.ok(observed.platforms[label]?.offerId,`Missing scoped ${label} price on the Paris results`);
          }
        }
        if(country==='ES'){
          assert.ok(observed.reveNew?.foundExactOffer,JSON.stringify(observed.reveNew));
          assert.match(observed.reveNew.pdc,/22 kW/u);
          assert.equal(Math.round(observed.reveNew.total*100),1755);
        }
        if(city.startsWith('Saint-Cyr')){
          const label=await page.locator('#results .v9-result-card').filter({hasText:'Rue de l’Aérostation maritime'}).count();
          const headings=await page.locator('#results .v9-result-card > b').allTextContents();
          const lidl=headings.find(name=>/Lidl France.*Aérostation maritime/iu.test(name));
          assert.ok(lidl,`The verified Lidl address is not used in its title (${label} address matches)`);
          console.error('Lidl '+lidl);
        }
        if(city==='Champs-sur-Marne'){
          const option=page.locator('#v9SubscriptionChoices input[value="labornebleue-annual"]');
          const card=page.locator('#results .v9-result-card[data-v9-station-id="FR:national:FRSIPP77083003"]');
          await page.locator('.v9-subscription-list > summary').click({timeout:10_000});
          assert.match(await option.locator('..').innerText({timeout:10_000}),/10,00\s*€\s*\/an/u);
          const readPrices=label=>card.locator(`[data-v9-lane-label="${label}"][data-v9-tariff-state="priced"]`).evaluateAll(
            rows=>rows.map(row=>Number(row.getAttribute('data-v9-effective-total'))));
          const direct=await readPrices('Direct');
          assert.ok(direct.some(total=>total>0),'Direct charge price is missing');
          await option.check({timeout:10_000});
          const subscription=card.locator('[data-v9-lane-label*="borne bleue" i],[data-v9-lane-label="labornebleue-annual"][data-v9-tariff-state="priced"]');
          await subscription.first().waitFor({state:'attached',timeout:45_000});
          const subscriptionPrices=await subscription.evaluateAll(rows=>rows.map(row=>Number(row.getAttribute('data-v9-effective-total'))));
          assert.ok(subscriptionPrices.some(total=>total>0&&total<Math.max(...direct)),'The subscription did not lower the session price');
          console.error('Champs-sur-Marne '+JSON.stringify({direct,subscriptionPrices}));
        }
      }catch(error){
        console.error(`${city} at ${width}px: ${error.message}`);
        results.push({city,country,error:error.message});
        await openSearch();
      }
    }
    for(const args of [['2026-12-12','09:45',13.5,22.05],['2026-12-12','22:50',15.75,22.05],
      ['2026-12-14','11:30',15.75,27.45],['2026-12-15','11:50',15.75,22.05],
      ['2026-12-13','03:00',15.75,17.55]]){
      const bois=await checkBois(page,...args);
      results.push({city:'Bois-d’Arcy',args,bois});
    }
    results.push({city:'Dole',dole:await checkDole(page)});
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
