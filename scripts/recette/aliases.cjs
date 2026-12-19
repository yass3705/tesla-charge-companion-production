// Read-only pilot. No import from the production shell.
const {isDeepStrictEqual:equal}=require('node:util');
const normalize=value=>typeof value==='string'&&/^[a-z0-9 *-]+$/i.test(value)
  ?value.toUpperCase().replace(/[ *-]/g,''):'';

function buildIndex(history,rows){
  const owners=new Map(),counts=new Map(),points=new Map(),review=[];
  const add=(map,key)=>map.set(key,(map.get(key)||0)+1);
  for(const row of rows){
    for(const group of row[8]||[])for(const raw of group[6]||[]){
      const key=normalize(raw);
      if(!owners.has(key))owners.set(key,[]);
      owners.get(key).push({row,group});
    }
  }
  // Count before validation so even an inconsistent third mapping blocks both ends.
  for(const p of history.points){
    add(counts,p.id);
    for(const c of p.codes)add(counts,normalize(c.raw));
  }
  for(const p of history.points){
    const valid=history.country==='FR'&&history.operator==='ALLEGO'&&history.site==='carrefour-fecamp-leborgne'
      &&history.status==='observed_together'&&history.replacementDate===null
      &&counts.get(p.id)===1&&p.codes.length===2&&new Set(p.codes.map(c=>c.station)).size===2
      &&p.codes.every(c=>{
        const key=normalize(c.raw),hits=owners.get(key)||[];
        if(!key||key!==c.normalized||counts.get(key)!==1||!history.sources[c.source]||!hits.length)return false;
        const station={evCars:'FRALLPEVCARSFCAMP',qualiCharge:'FREVCP000155'}[c.source];
        if(c.station!==station||!hits.every(({row})=>row[0]===station&&row[5]===history.operator&&row[10]==='EV Cars'))return false;
        const profiles=hits.map(({group:g})=>[g[1],g[2],g[3]]).sort();
        return (p.kind==='CCS'&&p.kw===150&&equal(profiles,[['IRVE · CCS 150 kW','DC',150]]))||
          (p.kind==='Type 2'&&p.kw===22&&equal(profiles,[['IRVE · EF 22 kW','AC',22],['IRVE · Type 2 22 kW','AC',22]]));
      });
    if(!valid){review.push(p.id);continue}
    for(const c of p.codes)points.set(c.normalized,{p,station:c.station});
  }
  function resolve({country,operator,station,code,kind,kw}){
    const hit=points.get(normalize(code));
    return hit&&country===history.country&&operator===history.operator&&station===hit.station&&
      kind===hit.p.kind&&kw===hit.p.kw?hit.p:null;
  }
  return {resolve,review};
}

// Search both literal keys in each channel. A match alone cannot create a rule.
// Only existing, independently verified connector-backed rules may be returned.
function lookup(index,query,provider,rules,links){
  const point=index.resolve(query);
  if(!point||!['Electra','Electroverse'].includes(provider))return [];
  const keys=point.codes.map(c=>c.normalized);
  const candidates=rules.filter(r=>r.provider===provider&&r.evseIds?.some(v=>keys.includes(normalize(v))));
  const receipts=links.filter(l=>l.point===point.id&&l.provider===provider);
  if(receipts.length!==1)return [];
  const [proof]=receipts;
  if(!keys.includes(normalize(proof.raw))||proof.kw!==point.kw||
    proof.standard!==(point.kind==='CCS'?'IEC_62196_T2_COMBO':'IEC_62196_T2'))return [];
  const matches=candidates.filter(r=>r.id===proof.offer);
  if(!matches.length||matches.some(r=>!equal(r,matches[0])))return [];
  const rule=matches[0],m=rule.metadata;
  if(rule.evseIds.length!==1||!equal(rule.countries,['FR'])||!rule.pricing?.rules?.length||
    m?.verified!==true||m.verifiedScope!=='exact_evse'||m.tariffHash!==proof.tariffHash||
    normalize(m.physicalReference)!==normalize(proof.raw)||!equal(m.connectorPks,[proof.connector]))return [];
  return [rule];
}
module.exports={buildIndex,lookup,normalize};

// A caller may have both national declarations on screen at the same time.
function byPoint(index,queries,channels,links){
  const result=new Map();
  for(const query of queries){
    const p=index.resolve(query);
    if(!p||result.has(p.id))continue;
    const offers=[];
    for(const provider of ['Electra','Electroverse'])
      offers.push(...lookup(index,query,provider,channels[provider]||[],links));
    result.set(p.id,offers);
  }
  return result;
}
module.exports.byPoint=byPoint;
