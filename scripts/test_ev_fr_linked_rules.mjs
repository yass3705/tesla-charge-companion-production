import assert from 'node:assert/strict';
import {link,register,stationOf} from './ev_fr_linked_rules.mjs';
const group=(cur,kw,ids)=>['c','l',cur,kw,ids.length,null,ids];
const row=(id,name,lat,op,...groups)=>[id,name,'1 rue',lat,2,op,1,'',groups];
const unit=(pk,reference,price,standard='IEC_62196_T2',power=22,status='AVAILABLE')=>({pk,reference,status,plugs:[{standard,power,price}]});
const site=(id,name,lat,operator,...units)=>({id,name,operator,lat,lon:2,observedAt:'2026-12-24T00:00:00Z',receipt:'r',units});
const run=(rows,sites,registered)=>{const r=link({reg:register(rows),sites,registered});return {...r,by:Object.fromEntries(r.links.map(l=>[l.code,[l.rule,l.price]]))};};
const five=n=>({rows:Array.from({length:n},(_,i)=>row('S'+i,'Site '+i,45+i/10,'ALDI SARL',group('AC',22,['FR*ALN*E'+(100+i)]))),
  sites:Array.from({length:n},(_,i)=>site('e'+i,'Other '+i,45+i/10,'ALDI Nord',unit('u'+i,'FR*ALN*E'+(100+i),1)))});

{ // Operator names: five identical codes within 15 m confirm a pair, four do not; a registered pair is the same operator.
  const a=five(5),b=five(4);
  assert.equal(run(a.rows,a.sites).by.FRALNE100[0],'exact-code-corroborated-operator');
  assert.deepEqual(run(b.rows,b.sites).by,{});
  assert.equal(run(b.rows,b.sites,()=>true).by.FRALNE100[0],'exact-code-same-operator');
  // 100 m away is the same place, 300 m is not.
  const near=a.sites.map(s=>({...s,units:[...s.units]}));near.push(site('x','X',46+.0009,'ALDI Nord',unit('ux','FR*ALN*E900',1)),site('y','Y',47+.0027,'ALDI Nord',unit('uy','FR*ALN*E901',1)));
  const rows=[...a.rows,row('SX','X1',46,'ALDI SARL',group('AC',22,['FRALNE900'])),row('SY','Y1',47,'ALDI SARL',group('AC',22,['FRALNE901']))];
  const r=run(rows,near).by;assert.ok(r.FRALNE900);assert.ok(!r.FRALNE901);
  // One code on two units, a removed unit or a DC plug on an AC code: no price. A stopped or unknown unit keeps its own.
  assert.ok(!run(a.rows,[...a.sites,site('z','Z',45,'ALDI Nord',unit('uz','FRALNE100',1))]).by.FRALNE100);
  const off=five(6);off.sites[0].units[0].status='REMOVED';off.sites[3].units[0].status='OUTOFORDER';off.sites[4].units[0].status='UNKNOWN';off.sites[1].units[0].plugs[0].standard='CHADEMO';
  const o=run(off.rows,off.sites).by;assert.ok(!o.FRALNE100&&!o.FRALNE101&&o.FRALNE102&&o.FRALNE103&&o.FRALNE104);
}
{ // Same code, same operator: the case of a Lidl car park shown on two supplier cards, 130 m from the national position.
  const rows=[row('L','CHENNEVIERES',48,'LIDL',group('AC',22,['FRLDLE499','FRLDLE500']),group('DC',180,['FRLDLE7170']))];
  const at=(d,at,...units)=>({...site('s'+d+at,'',48+d/111195,'Lidl',...units),city:'Chennevières-sur-Marne',observedAt:at}),ac=(price,st)=>unit('1','FR*LDL*E499',price,'IEC_62196_T2',22,st);
  const dc=unit('3','FR*LDL*E7170',9,'IEC_62196_T2_COMBO',180);
  assert.deepEqual(run(rows,[at(99,'2026-12-22T00:40:00Z',ac(5)),at(130,'2026-12-22T00:03:00Z',ac(5),dc)]).by,{FRLDLE499:['exact-code-same-operator',5],FRLDLE7170:['exact-code-same-operator',9]});
  // Two readings of the same unit: the newest one counts, whatever its state, unless the unit was removed.
  assert.equal(run(rows,[at(99,'2026-12-22T00:00:00Z',ac(5)),at(130,'2026-12-23T00:00:00Z',ac(6))]).by.FRLDLE499[1],6);
  assert.deepEqual(run(rows,[at(99,'2026-12-22T00:00:00Z',ac(5)),at(130,'2026-12-23T00:00:00Z',ac(7,'OUTOFORDER'))]).by,{FRLDLE499:['exact-code-same-operator',7]});
  assert.deepEqual(run(rows,[at(99,'2026-12-22T00:00:00Z',ac(5)),at(130,'2026-12-23T00:00:00Z',ac(5,'REMOVED'))]).by,{});
  // Two different units under one code stay held.
  assert.ok(!run(rows,[at(99,'2026-12-22T00:00:00Z',ac(5),unit('2','FRLDLE499',5))]).by.FRLDLE499);
  // Further away: town, power and five kilometres at most.
  const town=[row('L','LIDL',48,'LIDL',group('AC',22,['FRLDLE499']))];town[0][2]='Avenue de Pince Vent, 94430 CHENNEVIERES SUR MARNE';
  assert.ok(run(town,[at(900,'2026-12-22T00:00:00Z',ac(5))]).by.FRLDLE499);
  assert.deepEqual(run(rows,[at(900,'2026-12-22T00:00:00Z',ac(5))]).by,{});
  assert.deepEqual(run(town,[at(6000,'2026-12-22T00:00:00Z',ac(5))]).by,{});
  assert.deepEqual(run(town,[at(900,'2026-12-22T00:00:00Z',unit('1','FRLDLE499',5,'IEC_62196_T2',7))]).by,{});
  // Another operator name that nothing confirms: none.
  assert.deepEqual(run(rows,[{...at(10,'2026-12-22T00:00:00Z',ac(5)),operator:'Izivia'}]).by,{});
}
{ // End of code: unique in the station, never after another digit, right current.
  const rows=[row('A','Super U Imphy',45,'EVZEN',group('AC',22,['FREVZEAFSA1']),group('DC',50,['FREVZEAGOP1','FREVZEAGOP2']))];
  const r=run(rows,[site('1','Super U Imphy',45,'EVzen',unit('a','AFSA-1',1),unit('b','AGOP-1',2,'IEC_62196_T2_COMBO',50),unit('c','AGOP-2',3,'IEC_62196_T2_COMBO',50))]).by;
  assert.deepEqual(r,{FREVZEAFSA1:['code-suffix-same-station',1],FREVZEAGOP1:['code-suffix-same-station',2],FREVZEAGOP2:['code-suffix-same-station',3]});
  assert.equal(run(rows,[site('1','Super U Imphy',45,'EVzen',unit('a','AFSA-1',1,'IEC_62196_T2',22,'OUTOFORDER'))]).by.FREVZEAFSA1[1],1);
  // Identified but without a usable price: the station price never fills it in.
  const held=run(rows,[site('1','Super U Imphy',45,'EVzen',unit('a','AFSA-1',null),unit('b','ZZZ',5))]).by;assert.ok(!held.FREVZEAFSA1);
  const digits=[row('B','Mairie de Dole',46,'X',group('AC',22,['FRXXXE5123','FRXXXE6124']))];
  assert.deepEqual(run(digits,[site('1','Mairie de Dole',46,'X',unit('a','123',1),unit('b','124',2))]).by,{});
}
{ // One price for the station: same current and power, all units priced alike.
  const rows=[row('A','Best Hotel Lyon',45,'ELECTRA',group('DC',150,['FRELCENY5R','FRELCEENRN']),group('AC',22,['FRELCEAAAA']))];
  const dc=(pk,price,kw=150,st)=>unit(pk,pk,price,'IEC_62196_T2_COMBO',kw,st);
  assert.deepEqual(Object.keys(run(rows,[site('1','Best Hotel Lyon',45,'Electra',dc('01',1),dc('02',1))]).by),['FRELCEENRN','FRELCENY5R']);
  for(const units of [[dc('01',1),dc('02',2)],[dc('01',1),dc('02',null)],[dc('01',1,400)],[dc('01',1,150,'REMOVED')]])
    assert.deepEqual(run(rows,[site('1','Best Hotel Lyon',45,'Electra',...units)]).by,{});
  // The supplier's state never holds a price: a shop car park is closed when it is read at night.
  assert.equal(Object.keys(run(rows,[site('1','Best Hotel Lyon',45,'Electra',dc('01',1,150,'INOPERATIVE'))]).by).length,2);
  // Position alone also needs a confirmed operator, and a single operator around.
  assert.deepEqual(run(rows,[site('1','Tout autre nom',45,'Izivia',dc('01',1))]).by,{});
  assert.equal(Object.keys(run(rows,[site('1','Tout autre nom',45,'Electra',dc('01',1))]).by).length,2);
  const two=register([...rows,row('B','Voisin',45.0001,'IZIVIA',group('DC',150,['FRIZIE1']))]);
  assert.equal(stationOf(two,site('1','Tout autre nom',45,'Electra')),null);
  // An abandoned card with an older price yields to the working one.
  assert.equal(run(rows,[site('1','Best Hotel Lyon',45,'Electra',dc('01',1)),site('2','Best Hotel Lyon',45,'Electra',dc('09',2,150,'UNKNOWN'))]).by.FRELCENY5R[1],1);
  // Two sources with different prices for one point: none.
  assert.deepEqual(run(rows,[site('1','Best Hotel Lyon',45,'Electra',dc('01',1)),site('2','Best Hotel Lyon',45,'Electra',dc('09',2))]).by,{});
}
{ // One price per power: three slow units and a fast one in Lourmarin.
  const slow=['FR55CA1','FR55CA2','FR55CA3'],name='PARKING DES CERISIERS',rows=[row('A',name,45,'ELECTRIC 55',group('AC',7.4,slow),group('AC',22.1,['FR55CA0']))];
  const u=(pk,price,kw,st)=>unit(pk,'B0'+pk,price,'IEC_62196_T2',kw,st),usual=[u(1,4,7),u(2,4,7),u(3,4,7),u(4,8,22)],go=(r,...units)=>run(r,[site('1',name,45,'Electric 55',...units)]).by;
  const four=go(rows,...usual);assert.deepEqual(four.FR55CA0,['station-power-price',8]);for(const k of slow)assert.deepEqual(four[k],['station-power-price',4]);
  // The register gives 22 kW to every point: nobody knows which one is really fast.
  assert.deepEqual(go([row('A',name,45,'ELECTRIC 55',group('AC',22.1,[...slow,'FR55CA0']))],...usual),{});
  // Two prices, an unknown one or a removed unit at that power: none there, the other power keeps its own.
  for(const x of [u(3,5,7),u(3,null,7),u(3,4,7,'REMOVED')])assert.deepEqual(go(rows,u(1,4,7),u(2,4,7),x,u(4,8,22)),{FR55CA0:['station-power-price',8]});
  // Another card of the same place that proves one price keeps it.
  const card=site('2',name,45,'Electric 55',u(9,6,22));assert.deepEqual(run(rows,[site('1',name,45,'Electric 55',...usual),card]).by.FR55CA0,['station-single-price',6]);
  // A point with two plugs takes a price only when both have the same one.
  const both=price=>go([row('A',name,45,'ELECTRIC 55',group('AC',22,['FR55CA0']),group('DC',50,['FR55CA0','FR55CA1']),group('DC',300,['FR55CA2']))],
    unit(1,'B01',5,'IEC_62196_T2_COMBO',50),unit(2,'B02',5,'IEC_62196_T2_COMBO',50),unit(3,'B03',9,'IEC_62196_T2_COMBO',300),u(4,price,22));
  assert.deepEqual(Object.keys(both(5)),['FR55CA0','FR55CA1','FR55CA2']);assert.deepEqual(Object.keys(both(3)),['FR55CA1','FR55CA2']);
}
{ // One price for the whole operator, proven on both sides: misplaced cards and codes missing from the card of the place.
  const N=120,dc=(pk,ref,price,kw=120)=>unit(pk,ref,price,'IEC_62196_T2_COMBO',kw),pad=i=>String(1000+i);
  const net=(national='LIDL',price=()=>5)=>({rows:Array.from({length:N},(_,i)=>row('R'+i,'M'+i,40+i/20,national,group('AC',22,['FRLDLE'+pad(i)]))),
    sites:Array.from({length:N},(_,i)=>site('s'+i,'',40+i/20,'Lidl',unit('u'+i,'FR*LDL*E'+pad(i),price(i))))});
  const go=(n,rows,sites,registered)=>run([...n.rows,...rows],[...n.sites,...sites],registered).by,rule='operator-single-price',m=d=>d/111195;
  const lot=row('X','PARC',50,'LIDL',group('AC',22,['FRLDLE9001','FRLDLE9002']),group('DC',120,['FRLDLE9003']),group('DC',22,['FRLDLE9004'])),card=(d,...u)=>site('x','',50+m(d),'Lidl',...u);
  const near=[card(300,unit('x1','FRLDLE7777',5))];
  // No DC price is proven here, and "DC 22 kW" alone does not tell which plug it is.
  assert.deepEqual(Object.entries(go(net(),[lot],near)).filter(([k])=>k>'FRLDLE9'),[['FRLDLE9001',[rule,5]],['FRLDLE9002',[rule,5]]]);
  // No card within 400 m: the supplier may not work there at all.
  assert.ok(!go(net(),[lot],[card(500,unit('x1','FRLDLE7777',5))]).FRLDLE9001);
  // The code itself, read on a card 600 km away: its own plug settles the current, and a contradiction gives no price.
  assert.deepEqual(go(net(),[lot],[card(-6e5,unit('x1','FRLDLE9004',5))]).FRLDLE9004,[rule,5]);
  assert.ok(!go(net(),[lot],[card(-6e5,unit('x1','FRLDLE9003',5))]).FRLDLE9003);
  assert.ok(!go(net(),[lot],[card(-6e5,unit('x1','FRLDLE9001',5,'IEC_62196_T2',22,'REMOVED'))]).FRLDLE9001);
  // One other price, one price that cannot be calculated, or a small network: there is no network price.
  for(const n of [net('LIDL',i=>i===7?6:5),net('LIDL',i=>i===7?null:5),{rows:net().rows.slice(0,90),sites:net().sites.slice(0,90)}])assert.ok(!go(n,[lot],near).FRLDLE9001);
  // A national operator that gathers several suppliers with several prices: none, even next to a single-price supplier.
  const many=net('IZIVIA');many.sites.push(site('q','',30,'Autre',unit('q1','FRLDLE8000',9)));many.rows.push(row('Q','Q',30,'IZIVIA',group('AC',22,['FRLDLE8000'])));
  const izi=[...lot];izi[5]='IZIVIA';assert.ok(!go(many,[izi],near,()=>true).FRLDLE9001);assert.ok(go(net('IZIVIA'),[izi],near,()=>true).FRLDLE9001);
  // Another operator next door gets nothing.
  const other=[...lot];other[5]='TOTAL';assert.ok(!go(net(),[other],near).FRLDLE9001);
}
{ // Numbered units: an old register row with the exact name hides the current codes, and another station of the operator is across the motorway.
  const names=(...o)=>Object.fromEntries(link({reg:register(o[0]),sites:o[1],numbered:o[2]??true}).links.map(l=>[l.code,[l.rule,l.price]]));
  const dc=(pk,n,price,power=350,status)=>unit(pk,n,price,'IEC_62196_T2_COMBO',power,status);
  const old=row('O','IONITY Glanon',45,'IONITY',group('DC',350,['FRIONE4124']));
  const now=row('N','IONITY GmbH IONITY Glanon',45,'IONITY',group('DC',350,['FRIOYE412401','FRIOYE412402']),group('DC',50,['FRIOYE412451']));
  const facing=row('F','IONITY GmbH IONITY Across',45+.0036,'IONITY',group('DC',350,['FRIOYE410001','FRIOYE410002']),group('DC',50,['FRIOYE410051']));
  const shown=[site('g','IONITY Glanon',45,'IONITY',dc('a','01',5),dc('b','02',6),dc('c','51',7,50))];
  const wanted={FRIOYE412401:['station-numbers',5],FRIOYE412402:['station-numbers',6],FRIOYE412451:['station-numbers',7]};
  const only=r=>Object.fromEntries(Object.entries(r).filter(([k])=>k.startsWith('FRIOYE')));
  assert.deepEqual(only(names([old,now,facing],shown)),wanted);
  assert.deepEqual(only(names([old,now,facing],shown,false)),{});
  // The same plugs under another operator, one power that disagrees, two groups at the same spot or a single number: nothing.
  const change=(r,f)=>{const c=structuredClone(r);f(c);return c;};
  assert.deepEqual(only(names([old,change(now,r=>r[5]='OTHER')],shown)),{});
  assert.deepEqual(only(names([old,change(now,r=>r[8][1][3]=150)],shown)),{});
  assert.deepEqual(only(names([old,now,change(facing,r=>r[3]=45)],shown)),{});
  assert.deepEqual(only(names([old,now],[site('g','IONITY Glanon',45,'IONITY',dc('a','01',5),dc('b','7',6),dc('c','8',7,50))])),{});
  // A removed unit or a price that cannot be calculated leaves its own code without any, and never the price of its neighbours.
  const partial=names([old,now],[site('g','IONITY Glanon',45,'IONITY',dc('a','01',5,350,'REMOVED'),dc('b','02',6),dc('c','51',null,50))]);
  assert.deepEqual(only(partial),{FRIOYE412402:wanted.FRIOYE412402});
}
console.log('linked rules ok');
