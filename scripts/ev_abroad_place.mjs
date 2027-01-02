// What the French rules leave out abroad, where one place is often several national stations (one per charger) and one
// national point holds every plug of a charger. Pure functions: no network, no file, no publication.
//   local-code-same-place     the same code after the operator's prefix ("H000196-3" and IT*PLN*EH000196*3, EVO*E25BZ1420C*1 and
//                             IT*ENX*E25BZ1420C*1), one single unit and one single point around: the operator name, which the
//                             supplier and the register often write differently, adds nothing to it. So does the whole code
//   charger-code-same-place   the supplier names each plug ("BEEVR0036-1"): without its plug number the reference is the end
//                             of one single national code of that operator around; each current takes the price of its plugs
//   operator-place-price      the supplier shows the operator within 60 m, and every plug of that current and power that it
//                             shows for this operator within 150 m has one tariff. At least one of them must be free: a unit
//                             that its code gives to another national point says nothing about this one, whose own supplier
//                             site may be missing. When the supplier gives one tariff to several powers of that current, the
//                             power does not matter.
//   operator-place-count      the same between 60 and 150 m, when the supplier puts several national stations on one page: see
//                             countPrice
// Two operator names are the same when they are written alike, when the links already made join them in five stations, or when
// a unit of the site carries the national operator prefix of the station (IT*GES).
// The Italian register calls a 22 kW Type 2 socket "DC" (15 743 of 15 747 read by the supplier): up to 22 kW, the plug that the
// supplier shows tells the current, when it only shows one.
// A code may also be held by an abandoned card, without any working unit, beside a new card of the same operator that works
// (the French rule of the project owner): the price of the new card replaces it.
// A charger with a fast plug and a Type 2 socket often has two prices: each current has its own link (`current`).
import {code,label,metres} from './ev_fr_linked_rules.mjs';
export const PLACE=60,AROUND=150,STATIONS=5;
const CURRENT={IEC_62196_T2:'AC',IEC_62196_T3A:'AC',IEC_62196_T3C:'AC',IEC_62196_T2_COMBO:'DC',CHADEMO:'DC'};
const installed=x=>['AVAILABLE','CHARGING','OUTOFORDER','INOPERATIVE','BLOCKED','RESERVED','UNKNOWN'].includes(x);
const samePower=(current,a,b)=>Math.abs(a-b)<=Math.max(current==='AC'?2:15,.1*b);
const push=(m,k,v)=>{const a=m.get(k);if(a)a.push(v);else m.set(k,[v]);};
const STEP=.003,at=x=>Math.floor(x/STEP);
// "BEEVR0036-1" -> BEEVR0036; a stem needs four signs and a digit, or it says nothing ("Charger 1").
export function stem(reference){
  const m=/^(.*[^\s*_#.:-])[\s*_#.:-]+(?:\d{1,2}|[A-Z])$/i.exec(String(reference??'').trim()),k=m?code(m[1]):'';
  return k.length>=4&&/\d/.test(k)?k:null;
}
// The code without the country and operator prefix: IT*PLN*EH000196*3 -> H0001963.
export const local=k=>{const x=k.slice(5).replace(/^E(?=.{6})/,'');return x.length>=6&&(x.match(/\d/g)??[]).length>=3?x:null;};
const ends=(k,x)=>k.endsWith(x)&&!(/^\d/.test(x)&&/\d/.test(k[k.length-x.length-1]??''));
export function index(list){
  const grid=new Map();for(const s of list)push(grid,at(s.lat)+':'+at(s.lon),s);
  return (p,radius,span=2)=>{const out=[];
    for(let a=-span;a<=span;a++)for(let b=-span;b<=span;b++)for(const s of grid.get((at(p.lat)+a)+':'+(at(p.lon)+b))??[]){const d=metres(p,s);if(d<=radius)out.push([d,s]);}
    return out.sort((x,y)=>x[0]-y[0]||(String(x[1].id)<String(y[1].id)?-1:1));};
}
export function operators(reg,sites,links){
  const of=new Map(sites.map(s=>[s.id,s.operator])),seen=new Map();
  for(const l of links)for(const s of reg.points.get(l.code)??[]){const k=label(of.get(l.site))+'|'+label(s.operator),x=seen.get(k)??new Set();x.add(s.id);seen.set(k,x);}
  const pairs=new Set([...seen].filter(([,v])=>v.size>=STATIONS).map(([k])=>k));
  const prefixes=new Map(sites.map(s=>[s.id,new Set(s.units.map(u=>code(u.reference)).filter(k=>/^[A-Z]{2}[A-Z0-9]{3}E./.test(k)).map(k=>k.slice(0,5)))]));
  const own=s=>{const x=new Set([...s.points.keys()].map(k=>k.slice(0,5)));return x.size===1?[...x][0]:null;};
  return (site,s)=>!!label(s.operator)&&(label(site.operator)===label(s.operator)||pairs.has(label(site.operator)+'|'+label(s.operator))||prefixes.get(site.id).has(own(s)));
}
// The currents that one national plug may be.
const natures=(current,power)=>current==='DC'&&power>0&&power<=22.5?['AC','DC']:[current];
const working=site=>site.units.some(u=>['AVAILABLE','CHARGING'].includes(u.status));
const plugsOf=(sites)=>sites.flatMap(([d,site])=>site.units.filter(u=>installed(u.status)).flatMap(u=>u.plugs.filter(p=>CURRENT[p.standard]).map(p=>({...p,current:CURRENT[p.standard],unit:u,site,d}))));
const one=list=>{const x=new Set(list.map(p=>p.price));return list.length&&x.size===1&&!x.has(null)?[...x][0]:null;};

export const CODED=/^(?:exact|code|charger|local)-/;
// The price of one current of one point, from the plugs of its operator around; national: the points of that place;
// taken: tells the supplier units that a code gives to another point.
export function placePrice(around,current,power,national,taken){
  const mine=around.filter(p=>p.current===current);if(!mine.some(p=>p.d<=PLACE&&!taken(p.unit.pk)))return null;
  const alike=mine.filter(p=>samePower(current,p.power,power)),all=one(mine);
  if(alike.length){
    if(!alike.some(p=>p.d<=PLACE&&!taken(p.unit.pk)))return null;
    const price=one(alike);if(price===null)return null;
    // Several tariffs there: the register must not declare more points of that power than the supplier shows.
    return all!==null||national<=new Set(alike.map(p=>p.unit.pk)).size?{price,plugs:alike}:null;
  }
  const powers=mine.map(p=>p.power);
  return all!==null&&!samePower(current,Math.min(...powers),Math.max(...powers))?{price:all,plugs:mine}:null;
}

// Beyond 60 m: one supplier page may hold several national stations of one operator, at the place of one of them only. Every
// plug of that current and power shown around is then on that page, free, at one price, and the register declares exactly as
// many points of that power within 150 m, seen from the point as from the page.
export function countPrice(around,current,power,national,fromSite,taken){
  const alike=around.filter(p=>p.current===current&&samePower(current,p.power,power)),units=new Set(alike.map(p=>p.unit.pk)),price=one(alike);
  if(price===null||new Set(alike.map(p=>p.site.id)).size!==1||alike.some(p=>p.d<=PLACE||taken(p.unit.pk)))return null;
  return units.size===national&&fromSite(alike[0].site)===national?{price,plugs:alike}:null;
}

// links: those of the French rules. Returns all of them, those of mixed chargers told by current, and the new ones.
export function complete({reg,sites,links}){
  const near=index(sites),stationsNear=index(reg.stations),same=operators(reg,sites,links),unit=new Map(),byId=new Map(sites.map(s=>[s.id,s])),out=[],counts={};
  for(const s of sites)for(const u of s.units)unit.set(s.id+'|'+u.pk,u);
  const known=new Map(links.map(l=>[l.code,l])),coded=new Set(links.filter(l=>CODED.test(l.rule)).flatMap(l=>l.units)),taken=pk=>coded.has(pk);
  const add=(rule,k,s,current,mixed,price,plugs)=>{const site=plugs[0].site;counts[rule]=(counts[rule]??0)+1;
    out.push({code:k,ids:[...new Set(reg.points.get(k).flatMap(x=>[...x.points.get(k).raw]))].sort(),rule,price,site:site.id,units:[...new Set(plugs.map(p=>p.unit.pk))],observedAt:site.observedAt,receipt:site.receipt,...(mixed?{current}:{})});};
  for(const s of reg.stations){
    let every=null,around=null,points=null;
    const places=()=>every??=near(s,AROUND).map(([d,x])=>[d,x]),all=()=>points??=stationsNear(s,AROUND).flatMap(([,x])=>[...x.points].map(([c,q])=>[c,q,x]));
    for(const [k,p] of s.points){
      const kinds=[...new Set(p.plugs.map(x=>x[0]))],mixed=kinds.length>1,link=known.get(k),own=local(k);
      // Units around that end with the local code of this point, which no other point around has.
      const alone=()=>!own||all().filter(([c])=>c!==k&&ends(c,own)).length===0;
      const units=places().filter(([d])=>d<=PLACE).flatMap(([d,site])=>site.units.filter(u=>{const r=code(u.reference);return r===k||own&&ends(r,own);}).map(u=>[d,site,u]));
      const read=units.length?plugsOf([...new Map(units.map(([d,site])=>[site.id,[d,site]])).values()]).filter(x=>units.some(([,,u])=>u===x.unit)):[];
      if(link&&!mixed){
        const site=CODED.test(link.rule)&&byId.get(link.site),fresh=site&&!working(site)?read.filter(x=>x.site.id!==link.site&&label(x.site.operator)===label(site.operator)&&working(x.site)&&natures(...p.plugs[0]).includes(x.current)):[];
        const price=one(fresh);
        if(price!==null&&price!==link.price&&alone())add('code-of-working-card',k,s,null,false,price,fresh);else out.push(link);
        continue;
      }
      const covered=new Set();
      if(link){
        // A link of a mixed charger only tells the currents that its own units have.
        const own=new Set(link.units.flatMap(u=>unit.get(link.site+'|'+u)?.plugs??[]).filter(x=>x.price===link.price).map(x=>CURRENT[x.standard]));
        if(!own.size||kinds.every(c=>own.has(c))){out.push(link);continue;}
        for(const c of kinds)if(own.has(c)){covered.add(c);out.push({...link,current:c});}
      }
      // The same code on two national stations is not one place.
      if(reg.points.get(k).length>1||!places().length)continue;
      around??=plugsOf(places().filter(([,x])=>same(x,s)));
      const named=around.filter(x=>{const r=stem(x.unit.reference);return r&&!reg.points.has(code(x.unit.reference))&&ends(k,r)&&all().filter(([c,,x])=>label(x.operator)===label(s.operator)&&c.endsWith(r)).length===1;});
      for(const c of kinds){
        if(covered.has(c))continue;
        const powers=p.plugs.filter(x=>x[0]===c).map(x=>x[1]),power=Math.max(...powers),may=natures(c,Math.min(...powers));if(may.length>1&&power>22.5)continue;
        const mine=list=>list.filter(x=>may.includes(x.current)),coded=mine(read);
        if(read.length&&alone()){
          // Identified: an unsettled unit never takes the price of its neighbours.
          const price=new Set(units.map(([,,u])=>u.pk)).size===1&&read.every(x=>kinds.some(y=>natures(y,power).includes(x.current)))?one(coded):null;
          if(price!==null)add('local-code-same-place',k,s,c,mixed,price,coded);
          continue;
        }
        const told=one(mine(named));
        if(told!==null){add('charger-code-same-place',k,s,c,mixed,told,mine(named));continue;}
        if(mine(named).length||!(power>0))continue;
        const shown=may.filter(x=>around.some(y=>y.current===x&&samePower(x,y.power,power)));if(may.length>1&&shown.length!==1)continue;
        const current=shown[0]??c,alike=([,q,x])=>label(x.operator)===label(s.operator)&&q.plugs.some(([cc,kw])=>natures(cc,kw).includes(current)&&samePower(current,kw,power)),national=all().filter(alike).length;
        const found=placePrice(around,current,power,national,taken);
        if(found){add('operator-place-price',k,s,c,mixed,found.price,found.plugs);continue;}
        const page=countPrice(around,current,power,national,site=>stationsNear(site,AROUND).flatMap(([,x])=>[...x.points].map(([c,q])=>[c,q,x])).filter(alike).length,taken);
        if(page)add('operator-place-count',k,s,c,mixed,page.price,page.plugs);
      }
    }
  }
  return {links:out,counts};
}
