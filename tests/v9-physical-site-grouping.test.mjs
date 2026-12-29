// One card per physical site: same operator, address, access and place.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createRequire } from 'node:module';
const { physicalSiteGroups, sharedSiteRoutes, estimatedRoutes, installRankingOption, rowsFromArea, inPhysicalSite, stationCards, stationDisplayName, renderStationCard } =
  createRequire(import.meta.url)('../v9-production-shell/bridge.js');

const always = { kind: 'weekly', days: { 0: [['00:00', '24:00']] }, siteAccess: 'open' };
let serial = 0;
const st = (name, address, latitude, longitude, operator, extra = {}) => ({
  id: 'S' + String(++serial).padStart(4, '0'), countryCode: 'FR', name, address, latitude, longitude,
  physicalOperator: { name: operator }, access: always, ...extra });
const cards = stations => {
  const sites = physicalSiteGroups(stations, x => x.sharedSiteKey || x.id);
  return new Set(stations.map(x => sites.get(x.id)?.key || x.id)).size;
};
const metresNorth = metres => metres / 111320;

test('Lobau: one record per charge point becomes one card', () => {
  const old = st('Bump - SAGS – Paris – Lobau', '4 Rue de Lobau 75004 Paris, 75104', 48.85644, 2.35385, 'BUMP');
  const list = [old, ...Array.from({ length: 214 }, () => st('Bump - SAGS – Paris – Lobau', '4 Rue de Lobau, 75004 Paris', 48.85644, 2.35385, 'BUMP'))];
  assert.equal(cards(list), 1);
  const others = [st('QPARK - PARIS - LOBAU', '4 Rue de Lobau, 75004 Paris, 75104', 48.85644, 2.35385, 'IZIVIA'),
    st('Paris | SAGS Parking Lobau', '4 Rue de Lobau, 75004 Paris, 75104', 48.8568, 2.35387, 'TOTALENERGIES')];
  assert.equal(cards([...list, ...others]), 3, 'operators stay separate');
});

test('address spelling differs between records of one site', () => {
  const de = { countryCode: 'DE', access: { kind: 'unknown' } };
  assert.equal(cards([st('A', 'Franz-Mayer-Strasse 3, 93053, Regensburg', 49.0023511, 12.1014598, 'Rewag', de),
    st('A', 'Franz-Mayer-Str. 3, 93053, Regensburg', 49.0023511, 12.1014598, 'Rewag', de)]), 1);
  const nl = { countryCode: 'NL', access: {} };
  assert.equal(cards([st('Paal 1', 'Hermalen 7, 5481XX, Schijndel', 51.6, 5.4, 'E-Flux', nl),
    st('Paal 2', 'Hermalen  7, 5491 CG, Schijndel', 51.6, 5.4, 'E-Flux', nl)]), 1);
});

test('proximity or a shared point alone never groups', () => {
  assert.equal(cards([st('IONITY Montélimar Est', 'A7, Aire de Montélimar Est - 26780 Allan, 26005', 43.9149, 1.30849, 'IONITY'),
    st('IONITY GmbH IONITY Montbartier', 'Picoty Montbartier Carburants, Avenue du Pech, 82700', 43.9149, 1.30849, 'IONITY')]), 2);
  const de = { countryCode: 'DE', access: {} };
  assert.equal(cards([st('amba', 'Stadtgrabenstr., 20, 71032, Böblingen', 54.32459, 7.36405, 'amba', de),
    st('amba', 'Lindenstr., 1, 07589, Lederhose', 54.32459, 7.36405, 'amba', de)]), 2);
  assert.equal(cards([st('Lidl', '1 Rue A, 75001 Paris', 48.85, 2.35, 'Lidl'), st('Lidl', '3 Rue A, 75001 Paris', 48.8502, 2.35, 'Lidl')]), 2);
});

test('the two sides of a motorway stay separate', () => {
  const ch = { countryCode: 'CH', access: {} };
  assert.equal(cards([st('A4 - Raststätte Knonaueramt West', 'Moosbachstrasse 1 8910 Affoltern', 47.27, 8.44, 'Electra', ch),
    st('A4 - Raststätte Knonaueramt Ost', 'Moosbachstrasse 1 8910 Affoltern', 47.27 + metresNorth(97), 8.44, 'Electra', ch)]), 2);
  assert.equal(cards([st('IONITY Tavel Sud', 'Aire de Tavel Sud, A9, 30126 Tavel', 44, 4.7, 'IONITY'),
    st('IONITY GmbH IONITY Tavel Nord', 'A9 Aire de Tavel Nord, 30126 Tavel', 44, 4.7, 'IONITY')]), 2);
});

test('distance limits: 100 m with a street number, 30 m without', () => {
  const pair = (address, metres, names = ['X', 'X'], country = 'FR') => cards([
    st(names[0], address, 48, 2, 'Op', { countryCode: country }), st(names[1], address, 48 + metresNorth(metres), 2, 'Op', { countryCode: country })]);
  assert.equal(pair('7 rue Willy Brandt, 62000 Arras', 80), 1);
  assert.equal(pair('7 rue Willy Brandt, 62000 Arras', 130), 2);
  assert.equal(pair('Rue des Corsaires, 14600 Honfleur', 20), 1);
  assert.equal(pair('Rue des Corsaires, 14600 Honfleur', 60), 2);
  assert.equal(pair('Streathbourne Road, Wandsworth, SW17 8QZ', 25, ['48 Streathbourne Road', '33 Streathbourne Road'], 'GB'), 2);
});

test('Rome: one name and one street address without a number, 44 m apart, is one card', () => {
  const it = { countryCode: 'IT', access: {} }, name = 'ENEL X WAY ITALIA SRL – Via del Melone incrocio Largo del Teatro', street = 'Via del Melone incrocio Largo del Teatro, Roma';
  const post = (metres, n = name, address = street, more = {}) => st(n, address, 41.897098 + metresNorth(metres), 12.474469, 'ENEL X WAY ITALIA SRL', { ...it, ...more });
  assert.equal(cards([post(44), post(44), post(0)]), 1);
  assert.equal(cards([post(130), post(0)]), 2, 'too far');
  assert.equal(cards([post(44, 'ENEL X WAY ITALIA SRL – Largo del Teatro'), post(0)]), 2, 'another name');
  assert.equal(cards([post(44, name, 'Via del Melone, Roma'), post(0)]), 2, 'another address');
  assert.equal(cards([post(44, name, street, { access: { siteAccess: 'restricted' } }), post(0)]), 2, 'another access');
  assert.equal(cards([post(44, 'EWIVA – A 35', 'A 35, Caravaggio'), post(0, 'EWIVA – A 35', 'A 35, Caravaggio')]), 2, 'motorway');
  assert.equal(cards([post(44, 'ENEL – PARIOLI', 'PARIOLI, Roma'), post(0, 'ENEL – PARIOLI', 'PARIOLI, Roma')]), 2, 'a district is not a street');
});

test('a different access wording at one point is shown as mixed, other limits stay separate', () => {
  const a = st('IONITY Boismandé Ouest', 'Aire de Boismandé Ouest, A20 - 87160 Saint-Sulpice', 46.2, 1.4, 'IONITY');
  const b = st('IONITY GmbH IONITY Boismandé Ouest', 'A20 Aire de Boismandé Ouest, 87160 Saint-Sulpice', 46.2, 1.4, 'IONITY', { access: { ...always, siteAccess: 'conditional' } });
  const sites = physicalSiteGroups([a, b], x => x.id);
  assert.equal(sites.get(a.id).key, sites.get(b.id).key);
  assert.equal(sites.get(a.id).mixed, true);
  const pmr = st('IONITY Boismandé Ouest', a.address, 46.2, 1.4, 'IONITY', { access: { ...always, siteAccess: null, kind: 'unknown', parkingRestrictions: ['DISABLED'] } });
  assert.equal(cards([a, pmr]), 2);
});

test('keys that already group records are merged, reviewed sites are left alone', () => {
  const shared = { sharedSiteKey: 'FR|location|x' };
  const list = [st('E', '8 route A, 93430 Ville', 48.9, 2.3, 'Electra', shared), st('E', '8 route A, 93430 Ville', 48.9, 2.3, 'Electra', shared),
    st('E', '8 route A, 93430 Ville', 48.9, 2.3, 'Electra')];
  assert.equal(cards(list), 1);
  assert.equal(physicalSiteGroups(list.slice(0, 2), x => x.sharedSiteKey).size, 0, 'nothing to change when they already share a key');
  assert.equal(physicalSiteGroups(list, () => 'FR|site:reviewed').size, 0);
});

test('the public name keeps what the records share', () => {
  const name = (...stations) => physicalSiteGroups(stations, x => x.id).get(stations[0].id)?.name;
  const at = (n, a, op) => st(n, a, 47, 3, op);
  assert.equal(name(at('LEVAPARC - JULES GUESDE 1', '144 Jules Guesde, 92300 Levallois', 'IZIVIA'), at('LEVAPARC - JULES GUESDE 2', '144 Jules Guesde, 92300 Levallois', 'IZIVIA')), 'Levaparc - Jules Guesde');
  const posts = [at('OST1', 'Danzigerkade 15, Amsterdam', 'e-VOLTT'), at('OST2', 'Danzigerkade 15, Amsterdam', 'e-VOLTT')];
  assert.equal(name(...posts), null, 'post codes already read as the same place');
  for (const post of posts) assert.equal(stationDisplayName(post), 'e-VOLTT · Danzigerkade 15');
  assert.equal(name(at('X', '1 rue B, Paris', 'Op'), at('X', '1 rue B, Paris', 'Op')), null, 'one name needs no change');
});

test('the card keeps every charge point and each record keeps its own offers', () => {
  const evse = (id, pdc) => ({ id, pdcIds: pdc ? [pdc] : undefined, connectors: [{ id: id + '-c', kind: 'AC', powerKw: 4 }] });
  const row = (station, total) => ({ station, powerLine: { kind: 'AC', powerKw: 4 }, distanceKm: 1, score: {},
    evaluation: { recoveredKm: 300, best: { offerId: 'o' + station.id, provider: 'Op', kind: 'direct', total, currency: 'EUR', targetCurrency: 'EUR', result: { complete: true } }, alternatives: [], incomplete: [] } });
  const make = (n, id, pdc) => ({ ...st(n, '4 Rue de Lobau, 75004 Paris', 48.85644, 2.35385, 'Op'), evses: [evse(id, pdc)], offers: [] });
  // Every national record names its first group "irve-0-ac-4": local ids collide.
  const list = [make('Lobau A', 'irve-0-ac-4', 'FRBMPEEF8628'), make('Lobau B', 'irve-0-ac-4', 'FRBMPEEF8582'), make('Lobau C', 'local-1'), make('Lobau D', 'local-1')];
  list.forEach(x => { x.offers = [{ id: 'o' + x.id, evseIds: [x.evses[0].id], kind: 'direct' }]; });
  const sites = physicalSiteGroups(list, x => x.id);
  const result = stationCards(list.map((x, i) => inPhysicalSite(row(x, 9 - i), sites)));
  assert.equal(result.length, 1);
  assert.equal(result[0].pointCount, 4);
  assert.equal(result[0].station.evses.length, 4);
  assert.equal(result[0].zoneIds.length, 4);
  assert.equal(result[0].total, 6, 'the best price is the cheapest record of the site');
  assert.equal(result[0].bestChoice.station.id, list[3].id);
  // Same price on every record: the quickest charge is the best option, whatever the order.
  const timed = minutes => list.map((x, i) => ({ ...inPhysicalSite(row(x, 9), sites), plan: { chargingMinutes: minutes[i] } }));
  for (const [minutes, best] of [[[1281, 300, null, 900], 1], [[300, 1281, 900, null], 0], [[null, null, null, null], 0]])
    assert.equal(stationCards(timed(minutes))[0].bestChoice.station.id, list[best].id);
  const html = renderStationCard(result[0], 0, {});
  assert.match(html, /4 fiches source regroupées/u);
  assert.match(html, /Nom au registre : Lobau B/u);
  assert.equal(stationDisplayName(result[0].station), 'Op · 4 Rue de Lobau');
});

test('one card has one road route, so equal tariffs give equal prices', () => {
  // Two records of one car park in Levallois, 40 m apart: two routes, two prices.
  const address = "37 Rue d'Alsace 92300 Levallois-Perret, 92044";
  const a = st('LEVAPARC - Parking So Ouest - Canton 31', address, 48.89301, 2.29724, 'IZIVIA');
  const b = st('LEVAPARC - Parking So Ouest - Canton 33', address, 48.89275, 2.29755, 'IZIVIA');
  const unrouted = st('LEVAPARC - Parking So Ouest - Canton 34', address, 48.8931, 2.29743, 'IZIVIA');
  const other = st('Autre parking', '2 Rue Baudin 92300 Levallois-Perret', 48.8931, 2.2976, 'IZIVIA');
  const far = { distanceKm: 6.4, driveMinutes: 17.3, approachEnergyKwh: 0.96 }, near = { distanceKm: 5.5, driveMinutes: 14, approachEnergyKwh: 0.825 };
  const own = { distanceKm: 7, driveMinutes: 20, approachEnergyKwh: 1.05 };
  const routes = { [a.id]: far, [b.id]: near, [other.id]: own };
  const shared = sharedSiteRoutes([a, b, unrouted, other], routes, x => x.id);
  assert.deepEqual([a, b, unrouted, other].map(x => shared[x.id]), [near, near, near, own]);
  assert.equal(routes[a.id], far, 'the search result itself is not modified');
  assert.deepEqual(sharedSiteRoutes([a, b], {}, x => x.id), {});
});

test('a station without a road route gets an estimated one, energy included', () => {
  // SAFRAN VELIZY: 300 km recovered by straight line against 305.5 km by road, so 15 cents cheaper for nothing.
  const origin = { lat: 48.80, lon: 2.13 }, session = { consumptionKwhPer100Km: 15 };
  const routed = [st('A', '1 Rue A', 48.80, 2.20, 'X'), st('B', '1 Rue B', 48.81, 2.20, 'X'), st('C', '1 Rue C', 48.79, 2.20, 'X')];
  const missing = st('D', '1 Rue D', 48.80, 2.21, 'X'), nowhere = { ...st('E', '1 Rue E', 0, 0, 'X'), latitude: null };
  const routes = Object.fromEntries(routed.map((s, i) => [s.id, { distanceKm: 6.6 + i / 10, driveMinutes: 13, approachEnergyKwh: 1 }]));
  const all = estimatedRoutes([...routed, missing, nowhere], routes, origin, session), d = all[missing.id];
  assert.ok(d.distanceKm > 7 && d.distanceKm < 8 && d.driveMinutes > 13 && d.driveMinutes < 16, JSON.stringify(d));
  assert.ok(Math.abs(d.approachEnergyKwh - d.distanceKm * .15) < 1e-9);
  assert.equal(all[routed[0].id], routes[routed[0].id], 'a real route is never replaced');
  assert.equal(all[nowhere.id], undefined);
  assert.equal(routes[missing.id], undefined, 'the search result itself is not modified');
  // Tarifa to Tangier: the road service answered 15.4 km, to the nearest Spanish road.
  const tarifa = { lat: 36.0143, lon: -5.6044 }, tangier = { ...st('T', 'N1', 35.666173, -5.964525, 'Tesla'), countryCode: 'MA' };
  const sea = estimatedRoutes([tangier], { [tangier.id]: { distanceKm: 15.4, driveMinutes: 20, approachEnergyKwh: 2.3 } }, tarifa, session);
  assert.ok(Math.abs(sea[tangier.id].distanceKm - 50.5) < 1 && sea[tangier.id].driveMinutes === null && sea[tangier.id].approachEnergyKwh > 7);
  assert.equal(rowsFromArea({ stations: [tangier], routes: { byStationId: sea } }, tarifa)[0].distanceEstimated, true, 'shown as a straight line');
  const alone = estimatedRoutes([missing], {}, origin, session)[missing.id];
  assert.ok(alone.distanceKm > 7.4 && alone.distanceKm < 7.8 && alone.driveMinutes === null, 'road service down: usual ratio, no invented time');
  const shared = sharedSiteRoutes([routed[0], missing], all, () => 'same');
  assert.equal(shared[missing.id], routes[routed[0].id], 'a real route of the site wins');
  const rows = rowsFromArea({ stations: [routed[0], missing], routes: { byStationId: all } }, origin);
  assert.deepEqual(rows.map(x => x.distanceEstimated), [false, 'road']);
  assert.match(renderStationCard({ station: missing, zoneIds: [missing.id], variants: [], powerGroups: [], pointCount: 1, evaluation: null, bestChoice: null, distanceKm: 7.4, distanceEstimated: 'road' }, 0, {}), /7,4 km \(distance estimée\)/u);
});

test('a register key after a slash is not a name', () => {
  assert.equal(stationDisplayName(st('Freshmile France/58cab98e76bd3', '12 Rue du Lac 74000 Annecy', 45.9, 6.1, 'Freshmile')), 'Freshmile · 12 Rue du Lac 74000 Annecy');
  assert.equal(stationDisplayName(st('Freshmile France/KXIPG0APTF', '12 Rue du Lac 74000 Annecy', 45.9, 6.1, 'Freshmile')), 'Freshmile · 12 Rue du Lac 74000 Annecy');
  assert.equal(stationDisplayName(st('Freshmile France/ZSFMSZ', '12 Rue du Lac 74000 Annecy', 45.9, 6.1, 'Freshmile')), 'Freshmile · 12 Rue du Lac 74000 Annecy');
  assert.equal(stationDisplayName(st('Parking P1/P2', '12 Rue du Lac 74000 Annecy', 45.9, 6.1, 'Freshmile')), 'Parking P1/P2');
});

test('price and distance announce the single value they sort on', () => {
  const options = [['distance', '70% distance / 30% prix'], ['price', '30% distance / 70% prix'], ['balanced', '50/50']].map(([value, textContent]) => ({ value, textContent }));
  options.push = Array.prototype.push;
  const select = { options, appendChild: x => options.push(x), value: '' };
  installRankingOption({ document: { getElementById: () => select, createElement: () => ({}) } }, {});
  assert.deepEqual(options.slice(0, 3).map(x => x.textContent), ['Distance uniquement', 'Prix uniquement', '50/50']);
});

test('the card gives the battery level when leaving the charger, next to the km', () => {
  const station = { ...st('Lobau', '4 Rue de Lobau, 75004 Paris', 48.85644, 2.35385, 'BUMP'), evses: [], offers: [] };
  const html = plan => renderStationCard({ station, zoneIds: [station.id], variants: [], powerGroups: [], pointCount: 1,
    evaluation: { best: { total: 6, costPerRecoveredKm: 0.03, result: { complete: true } }, recoveredKm: 200 },
    bestChoice: { row: { plan, powerLine: { kind: 'AC', powerKw: 11 } }, station, lane: 'direct', total: 6, item: { total: 6 } } }, 0, {});
  const text = plan => html(plan).replace(/<[^>]+>/gu, '');
  assert.match(text({ actualTargetSoc: 63.4, targetReached: false, chargingMinutes: 180 }), /200,0 km récupérés · 63 % de batterie au départ/u);
  assert.match(text({ actualTargetSoc: 99.8, targetReached: false, chargingMinutes: 180 }), / 99 % de batterie/u, 'a cut charge is not shown as full');
  assert.match(text({ actualTargetSoc: 80, targetReached: true, chargingMinutes: 180 }), / 80 % de batterie/u);
  assert.doesNotMatch(text({ actualTargetSoc: 80, targetReached: true, chargingMinutes: null }), /% de batterie/u, 'unknown duration, unknown level');
});

test('each power of the card gives its own battery level', () => {
  const station = { ...st('Grand Frais', '5-7 Rue de Dampierre, 78280 Guyancourt', 48.7708, 2.0765, 'POWER DOT FRANCE'), evses: [], offers: [] };
  const row = plan => ({ station, plan, pdcEntries: [], evaluation: null });
  const group = (kind, powerKw, ...plans) => ({ key: kind + powerKw, kind, powerKw, pointCount: 1, pdcIds: new Set(), variants: plans.map(row) });
  const html = renderStationCard({ station, zoneIds: [station.id], variants: [], pointCount: 4, evaluation: null, bestChoice: null, powerGroups: [
    group('AC', 22, { actualTargetSoc: 61.4, targetReached: false, chargingMinutes: 180 }),
    group('DC', 200, { actualTargetSoc: 100, targetReached: true, chargingMinutes: 50 }),
    group('DC', 50, { actualTargetSoc: 70.2, targetReached: false, chargingMinutes: 60 }, { actualTargetSoc: 72, targetReached: false, chargingMinutes: 60 }),
    group('UNKNOWN', null, undefined)] }, 0, {});
  const lines = [...html.matchAll(/<summary>(.*?)<span class="v9-power-lane-grid">/gu)].map(m => m[1].replace(/<[^>]+>/gu, ''));
  assert.deepEqual(lines, ['22 kW AC · 1 PDC · 61 % au départ', '200 kW DC · 1 PDC · 100 % au départ',
    '50 kW DC · 1 PDC · 70 à 72 % au départ', 'Puissance non renseignée · 1 PDC']);
});

test('the card puts the amount first, marks the best tariff and never cuts a tariff name', () => {
  const station = { ...st('Freilager Zürich', 'Freilagerstrasse 57 8047 Zürich', 47.379337, 8.48909, 'swisscharge.ch AG'), countryCode: 'CH',
    evses: [{ id: 'E1', pdcIds: ['P1'], connectors: [{ kind: 'AC', powerKw: 7.4 }] }] };
  const offer = (offerId, provider, kind, total) => ({ offerId, provider, kind, total, currency: 'CHF', targetCurrency: 'CHF', comparable: true, costPerRecoveredKm: total / 300, result: { complete: true, totalEur: total } });
  const offers = [offer('own', 'swisscharge', 'direct', 19.6), offer('electra-1', 'Electra', 'roaming', 30.62)];
  const [card] = stationCards([{ station: { ...station, offers: offers.map(o => ({ id: o.offerId, pricing: { type: 'simple', pricePerKwh: 0.4 } })) },
    powerLine: { kind: 'AC', powerKw: 7.4, count: 1 }, displayPowerKw: 7.4, distanceKm: 5.4, evaluation: { best: offers[0], alternatives: offers.slice(1), incomplete: [] } }]);
  const html = renderStationCard(card, 0, { displayFxRates: { CHF: 0.925 } });
  assert.match(html, /v9-best-amount"><span class="v9-amount">19,60 CHF<\/span> <span class="v9-amount-note">≈ 21,19 €</u);
  assert.match(html, /7,4 kW AC/u);
  const abroad = renderStationCard({ ...card, station: { ...card.station, countryCode: 'FR' }, bestChoice: { ...card.bestChoice, station: { ...card.bestChoice.station, countryCode: 'FR' } } }, 0, { displayFxRates: { CHF: 0.925 } });
  assert.match(abroad, /v9-best-amount">(?:<span class="v9-amount">)?21,19 €/u, 'the same amount at a French charger is shown in euros');
  assert.match(html, /CHF\/km/u); assert.match(abroad, /€\/km/u);
  assert.deepEqual([...html.matchAll(/class="v9-power-lane([^"]*)"[^>]*><b>(\w+)/gu)].map(m => [m[2], m[1].trim()]),
    [['Direct', 'v9-lane-best'], ['Electra', ''], ['Electroverse', 'v9-lane-none']]);
  const style = { textContent: '' };
  createRequire(import.meta.url)('../v9-production-shell/bridge.js').installV9MobileLayout({ document: { getElementById: () => null, createElement: () => style, head: { appendChild() {} } } });
  assert.match(style.textContent, /\.v9-power-lane>b\{flex:none/u);
});
