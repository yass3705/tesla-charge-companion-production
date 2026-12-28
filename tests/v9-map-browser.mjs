// The results map under real touch input: smooth pinch, two-finger tap, double tap, drag, prices that stay on their station.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {chromium} from 'playwright';
const {mapGroups}=createRequire(import.meta.url)('../v9-production-shell/bridge.js');
{ // The cheapest of a group carries it, every point is in exactly one group, and zooming in separates them.
  const points=[{x:.5,y:.5,value:20},{x:.50001,y:.5,value:12},{x:.5,y:.50001,value:null},{x:.6,y:.5,value:15}];
  const far=mapGroups(points,8),near=mapGroups(points,17);
  assert.equal(far.length,2);assert.equal(far[0].lead,1);assert.deepEqual([...far[0].indices].sort(),[0,1,2]);
  assert.equal(near.length,4);assert.deepEqual(near.flatMap(group=>group.indices).sort(),[0,1,2,3]);
}
const html=sticky=>`<!doctype html><html lang="fr"><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{margin:0;background:#0b0b0c;color:#eee;font:16px system-ui}main{padding:12px}.box{padding:12px;border-radius:14px}.small{font-size:13px;color:#aaa}button{width:100%;padding:12px;border-radius:14px;font-weight:700;border:1px solid #333;background:#111;color:#fff}</style></head><body>${sticky}<main><section id="compare"><div id="results"></div></section></main></body></html>`;
const tile=(z,x,y)=>`<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256"><rect width="256" height="256" fill="#eef0ea" stroke="#d3d8cf"/><path d="M0 ${60+(x*37+y*11)%90}L256 ${90+(x*37+37+y*11)%90}" stroke="#fff" stroke-width="12"/><path d="M${70+(y*53)%110} 0V256" stroke="#fbd58a" stroke-width="7"/><text x="8" y="20" font-size="11" fill="#9aa">${z}/${x}/${y}</text></svg>`;
const browser=await chromium.launch({...(process.env.TCC_CHROME?{}:{channel:'chrome'}),headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
await mkdir('artifacts',{recursive:true});
try{
  for(const [name,width,height] of [['phone',390,844],['small',320,640],['desktop',1280,900]]){
    const context=await browser.newContext({viewport:{width,height},deviceScaleFactor:2,locale:'fr-FR',hasTouch:true,isMobile:name!=='desktop'}),page=await context.newPage(),errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    await page.route('**/*',route=>{const url=route.request().url(),part=url.match(/tile\.openstreetmap\.org\/(\d+)\/(\d+)\/(\d+)\.png/);
      return part?route.fulfill({contentType:'image/svg+xml',body:tile(...part.slice(1).map(Number))}):url==='https://tcc.test/'?route.fulfill({contentType:'text/html; charset=utf-8',body:html(name==='desktop'?'<header style="position:sticky;top:0;z-index:100;height:100px;background:#111">TCC</header>':'')}):route.abort();});
    await page.goto('https://tcc.test/');
    await page.evaluate(()=>{window.__TCC_V9_SHELL__={ready:true};window.TCCV9MapPriceEngine={summarizeZones:()=>[],formatPricePerKm:String};});
    await page.addScriptTag({path:fileURLToPath(new URL('../v9-production-shell/bridge.js',import.meta.url))});
    await page.evaluate(()=>{
      const row=(id,label,latitude,longitude,total,currency='EUR',countryCode='FR')=>{const best=total==null?null:{total,targetCurrency:currency,currency,provider:'Direct',kind:'direct',result:{complete:true}};
        return{station:{id,name:label,latitude,longitude,countryCode,physicalOperator:{name:label.split(' ')[0]}},powerLine:{kind:'DC',powerKw:150},costPerKm:total==null?null:total/250,evaluation:{best,alternatives:best?[best]:[],incomplete:[]}};};
      const rows=[row('a','Lidl Saint-Cyr',48.8052,2.0601,16.2),row('b','Electra Versailles',48.8049,2.1203,24.9),row('c','Tesla Vélizy',48.7823,2.1892,18.7),row('d','Fastned Trappes',48.7771,1.9921,29.1),
        row('e','Izivia Montigny',48.7802,2.0403,13.4),row('f','Ionity Rambouillet',48.6436,1.8302,31),row('g','Commune Bailly',48.8402,2.0801,null),row('h','Zurich test',48.93,1.92,14,'CHF','CH')];
      for(let i=0;i<30;i++)rows.push(row('z'+i,'Paris '+i,48.85+i*.0011,2.33+(i%6)*.004,20+i/10));
      window.area={query:{origin:{lat:48.8061,lon:2.0539},radiusKm:10,stationOffset:0,stationLimit:160},displayFxRates:{CHF:.5}};window.rows=rows;
      window.away={id:'far',name:'Autre page Orsay',latitude:48.70,longitude:2.187,countryCode:'FR',page:1};
      TCCV9ProductionShell.renderMapSummary(window,area,rows);
    });
    const view=()=>page.locator('#v9MapSummary').evaluate(el=>el._v9MapView),rest=async()=>{await page.waitForTimeout(420);return view();};
    const near=(value,wanted,by,label)=>assert.ok(Math.abs(value-wanted)<by,`${name}: ${label} (${value} / ${wanted})`);
    await page.locator('.v9-view-map').click();let now=await rest();
    const box=await page.locator('.v9-real-map').boundingBox();
    assert.ok(box.y>=(name==='desktop'?100:0)&&box.y+box.height<=height,name+': the whole map fits on the screen');
    assert.equal(await page.evaluate(()=>{const r=document.querySelector('.v9-view-list').getBoundingClientRect();return document.elementFromPoint(r.x+9,r.y+r.height/2).className.includes('v9-view-list');}),true,name+': the list/map switch is not under the header');
    assert.ok(box.height>=({small:380,phone:560,desktop:560}[name]),name+': a tall map');
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
    const spot=(id)=>page.evaluate(id=>{const node=[...document.querySelectorAll('.v9-map-marker')].find(el=>el.title.includes(id));if(!node)return null;const r=node.getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height/2};},id);
    // Every station and the departure are in view, and the cheapest one on screen stands out: 14 CHF is 28 €.
    assert.match(await page.locator('.v9-map-best').innerText(),/13,40/);assert.equal(await page.locator('.v9-map-best').count(),1);
    assert.match(await page.locator('.v9-map-marker',{hasText:'CHF'}).first().innerText(),/14,00 CHF/);
    assert.ok(await page.locator('.v9-map-tiles img.v9-loaded').count()>3);
    await page.screenshot({path:`artifacts/map-${name}.png`});

    const client=await context.newCDPSession(page),touch=(type,...points)=>client.send('Input.dispatchTouchEvent',{type,touchPoints:points.map(([x,y],id)=>({x,y,id}))});
    const cx=box.x+box.width/2-20,cy=box.y+box.height/2;
    const place=(point,state)=>{const size=256*2**state.zoom,rad=state.center.lat*Math.PI/180;return{x:(state.center.lon+180)/360+(point[0]-box.x-box.width/2)/size,y:(1-Math.log(Math.tan(rad)+1/Math.cos(rad))/Math.PI)/2+(point[1]-box.y-box.height/2)/size};};
    // Pinch: the zoom follows the fingers without steps, around the place between them.
    const held=place([cx,cy],now),before=now;
    await touch('touchStart',[cx-40,cy],[cx+40,cy]);
    const levels=[];for(const span of [50,60,70,80,90]){await touch('touchMove',[cx-span,cy],[cx+span,cy]);await page.waitForTimeout(30);levels.push(await page.evaluate(()=>{const t=[...document.querySelectorAll('.v9-map-layer')].at(-1).style.transform;return t;}));}
    assert.equal(new Set(levels).size,5,name+': every finger move changes the picture');
    assert.ok(await page.locator('.v9-map-tiles img').count()>0);
    await touch('touchEnd');now=await rest();
    near(now.zoom-before.zoom,Math.log2(90/50),.2,'pinch out follows the fingers');
    const after=place([cx,cy],now);near(after.x,held.x,12/256/2**now.zoom,'same place under the fingers (x)');near(after.y,held.y,12/256/2**now.zoom,'same place under the fingers (y)');
    // One appui with two fingers steps back; twice with one finger steps in.
    let level=now.zoom;await touch('touchStart',[cx-30,cy],[cx+30,cy]);await touch('touchEnd');now=await rest();assert.equal(now.zoom,Math.round(level)-1,name+': two-finger tap zooms out');
    const clearSpot=()=>page.evaluate(([x,y])=>{ // a spot away from every price: browsers widen small targets
      const clear=(a,b)=>[[0,0],[28,0],[-28,0],[0,28],[0,-28],[20,20],[-20,-20],[20,-20],[-20,20]].every(([i,j])=>document.elementFromPoint(a+i,b+j)?.className==='v9-real-map');
      for(let r=0;r<260;r+=8)for(const [a,b] of [[-r,0],[0,r],[0,-r],[-r,r],[-r,-r]])if(clear(x+a,y+b))return[x+a,y+b];return null;},[cx,cy]);
    let empty=await clearSpot();assert.ok(empty);
    level=now.zoom;for(let i=0;i<2;i++){await touch('touchStart',empty);await touch('touchEnd');}now=await rest();assert.equal(now.zoom,level+1,name+': double tap zooms in');
    // Second tap held and pulled down: one-finger zoom.
    level=now.zoom;empty=await clearSpot();assert.ok(empty);const [ex,ey]=empty;await touch('touchStart',empty);await touch('touchEnd');await touch('touchStart',empty);await touch('touchMove',[ex,ey+30]);await touch('touchMove',[ex,ey+55]);await touch('touchEnd');now=await rest();
    near(now.zoom-level,.5,.02,'one-finger zoom');
    // A fast swipe keeps gliding; the page underneath does not scroll. It works from a price too, without opening it.
    await page.locator('.v9-map-all').click();now=await rest();const mark=await spot('Ionity');assert.ok(mark,name+': Ionity on the map');
    const scroll=await page.evaluate(()=>scrollY);await touch('touchStart',[mark.x,mark.y]);for(let i=1;i<=5;i++){await touch('touchMove',[mark.x+i*14,mark.y+i*6]);}await touch('touchEnd');
    await page.waitForTimeout(800);const moved=await view();
    assert.ok((now.center.lon-moved.center.lon)/360*256*2**now.zoom>60,name+': drag moves the map');assert.equal(moved.zoom,now.zoom);
    assert.equal(await page.locator('#v9MapSelected').isVisible(),false,name+': dragging from a price does not open it');assert.equal(await page.evaluate(()=>scrollY),scroll);
    // Buttons, wheel, keyboard.
    await page.getByRole('button',{name:'Zoomer',exact:true}).click();now=await rest();assert.equal(now.zoom,Math.floor(moved.zoom+.01)+1);
    await page.getByRole('button',{name:'Dézoomer',exact:true}).click();assert.equal((await rest()).zoom,now.zoom-1);
    level=(await view()).zoom;await page.mouse.move(cx,cy);await page.mouse.wheel(0,-100);await page.waitForTimeout(200);near((await rest()).zoom,level+.4,.25,'wheel');
    await page.locator('.v9-real-map').focus();await page.keyboard.press('-');assert.ok((await rest()).zoom<=level);
    // A price opens the station over the map, and the station stays visible beside its sheet.
    await page.locator('.v9-map-all').click();await rest();const tap=await spot('Ionity');await touch('touchStart',[tap.x,tap.y]);await touch('touchEnd');await rest();
    assert.match(await page.locator('#v9MapSelected').innerText(),/Ionity Rambouillet[\s\S]*31,00 €/);
    assert.match(await page.locator('#v9MapSelected a').first().getAttribute('href'),/daddr=48\.6436%2C1\.8302/);
    const free=await page.evaluate(()=>{const s=document.getElementById('v9MapSelected').getBoundingClientRect(),m=document.querySelector('.v9-map-selected').getBoundingClientRect();return m.bottom<=s.top||m.left>=s.right;});assert.equal(free,true,name+': the chosen station is not under its sheet');
    await page.screenshot({path:`artifacts/map-${name}-station.png`});
    await page.locator('.v9-map-close').click();assert.equal(await page.locator('#v9MapSelected').isVisible(),false);
    // A crowded label brings its stations apart; a small one lists them, cheapest first.
    const paris=await page.evaluate(()=>{const node=[...document.querySelectorAll('.v9-map-marker')].filter(el=>/stations proches/.test(el.title)).sort((a,b)=>parseInt(b.title)-parseInt(a.title))[0];const r=node.getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height/2,count:parseInt(node.title)};});
    level=(await view()).zoom;await touch('touchStart',[paris.x,paris.y]);await touch('touchEnd');assert.ok((await rest()).zoom>level+1,name+': the crowd is spread out');
    // Full screen and back.
    await page.locator('.v9-map-expand').click();await rest();const full=await page.locator('.v9-map-frame').boundingBox();assert.deepEqual([full.x,full.y,full.width,full.height],[0,0,width,height]);assert.equal(await page.evaluate(()=>!!document.elementFromPoint(innerWidth-32,32)?.closest('.v9-map-expand')),true);
    await page.keyboard.press('Escape');assert.equal(await page.locator('.v9-map-full').count(),0);
    // A station of another page of results: its prices load, then the same station opens.
    await page.evaluate(()=>{const kept=rows;area.mapStations=[...kept.map(r=>({...r.station,page:0})),away];area.navigateToPage=async page=>{window.wentTo=page;await new Promise(r=>setTimeout(r,50));
      const best={total:19.5,targetCurrency:'EUR',currency:'EUR',provider:'Direct',kind:'direct',result:{complete:true}};
      TCCV9ProductionShell.renderMapSummary(window,{...area,query:{...area.query,stationOffset:160}},[{station:away,costPerKm:.08,evaluation:{best,alternatives:[best],incomplete:[]}}]);};
      TCCV9ProductionShell.renderMapSummary(window,area,kept);});
    assert.equal(await page.locator('#v9MapSummary').getAttribute('data-v9-view'),'map',name+': a new sort keeps the map open');
    await page.locator('.v9-map-all').click();await rest();const far=await spot('Orsay');assert.ok(far);await touch('touchStart',[far.x,far.y]);await touch('touchEnd');await rest();
    assert.equal(await page.evaluate(()=>window.wentTo),1);assert.match(await page.locator('#v9MapSelected').innerText(),/Orsay[\s\S]*19,50 €/);
    await page.locator('.v9-map-open-row').click();assert.equal(await page.locator('#results').isVisible()||await page.locator('#results').count()===1,true);assert.equal(await page.locator('#v9MapZones').isVisible(),false);
    assert.deepEqual(errors,[]);await context.close();
  }
  console.log('V9 map browser OK');
}finally{await browser.close();}
