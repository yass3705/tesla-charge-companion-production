import assert from 'node:assert/strict';
import { chromium } from 'playwright';

const url='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const locations=[
  ['FR','Paris',48.8566,2.3522],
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
    const response=await page.goto(url,{waitUntil:'domcontentloaded'});
    assert.equal(response?.status(),200);
    await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready===true,null,{timeout:120_000});
    const snapshot=await page.evaluate(()=>window.__TCC_V9_SHELL_CONFIG__?.snapshotId);
    assert.ok(snapshot?.endsWith('-r'+expected),`Pages serves unexpected snapshot ${snapshot}`);
    await page.evaluate(()=>{
      document.querySelector('nav button[data-tab="compare"]')?.click();
      document.getElementById('compare')?.classList.add('active');
      document.querySelectorAll('details.v9-filter-group').forEach(group=>{group.open=true;});
    });
    assert.equal(await page.locator('#simRanking').inputValue(),'costPerKm');
    assert.equal(await page.evaluate(()=>document.querySelector('#simOrigin')?.parentElement?.nextElementSibling
      ===document.querySelector('#simMaxDistance')?.parentElement),true);
    const results=[];
    for(const [country,city,lat,lon] of locations){
      await page.locator('#simOrigin').fill(`${lat}, ${lon}`);
      await page.locator('#simMaxDistance').fill('12');
      const observed=await page.evaluate(async code=>{
        const area=await window.compare();
        const stations=(area?.stations||[]).filter(station=>station.countryCode===code);
        const sample=stations.flatMap(station=>{
          const best=area.sessionEvaluations?.[station.id]?.best;
          if(!best||!Number.isFinite(best.total)||!best.result?.complete)return[];
          const offer=(station.offers||[]).find(item=>item.id===best.offerId);
          return [{stationId:station.id,offerId:best.offerId,provider:best.provider||offer?.provider,
            total:best.total,currency:best.currency||best.result.currency,
            evseIds:offer?.evseIds||[],connectorIds:offer?.connectorIds||[]}];
        }).find(item=>item.evseIds.length);
        return {country:area?.query?.countryCode,stations:stations.length,sample:sample||null,
          cards:document.querySelectorAll('#results .v9-result-card').length,
          overflow:document.documentElement.scrollWidth>innerWidth};
      },country);
      assert.equal(observed.country,country,`Search failed in ${city}`);
      assert.ok(observed.stations>0&&observed.cards>0,`No local results in ${city}`);
      assert.equal(observed.overflow,false,`Horizontal overflow in ${city} at ${width}px`);
      results.push({city,...observed});
      console.error(`Verified ${city} at ${width}px (${observed.stations} stations).`);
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
}finally{
  await browser.close();
}
