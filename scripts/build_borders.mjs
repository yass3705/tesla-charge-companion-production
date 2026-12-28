// Land borders of the covered countries, for searches that start near one.
// Source: Natural Earth 1:10m (public domain), as packaged by world-atlas 2.0.2 on npm.
//   npm pack world-atlas@2.0.2 && tar xzf world-atlas-2.0.2.tgz && node scripts/build_borders.mjs package/countries-10m.json
// Prints one « A-B:lat,lon lat,lon … » entry per border line, simplified to 2.5 km.
import {readFileSync} from 'node:fs';
const covered=['FR','DE','IT','ES','CH','BE','NL','GB','MA','LU','PT'];
const iso={250:'FR',276:'DE',380:'IT',724:'ES',756:'CH','056':'BE',528:'NL',826:'GB',504:'MA',442:'LU',620:'PT',492:'MC','020':'AD',438:'LI','040':'AT',208:'DK',616:'PL',203:'CZ',705:'SI',674:'SM',336:'VA',372:'IE','012':'DZ',292:'GI'};
const topo=JSON.parse(readFileSync(process.argv[2],'utf8')),{scale:[sx,sy],translate:[tx,ty]}=topo.transform,owners=new Map();
const walk=(arcs,code)=>{for(const arc of arcs)Array.isArray(arc)?walk(arc,code):(owners.get(arc<0?~arc:arc)||owners.set(arc<0?~arc:arc,new Set()).get(arc<0?~arc:arc)).add(code);};
for(const land of topo.objects.countries.geometries){const code=iso[land.id];if(code&&land.arcs)walk(land.arcs,code);}
const KM=111.2,flat=(p,at)=>[p[0]*KM*Math.cos(at*Math.PI/180),p[1]*KM];
const away=(p,a,b)=>{const [px,py]=flat(p,p[1]),[ax,ay]=flat(a,p[1]),[bx,by]=flat(b,p[1]),dx=bx-ax,dy=by-ay,t=dx||dy?Math.max(0,Math.min(1,((px-ax)*dx+(py-ay)*dy)/(dx*dx+dy*dy))):0;return Math.hypot(px-ax-t*dx,py-ay-t*dy);};
const thin=line=>{if(line.length<3)return line;let far=0,at=0;for(let i=1;i<line.length-1;i++){const d=away(line[i],line[0],line.at(-1));if(d>far){far=d;at=i;}}return far>2.5?[...thin(line.slice(0,at+1)),...thin(line.slice(at)).slice(1)]:[line[0],line.at(-1)];};
const out=[];
for(const [arc,codes] of owners){
  if(codes.size!==2||![...codes].some(c=>covered.includes(c)))continue;
  let x=0,y=0;const line=thin(topo.arcs[arc].map(([dx,dy])=>[(x+=dx)*sx+tx,(y+=dy)*sy+ty]));
  if(line.every(([lon,lat])=>lat>27&&lon>-20&&lon<30))out.push([...codes].sort().join('-')+':'+line.map(([lon,lat])=>lat.toFixed(2)+','+lon.toFixed(2)).join(' '));
}
console.log(out.sort().join('\n'));
