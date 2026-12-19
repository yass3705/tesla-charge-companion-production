// Recette only. Never feed group evidence into the offer catalogue.
const history=require('./history.json');
const evidence=require('./fecamp.json');
const paris=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Paris'});
function qualify(index,instant,proof=evidence){
  const {observation:o,evses,historic}=proof;
  if(!Number.isFinite(Date.parse(instant))||paris.format(new Date(instant))!=='2026-12-19'||
    proof.site!=='069cc584-3292-4939-88c3-9a763107f809'||proof.operator!=='Allego'||
    proof.country!=='FR'||proof.address!==o.address||proof.address!=='Rue Charles Leborgne'||
    proof.city!=='Fecamp'||o.city!=='Fécamp'||o.groups.length!==2||historic.length!==2||
    evses.length!==8||history.points.length!==8)return null;
  const matched=new Set();
  for(const [raw,reference] of evses){
    const p=history.points.find(p=>p.codes[0].raw===raw);
    if(!p||matched.has(p)||reference.replace('-','')!==raw)return null;
    for(const c of p.codes){
      const q={country:'FR',operator:'ALLEGO',station:c.station,kind:p.kind,kw:p.kw};
      if(index.resolve({...q,code:c.raw})?.id!==p.id||
        (c.source==='evCars'&&index.resolve({...q,code:reference})?.id!==p.id))return null;
    }
    matched.add(p);
  }
  for(const [kind,maxKw,rate] of [['CCS',150,.49],['Type 2',7,.36]]){
    const g=o.groups.find(g=>g.kind===kind);
    if(g?.count!==4||g.maxKw!==maxKw||g.eurKwh!==rate||
      history.points.filter(p=>p.kind===kind).length!==4||
      historic.filter(t=>t.currency==='EUR'&&t.energy===rate).length!==1)return null;
  }
  const dc=o.groups.find(g=>g.kind==='CCS');
  const points=new Map();
  for(const p of matched)if(p.kind===dc.kind&&p.kw===dc.maxKw){
    points.set(p.id,{provider:'Electra',kind:'emsp',eurKwh:dc.eurKwh,
      source:o.source,total:null,parking:null,comparable:false});
  }
  if(points.size!==4)return null;
  return {points,acGroupOnly:{...o.groups.find(g=>g.kind==='Type 2'),irveKw:22,
    conflict:'7 kW Electra / 22 kW IRVE',duration:null,total:null},
    lookup(query){return points.get(index.resolve(query)?.id)??null}};
}
module.exports={qualify};
