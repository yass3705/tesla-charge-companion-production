import assert from 'node:assert/strict';
import {chromium} from 'playwright';
import {gunzipSync} from 'node:zlib';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const e55cAdapter=require('../runtime-overrides/assets/v9/adapters/e55c-exact.js');
const repo='https://raw.githubusercontent.com/yass3705/tesla-charge-companion-production/';
const url='https://yass3705.github.io/tesla-charge-companion-production/v9-production-shell/';
const read=async p=>{const r=await fetch(repo+p);assert.equal(r.status,200);return r.json()};
const pointer=await read('v9-public-data/current.json');
const renewals=await read(pointer.revision+'/snapshot-inputs/source-renewals.json');
const atlanteFR=renewals.sources.find(s=>s.id==='atlante-direct-france')?.served;
const atlanteIT=renewals.sources.find(s=>s.id==='italy-atlante-r8')?.served;
const lidl=renewals.sources.find(s=>s.id==='france-canonical-direct-offers')?.componentReceipts?.['lidl-plus-fr'];
const belib=renewals.sources.find(s=>s.id==='france-belib-offers')?.served;
assert.ok(atlanteFR?.derived?.nationalProof?.admittedSample&&atlanteIT?.derived?.nationalProof?.admittedSample&&lidl?.rates&&belib?.charging?.rows);
const zephyre=renewals.sources.find(s=>s.id==='france-zephyre-offers')?.served;
const zewatt=renewals.sources.find(s=>s.id==='france-zewatt-offers')?.served;
assert.ok(zephyre?.derived?.nationalProof?.sample&&zewatt?.derived?.nationalProof?.sample);
const nationalReply=await fetch(repo+pointer.revision+'/runtime/data/v9/france-static/all.json.gz');
assert.equal(nationalReply.status,200);
const nationalRows=JSON.parse(gunzipSync(Buffer.from(await nationalReply.arrayBuffer())));
const priorFailedZephyre=(await read('2ecd38f46e63aee12731328242ee2d16750785a2/snapshot-inputs/source-renewals.json')).sources.find(s=>s.id==='france-zephyre-offers').served.derived.nationalProof.sample;
const exactCase=(title,receipt,source,sample=receipt.derived.nationalProof.sample)=>{
 const row=nationalRows.find(r=>String(r[0])===String(sample.stationId));assert.ok(row);
 return {id:title,country:'FR',...sample,latitude:Number(row[3]),longitude:Number(row[4]),source,pricePerKwhEur:sample.pricing.rules?.[0]?.pricePerKwh};
};
const e55c=renewals.sources.find(s=>s.id==='france-e55c-exact')?.served;
assert.ok(e55c?.derived?.nationalProof?.runtime?.scopedExact);
const p55='snapshot-inputs/FR/direct/e55c-exact-france.json';
const [e55Current,e55Prior]=await Promise.all([read(pointer.revision+'/'+p55),read('ddc592212e07c963488176f82d187519d55a8a70/'+p55)]);
const compact=v=>String(v??'').toUpperCase().replace(/[^A-Z0-9]/g,'');
const oldKeys=new Set(e55cAdapter.normalizePayload(e55Prior).offerRules.map(o=>compact(o.evseIds[0])));
const newOffer=e55cAdapter.normalizePayload(e55Current).offerRules.find(o=>!oldKeys.has(compact(o.evseIds[0]))&&o.pricing.localRateWindows);
assert.ok(newOffer,'no newly served E55C exact offer');
const e55Key=compact(newOffer.evseIds[0]);
const e55Station=nationalRows.find(r=>r[8].some(g=>[g[0],...(g[6]||[])].some(id=>compact(id)===e55Key)));
assert.ok(e55Station,'new E55C offer lacks current station');
const bump=renewals.sources.find(s=>s.id==='france-bump-offers')?.served;
assert.ok(bump?.derived?.runtime?.actualRuntimeNationalMatches);
const bumpPath='runtime/data/v9/france-bump-offers.json';
const [bumpCurrent,bumpPrior]=await Promise.all([read(pointer.revision+'/'+bumpPath),read('4c9c4d0826987883fcb74f1af9eb6cb94885dc70/'+bumpPath)]);
const priorBumpKeys=new Set(bumpPrior.directOffers.flatMap(o=>o.evseIds.map(compact)));
const bumpCandidates=bumpCurrent.directOffers.flatMap(o=>(o.evseIds||[]).filter(v=>!priorBumpKeys.has(compact(v))).map(v=>({offer:o,key:compact(v)})));
const simpleBump=z=>Number.isFinite(z.offer.pricing.rules?.[0]?.pricePerKwh)&&!z.offer.pricing.postChargeFee&&!z.offer.pricing.rules[0].chargingTimePerMinuteEur&&!z.offer.pricing.rules[0].afterMinutesRate;
const newBump=bumpCandidates.find(z=>simpleBump(z)&&z.offer.pricing?.conditionalSessionFees?.length)||bumpCandidates.find(simpleBump);
assert.ok(newBump,'no newly scoped complete Bump conditional price');
const bumpStation=nationalRows.find(r=>r[8].some(g=>[g[0],...(g[6]||[])].some(id=>compact(id)===newBump.key)));
assert.ok(bumpStation);
const belibExactStation=nationalRows.find(r=>String(r[0])==='FRV75PPX0401');assert.ok(belibExactStation);
const cases=[
 {id:'Atlante FR',country:'FR',...atlanteFR.derived.nationalProof.admittedSample,source:'snapshot-inputs/FR/direct/atlante_direct_stations_france_latest.json.gz'},
 {id:'Atlante IT',country:'IT',...atlanteIT.derived.nationalProof.admittedSample,source:'snapshot-inputs/IT/direct/atlante_direct_stations_italy_latest.json.gz'},
 {id:'Lidl Plus',country:'FR',latitude:48.800,longitude:2.060,source:'runtime/data/v9/france-direct-offers.json',rates:lidl.rates},
 {id:'Bélib',country:'FR',stationId:belibExactStation[0],latitude:Number(belibExactStation[3]),longitude:Number(belibExactStation[4]),source:'runtime/data/v9/france-belib-offers.json',grid:belib.charging.rows},
 exactCase('Zephyre direct',zephyre,'runtime/data/v9/france-zephyre-offers.json',priorFailedZephyre),
 exactCase('Ze-Watt direct',zewatt,'runtime/data/v9/france-zewatt-offers.json'),
 {id:'E55C direct',country:'FR',stationId:e55Station[0],longitude:Number(e55Station[4]),latitude:Number(e55Station[3]),source:p55,evse:e55Key,pricing:newOffer.pricing},
 {id:'Bump direct',country:'FR',stationId:bumpStation[0],longitude:Number(bumpStation[4]),latitude:Number(bumpStation[3]),source:bumpPath,evse:newBump.key,pricing:newBump.offer.pricing,pricePerKwhEur:newBump.offer.pricing.rules[0].pricePerKwh}
];
cases.sort((a,b)=>(a.id==='Bump direct'?-2:a.id==='Bélib'?-1:0)-(b.id==='Bump direct'?-2:b.id==='Bélib'?-1:0));
const browser=await chromium.launch({channel:'chrome',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
function checkRate(value,expected){assert.ok(Math.abs(value-expected)<1e-8, 'actual rate differs from accepted receipt')}
try{
 const results=[];const failures=[];
 for(const [width,height,touch] of [[1280,900,false],[390,844,true]]){
  const context=await browser.newContext({viewport:{width,height},hasTouch:touch,serviceWorkers:'block'});
  try{
   const page=await context.newPage();
   const files=new Map();
   page.on('response',r=>{
    if(!r.ok()||!r.url().startsWith(repo))return;
    const m=/^([a-f0-9]{40})\/(.+)$/.exec(r.url().slice(repo.length).split('?')[0]);
    if(m){if(!files.has(m[1]))files.set(m[1],new Set());files.get(m[1]).add(m[2]);}
   });
   await page.route('https://router.project-osrm.org/**',r=>r.abort());
   await page.route('https://nominatim.openstreetmap.org/**',r=>r.abort());
   await page.addInitScript(xs=>{for(const t of xs)sessionStorage.setItem(`tcc-v9-country:${t.latitude.toFixed(3)},${t.longitude.toFixed(3)}`,t.country)},cases);
   const r=await page.goto(url,{waitUntil:'domcontentloaded',timeout:45000});assert.equal(r.status(),200);
   await page.waitForFunction(()=>window.__TCC_V9_SHELL__?.ready||window.__TCC_V9_SHELL__?.error,null,{timeout:120000});
   await page.evaluate(()=>{
    if(window.__TCC_V9_SHELL__?.error)throw Error(window.__TCC_V9_SHELL__.error);
    document.querySelector('nav button[data-tab="compare"]')?.click();
    document.getElementById('compare')?.classList.add('active');
    document.querySelectorAll('details.v9-filter-group').forEach(g=>{g.open=true})
   });
   for(const t of cases){
    await page.locator('#simOrigin').fill(`${t.latitude}, ${t.longitude}`);
    await page.locator('#simMaxDistance').fill(t.id==='Lidl Plus'?'8':t.id==='Bélib'?'1':'2');
    await page.locator('#simNow').fill('20');
    await page.locator('#simTarget').fill('80');
    if(t.id==='Bélib'){
      const unfiltered=await page.evaluate(async()=>{const a=await window.compare(),target='FR:national:FRV75PPX0401',ranking=a.mapRankingRows||[],idx=ranking.findIndex(x=>x.station?.id===target||x.stationIds?.includes(target)),r=ranking[idx]; const hydrated=a.stations.some(s=>s.id===target);let next=null;if(idx>=160){const b=await a.navigateToPage(Math.floor(idx/160));next={offset:b?.query?.stationOffset,contains:b?.stations?.some(s=>s.id===target),ranked:b?.mapRankingRows?.length,source:b?.stations?.find(s=>s.id===target)?.offers?.filter(o=>o.id.startsWith('belib-visitor-flex')).map(o=>({id:o.id,pricing:o.pricing}))};}return {stations:a.stations.length,globalCount:ranking.length,diagnostics:{spatial:a.diagnostics?.spatialStationCount,global:a.diagnostics?.globallyRankedStationCount},unfilteredHydrated:hydrated,targetRank:idx+1,target:r?{id:r.station?.id,name:r.station?.name,total:r.total,costPerKm:r.costPerKm,distanceKm:r.distanceKm,distanceEstimated:r.distanceEstimated}:null,next};});console.log(JSON.stringify({kind:'dense-global-ranking',width,...unfiltered}));assert.ok(unfiltered.targetRank>0,'exact Bélib absent from full ranking');if(!unfiltered.unfilteredHydrated){assert.ok(unfiltered.next?.contains,'exact Bélib not accessible by detail page');const needle='Quai aux Fleurs 23';for(let i=0;i<8;i++){if(await page.locator('#results .v9-result-card').filter({hasText:needle}).count())break;const more=page.locator('#results .v9-more-stations');if(await more.count())await more.click();else break;}assert.ok(await page.locator('#results .v9-result-card').filter({hasText:needle}).count(),'exact omitted detail not revealed in 20-card UI paging');}
      const summary=page.locator('#v9OperatorDropdown > summary');if(!await page.locator('#v9OperatorDropdown').evaluate(el=>el.open))await summary.click();
      await page.locator('#v9OperatorDropdown input[type="search"]').fill('Bélib');
      const option=page.locator('#v9OperatorDropdown input[type="checkbox"][value="belib"]');
      if(await option.count()===1)await option.check();
      else{const visible=page.locator('#v9OperatorDropdown input[type="checkbox"]:visible');assert.equal(await visible.count(),1,'Bélib selector must be uniquely visible');await visible.first().check();}
      assert.equal(await page.evaluate(()=>window.TCCV9ProductionShell.readInputs(window).operatorMode),'selected');
    }
    await page.evaluate(x=>{
     window.__TCC_CPO_PROOF__=null;
     const compact=id=>String(id??'').toUpperCase().replace(/[^A-Z0-9]/g,'');
     const price=o=>o?.pricing?.rules?.[0]?.pricePerKwh??o?.pricing?.componentGroups?.[0]?.rules?.[0]?.pricePerKwh;
     window.compare().then(area=>{
       const stations=(area?.stations||[]).filter(s=>s.countryCode===x.country);
       const matches=[];const diagnostic={query:area?.query,source:area?.diagnostics?.sources?.['france-belib-offers'],target:stations.filter(s=>String(s.sourceStationId)===String(x.stationId)||String(s.id).includes(String(x.stationId))).map(s=>({id:s.id,operator:s.physicalOperator,offers:s.offers?.filter(o=>/belib|bump/i.test(o.provider??'')).map(o=>[o.id,o.provider]),evses:s.evses?.map(e=>[e.id,e.pdcIds])})),stationIds:x.id==='Bélib'?stations.slice(0,4).map(s=>[s.id,s.name]):undefined};
       for(const s of stations){
         if(x.stationId&&!(String(s.sourceStationId)===String(x.stationId)||String(s.id).includes(String(x.stationId))))continue;
         for(const o of s.offers||[]){
           const rate=price(o);if(x.id!=='E55C direct'&&!Number.isFinite(rate))continue;
           if(x.id.startsWith('Atlante')){
             if(!/^atlante direct$/i.test(o.provider??'')||!([o.metadata?.sourceEvseId,...(o.evseIds||[])].some(id=>compact(id)===compact(x.evse))))continue;
           }else if(x.id==='Zephyre direct'||x.id==='Ze-Watt direct'){
             if(o.provider!==x.id||!([o.metadata?.sourceEvseId,...(o.evseIds||[])].some(id=>compact(id)===compact(x.evse))))continue;
           }else if(x.id==='Bump direct'){
             if(o.provider!=='Bump direct'||!o.evseIds?.some(v=>compact(v)===compact(x.evse)))continue;
           }else if(x.id==='E55C direct'){
             if(o.provider!=='Electric 55 Charging'||o.pricing?.type!=='e55c_exact'||!o.evseIds?.some(v=>compact(v)===compact(x.evse)))continue;
           }else if(x.id==='Bélib'){
             if(!/^belib-visitor-flex/.test(String(o.id)))continue;
           }else if(!/^Lidl Plus$/i.test(o.provider??'')||!String(o.id).includes('lidl-plus-ac'))continue;
           const priceProof=(x.id==='E55C direct'||x.id==='Bump direct')?window.TCCV9PricingEngine.evaluateOffer(o,{startAt:'2026-12-22T09:00:00Z',durationMinutes:30,chargingMinutes:30,energyKwh:20,postChargeMinutes:10}):undefined;
           matches.push({priceProof,stationId:s.sourceStationId??s.id,name:s.name,offerId:o.id,provider:o.provider,pricePerKwh:rate,evse:x.evse??o.metadata?.sourceEvseId??o.evseIds?.[0],components:o.pricing.type,pricing:o.pricing,timeBlock:o.pricing.rules?.[0]?.connectedTimeBlockEur,blockMinutes:o.pricing.rules?.[0]?.connectedTimeBlockMinutes});
         }
       }
       window.__TCC_CPO_PROOF__={country:area?.query?.countryCode,stations:stations.length,cards:document.querySelectorAll('#results .v9-result-card').length,match:matches[0]??null,diagnostic:x.id==='Bélib'||x.id==='Bump direct'?diagnostic:undefined};
     }).catch(e=>{window.__TCC_CPO_PROOF__={error:e.message}});
    },t);
    const observed=await page.waitForFunction(()=>window.__TCC_CPO_PROOF__,null,{timeout:120000}).then(x=>x.jsonValue());
    console.log(JSON.stringify({width,case:t.id,...observed}));
    assert.equal(observed.error,undefined);
    assert.equal(observed.country,t.country);
    assert.ok(observed.stations>0&&observed.cards>0,'no visible candidate stations');
    if(!observed.match&&t.id==='Bélib'){failures.push({width,t:t.id,why:'no exact Bélib after official network filter'});await page.locator('#v9AllNetworks').click();continue;}
    assert.ok(observed.match,'specific newly verified tariff not present in the actual served comparison');
    if(t.id!=='E55C direct')checkRate(observed.match.pricePerKwh,t.id==='Lidl Plus'?t.rates.AC:t.id==='Bélib'?t.grid.visitor.flex.eurPerKwh:t.pricePerKwhEur);
    else{assert.deepEqual(observed.match.pricing,t.pricing);const p=t.pricing,w=p.localRateWindows.find(x=>x.start==='07:00');const expected=p.sessionFeeEur+(p.energyEurPerKwh!=null?20*p.energyEurPerKwh:30*w.chargingTimeEurPerMinute)+10*w.parkingTimeEurPerMinute;assert.equal(observed.match.priceProof?.complete,true);checkRate(observed.match.priceProof.totalEur,expected);}
    if(t.id==='Bélib'){const filtered=await page.evaluate(()=>[...document.querySelectorAll('#results .v9-result-card')].map(e=>e.innerText.slice(0,800)));console.log(JSON.stringify({kind:'dense-bel ib-filtered',width,filtered}));checkRate(observed.match.timeBlock,t.grid.visitor.flex.eurPer15MinConnected);assert.equal(observed.match.blockMinutes,15);}
    if(t.id==='Zephyre direct'||t.id==='Ze-Watt direct'||t.id==='Bump direct')assert.deepEqual(observed.match.pricing,t.pricing);
    if(t.id==='Bump direct'){const p=t.pricing,extra=(p.conditionalSessionFees||[]).filter(f=>(f.conditions||[]).every(c=>c.kind==='energy_above_kwh'?20>c.value:c.kind==='session_duration_after_minutes'?40>c.value:false)).reduce((sum,f)=>sum+f.amountEur,0);const expected=Math.max(p.minimumTotalEur||0,20*p.rules[0].pricePerKwh+(p.rules[0].sessionFeeEur||0)+extra);assert.equal(observed.match.priceProof?.complete,true);checkRate(observed.match.priceProof.totalEur,expected);}
    results.push({width,case:t.id,...observed});
    if(t.id==='Bélib'){await page.locator('#v9OperatorDropdown input[type="search"]').fill('');await page.locator('#v9AllNetworks').click();}
   }
   const actual=[...files].find(([,list])=>list.has('data-manifest.json')&&list.has('runtime/data/v9/source-registry.json'));
   assert.ok(actual,'no current immutable data manifest read in browser');
   const [rev,used]=actual;
   for(const t of cases)assert.ok(used.has(t.source),'browser did not load expected exact source '+t.source);
   const proof=await read(rev+'/snapshot-inputs/source-renewals.json');
   assert.equal(proof.sources.find(s=>s.id==='atlante-direct-france').served.artifactId,atlanteFR.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='italy-atlante-r8').served.artifactId,atlanteIT.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-canonical-direct-offers').componentReceipts['lidl-plus-fr'].artifactId,lidl.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-belib-offers').served.artifactId,belib.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-zephyre-offers').served.artifactId,zephyre.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-zewatt-offers').served.artifactId,zewatt.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-e55c-exact').served.artifactId,e55c.artifactId);
   assert.equal(proof.sources.find(s=>s.id==='france-bump-offers').served.artifactId,bump.artifactId);
   console.log(JSON.stringify({width,revision:rev,selectedSources:cases.map(x=>x.source),complete:true}));
  }finally{await context.close()}
 }
 console.log(JSON.stringify({result:results,failures}));assert.deepEqual(failures,[]);
}finally{await browser.close()}
