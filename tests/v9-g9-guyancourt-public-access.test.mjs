import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require=createRequire(import.meta.url);
const {hasReviewedPublicAccessHold:held}=require('../v9-production-shell/bridge.js');
const base={countryCode:'FR',physicalOperator:{id:'izivia'},address:'15 BIS AVENUE DU CENTRE 78280 GUYANCOURT'};
const ref=officialEvseId=>({officialEvseId});
test('withholds the exact four Izivia points whose access conflicts',()=>{
 for(const n of [11,21,31,41]) assert.ok(held({...base,evses:[ref('FROTHESENT446'+n)]}));
 assert.ok(held({...base,evses:[{pdcIds:['FR*OTH*ESENT*446*2*1']}]}));
});
test('does not withhold public private-land stations, similarly named sites or mixed station identities',()=>{
 for(const s of [
   {...base,evses:[ref('FROTHESENT44651')],name:'PARKING PRIVE'},
   {...base,evses:[ref('FROTHESENT44621'),ref('FROTHESENT44651')]},
   {...base,address:'5 avenue du Centre 78280 Guyancourt',evses:[ref('FROTHESENT44621')]},
   {...base,physicalOperator:{id:'lidl-france'},evses:[ref('FROTHESENT44621')]},
   {...base,evses:[]}
 ]) assert.equal(held(s),false);
});
