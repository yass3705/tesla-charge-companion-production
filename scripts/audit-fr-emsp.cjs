const fs=require('node:fs'), zlib=require('node:zlib'), path=require('node:path');
const [root,modules,output]=process.argv.slice(2);
const national=require('../runtime-overrides/assets/v9/adapters/national-compact.js');
const adapter=require('../runtime-overrides/assets/v9/adapters/direct-offers.js');
const engine=require('../runtime-overrides/assets/v9/data-engine.js');
const before=require(path.resolve(modules,'before.js'));
const after=require(path.resolve(modules,'session-engine.js'));
const read=file=>JSON.parse(zlib.gunzipSync(fs.readFileSync(path.join(root,file))));
const normalize=id=>String(id||'').toUpperCase().replace(/[\s*.-]/g,'');
const rows=read('runtime/data/v9/france-static/all.json.gz');
const owners=new Map();
for(const row of rows)for(const config of row[8])for(const id of config[6]||[]){
  const key=normalize(id);
  if(!owners.has(key))owners.set(key,new Set());
  owners.get(key).add(row[0]+'|'+id);
}
const session={startAt:'2026-12-18T12:00:00Z',energyKwh:5,durationMinutes:60,chargingMinutes:60,targetCurrency:'EUR'};
const stats={},witnesses=[],networks=[];
for(const channel of ['electra','electroverse']){
  const folder='snapshot-inputs/FR/platforms/'+channel;
  const index=new Map(),offers=[],matched=new Set(),priced=new Set(),raw=new Map();
  if(channel==='electra'){
    const locations=read(folder+'/source-locations.json.gz').locations;
    for(const loc of locations)for(const evse of loc.evses){
      const key=normalize(evse.evseId);
      if(!key)continue;
      if(!raw.has(key))raw.set(key,[]);
      raw.get(key).push({location:loc.id,tariffs:loc.chargeTariffs?.length||0,status:evse.status,
        reference:evse.physicalReference,cpo:loc.cpo?.name,address:loc.address,coordinates:loc.coordinates,
        types:loc.connectorTypes,maxPower:loc.maxPower});
    }
  }
  const manifest=JSON.parse(fs.readFileSync(path.join(root,folder,'manifest.json')));
  for(const tile of manifest.tiles){
    const data=read(folder+'/'+tile.file);
    for(const offer of data.emspOffers){
      const rule=adapter.emspRule(offer,'FR');
      offers.push(rule);
      for(const key of new Set(rule.evseIds.map(normalize))){
        if(!index.has(key))index.set(key,[]);
        index.get(key).push(rule);
      }
    }
  }
  const reasons={},signals={},previouslyPriced=new Set();
  const counts={},byNetwork=new Map(),changes=[];
  for(const row of rows){
    const station=national.normalizeRow(row,{countryCode:'FR',sourceId:'france-national',queryDate:'2026-12-18'});
    const pdc=new Map();
    for(const evse of station.evses)for(const id of evse.pdcIds||[]){
      if(!pdc.has(id))pdc.set(id,[]);
      pdc.get(id).push({...evse,pdcIds:[id],aliases:['irve-pdc:'+id]});
    }
    for(const [id,evses] of pdc){
      const key=normalize(id),candidates=index.get(key)||[],sources=raw.get(key)||[];
      const flag=name=>{signals[name]=(signals[name]||0)+1;};
      if(candidates.length)flag(candidates.some(r=>r.evseIds[0]===id)?'literal':'normalized');
      if(owners.get(key).size>1)flag('collision');
      if(sources.length>1)flag('multipleSourceRows');
      if(sources.length===1){
        const source=sources[0];
        if(source.status)flag('status_'+source.status);
        if(source.coordinates&&engine.distanceKm({lat:row[3],lon:row[4]},source.coordinates)>1)flag('distanceOver1km');
        if(source.maxPower&&evses.some(e=>e.connectors[0].powerKw*1000>source.maxPower+500))flag('powerAboveSite');
      }
      const scoped={...station,id:station.canonicalId,evses,offers:[]};
      const rules=candidates.filter(rule=>engine.ruleMatchesStation(rule,scoped));
      const results=[];
      for(const rule of rules){
        matched.add(rule);
        for(const evse of evses){
          const [target]=engine.applyOfferRules([{...scoped,evses:[evse]}],[{rule,source:{id:channel}}]);
          const quote=after.evaluateStation(target,session);
          const total=quote.best?.total??null;
          if(total!==null)priced.add(rule);
          const previous=before.evaluateStation(target,session).best?.total??null;
          if(previous!==null)previouslyPriced.add(rule);
          if(total===null){
            const reason=quote.incomplete[0]?.incompletePricingReason||quote.incomplete[0]?.result?.reason||'ineligible';
            reasons[reason]=(reasons[reason]||0)+1;
          }
          if(previous!==total)changes.push({id,offer:rule.id,previous,total});
          results.push({offer:rule.id,config:evse.id,total,previous,reason:quote.incomplete[0]?.incompletePricingReason||quote.incomplete[0]?.result?.reason});
        }
      }
      const conflict=evses.some(e=>new Set(results.filter(r=>r.config===e.id&&r.total!==null).map(r=>r.total)).size>1);
      let status='unverified';
      if(owners.get(key).size>1||conflict||sources.length>1)status='ambiguous';
      else if(results.some(r=>r.total!==null))status='priced';
      else if(rules.length)status='unpriced';
      else if(candidates.length)status='candidate_unmatched';
      else if(sources.some(s=>s.tariffs))status='raw_site_tariff_only';
      else if(sources.length)status='raw_no_site_tariff';
      const network=row[5]||'unknown';
      if(!byNetwork.has(network))byNetwork.set(network,{});
      for(const group of [counts,byNetwork.get(network)])group[status]=(group[status]||0)+1;
      if(['FRALLPEVCARSFCAMP','FREVCP000155','FRSGAP1M2108','FRLE2P2065861108419868068','FRLE2P4956359327496492646'].includes(row[0]))
        witnesses.push({channel,station:row[0],network,address:row[2],lat:row[3],lon:row[4],id,status,sources,results});
    }
  }
  stats[channel]={generatedAt:manifest.generatedAt,offers:offers.length,matched:matched.size,priced:priced.size,
    unmatched:offers.length-matched.size,rawDistinct:raw.size,previouslyPriced:previouslyPriced.size,reasons,signals,counts,changedConfigurations:changes.length};
  for(const [network,values] of byNetwork)networks.push({channel,network,...values});
  fs.writeFileSync(path.join(output,channel+'-changes.json'),JSON.stringify(changes));
  console.log(stats[channel]);
}
fs.writeFileSync(path.join(output,'audit.json'),JSON.stringify({session,stats,networks,witnesses},null,2));
