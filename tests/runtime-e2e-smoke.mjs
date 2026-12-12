import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {runInNewContext} from 'node:vm';
import zlib from 'node:zlib';
import { createHash } from 'node:crypto';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const require=createRequire(import.meta.url);
const root=path.resolve(process.argv[2]||'dist/v9-2026-09-30-r8');
const runtime=path.join(root,'runtime');

const dataEngine=require(path.join(runtime,'assets/v9/data-engine.js'));
const browserLoaders=require(path.join(runtime,'assets/v9/browser-loaders.js'));
const de=require(path.join(runtime,'assets/v9/adapters/germany-national.js'));
const uk=require(path.join(runtime,'assets/v9/adapters/uk-open-feeds.js'));
const ma=require(path.join(runtime,'assets/v9/adapters/morocco-public.js'));
const nationalCompact=require(path.join(runtime,'assets/v9/adapters/national-compact.js'));
const directOffers=require(path.join(runtime,'assets/v9/adapters/direct-offers.js'));
const legacyDirectStations=require(path.join(runtime,'assets/v9/adapters/legacy-direct-stations.js'));
const switzerlandAvia=require(path.join(runtime,'assets/v9/adapters/switzerland-avia.js'));
const italyIonityExact=require(path.join(runtime,'assets/v9/adapters/italy-ionity-exact.js'));
const franceIonityExact=require(path.join(runtime,'assets/v9/adapters/france-ionity-exact.js'));
const atlanteItalyExact=require(path.join(runtime,'assets/v9/adapters/atlante-italy-exact.js'));
const netherlandsDotnl=require(path.join(runtime,'assets/v9/adapters/netherlands-dotnl.js'));
const belgiumNap=require(path.join(runtime,'assets/v9/adapters/belgium-nap.js'));
const energyvisionBelgium=require(path.join(runtime,'assets/v9/adapters/energyvision-belgium.js'));
const extension=require(path.join(runtime,'assets/v9/production-loader-extension.js'));

function fileFetch(baseRoot){
  return async function(url){
    const u=String(url);
    let file;
    if(u.startsWith('file://')) file=new URL(u);
    else file=path.resolve(baseRoot,u);
    try{
      const bytes=fs.readFileSync(file);
      return new Response(bytes,{status:200});
    }catch(err){
      return new Response(String(err),{status:404});
    }
  };
}

const registry=JSON.parse(fs.readFileSync(path.join(runtime,'data/v9/source-registry.json'),'utf8'));
const snapshotManifest=JSON.parse(fs.readFileSync(path.join(root,'manifest.json'),'utf8'));
const historicalR9=snapshotManifest.snapshotId==='2026-09-30-r9-electra-fr'
  && snapshotManifest.sources?.dataLab?.sha==='fece067bd58916d493a9479ff9db31bcc94bef6b'
  && snapshotManifest.sources?.stable?.sha==='0a6d2c3415504397310d3dc92fae40be843b2435';
const wanted=new Set(['germany-production-snapshot','germany-ionity-isolated-r8','uk-production-open-feeds','spain-reve','spain-reve-offers','netherlands-dotnl-national','belgium-nap-national','netherlands-direct-offers','morocco-evgo-native','morocco-fastvolt-public','morocco-kilowatt-public','morocco-totalenergies-hosts','france-national','france-canonical-direct-offers','france-belib-offers','atlante-direct-france','france-electra-platform','france-electroverse-r8','italy-pun','italy-verified-offers','italy-ionity-r8','france-ionity-r8','italy-atlante-r8','switzerland-national','switzerland-verified-offers','switzerland-avia-r8']);
const electric55ExactActive=registry.sources.some(s=>s.id==='france-e55c-offers'&&s.active===true);
if(!historicalR9)assert.ok(electric55ExactActive,'pinned Electric 55 exact direct source missing');
if(electric55ExactActive)wanted.add('france-e55c-offers');
const sourceEvActive=registry.sources.some(s=>s.id==='uk-source-ev-pcpr-direct'&&s.active===true);
if(sourceEvActive)wanted.add('uk-source-ev-pcpr-direct');
const allegoActive=registry.sources.some(s=>s.id==='allego-uk-pcpr-direct'&&s.active===true);
if(allegoActive)wanted.add('allego-uk-pcpr-direct');
const ukPcpr=allegoActive?require(path.join(runtime,'assets/v9/adapters/uk-pcpr.js')):null;
const ckGuestActive=registry.sources.some(s=>s.id==='uk-connected-kerb-guest-direct'&&s.active===true);
if(ckGuestActive)wanted.add('uk-connected-kerb-guest-direct');
const spieDirectActive=registry.sources.some(s=>s.id==='france-spie-metropolis-direct-exact'&&s.active===true);
if(spieDirectActive)wanted.add('france-spie-metropolis-direct-exact');
const energyvisionActive=registry.sources.some(s=>s.id==='energyvision-be-official'&&s.active===true);
if(energyvisionActive)wanted.add('energyvision-be-official');
const iziviaReviewed=registry.sources.find(s=>s.id==='france-izivia-fast-direct-exact'&&
  s.active===true&&s.refresh==='verified operator evidence; national EVSE rechecked');
if(iziviaReviewed)wanted.add(iziviaReviewed.id);
const driveco=registry.sources.find(source=>source.id==='france-driveco-exact-direct'&&source.active===true);
if(driveco)wanted.add(driveco.id);
const subRegistry={...registry,sources:(registry.sources||[]).filter(s=>wanted.has(s.id))};

extension.install({
  baseLoaders:browserLoaders,
  adapters:{germanyNational:de,ukOpenFeeds:uk,ukPcpr,moroccoPublic:ma,nationalCompact,directOffers,legacyDirectStations,switzerlandAvia,italyIonityExact,franceIonityExact,atlanteItalyExact,netherlandsDotnl,belgiumNap,energyvisionBelgium}
});

const loaders=browserLoaders.createRegistryLoaders({
  registry:subRegistry,
  basePath:pathToFileURL(runtime+path.sep).href,
  adapters:{germanyNational:de,ukOpenFeeds:uk,ukPcpr,moroccoPublic:ma,nationalCompact,directOffers,legacyDirectStations,netherlandsDotnl,belgiumNap},
  fetchImpl:fileFetch(runtime)
});

assert.equal(typeof loaders['germany-production-snapshot'],'function');
assert.equal(typeof loaders['uk-production-open-feeds'],'function');
if(sourceEvActive)assert.equal(typeof loaders['uk-source-ev-pcpr-direct'],'function');
if(allegoActive){
  assert.equal(typeof loaders['allego-uk-pcpr-direct'],'function');
  const allegoRows=await loaders['allego-uk-pcpr-direct']();
  const audit=JSON.parse(fs.readFileSync(path.join(root,'snapshot-inputs/UK/reports/allego_uk-pcpr-validation-latest.json')));
  assert.equal(allegoRows.stations.length,audit.publicLocations);
  assert.equal(allegoRows.stations.reduce((n,s)=>n+s.offers.length,0),audit.exactPricedConnectors);
}
if(ckGuestActive)assert.equal(typeof loaders['uk-connected-kerb-guest-direct'],'function');
assert.equal(typeof loaders['morocco-evgo-native'],'function');
assert.equal(typeof loaders['morocco-kilowatt-public'],'function');
assert.equal(typeof loaders['france-national'],'function');
if(process.env.REQUIRE_ELECTRA_PLATFORM==='1') assert.equal(typeof loaders['france-electra-platform'],'function');
assert.equal(typeof loaders['italy-pun'],'function');
assert.equal(typeof loaders['switzerland-national'],'function');
assert.equal(typeof loaders['switzerland-avia-r8'],'function');
assert.equal(typeof loaders['italy-ionity-r8'],'function');
assert.equal(typeof loaders['france-ionity-r8'],'function');
assert.equal(typeof loaders['italy-atlante-r8'],'function');

const engine=dataEngine.createEngine({registry:subRegistry,loaders});

// TESLA is a required local source: never silently replace it with a remote or empty feed.
const teslaPath=path.join(runtime,'data/tesla_stations.json');
const teslaBytes=fs.readFileSync(teslaPath);
assert.ok(teslaBytes.byteLength>1000,'TESLA inventory is unexpectedly empty');
const teslaInventory=JSON.parse(teslaBytes.toString('utf8'));
assert.ok(Array.isArray(teslaInventory)?teslaInventory.length>0:teslaInventory&&typeof teslaInventory==='object'&&Object.keys(teslaInventory).length>0,'TESLA inventory JSON is empty');
assert.ok(registry.sources.some(s=>(s.countries||[]).includes('ES')&&s.active!==false),'ES runtime sources missing');
assert.ok(registry.sources.some(s=>(s.countries||[]).includes('NL')&&s.active!==false),'NL runtime sources missing');

const supplement=JSON.parse(fs.readFileSync(path.join(root,'snapshot-inputs/DE/direct/ionity_isolated_unpriced_supplement.json'),'utf8'));
const provenanceManifest=JSON.parse(fs.readFileSync(new URL('../config/germany-ionity-supplement-provenance.json',import.meta.url),'utf8'));
const sourceDigest=file=>createHash('sha256').update(fs.readFileSync(path.join(root,'snapshot-inputs/DE',file))).digest('hex');
const nationalSha256=sourceDigest('all.json.gz');
const ionitySha256=sourceDigest('direct/ionity_direct_stations_germany.json.gz');
const candidateDataLabSha=JSON.parse(fs.readFileSync(path.join(root,'manifest.json'),'utf8')).sources.dataLab.sha;
const renewal=supplement.metadata.renewal;
let checkoutDataLabSha=candidateDataLabSha;
if(renewal!==undefined){
  assert.equal(renewal.candidateDataLabSha,candidateDataLabSha,'Germany IONITY candidate pin mismatch');
  if(renewal.status==='preserved_last_good'){
    assert.ok(process.argv.includes('--preview-last-good',3),'Germany IONITY fallback not allowed for this smoke');
    const policy=JSON.parse(fs.readFileSync(new URL('../config/uk-direct-last-good.json',import.meta.url),'utf8'));
    assert.match(policy.dataLabSha,/^[a-f0-9]{40}$/,'Germany IONITY fallback pin is missing');
    checkoutDataLabSha=policy.dataLabSha;
  }else assert.equal(renewal.status,'accepted','Unknown Germany IONITY renewal status');
}
const matchingProvenance=provenanceManifest.sources.filter(source=>source.nationalSha256===nationalSha256&&source.ionitySha256===ionitySha256);
assert.ok(matchingProvenance.length>0,'Unknown Germany IONITY source provenance');
// A new unrelated Data Lab commit may reuse *identical* reviewed DE source bytes.
// Reject conflicting counter contracts and retain historical exact-SHA evidence.
for(const source of matchingProvenance)assert.deepEqual(source.expected,matchingProvenance[0].expected,
  'Conflicting Germany IONITY source provenance for identical digests');
const exact=matchingProvenance.filter(source=>source.referenceDataLabSha===checkoutDataLabSha);
assert.ok(exact.length<=1,'Duplicate Germany IONITY commit-specific provenance');
const provenance=exact[0]||[...matchingProvenance].sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0)[0];
for(const [key,value] of Object.entries(provenance.expected))assert.equal(supplement.metadata[key],value,`Germany IONITY ${key} drift`);
assert.deepEqual(supplement.metadata.provenance,{
  id:provenance.id,referenceDataLabSha:provenance.referenceDataLabSha,
  checkoutDataLabSha,
  nationalSha256,ionitySha256
});
assert.equal(supplement.sites.length,provenance.expected.isolatedUnpricedSupplement);
assert.equal(supplement.metadata.quarantinedNearThirdParty,8,'Ambiguous German IONITY sites must remain quarantined');
const supplementRows=await loaders['germany-ionity-isolated-r8']({});
assert.equal(supplementRows.length,provenance.expected.isolatedUnpricedSupplement,'German isolated supplement loader must retain the verified unpriced sites');
assert.ok(supplementRows.every(s=>s.offers.length===0),'Supplemental IONITY stations must not receive guessed tariffs');
const knownSupplementIds=new Set(supplementRows.map(s=>s.canonicalId));
assert.equal(knownSupplementIds.size,provenance.expected.isolatedUnpricedSupplement,'Supplemental IONITY canonical identities collide');

const deAll=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(root,'snapshot-inputs/DE/all.json.gz'))).toString('utf8'));
const deIonity=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(root,'snapshot-inputs/DE/direct/ionity_direct_stations_germany.json.gz'))).toString('utf8'));
const deCoordIndex=new Map();
for(const site of deAll.sites||[]){
  const co=site.coordinates||{},lat=Number(co.latitude),lon=Number(co.longitude);
  if(!Number.isFinite(lat)||!Number.isFinite(lon))continue;
  const key=lat.toFixed(6)+'|'+lon.toFixed(6);
  const rows=deCoordIndex.get(key)||[];rows.push(site);deCoordIndex.set(key,rows);
}
let safeIonityPoint=null;
for(const loc of deIonity.locations||[]){
  const lat=Number(loc.latitude),lon=Number(loc.longitude),key=lat.toFixed(6)+'|'+lon.toFixed(6),rows=deCoordIndex.get(key)||[];
  if(rows.length===1&&String(rows[0].operator||'').toLowerCase().includes('ionity')){
    safeIonityPoint={lat,lon,name:loc.name};break;
  }
}
assert.ok(safeIonityPoint,'No safe IONITY Germany smoke point found');
const isolatedPoint={lat:supplement.sites[0].coordinates.latitude,lon:supplement.sites[0].coordinates.longitude};
const isolatedResult=await engine.queryArea({countryCode:'DE',origin:isolatedPoint,radiusKm:0.2,routingBudget:20});
assert.ok(isolatedResult.stations.some(s=>knownSupplementIds.has(s.id)),'No isolated IONITY station surfaced through the production engine');
assert.ok(isolatedResult.stations.filter(s=>knownSupplementIds.has(s.id)).every(s=>(s.offers||[]).length===0),'Isolated IONITY stations acquired unsupported prices');
assert.ok(isolatedResult.diagnostics.sources['germany-ionity-isolated-r8']?.loaded===true,'Supplemental DE source did not load');

const deResult=await engine.queryArea({countryCode:'DE',origin:safeIonityPoint,radiusKm:5,routingBudget:20});
assert.ok(deResult.stations.length>0,'DE area query returned no stations');
assert.ok(deResult.stations.length<5000,'DE tiled query loaded unexpectedly many stations: '+deResult.stations.length);
const dePriced=deResult.stations.filter(s=>(s.offers||[]).length>0);
const ionityPriced=deResult.stations.filter(s=>(s.offers||[]).some(o=>o.provider==='IONITY Direct'));
assert.ok(ionityPriced.length>=1,'IONITY DE exact smoke point did not receive direct pricing');
assert.ok(deResult.diagnostics.sources['germany-production-snapshot']?.loaded===true);

const gbResult=await engine.queryArea({countryCode:'GB',origin:{lat:51.751274,lon:-0.313710},radiusKm:10,routingBudget:20});
assert.ok(gbResult.stations.length>0,'GB returned no stations');
const gbPriced=gbResult.stations.filter(s=>(s.offers||[]).length>0);
assert.ok(gbPriced.length>0,'GB returned no priced stations from exact tariff joins');
assert.ok(gbResult.diagnostics.sources['uk-production-open-feeds']?.loaded===true);
let sourceEvStations=0;
if(sourceEvActive){
  const sourceEvRaw=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(root,'snapshot-inputs/UK/sources/uk_source_ev_pcpr_v9.json.gz'))));
  const testedLocation=sourceEvRaw.sources[0].locations.find(loc=>loc.evses.some(evse=>evse.connectors.some(c=>c.tariff_ids?.length)));
  assert.ok(testedLocation,'Source EV archive has no deterministically scoped tariff');
  const origin={lat:Number(testedLocation.coordinates.latitude),lon:Number(testedLocation.coordinates.longitude)};
  const sourceEvResult=await engine.queryArea({countryCode:'GB',origin,radiusKm:2,routingBudget:20});
  assert.ok(sourceEvResult.diagnostics.sources['uk-source-ev-pcpr-direct']?.loaded===true,'Source EV runtime source did not load');
  const exact=sourceEvResult.stations.filter(s=>s.physicalOperator?.name==='Source EV'&&(s.offers||[]).some(o=>o.provider==='Source EV'&&o.connectorIds?.length===1&&o.stationIds?.includes(testedLocation.id)));
  assert.ok(exact.length>0,'Source EV exact connector offers missing near a verified site');
  sourceEvStations=exact.length;
}
let connectedKerbStations=0;
if(ckGuestActive){
  const ckResult=await engine.queryArea({countryCode:'GB',origin:{lat:51.866002,lon:-2.248667},radiusKm:2,routingBudget:20});
  assert.ok(ckResult.diagnostics.sources['uk-connected-kerb-guest-direct']?.loaded===true);
  const exact=ckResult.stations.filter(s=>s.physicalOperator?.name==='Connected Kerb'&&
    (s.offers||[]).some(o=>o.provider==='Connected Kerb'&&o.connectorIds?.length===1&&o.pricing?.timeZone==='UTC'));
  assert.ok(exact.length>0,'Connected Kerb guest exact connector offers missing near Gloucester');
  connectedKerbStations=exact.length;
}

const exactMfg=gbResult.stations.find(s=>(s.evses||[]).some(e=>e.id==='GB*MFL*E5550'));
assert.ok(exactMfg,'Expected MFG EVSE GB*MFL*E5550 missing from GB runtime query');
const ukRaw=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(root,'snapshot-inputs/UK/all.json.gz'))).toString('utf8'));
const mfgSource=(ukRaw.sources||[]).find(s=>s.name==='MFG EV Power');
assert.ok(mfgSource,'MFG source missing from pinned UK bundle');
let expectedTariff=null;
for(const loc of mfgSource.locations||[]){
  for(const evse of loc.evses||[]){
    if(evse.evse_id!=='GB*MFL*E5550')continue;
    const tid=String(evse.connectors?.[0]?.tariff_ids?.[0]??'');
    const rawTariff=(mfgSource.tariffs||[]).find(t=>String(t.id)===tid);
    expectedTariff=uk.tariffPricing(rawTariff);
  }
}
assert.ok(expectedTariff?.rules?.length,'Expected raw MFG tariff is not rankable');
const expectedRule=expectedTariff.rules[0];
const energyOffers=(exactMfg.offers||[]).flatMap(o=>(o.pricing?.rules||[]).map(r=>({provider:o.provider,price:r.pricePerKwh,currency:r.currency})));
assert.ok(energyOffers.some(x=>x.currency===expectedRule.currency&&Math.abs(Number(x.price)-Number(expectedRule.pricePerKwh))<1e-9),'Exact MFG tariff-id join did not survive runtime engine');


const esResult=await engine.queryArea({countryCode:'ES',origin:{lat:40.4168,lon:-3.7038},radiusKm:12,routingBudget:20});
assert.ok(esResult.stations.length>0,'ES Madrid runtime query returned no stations');
assert.ok(esResult.diagnostics.sources['spain-reve']?.loaded===true,'ES REVE runtime source not loaded');

const nlResult=await engine.queryArea({countryCode:'NL',origin:{lat:52.3676,lon:4.9041},radiusKm:12,routingBudget:20});
if(historicalR9){
  const legacyNlManifest=JSON.parse(fs.readFileSync(path.join(runtime,'data/non_tesla_netherlands/manifest.json'),'utf8'));
  assert.equal(legacyNlManifest.scope?.publishedToTcc,false,
    'Historical r9 NL exclusion requires an explicitly unpublished legacy source');
  assert.equal(registry.sources.find(s=>s.id==='netherlands-dotnl-national')?.active,false,
    'Historical r9 must not claim the later DOT-NL national overlay');
  assert.equal(registry.sources.find(s=>s.id==='netherlands-dotnl')?.active,true,
    'Historical r9 legacy NL source missing');
}else{
  assert.ok(nlResult.stations.length>0,'NL Amsterdam runtime query returned no stations');
  assert.ok(nlResult.diagnostics.sources['netherlands-dotnl-national']?.loaded===true,'NL runtime source not loaded');
}

const beActive=registry.sources.some(s=>s.id==='belgium-nap-national'&&s.active===true);
if(process.env.REQUIRE_BE==='1')assert.ok(beActive,'BE NAP source required by nine-country candidate');
let beResult=null,bePriced=[];
if(beActive){
  beResult=await engine.queryArea({countryCode:'BE',origin:{lat:50.85,lon:4.35},radiusKm:20,routingBudget:20});
  assert.ok(beResult.stations.length>0,'BE Brussels runtime query returned no stations');
  assert.ok(beResult.diagnostics.sources['belgium-nap-national']?.loaded===true,'BE NAP source not loaded');
  bePriced=beResult.stations.filter(s=>(s.offers||[]).some(o=>o.kind==='direct'&&o.currency==='EUR'));
  assert.ok(bePriced.length>0,'BE NAP exact gross EUR offers missing near Brussels');
}
if(energyvisionActive){
  const file=path.join(root,'snapshot-inputs/BE/energyvision-official.json.gz');
  const raw=JSON.parse(zlib.gunzipSync(fs.readFileSync(file)));
  const site=energyvisionBelgium.normalizePayload(raw).find(row=>row.offers.length);
  assert.ok(site,'EnergyVision has no exact price on a qualified EVSE');
  const area=await engine.queryArea({countryCode:'BE',origin:{lat:site.latitude,lon:site.longitude},radiusKm:2,routingBudget:20});
  assert.equal(area.diagnostics.sources['energyvision-be-official']?.loaded,true);
  const matched=area.stations.find(row=>row.id===site.canonicalId&&row.provenance.some(proof=>proof.sourceId==='energyvision-be-official'&&proof.sourceStationId===site.sourceStationId));
  assert.ok(matched?.offers.some(offer=>offer.id===site.offers[0].id&&offer.evseIds.length===1));
}

const frResult=await engine.queryArea({countryCode:'FR',origin:{lat:48.8566,lon:2.3522},radiusKm:25,routingBudget:20});
assert.ok(frResult.stations.length>0,'FR returned no stations');
if(iziviaReviewed){
  const found=await engine.queryArea({countryCode:'FR',origin:{lat:49.75946,lon:0.37593},radiusKm:2,routingBudget:20});
  assert.equal(found.diagnostics.sources[iziviaReviewed.id]?.loaded,true);
  const station=found.stations.find(item=>item.id==='FR:national:FRIZFPFAST97'&&item.provenance.some(proof=>proof.sourceId==='france-national'&&proof.sourceStationId==='FRIZFPFAST97'));
  const offers=station?.offers.filter(offer=>offer.sourceId===iziviaReviewed.id)||[];
  assert.deepEqual(offers.flatMap(offer=>offer.evseIds).sort(),['FRIZFEFAST9711','FRIZFEFAST9713']);
  const pricing=require(path.join(runtime,'assets/v9/pricing-engine.js'));
  const session={startAt:'2026-12-12T10:00:00+01:00',durationMinutes:10,chargingMinutes:10,energyKwh:10.1};
  for(const offer of offers){
    assert.equal(pricing.evaluateOffer(offer,session).totalEur,3.3);
    assert.equal(pricing.evaluateOffer(offer,{...session,startAt:'2026-12-12T11:00:00+01:00'}).totalEur,3.85);
    assert.equal(pricing.evaluateOffer(offer,{...session,energyKwh:100,durationMinutes:200,chargingMinutes:200}).totalEur,50);
  }
}
if(driveco){
  const compiled=JSON.parse(fs.readFileSync(path.join(root,'snapshot-inputs/FR/direct/driveco-direct.json')));
  const sample=compiled.directOffers[0];
  assert.ok(sample?.evseIds.length===1);
  const national=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(runtime,'data/v9/france-static/all.json.gz'))));
  const station=national.find(row=>row[0]===sample.stationIds[0]);
  assert.ok(station);
  const area=await engine.queryArea({countryCode:'FR',origin:{lat:station[3],lon:station[4]},radiusKm:2,routingBudget:20});
  assert.equal(area.diagnostics.sources[driveco.id]?.loaded,true);
  const result=area.stations.find(item=>item.id===`FR:national:${station[0]}`);
  const offer=result?.offers.find(item=>item.id===sample.id);
  assert.ok(offer?.evseIds.includes(sample.evseIds[0]));
  assert.equal(offer.pricing.postChargeFeeUnknown,sample.pricing.postChargeFeeUnknown);
  const pricing=require(path.join(runtime,'assets/v9/pricing-engine.js'));
  const base=pricing.evaluateOffer(offer,{energyKwh:10,durationMinutes:30});
  const rule=sample.pricing.rules[0];
  assert.equal(base.totalEur,Number(Math.max(sample.pricing.minimumTotalEur,10*rule.pricePerKwh+rule.sessionFeeEur).toFixed(6)));
}
if(spieDirectActive){
  const spiePayload=JSON.parse(fs.readFileSync(path.join(root,'snapshot-inputs/FR/direct/metropolis_spie_direct_offers.json'),'utf8'));
  if(Array.isArray(spiePayload.heldOffers)){
    const proof=JSON.parse(fs.readFileSync(path.join(root,'snapshot-inputs/FR/direct/metropolis_spie_official_france.json'),'utf8'));
    const exact=spiePayload.directOffers.flatMap(offer=>offer.evseIds);
    const accounted=[...exact,...spiePayload.heldOffers.map(offer=>offer.evseId)].sort();
    assert.deepEqual(accounted,proof.exact.map(row=>row.id_pdc_itinerance).sort());
    assert.equal(spiePayload.stats.compiled,exact.length);
    assert.equal(Object.values(spiePayload.stats.excluded).reduce((a,b)=>a+b,0),spiePayload.heldOffers.length);
    assert.equal(spiePayload.stats.specialRateWindowOffers,spiePayload.directOffers.filter(offer=>offer.pricing.postChargeFee.localRateWindows).length);
    assert.ok(spiePayload.stats.specialRateWindowOffers>0);
  }else{
    assert.equal(spiePayload.stats.sourceExact,740,'Metropolis source pin changed without audit');
    assert.equal(spiePayload.directOffers.length,740,'Metropolis exact offers lost');
    assert.equal(spiePayload.stats.specialRateWindowOffers,14,'Neuilly rate-window scope changed');
    assert.deepEqual(spiePayload.stats.excluded,{},'A sourced Metropolis offer was silently excluded');
  }
  const rawStatic=JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(runtime,'data/v9/france-static/all.json.gz'))));
  const staticById=new Map(rawStatic.map(row=>[row[0],row]));
  const spieRules=directOffers.normalizePayload(spiePayload).offerRules;
  const pricing=require(path.join(runtime,'assets/v9/pricing-engine.js'));
  for(const rule of spieRules){
    const raw=staticById.get(rule.stationIds[0]);
    assert.ok(raw,`Metropolis ${rule.id} lost its exact national station`);
    const fragment=nationalCompact.normalizeRow(raw,{countryCode:'FR',sourceId:'france-national',queryDate:'2026-10-13'});
    const station=dataEngine.resolveEntities([{source:registry.sources.find(s=>s.id==='france-national'),fragment}])[0];
    assert.ok(dataEngine.ruleMatchesStation(rule,station),`Metropolis ${rule.id} failed actual runtime identity rules`);
    const matchedEvse=station.evses.filter(evse=>(evse.pdcIds||[]).some(id=>rule.evseIds.includes(id)));
    assert.equal(matchedEvse.length,1,`Metropolis ${rule.id} no longer has one matching EVSE`);
    const quote=pricing.evaluateOffer(rule,{energyKwh:10.1,durationMinutes:60,chargingMinutes:60,
      postChargeMinutes:11.2,startAt:'2026-10-13T10:00:00Z'});
    const postFee=rule.pricing.postChargeFee;
    const postRate=postFee.localRateWindows
      ?postFee.localRateWindows.find(window=>window.start==='08:00')?.eurPerMinute
      :postFee.blockEur;
    assert.ok(Number.isFinite(postRate),`Metropolis ${rule.id} has no applicable post-charge rate`);
    const expected=Math.round((11*rule.pricing.rules[0].pricePerKwh+2*postRate)*100)/100;
    assert.equal(quote.complete,true,`Metropolis ${rule.id} became incalculable`);
    assert.equal(quote.totalEur,expected,`Metropolis ${rule.id} diverges from independent fee arithmetic`);
  }
  const spieArea=await engine.queryArea({countryCode:'FR',origin:{lat:48.69076,lon:2.37082},radiusKm:2,routingBudget:20});
  const station=spieArea.stations.find(s=>s.id==='FR:national:FRMGPP91326A');
  assert.ok(station,'Metropolis Juvisy station absent from national runtime');
  const offer=(station.offers||[]).find(o=>o.id==='metropolis-direct:FRMGPE91326AB1P5');
  assert.ok(offer,'Exact Metropolis direct offer failed to attach to Juvisy EVSE');
  assert.ok(offer.evseIds.includes('FRMGPE91326AB1P5'),'Metropolis offer lost exact EVSE identity');
  const quote=pricing.evaluateOffer(offer,{energyKwh:10.1,durationMinutes:60,chargingMinutes:60,
    postChargeMinutes:11.2,startAt:'2026-10-13T10:00:00Z'});
  assert.equal(quote.complete,true,'Metropolis public standard price became incalculable');
  assert.equal(quote.totalEur,6.23,'Metropolis started kWh and post-charge minutes billed incorrectly');
}
const frStaticManifest=JSON.parse(fs.readFileSync(path.join(runtime,'data/v9/france-static/manifest.json'),'utf8'));
if(frStaticManifest.exactSupplement){
  const belibIds=['FRV75PPX0750','FRV75PPX1633','FRV75PPX1634','FRV75PPX1817'];
  const calculationContext={TCCV9OfferEngine:{eligibleOffers:station=>station.offers||[]},TCCV9PricingEngine:require(path.join(runtime,'assets/v9/pricing-engine.js'))};
  runInNewContext(fs.readFileSync(path.join(runtime,'assets/v9/session-engine.js'),'utf8'),calculationContext);
  let electraOffers=0,electroverseOffers=0;
  for(const id of belibIds){
    const station=frResult.stations.find(s=>s.id==='FR:national:'+id);
    assert.ok(station,`Exact active Belib station ${id} missing at runtime`);
    const direct=(station.offers||[]).filter(o=>o.kind==='direct'&&String(o.id).includes(':'+id+':'));
    assert.equal(direct.length,1,`Belib ${id} direct offer did not attach uniquely`);
    const stationEvse=new Set((station.evses||[]).flatMap(e=>e.pdcIds||[]));
    assert.ok(direct[0].evseIds?.every(value=>stationEvse.has(value)),`Belib ${id} direct offer leaked to another EVSE`);
    const quote=calculationContext.TCCV9SessionEngine.evaluateStation(station,{energyKwh:5,durationMinutes:60,connectionMinutes:60,startDateTime:'2026-10-13T12:00:00+02:00',targetCurrency:'EUR'});
    const directQuote=[quote.best,...quote.alternatives].find(item=>item?.offerId===direct[0].id);
    assert.ok(directQuote?.total>0,`Belib ${id} direct offer attached but not calculable`);
    electraOffers+=(station.offers||[]).filter(o=>o.provider==='Electra').length;
    electroverseOffers+=(station.offers||[]).filter(o=>o.provider==='Electroverse').length;
  }
  assert.equal(electraOffers,17,'Exact Belib EVSEs lost Electra eMSP coverage');
  assert.equal(electroverseOffers,12,'Exact Belib EVSEs lost Electroverse eMSP coverage');
}
if(electric55ExactActive){
  const lons=await engine.queryArea({countryCode:'FR',origin:{lat:46.67493,lon:5.54852},radiusKm:0.2,routingBudget:20});
  assert.equal(lons.diagnostics.sources['france-e55c-offers']?.loaded,true);
  const station=lons.stations.find(s=>s.id==='FR:national:FR55CP39000LSAP7PPFG');
  assert.ok(station,'Electric 55 Lons exact national station missing');
  const direct=(station.offers||[]).filter(o=>o.id==='e55c-lons-le-saunier-lecourbe-direct'&&o.kind==='direct');
  assert.equal(direct.length,1,'collected Electric 55 direct offer was lost before EVSE attachment');
  assert.ok(direct[0].evseIds?.includes('FR55CEFR39000P7PPFG1'));
  assert.equal(lons.stations.filter(s=>(s.offers||[]).some(o=>o.id===direct[0].id)).length,1,
    'the exact site offer must not spread to nearby Electric 55 stations');
}
const irveReviewPath=path.join(root,'snapshot-inputs/FR/irve-source-review.json.gz');
if(fs.existsSync(irveReviewPath)){
  const review=JSON.parse(zlib.gunzipSync(fs.readFileSync(irveReviewPath)));
  assert.equal(frStaticManifest.sourceRetrievedAt,review.candidateReceipt.sourceRetrievedAt);
  assert.equal(frStaticManifest.allSha256,review.candidateReceipt.allSha256);
  const held=new Set(Object.values(review.platforms).flatMap(platform=>(platform.review||[]).map(row=>row.offerId)));
  for(const station of frResult.stations){
    for(const offer of station.offers||[]){
      assert.ok(!held.has(offer.id),'An eMSP offer needing station/EVSE requalification reached the runtime');
    }
  }
}
const frPriced=frResult.stations.filter(s=>(s.offers||[]).length>0);
const frElectroverse=frResult.stations.filter(s=>(s.offers||[]).some(o=>o.provider==='Electroverse'));
const frElectra=frResult.stations.filter(s=>(s.offers||[]).some(o=>o.provider==='Electra'));
const frDualEmsp=frResult.stations.filter(st=>{
  const providers=new Set((st.offers||[]).map(o=>o.provider));
  return providers.has('Electra')&&providers.has('Electroverse');
});
assert.ok(frElectroverse.length>0,'FR compact Electroverse offers did not attach in Paris-area runtime query');
const requireElectra=process.env.REQUIRE_ELECTRA_PLATFORM==='1';
if(requireElectra){
  assert.ok(frResult.diagnostics.sources['france-electra-platform']?.loaded===true,'FR Electra platform overlay source not loaded');
  assert.ok(frElectra.length>0,'FR Electra platform offers did not attach to national France stations');
  assert.ok(frDualEmsp.length>0,'FR national station hub did not independently receive both Electra and Electroverse offers');
}

const itResult=await engine.queryArea({countryCode:'IT',origin:{lat:41.9028,lon:12.4964},radiusKm:25,routingBudget:20});
assert.ok(itResult.stations.length>0,'IT returned no stations');
const itPriced=itResult.stations.filter(s=>(s.offers||[]).length>0);
const itIonityPriced=itResult.stations.filter(s=>(s.offers||[]).some(o=>o.provider==='IONITY Direct'));
assert.ok(itIonityPriced.length>0,'IT exact IONITY offers did not attach to Rome-area PUN stations');

const atlanteProbe=await engine.queryArea({countryCode:'IT',origin:{lat:44.958471,lon:9.909126},radiusKm:2,routingBudget:20});
const atlanteSmoke=atlanteProbe.stations.find(s=>
  (s.evses||[]).some(e=>e.id==='IT*ATE*E01003*1'||(e.aliases||[]).includes('IT*ATE*E01003*1')) &&
  (s.offers||[]).some(o=>o.provider==='Atlante direct')
);
assert.ok(atlanteSmoke,'Atlante Italy exact offer did not attach to pinned Fiorenzuola EVSE IT*ATE*E01003*1');

const chResult=await engine.queryArea({countryCode:'CH',origin:{lat:47.61764,lon:9.2688},radiusKm:8,routingBudget:20});
assert.ok(chResult.stations.length>0,'CH returned no stations');
const chPriced=chResult.stations.filter(s=>(s.offers||[]).length>0);
const chAviaPriced=chResult.stations.filter(s=>(s.offers||[]).some(o=>o.provider==='AVIA VOLT direct'));
assert.ok(chAviaPriced.length>0,'CH exact AVIA offers did not attach around validated Altnau EVSE');

const maResult=await engine.queryArea({countryCode:'MA',routingBudget:20});
const evgoReceiptPath=path.join(root,'snapshot-inputs/MA/evgo-refresh-receipt.json');
if(fs.existsSync(evgoReceiptPath)){
  const receipt=JSON.parse(fs.readFileSync(evgoReceiptPath,'utf8'));
  if(receipt.state==='accepted_preview'){
    const evgoRaw=JSON.parse(fs.readFileSync(path.join(root,'snapshot-inputs/MA/sources/evgo-production.json'),'utf8'));
    assert.equal(evgoRaw.generated_at,receipt.sourceRetrievedAt,'EVGO served timestamp must match fresh receipt');
    const referenced=new Set(evgoRaw.stations.filter(st=>st.evses.some(evse=>evse.tariffId!=null)).map(st=>String(st.locationId)));
    const forbiddenFreeIds=new Set([...referenced].map(id=>'evgo-free:'+id));
    const native=ma.normalizeEvgoDataset(evgoRaw);
    assert.equal(native.length,evgoRaw.stations.length);
    for(const station of [...native,...maResult.stations]){
      assert.ok(!(station.offers||[]).some(o=>forbiddenFreeIds.has(o.id)),
        'A referenced EVGO tariff must not be inherited as free');
    }
  }
}
assert.ok(maResult.stations.length>=150,'MA station count too low: '+maResult.stations.length);
const maPriced=maResult.stations.filter(s=>(s.offers||[]).length>0);
assert.ok(maPriced.length>=100,'MA priced station count too low: '+maPriced.length);
for(const id of ['morocco-evgo-native','morocco-fastvolt-public','morocco-kilowatt-public','morocco-totalenergies-hosts']){
  assert.ok(maResult.diagnostics.sources[id]?.loaded===true,'MA source not loaded: '+id);
}
const maRegistrySources=subRegistry.sources.filter(s=>(s.countries||[]).includes('MA'));
for(const src of maRegistrySources){
  const serialized=JSON.stringify(src);
  assert.ok(!serialized.includes('raw.githubusercontent.com/yass3705/tesla-charge-companion-data-lab/main'),'MA source still depends on Data Lab main: '+src.id);
}

console.log(JSON.stringify({
  ok:true,
  TESLA:{localInventoryPresent:true,bytes:teslaBytes.byteLength},
  ES:{stations:esResult.stations.length,sourceLoaded:true},
  NL:{stations:nlResult.stations.length,sourceLoaded:!historicalR9,historicalLegacySource:historicalR9},
  BE:{stations:beResult?.stations.length||0,pricedStations:bePriced.length,sourceLoaded:beActive},
  DE:{supplementalIsolatedUnpriced:supplementRows.length,areaStations:deResult.stations.length,pricedStations:dePriced.length,ionityDirectSmokeStations:ionityPriced.length,tiled:true},
  GB:{stations:gbResult.stations.length,pricedStations:gbPriced.length,mfgExactTariffIdJoinVerified:true,sourceEvStations,connectedKerbStations},
  FR:{stations:frResult.stations.length,pricedStations:frPriced.length,electroverseStations:frElectroverse.length,electraStations:frElectra.length,dualEmspStations:frDualEmsp.length},
  IT:{stations:itResult.stations.length,pricedStations:itPriced.length,ionityExactPricedStations:itIonityPriced.length,atlanteExactSmoke:true},
  CH:{stations:chResult.stations.length,pricedStations:chPriced.length,aviaExactPricedStations:chAviaPriced.length},
  MA:{stations:maResult.stations.length,pricedStations:maPriced.length,allRuntimeSourcesSnapshotLocal:true}
}));
