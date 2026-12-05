import assert from 'node:assert/strict';
import bridge from '../v9-production-shell/bridge.js';
const nodes=new Map();
const make=(tag='div')=>({
  tag, children:[], dataset:{}, style:{setProperty(k,v){this[k]=v;}}, attrs:{},
  classList:{add(){},remove(){}},
  setAttribute(k,v){this.attrs[k]=v;},
  appendChild(n){this.children.push(n);n.parentElement=this;return n;},
  querySelector(q){return this.children.find(n=>n.tag===q)||null;},
  set innerHTML(_){this.children=[];},
});
const grid=make(), origin=make('label'), radius=make('label');
for(const [id,value,parent] of [['simOrigin','Adresse de test',origin],['simMaxDistance','35',radius]]){
  const n=make('input');n.id=id;n.value=value;n.max=id==='simMaxDistance'?'100':'';
  parent.appendChild(n);grid.appendChild(parent);nodes.set(id,n);
}
const w={document:{querySelector:q=>q==='#compare .card .grid'?grid:null,
  getElementById:id=>nodes.get(id),createElement:make}};
bridge.installProgressiveSearchForm(w);
const location=grid.children[0];assert.equal(location.className,'full v9-search-location');
assert.equal(location.attrs['aria-label'],'Adresse et rayon de recherche');
assert.deepEqual(location.children,[origin,radius]);
assert.equal(nodes.get('simMaxDistance').max,'100');
assert.equal(bridge.readInputs(w).radiusKm,35);
assert.equal(bridge.readInputs(w).originText,'Adresse de test');
const current=grid.children.length;bridge.installProgressiveSearchForm(w);
assert.equal(grid.children.length,current,'reinstall does not duplicate fields');
console.log('Address and unchanged radius are visible in one group, before optional filters');
