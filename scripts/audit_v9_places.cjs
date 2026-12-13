// Offline replay against a published data root and the corresponding built runtime.
// node scripts/audit_v9_places.cjs DATA_ROOT BUILT_SITE FR > FR.ndjson
const fs=require('node:fs'),path=require('node:path'),{pathToFileURL}=require('node:url');
const [, ,root,dist,countryCode]=process.argv;
const base=path.resolve(root,'runtime'),lib=path.resolve(dist,'runtime/assets/v9');
const registry=require(path.join(base,'data/v9/source-registry.json'));
const loaders=require(path.join(lib,'browser-loaders.js'));
const engine=require(path.join(lib,'data-engine.js'));
const shell=require('../v9-production-shell/bridge.js');
const adapters={};
for(const file of fs.readdirSync(path.join(lib,'adapters')).filter(name=>name.endsWith('.js'))){
  const key=file.slice(0,-3).replace(/-([a-z])/g,(_,s)=>s.toUpperCase());
  adapters[key]=require(path.join(lib,'adapters',file));
}
require(path.join(lib,'production-loader-extension.js')).install({baseLoaders:loaders,adapters});
const query={countryCode,origin:{lat:45,lon:0},radiusKm:24000};
registry.sources=registry.sources.filter(s=>engine.sourceApplies(s,query)&&s.id!=='user-stations'&&
  s.capabilities?.some(c=>c==='inventory'||c==='connectors'));
const sourceLoaders=loaders.createRegistryLoaders({registry,basePath:pathToFileURL(base+'/').href,adapters,
  fetchImpl:async url=>new Response(fs.readFileSync(new URL(url)))});
(async()=>{
  const items=[];
  for(const source of registry.sources){
    try{
      const data=await sourceLoaders[source.id](query,source);
      const fragments=Array.isArray(data)?data:data.fragments||data.stations||[];
      const excluded=new Set((source.excludeOperatorIds||[]).map(engine.operatorId));
      for(const fragment of fragments){
        if(fragment.countryCode!==countryCode||excluded.has(engine.operatorId(fragment.physicalOperator))||
          excluded.has(engine.operatorId(fragment.networkBrand)))continue;
        // No price is needed for either identity or access.
        items.push({source,fragment:{...fragment,offers:[]}});
      }
    }catch(error){console.error(countryCode,source.id,error.message);process.exitCode=1;}
  }
  for(const s of engine.resolveEntities(items)){
    const row={id:s.id,countryCode,name:s.name,label:shell.stationDisplayName(s),address:s.address,
      operator:s.physicalOperator.name,access:shell.siteAccess(s),condition:s.access?.siteAccess,
      source:s.provenance.map(p=>p.sourceId),network:s.networkBrand};
    console.log(JSON.stringify(row));
  }
})();
