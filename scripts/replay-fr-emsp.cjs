const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const browser=require('../runtime-owned/assets/v9/browser-loaders.js');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const [root,output]=process.argv.slice(2);
const registry=JSON.parse(fs.readFileSync(path.join(root,'runtime/data/v9/source-registry.json')));
const audit=JSON.parse(fs.readFileSync(path.join(output,'audit.json')));
async function replay(){
  const proof=[];
  for(const [channel,id] of [['electra','france-electra-platform'],['electroverse','france-electroverse-r8']]){
    const source=registry.sources.find(row=>row.id===id);
    const loader=browser.createShardedOfferLoader({source,adapter,basePath:path.resolve(root,'runtime'),
      fetchImpl:async file=>new Response(fs.readFileSync(file))});
    for(const [city,lat,lon] of [['Fécamp',49.75,.37],['Le Havre',49.49,.11]]){
      const {offerRules}=await loader({origin:{lat,lon},radiusKm:5});
      const cases=audit.witnesses.filter(row=>row.channel===channel&&Math.abs(row.lat-lat)<.05);
      let verified=0;
      for(const row of cases){
        for(const result of row.results){
          assert.ok(offerRules.some(rule=>rule.id===result.offer&&rule.evseIds.includes(row.id)),row.id);
          verified++;
        }
      }
      proof.push({city,channel,pdc:cases.length,verified});
    }
  }
  console.log(proof);
}
replay().catch(error=>{console.error(error);process.exitCode=1;});
