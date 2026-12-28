// One plug declared twice in the French register, under the former operator's code and the new one's.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createRequire } from 'node:module';
const { mergeTwinPoints, physicalSiteGroups } = createRequire(import.meta.url)('../v9-production-shell/bridge.js');

const station = (id, operator, day, codes, extra = {}) => ({ id, countryCode: 'FR', name: id, address: '1 rue A', latitude: 49.75, longitude: 0.38,
  physicalOperator: { name: operator }, access: { siteAccess: 'open' }, updatedAt: day, offers: [],
  evses: [{ id: `${id}:0`, pdcIds: codes, aliases: codes.map(c => `irve-pdc:${c}`), stalls: codes.length, connectors: [{ id: `${id}:0:connector`, kind: 'AC', powerKw: 22 }] }], ...extra });
const direct = (id, price, evseIds) => ({ id, provider: 'Allego direct', kind: 'direct', currency: 'EUR', evseIds, pricing: { type: 'rules', rules: [{ pricePerKwh: price }] } });
const roaming = (id, price, evseIds) => ({ id, provider: 'Electroverse', kind: 'emsp', currency: 'EUR', evseIds, pricing: { type: 'rules', rules: [{ pricePerKwh: price }] } });

test('two codes, one plug, the prices of both', () => {
  const old = station('old', 'ALLEGO', '2026-03-05', ['FRALLEGO9007022', 'FRALLEGO9007031'],
    { offers: [direct('d', .48, ['FRALLEGO9007022', 'FRALLEGO9007031']), roaming('ev-old', .9, ['FRALLEGO9007022'])] });
  const now = station('now', 'Allego', '2026-12-27', ['FREVCE9007022', 'FREVCE9007031', 'FREVCE9007040'], { offers: [roaming('ev', .52, ['FREVCE9007022', 'FREVCE9007031'])] });
  const list = [old, now];
  assert.equal(mergeTwinPoints(list), list);
  assert.deepEqual(list.map(s => s.id), ['now'], 'the former record has no point of its own left');
  assert.deepEqual(now.evses[0].pdcIds, ['FREVCE9007022', 'FREVCE9007031', 'FREVCE9007040']);
  assert.deepEqual(now.offers.map(o => [o.id, o.evseIds]), [['ev', ['FREVCE9007022', 'FREVCE9007031']], ['d', ['FREVCE9007022', 'FREVCE9007031']]],
    'a lane the current code already prices keeps its own price only; the third plug gains nothing');
  assert.deepEqual(now.twinCodes.FREVCE9007022, ['FRALLEGO9007022']);
});

test('the record that knows the power describes the plug; what remains shares its card', () => {
  const blank = station('blank', 'SOREGIES', '2026-12-25', ['FRLMSE10000250543', 'FRLMSE10000999999'], { offers: [{ ...direct('all', .4), evseIds: [] }] });
  blank.evses[0].connectors[0].powerKw = 0;
  const known = station('known', 'ZEENCO', '2026-12-24', ['FRZEEE10000250543']);
  const list = [blank, known];
  mergeTwinPoints(list);
  assert.deepEqual([blank.evses[0].pdcIds, blank.evses[0].stalls, blank.evses[0].aliases], [['FRLMSE10000999999'], 1, ['irve-pdc:FRLMSE10000999999']]);
  assert.deepEqual(known.offers.map(o => o.evseIds), [['FRZEEE10000250543']], 'a price for a whole station is carried for the shared plug only');
  assert.equal(physicalSiteGroups(list, s => s.id).get('blank').key, physicalSiteGroups(list, s => s.id).get('known').key);
});

test('nothing is merged without proof', () => {
  const far = [station('a', 'ATLANTE', '2026-01-01', ['FRATLE000551']), station('b', 'OTHER', '2026-01-01', ['FRCG0E000551'], { latitude: 49.76 })];
  const short = [station('a', 'A', '2026-01-01', ['FRAAAE12345']), station('b', 'B', '2026-01-01', ['FRBBBE12345'])];
  const sameOwner = [station('a', 'A', '2026-01-01', ['FRAAAE1234567']), station('b', 'A', '2026-01-02', ['FRAAAE1234567'])];
  const closed = [station('a', 'A', '2026-01-01', ['FRAAAE1234567'], { access: { siteAccess: 'restricted' } }), station('b', 'B', '2026-01-02', ['FRBBBE1234567'])];
  const abroad = [station('a', 'A', '2026-01-01', ['DEAAAE1234567'], { countryCode: 'DE' }), station('b', 'B', '2026-01-02', ['DEBBBE1234567'], { countryCode: 'DE' })];
  // Two networks of one town number their terminals from the town's code.
  const town = [station('a', 'A', '2026-01-01', ['FRP01E9550000191']), station('b', 'B', '2026-01-01', ['FRPKGE9550000191'], { latitude: 49.753 })];
  for (const list of [far, town, short, sameOwner, closed, abroad]) {
    const before = JSON.stringify(list);
    mergeTwinPoints(list);
    assert.equal(JSON.stringify(list), before);
  }
});

test('a known succession reaches a record placed a few hundred metres off', () => {
  const list = [station('old', 'ALLEGO', '2026-03-05', ['FRALLEGO9004472']), station('now', 'ALLEGO', '2026-12-27', ['FREVCE9004472'], { latitude: 49.753 })];
  mergeTwinPoints(list);
  assert.deepEqual(list.map(s => s.id), ['now']);
  const ibis = [station('old', 'GREENSPOT', '2024-06-04', ['FRGSPP12345956421']), station('now', 'GREENSPOT', '2026-12-27', ['FRGSPE12345956421'], { latitude: 49.7546 })];
  mergeTwinPoints(ibis);
  assert.deepEqual(ibis.map(s => s.id), ['now']);
});

test('one record may itself hold both codes', () => {
  const both = station('ibis', 'GREENSPOT', '2026-12-27', ['FRGSPE12345956421', 'FRGSPP12345956421'], { offers: [direct('d', .4, ['FRGSPP12345956421'])] });
  mergeTwinPoints([both]);
  assert.deepEqual([both.evses[0].pdcIds, both.evses[0].stalls, both.offers[0].evseIds.includes('FRGSPE12345956421')], [['FRGSPE12345956421'], 1, true]);
});

test('three codes for one plug, and a point listed under two kinds of current', () => {
  const list = ['FR5GSE', 'FRGSPE', 'FRGSPP'].map((p, i) => station(p, 'GREENSPOT', `2026-12-1${i}`, [`${p}10000469251`]));
  list[0].evses.push({ ...list[0].evses[0], id: 'x', connectors: [{ id: 'x:connector', kind: 'DC', powerKw: 50 }] });
  // The former code itself is held by two records.
  list.push(station('again', 'GREENSPOT', '2024-01-01', ['FRGSPE10000469251']));
  mergeTwinPoints(list);
  assert.deepEqual(list.map(s => [s.id, Object.values(s.twinCodes)[0]]), [['FRGSPP', ['FRGSPE10000469251', 'FR5GSE10000469251']]]);
});
