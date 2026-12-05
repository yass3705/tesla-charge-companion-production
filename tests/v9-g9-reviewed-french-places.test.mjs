import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {test} from 'node:test';

const shell=createRequire(import.meta.url)('../v9-production-shell/bridge.js');
const aldi='tcc:57f3ff3dbba5233c0ae148314d28d4cdeb2eb08868cf46e493562845f004fc6f';
const aldi2='tcc:ea924ee43b673dac1256cff76d11ea61de7fa41f5fc6f271de666cafe4f78b1f';
const leclerc='tcc:6178c30c1371c856cd1c4287b972b1db32f6efed8d942cdf705a4169d76d234f';
const mcdo='tcc:1e5787ec700bd049c20c23be75703975fa0823129f7422e8050e051403a98ff7';
test('uses verified place aliases only on exact French station identities',()=>{
  assert.equal(shell.stationDisplayName({id:aldi,countryCode:'FR',name:'SAINTE-FOY-LES-LYON'}),'ALDI Sainte-Foy-lès-Lyon · Général de Gaulle');
  assert.equal(shell.stationDisplayName({id:aldi2,countryCode:'FR',name:'SAINTE-FOY-LES-LYON 2'}),'ALDI Sainte-Foy-lès-Lyon · Commandant Charcot');
  assert.equal(shell.stationDisplayName({id:leclerc,countryCode:'FR',name:'Freshmile France/MMIX8ETSRI'}),'E.Leclerc Fécamp');
  assert.equal(shell.stationDisplayName({id:'tcc:1b293a47c67d3541a8158d8a19bd075305103952c2e9550a02a9c1fd6558c5c3',countryCode:'FR',name:'Freshmile France/MMIX8ETSRI'}),'E.Leclerc Fécamp');
  assert.equal(shell.stationDisplayName({id:mcdo,countryCode:'FR',name:"IZIVIA FAST - McDonald's - Fecamp"}),'McDonald’s Fécamp');
  assert.equal(shell.stationDisplayName({id:mcdo,countryCode:'BE',name:'Station belge'}),'Station belge');
  assert.equal(shell.stationDisplayName({id:'another',countryCode:'FR',name:'Freshmile France/MMIX8ETSRI'}),'Freshmile France/MMIX8ETSRI');
});
test('shows the dated national catalogue separately from offer and status provenance',()=>{
  const station={id:leclerc,countryCode:'FR',offers:[],evses:[],
    status:{updatedAt:'2026-12-03T08:00:00Z'},
    provenance:[{sourceId:'prepared:FR:electra_emsp_exact',generatedAt:'2026-12-04T09:00:00Z'},
      {sourceId:'prepared:FR:irve_static',generatedAt:'2026-11-25T01:00:00Z',sourceRetrievedAt:'2026-11-24T15:48:51Z'}]};
  const html=shell.renderStationCard({station,variants:[],powerGroups:[],pointCount:20},0,{});
  assert.match(html,/Catalogue daté du 24\/11\/2026/);
  assert.match(html,/Statut relevé le 03\/12\/2026/);
  assert.doesNotMatch(html,/04\/12\/2026|25\/11\/2026/);
});
