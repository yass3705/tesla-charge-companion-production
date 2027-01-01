// Links between verified Electroverse units and national IRVE codes that the exact native path cannot make.
// Rules authorised by the project owner on 2026-12-25 and 26, and the plain case that both paths left out until then:
// the native path needs 15 m and one supplier card per unit. Pure functions: no network, no file, no publication.
//   exact-code-same-operator          same full code, same operator, within 150 m; further away (5 km at most) the town
//                                     and the power must agree too. Several cards of one unit are one unit.
//   exact-code-corroborated-operator  same full code within 150 m; the two operator names differ, but the pair is
//                                     confirmed by at least five identical codes within 15 m
//   code-suffix-same-station          the source reference is the end of one single code of the matched station
//   station-single-price              every priced unit of that current has one tariff, applied to the same power
//   station-power-price               (project owner, 2026-12-26) the station has several tariffs for that current, one per
//                                     power: every supplier plug of the point's power has the same one, for each plug of the
//                                     point. The register must not declare more points of that power than the supplier shows:
//                                     it sometimes gives 22 kW to every point of a station with three 7 kW units.
//                                     It only completes: any other link of the point prevails.
//   station-numbers                   (2027-01-02) the units are numbered like the end of the codes of the station, see ordinals()
//   operator-single-price             last resort (project owner, 2026-12-25): the supplier shows one single tariff for that
//                                     current on every unit of the operator in France. It then also applies to a code read
//                                     on a misplaced card, and to a code missing from the operator's card within 400 m.
//                                     The national operator must have that single tariff too: IZIVIA, for instance, also
//                                     declares the car parks of Q-Park and Indigo. A station without any supplier card nearby
//                                     stays without a price.
// The state of a charging point comes from the national register only (project owner, 2026-12-25). The supplier is read at
// night, when a shop car park is closed: its state never holds a price, unless the unit is planned or removed.
// It only settles two cards of one place with two prices: a card without any working unit is the abandoned one.
export const RULES=['exact-code-same-operator','exact-code-corroborated-operator','code-suffix-same-station','station-single-price','operator-single-price','station-power-price','station-numbers'];
export const CONFIRMATIONS=5,NEAR=15,SAME_PLACE=150,SAME_TOWN=5000,AROUND=400,NETWORK_UNITS=100,NETWORK_SITES=20;
export const code=x=>String(x??'').toUpperCase().replace(/[^A-Z0-9]/g,'');
export const label=x=>String(x??'').normalize('NFKD').toUpperCase().replace(/[^A-Z0-9]/g,'');
const words=x=>String(x??'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toUpperCase().split(/[^A-Z0-9]+/).filter(Boolean);
const installed=x=>['AVAILABLE','CHARGING','OUTOFORDER','INOPERATIVE','BLOCKED','RESERVED','UNKNOWN'].includes(x);
const CURRENT={IEC_62196_T2:'AC',IEC_62196_T3A:'AC',IEC_62196_T3C:'AC',IEC_62196_T2_COMBO:'DC',CHADEMO:'DC'};
const working=site=>site.units.some(u=>['AVAILABLE','CHARGING'].includes(u.status));
const push=(m,k,v)=>{const a=m.get(k);if(a)a.push(v);else m.set(k,[v]);};
export function metres(a,b){
  const r=Math.PI/180,x=Math.sin((b.lat-a.lat)*r/2)**2+Math.cos(a.lat*r)*Math.cos(b.lat*r)*Math.sin((b.lon-a.lon)*r/2)**2;
  return 2*6371000*Math.asin(Math.sqrt(x));
}
export function register(rows){
  const stations=[],points=new Map(),grid=new Map(),names=new Map();
  for(const [id,name,address,lat,lon,operator,,,groups] of rows){
    if(!Number.isFinite(lat)||!Number.isFinite(lon))continue;
    const s={id:String(id),name,address,lat,lon,operator:operator??'',points:new Map()};
    for(const [,,current,power,,,ids] of groups)for(const raw of ids){
      const k=code(raw);if(!k)continue;
      const p=s.points.get(k)??{raw:new Set(),plugs:[]};p.raw.add(raw);p.plugs.push([current,Number(power)]);s.points.set(k,p);
    }
    stations.push(s);push(grid,cell(lat,lon),s);push(names,words(name).join(' '),s);
    for(const k of s.points.keys())push(points,k,s);
  }
  return {stations,points,grid,names};
}
const STEP=.003,cell=(lat,lon)=>Math.floor(lat/STEP)+':'+Math.floor(lon/STEP);
function near(reg,site,radius,span=1){
  const i=Math.floor(site.lat/STEP),j=Math.floor(site.lon/STEP),out=[];
  for(let a=-span;a<=span;a++)for(let b=-span;b<=span;b++)for(const s of reg.grid.get((i+a)+':'+(j+b))??[]){const d=metres(site,s);if(d<=radius)out.push([d,s]);}
  return out.sort((x,y)=>x[0]-y[0]||(x[1].id<y[1].id?-1:1));
}
const single=list=>new Set(list.map(s=>s.operator)).size===1;
// The IRVE rows of one site: same name nearby, else a unique distinctive name, else the only operator within 60 m.
export function stationOf(reg,site){
  const name=words(site.name).join(' '),around=near(reg,site,SAME_PLACE);
  const same=name?around.filter(([,s])=>words(s.name).join(' ')===name).map(([,s])=>s):[];
  if(same.length)return single(same)?{rows:same,how:'name'}:null;
  const far=name.length>=8&&words(site.name).length>=2?reg.names.get(name)??[]:[];
  if(far.length&&single(far)&&far.every(s=>metres(site,s)<=1000))return {rows:far,how:'name'};
  const close=around.filter(([d])=>d<=60);
  if(!close.length||close[0][0]>NEAR||!single(close.map(([,s])=>s)))return null;
  return {rows:close.filter(([,s])=>metres(s,close[0][1])<=NEAR).map(([,s])=>s),how:'position'};
}
// The register often keeps an old row of a station next to the current one, under another name ("IONITY Glanon" of 2023,
// "IONITY GmbH IONITY Glanon" of today), sometimes with the position of the station across the motorway: the rows of that
// operator at the very spot of the supplier come first, then those around the rows already identified.
function places(reg,site,rows){
  const names=new Set([site,...rows].map(s=>label(s.operator)).filter(Boolean));
  const at=list=>{const out=new Map();for(const r of list)for(const [,s] of near(reg,r,NEAR))if(names.has(label(s.operator)))out.set(s.id,s);return [...out.values()];};
  return [at([site]),at(rows)];
}
// The supplier numbers the units of some stations 01, 02, 51...: the end of the national codes. Proof: at least two codes that
// only differ by that number, and two thirds of them, each with its own unit of the same current and power. A code without any
// unit is left out; one unit that disagrees and none is linked.
function ordinals(rows,site){
  const stems=new Map(),units=new Map(),whole=[],most=[];
  for(const s of rows)for(const [k,p] of s.points){const m=stems.get(k.slice(0,-2))??new Map(),o=m.get(k)??[];o.push(...p.plugs);m.set(k,o);stems.set(k.slice(0,-2),m);}
  for(const u of site.units)push(units,code(u.reference),u);
  for(const codes of stems.values()){
    const found=[...codes].filter(([k])=>/^\d\d$/.test(k.slice(-2))&&units.has(k.slice(-2))).map(([k,plugs])=>{
      const own=units.get(k.slice(-2)),real=own.length===1?own[0].plugs.filter(p=>CURRENT[p.standard]):[];
      return real.length&&real.every(p=>plugs.some(([c,kw])=>c===CURRENT[p.standard]&&samePower(c,p.power,kw)))?[k,own[0]]:null;
    });
    if(found.length>1&&found.every(Boolean)&&found.length*3>=codes.size*2)(found.length===codes.size?whole:most).push(found);
  }
  const proven=whole.length?whole:most;
  return proven.length===1?proven[0]:[];
}
const family=k=>k.slice(0,5);
const pairKey=(site,station,k)=>label(site.operator)+'|'+label(station.operator)+'|'+family(k);
// The register sometimes declares "AC 120 kW" for a fast charger. Its "DC 22 kW" is either a Type 2 socket or a slow fast
// charger: only a plug read by the supplier tells which one.
const nature=([current,power])=>current==='AC'&&power>43?'DC':current==='DC'&&!(power>22)?null:current;
const mainPlug=p=>p.plugs.reduce((a,b)=>b[1]>a[1]?b:a);
// The town of the supplier, as whole words of the national address or name.
const town=(site,s)=>{const a=words(site.city).join(' ');return a.length>=3&&(' '+words(s.address+' '+s.name).join(' ')+' ').includes(' '+a+' ');};
const samePower=(current,a,b)=>Math.abs(a-b)<=Math.max(current==='AC'?2:15,.1*b);

// Operator -> current -> its only tariff, when every plug of the operator has it, on enough units and sites to call it a
// network price. One plug with another price, or without a calculable one, is enough to have none.
export function networkPrices(sites){
  const seen=new Map(),out=new Map();
  for(const site of sites)for(const u of site.units)for(const p of u.plugs){
    const current=CURRENT[p.standard];if(!current||!label(site.operator))continue;
    const k=label(site.operator)+'|'+current,x=seen.get(k)??{units:new Set(),sites:new Set(),prices:new Set()};
    x.units.add(u.pk);x.sites.add(site.id);x.prices.add(p.price);seen.set(k,x);
  }
  for(const [k,x] of seen)if(x.prices.size===1&&!x.prices.has(null)&&x.units.size>=NETWORK_UNITS&&x.sites.size>=NETWORK_SITES)out.set(k,[...x.prices][0]);
  return out;
}

// sites: [{id,name,operator,lat,lon,units:[{pk,reference,status,plugs:[{standard,power,price}]}]}]
// price is a tariff fingerprint, or null when the tariff cannot be calculated.
// `numbered`: also link the numbered units and the other rows of the place (France only: elsewhere ev_abroad_place.mjs does it).
export function link({reg,sites,registered=()=>false,numbered=false}){
  const claims=new Map(),confirmed=new Map(),out=new Map(),held={},inc=k=>held[k]=(held[k]??0)+1;
  for(const site of sites)for(const u of site.units){
    const k=code(u.reference);if(!reg.points.has(k))continue;
    push(claims,k,[site,u]);
    for(const s of reg.points.get(k))if(metres(site,s)<=NEAR){
      const key=pairKey(site,s,k),set=confirmed.get(key)??new Set();set.add(k);confirmed.set(key,set);
    }
  }
  const corroborated=(site,s,k)=>(confirmed.get(pairKey(site,s,k))?.size??0)>=CONFIRMATIONS;
  const pairs=new Set([...confirmed].filter(([,v])=>v.size>=CONFIRMATIONS).map(([k])=>k.split('|').slice(0,2).join('|')));
  const sameOperator=(site,s)=>label(site.operator)===label(s.operator)||pairs.has(label(site.operator)+'|'+label(s.operator))||
    words(site.operator).some(w=>w.length>=4&&label(s.operator).includes(w));
  const real=u=>u.plugs.filter(p=>CURRENT[p.standard]);
  const priceOf=(u,current)=>{const all=real(u).filter(p=>!current||CURRENT[p.standard]===current),set=new Set(all.map(p=>p.price));
    return all.length&&set.size===1?[...set][0]:null;};
  // Two different tariffs for one code cancel each other; a stronger rule is never replaced by a weaker one.
  const propose=(k,x)=>{const list=out.get(k)??[];list.push(x);out.set(k,list);};

  for(const [k,owners] of claims){
    const rows=reg.points.get(k),far=([site])=>Math.max(...rows.map(s=>metres(site,s)));
    // The supplier often shows one unit on two cards of the same car park: it is still one unit, read last on one of them.
    if(new Set(owners.map(([,u])=>u.pk)).size!==1){inc('code_claimed_by_several_units');continue;}
    const [site,u]=owners.reduce((a,b)=>b[0].observedAt>a[0].observedAt?b:a),distance=Math.min(...owners.map(far));
    if(!installed(u.status)){inc('source_not_installed');continue;}
    const same=rows.every(s=>label(site.operator)===label(s.operator)||registered(site.operator,s.operator,family(k)));
    if(!same&&!rows.every(s=>corroborated(site,s,k))){inc('operator_pair_not_confirmed');continue;}
    const plugs=rows.flatMap(s=>s.points.get(k).plugs),kinds=new Set(plugs.map(p=>p[0])),price=priceOf(u);
    if(distance>SAME_PLACE&&!(distance<=SAME_TOWN&&rows.every(s=>town(site,s))&&
      real(u).every(p=>plugs.some(([current,power])=>current===CURRENT[p.standard]&&samePower(current,p.power,power))))){inc('exact_code_elsewhere');continue;}
    if(price===null||real(u).some(p=>!kinds.has(CURRENT[p.standard]))){inc('exact_price_or_plug_unsettled');continue;}
    propose(k,{rule:same?0:1,price,site,units:[u.pk]});
  }
  for(const site of sites){
    const found=stationOf(reg,site),sure=found&&(found.how==='name'||found.rows.every(s=>sameOperator(site,s)));
    const codes=new Map(),taken=new Set();
    const own=numbered?places(reg,site,sure?found.rows:[]).map(rows=>ordinals(rows,site)).find(x=>x.length)??[]:[];
    for(const [k,u] of own){
      const price=priceOf(u);if(claims.has(k))continue;
      taken.add(k);if(installed(u.status)&&price!==null)propose(k,{rule:6,price,site,units:[u.pk]});else inc('number_unsettled');
    }
    if(!found){inc('station_not_identified');continue;}
    if(!sure){inc('station_operator_not_confirmed');continue;}
    for(const s of found.rows)for(const [k,p] of s.points){const o=codes.get(k)??{plugs:[]};o.plugs.push(...p.plugs);codes.set(k,o);}
    for(const u of site.units){
      const ref=code(u.reference);
      if(ref.length<3||reg.points.has(ref))continue;
      const hits=[...codes.keys()].filter(k=>k!==ref&&k.endsWith(ref)&&!(/^\d+$/.test(ref)&&/\d/.test(k[k.length-ref.length-1])));
      if(hits.length!==1)continue;
      const [k]=hits;taken.add(k); // identified: never priced by the weaker rule, whatever its own state
      const kinds=new Set(codes.get(k).plugs.map(p=>p[0])),price=priceOf(u);
      if(claims.has(k)||!installed(u.status)||price===null||real(u).some(p=>!kinds.has(CURRENT[p.standard]))){inc('suffix_unsettled');continue;}
      propose(k,{rule:2,price,site,units:[u.pk]});
    }
    const plugs=site.units.flatMap(u=>real(u).map(p=>({...p,current:CURRENT[p.standard],unit:u})));
    for(const [k,p] of codes){
      if(taken.has(k)||claims.has(k))continue;
      const [current,power]=mainPlug(p),same=plugs.filter(x=>x.current===current),prices=new Set(same.map(x=>x.price));
      if(power>0&&prices.size>1){
        const alike=(c,kw)=>plugs.filter(x=>x.current===c&&samePower(c,x.power,kw)),wanted=p.plugs.map(([c,kw])=>alike(c,kw)),own=new Set(wanted.flat().map(x=>x.price));
        const shown=alike(current,power),national=[...codes.values()].filter(q=>{const [c,kw]=mainPlug(q);return c===current&&samePower(c,kw,power);}).length;
        const units=new Set(shown.filter(x=>installed(x.unit.status)).map(x=>x.unit.pk));
        if(wanted.some(x=>!x.length)||own.size!==1||own.has(null)||!units.size||national>units.size){inc('station_power_price_unsettled');continue;}
        propose(k,{rule:5,price:[...own][0],site,units:[...units]});
        continue;
      }
      if(!(power>0)||prices.size!==1||prices.has(null))continue;
      const match=same.filter(x=>installed(x.unit.status)&&samePower(current,x.power,power));
      if(match.length)propose(k,{rule:3,price:match[0].price,site,units:[...new Set(match.map(x=>x.unit.pk))]});
    }
  }
  const proven=new Map();
  for(const [k,list] of out)for(const s of reg.points.get(k)){
    const current=nature(mainPlug(s.points.get(k)));if(!current)continue;
    const key=label(s.operator)+'|'+current,x=proven.get(key)??{codes:new Set(),prices:new Set()};
    x.codes.add(k);for(const y of list)x.prices.add(y.price);proven.set(key,x);
  }
  const network=networkPrices(sites),last=(site,s,k,current,units)=>{
    const price=network.get(label(site.operator)+'|'+current),x=proven.get(label(s.operator)+'|'+current);
    if(price===undefined||!x||x.codes.size<NETWORK_UNITS||x.prices.size!==1||!x.prices.has(price)||
      !(label(site.operator)===label(s.operator)||registered(site.operator,s.operator,family(k))||corroborated(site,s,k)))return null;
    return {rule:4,price,site,units};
  };
  const late=new Map();
  for(const [k,owners] of claims)if(!out.has(k)){
    // Every reading of the code must agree with the national current: a contradiction gives no price.
    const rows=reg.points.get(k),declared=new Set(rows.flatMap(s=>s.points.get(k).plugs.map(nature)).filter(Boolean));
    const read=new Set(owners.flatMap(([,u])=>real(u).map(p=>CURRENT[p.standard])));
    if(read.size!==1||[...declared].some(c=>!read.has(c))||!owners.every(([,u])=>installed(u.status)&&real(u).length))continue;
    const found=owners.flatMap(([site,u])=>rows.map(s=>last(site,s,k,[...read][0],[u.pk])));
    if(found.every(Boolean))late.set(k,found);
  }
  for(const site of sites){
    if(!network.has(label(site.operator)+'|AC')&&!network.has(label(site.operator)+'|DC'))continue;
    for(const [,s] of near(reg,site,AROUND,2))for(const [k,p] of s.points){
      const kinds=new Set(p.plugs.map(nature));
      if(claims.has(k)||out.has(k)||kinds.size!==1)continue;
      const x=last(site,s,k,[...kinds][0],[]);if(x)push(late,k,x);
    }
  }
  for(const [k,list] of late)out.set(k,list);
  const links=[];
  for(const [k,found] of out){
    // The price of a power only completes: it never cancels a stronger link.
    const strong=found.filter(x=>x.rule!==5),all=strong.length?strong:found;
    const awake=all.filter(x=>working(x.site)),list=awake.length&&new Set(all.map(x=>x.price)).size>1?awake:all;
    const best=Math.min(...list.map(x=>x.rule)),top=list.filter(x=>x.rule===best);
    if(new Set(list.map(x=>x.price)).size!==1){inc('different_prices_for_one_code');continue;}
    links.push({code:k,ids:[...new Set(reg.points.get(k).flatMap(s=>[...s.points.get(k).raw]))].sort(),rule:RULES[best],price:top[0].price,
      site:top[0].site.id,units:top[0].units,observedAt:top[0].site.observedAt,receipt:top[0].site.receipt});
  }
  links.sort((a,b)=>a.code<b.code?-1:1);
  return {links,held,confirmedPairs:pairs.size,network:Object.fromEntries(network)};
}
