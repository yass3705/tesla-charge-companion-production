import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { createHash } from 'node:crypto';
import vm from 'node:vm';
const require=createRequire(import.meta.url);
const root=path.resolve(process.argv[2]);
const runtime=path.join(root,'runtime');
const base=(process.env.TCC_LIVE_TEST_ORIGIN||'http://127.0.0.1:8766')+'/';
const receipt=await (await fetch(base+'snapshot-inputs/FR/recette-live.json')).json();
assert.equal(receipt.productionPublication,false);
const all=await (await fetch(base+'runtime/data/v9/france-static/all.json.gz')).arrayBuffer();
assert.equal(createHash('sha256').update(Buffer.from(all)).digest('hex'),receipt.irve.allSha256);
const registry=JSON.parse(fs.readFileSync(path.join(runtime,'data/v9/source-registry.json')));
const browser=require(path.join(runtime,'assets/v9/browser-loaders.js'));
const direct=require(path.join(runtime,'assets/v9/adapters/direct-offers.js'));
const national=require(path.join(runtime,'assets/v9/adapters/national-compact.js'));
const prices=require(path.join(runtime,'assets/v9/pricing-engine.js'));
const offerEngine=require(path.join(runtime,'assets/v9/offer-engine.js'));
const sessions=require(path.join(runtime,'assets/v9/session-engine.js'));
const loaders=browser.createRegistryLoaders({registry,basePath:base+'runtime',adapters:{directOffers:direct,nationalCompact:national},fetchImpl:(u,o)=>fetch(new URL(u),o)});
for(const id of receipt.pausedFranceSources) assert.equal(loaders[id],undefined);
const fr=await loaders['france-national']({origin:{lat:48.84254,lon:2.586},radiusKm:5});
assert.ok(fr.some(s=>s.sourceStationId==='FRSIPP77083003' || s.canonicalId?.includes('FRSIPP77083003')));
const rows=await loaders['france-labb-recipe-exact']();
const match=rows.offerRules.find(o=>o.stationIds.includes('FRSIPP77083003') && o.evseIds.includes('FRSIPE770830031'));
assert.ok(match);
const charge=prices.evaluateOffer(match,{durationMinutes:60,energyKwh:7,startAt:'2026-12-11T13:00:00+01:00',timeZone:'Europe/Paris'});
assert.equal(charge.complete,true);
assert.equal(charge.totalEur,6.50);
console.log('Latest IRVE served at exact receipt hash; real Champs-sur-Marne Direct prices 60 min at EUR 6.50.');

const station=fr.find(s=>s.sourceStationId==='FRSIPP77083003');
assert.ok(station);
const merged=offerEngine.mergeStationOffers(station, rows.offerRules.filter(o=>o.stationIds.includes(station.sourceStationId)));
const sub=merged.offers.find(o=>o.subscriptionId==='labornebleue-annual');
assert.ok(sub);
assert.equal(sub.metadata.annualFeeEur,10);
const session={durationMinutes:60,energyKwh:7,startAt:'2026-12-11T13:00:00+01:00',timeZone:'Europe/Paris'};
assert.equal(sessions.evaluateStation(merged,session).best.total,6.50);
assert.equal(sessions.evaluateStation(merged,session,{selectedSubscriptions:['labornebleue-annual']}).best.total,5.50);
assert.equal(receipt.rankableSubscriptions, rows.offerRules.filter(o=>o.subscriptionId).length);
console.log('Real Champs-sur-Marne offer is EUR 5.50 only when the EUR 10/year subscription is selected.');

const shellHtml=await (await fetch(base+'v9-production-shell/')).text();
const notice=shellHtml.match(/<aside id="v9-live-recette"[\s\S]*?<\/aside>/)?.[0];
assert.ok(notice?.includes('IRVE'));
const shellConfig=await (await fetch(base+'v9-production-shell/shell-config.json')).json();
let importedNotice, written;
const head={prepend(){},append(){}}, body={append(){},prepend(node){importedNotice=node;}};
const parsed={querySelector:()=>({content:shellConfig.expectedControlBuild}),createElement:()=>({setAttribute(){}}),head,body,
  importNode:(node,deep)=>{assert.equal(deep,true);return node;},
  get documentElement(){return {outerHTML:importedNotice||''}}};
await vm.runInNewContext(shellHtml.match(/<script>([\s\S]*?)<\/script>/)[1],{
  fetch:async()=>({ok:true,json:async()=>shellConfig,text:async()=>''}),
  DOMParser:class{parseFromString(){return parsed}},
  document:{getElementById(id){assert.equal(id,'v9-live-recette');return notice},open(){},write(x){written=x},close(){}},
  location:{replace(){throw new Error('V9 shell used the fallback')}},
  console
});
assert.ok(written?.includes(notice));
console.log('Source notice persists after the shell replaces the loading document.');
