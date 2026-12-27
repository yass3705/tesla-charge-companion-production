// What the site knows of one country, read by its own engine from the published data.
// usage: node abroad_points.cjs <assets/v9> <published folder> <CC> <out.json>          every charging point
//        node abroad_points.cjs <assets/v9> <published folder> <CC> --lane <source id>  the points that a price source reaches
const fs=require('fs'),path=require('path'),{pathToFileURL}=require('url');
const [,,code,folder,country,out,lane]=process.argv,assets=path.resolve(code),root=path.resolve(folder,'runtime'),load=p=>require(path.join(assets,p));
const engine=load('data-engine.js'),base=load('browser-loaders.js'),extension=load('production-loader-extension.js');
const camel=x=>x.replace(/-./g,m=>m[1].toUpperCase());
const adapters=Object.fromEntries(fs.readdirSync(path.join(assets,'adapters')).filter(f=>f.endsWith('.js')).map(f=>[camel(f.slice(0,-3)),load('adapters/'+f)]));
extension.install({baseLoaders:base,adapters});
const fetchImpl=async url=>{try{return new Response(fs.readFileSync(String(url).startsWith('file:')?new URL(String(url).split('?')[0]):path.resolve(root,String(url))),{status:200});}catch(e){return new Response(String(e),{status:404});}};
const registry=JSON.parse(fs.readFileSync(path.join(root,'data/v9/source-registry.json')));
registry.sources=registry.sources.filter(s=>s.id===lane||s.id!=='tesla-global'&&(s.capabilities||[]).some(c=>c!=='tariff'));
// The rule of the page: a type without a current is told by its power.
const kindOf=(c,kw)=>{
  const raw=String(c.kind||c.currentType||c.powerType||c.plugName||c.plugType||'').toUpperCase();
  return/DC|CCS|CHADEMO|COMBO/.test(raw)?'DC':/AC|TYPE ?2/.test(raw)?'AC':kw>22?'DC':'AC';
};
(async()=>{
  const loaders=base.createRegistryLoaders({registry,basePath:pathToFileURL(root+path.sep).href.replace(/\/$/,''),adapters,fetchImpl});
  const area=await engine.createEngine({registry,loaders}).queryArea({countryCode:country,origin:{lat:48,lon:6},radiusKm:3500});
  if(area.diagnostics.errors.length)throw Error(JSON.stringify(area.diagnostics.errors).slice(0,500));
  if(lane){
    let stations=0,points=0,offers=0;
    for(const s of area.stations){
      const mine=(s.offers||[]).filter(o=>o.sourceId===lane);if(!mine.length)continue;
      stations++;offers+=mine.length;
      points+=s.evses.filter(e=>mine.some(o=>o.evseIds?.length?[e.id,...(e.aliases||[])].some(x=>o.evseIds.includes(x))
        :(e.connectors||[]).some(c=>{const kw=Number(c.powerKw??e.powerKw);return o.connectorKinds.includes(kindOf(c,kw))&&kw>=o.minPowerKw&&kw<=o.maxPowerKw;}))).length;
    }
    return console.log(JSON.stringify({stations,points,offers,allStations:area.stations.length}));
  }
  const rows=area.stations.filter(s=>Number(s.latitude)&&Number(s.longitude)).map(s=>[s.id,s.name||'',s.address||'',Number(s.latitude),Number(s.longitude),s.physicalOperator?.name||'',
    (s.evses||[]).map(e=>[e.id,e.aliases||[],(e.connectors||[]).map(c=>{const kw=Number(c.powerKw??e.powerKw)||0;return[kindOf(c,kw),kw];})])]);
  fs.writeFileSync(out,JSON.stringify(rows));
})().catch(e=>{console.error(e);process.exit(1);});
