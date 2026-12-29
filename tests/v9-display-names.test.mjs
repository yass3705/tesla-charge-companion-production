// Names as people read them: one rule set, eleven countries. Real register wordings.
import assert from 'node:assert/strict';
import test from 'node:test';
import { createRequire } from 'node:module';
const { stationDisplayName, operatorDisplayName, registerWording } = createRequire(import.meta.url)('../v9-production-shell/bridge.js');
const st = (countryCode, name, operator, address) => ({ id: 'x', countryCode, name, address, physicalOperator: { name: operator } });
const same = rows => rows.forEach(([country, name, operator, address, expected]) =>
  assert.equal(stationDisplayName(st(country, name, operator, address)), expected, name));

test('a register key after a slash is not a place', () => same([
  ['FR', 'Tohmo/d8f26cc4-fe55-418e-a3b0-7017e6495089', 'CHARGEPOINT AUSTRIA GMBH | FR*CG0', 'Route de Valmont, Goderville 76110 France', 'Tohmo · Route de Valmont'],
  ['FR', 'Qwello France SAS/435fc502-e74d-4f23-aacd-e8c107e58c8c', 'QWELLO GMBH | FR*QWC', '0 Rue du Chemin Neuf, Mâcon 71000 France', 'Qwello · 0 Rue du Chemin Neuf'],
  ['FR', 'FR*Y55/2044032397829062657', 'YES55 | FR*Y55', '3 Rue Haute, Lens 62300 France', 'YES55 · 3 Rue Haute'],
  ['FR', 'Zunder/389285', 'ZUNDER | ES*ZUN', 'Le Seuil, Pouilly-en-Auxois 21320 France', 'Zunder · Le Seuil'],
  ['FR', 'Révéo 2025/69a7391c9cdd1412d0f4496d', 'REVEO SYADEN | FR*RVE', '2 Place Carnot, Carcassonne 11000 France', 'Révéo · 2 Place Carnot'],
  ['NL', 'Eindhoven/Stuiverstraat', 'E-Flux by Road', 'Stuiverstraat 1, 5611, Eindhoven', 'Eindhoven/Stuiverstraat']]));

test('a post number after the operator name, or alone, gives the street', () => same([
  ['NL', 'Ecotap 80219222', 'Ecotap', 'Dijk van Bommenede 70, 4316 AT, Zonnemaire', 'Ecotap · Dijk van Bommenede 70'],
  ['NL', '50five-S NL 08100448', '50five', 'Industrieweg 44, 2382 NW, Zoeterwoude', '50five · Industrieweg 44'],
  ['GB', 'C2/P3', 'Monta', 'Lavenir Opladen Way, Bracknell, RG12 0PH', 'Monta · Lavenir Opladen Way'],
  ['FR', 'TAO2129', 'LOAD STATIONS', 'Place de la Lombarderie, 14400 BAYEUX, 14047', 'Load Stations · Place de la Lombarderie'],
  ['FR', 'TAO2129', 'LOAD STATIONS', '', 'TAO2129'],
  ['PT', 'RGR', 'SEGMA', 'Rua Direita 4, 9600-522 Ribeira Grande', 'RGR · Rua Direita 4'],
  ['ES', 'MORELL2', 'AJUNTAMENT DE EL MORELL', 'Av. de Catalunya', 'Morell2']]));

test('company forms and technical tags leave the title', () => same([
  ['IT', 'ENEL X WAY ITALIA SRL – Via Marsala, 51', 'ENEL X WAY ITALIA SRL', 'Via Marsala, 51, Roma', 'Enel X Way · Via Marsala, 51'],
  ['IT', 'ENEL X WAY ITALIA SRL – undefined undefined', 'ENEL X WAY ITALIA SRL', 'undefined undefined, Cinisi', 'Enel X Way · Cinisi'],
  ['DE', 'EWE Go GmbH', 'EWE Go GmbH', 'Weißenburger Str., 38, 85072, Eichstätt', 'EWE Go · Weißenburger Str.'],
  ['DE', '[CUBOS] [FL-PUB] Autohaus Schreiber GmbH - Karlsruhe - AC - Eichrecht - DE*DES*E1004737', 'Autohaus Schreiber GmbH', 'Im Husarenlager 12+15, 76131, Karlsruhe', 'Autohaus Schreiber · Karlsruhe - AC'],
  ['FR', 'IONITY GmbH IONITY Lauragais', 'IONITY', 'Aire de Port-Lauragais, 31290 Avignonet', 'IONITY Lauragais'],
  ['CH', 'Lidl Sant&#039; Antonio', 'Lidl Schweiz AG', 'Via Serrai 8 6592 Sant\'Antonino', 'Lidl Sant\' Antonio'],
  ['IT', 'NEOGY SRL – J. Kepler StraÃƒÅ¸e', 'NEOGY SRL', 'J. Kepler StraÃƒÅ¸e, Bolzano', 'Neogy · J. Kepler Straße']]));

test('capitals become readable, acronyms and real names stay', () => same([
  ['FR', 'PASINO GRAND - AIX-EN-PROVENCE', 'IZIVIA', '21 AVENUE DE LEUROPE 13090 AIX-EN-PROVENCE', 'Pasino Grand - Aix-en-Provence'],
  ['FR', 'SUPER U LA BATHIE', 'STATIONS-E', '1 Rue A, 73540 La Bâthie', 'Super U La Bathie'],
  ['ES', 'AYUNTAMIENTO CARDIEL DE LOS MONTES', 'EDP Charge', 'Plaza 1', 'Ayuntamiento Cardiel de los Montes'],
  ['FR', 'Electra Vélizy', 'ELECTRA', '1 Avenue', 'Electra Vélizy'],
  ['NL', 'BMW', 'Pluq', '', 'BMW']]));

test('operators: brand first, company form and country only when a name remains', () => {
  for (const [source, expected] of [
    ['CHARGEPOINT AUSTRIA GMBH | FR*CG0', 'ChargePoint'], ['BOUYGUES ENERGIES SERVICES', 'Bouygues Energies & Services'], ['LIDL FRANCE', 'Lidl'],
    ['Lidl Dienstleistung GmbH & Co. KG', 'Lidl'], ['ENDESA X WAY, S.L.', 'Endesa X Way'], ['Iberdrola | bp pulse', 'Iberdrola | bp pulse'],
    ['Otto Fricke & Co. GmbH', 'Otto Fricke & Co.'], ['L\'Arrivée Hotel & Spa GmbH', 'L\'Arrivée Hotel & Spa'], ['Stadtwerke Köln AG', 'Stadtwerke Köln'],
    ['SYNDICAT DÉPARTEMENTAL D\'ÉNERGIE DE LA HAUTE-GARONNE (SDEHG) | FR*S31', 'Syndicat Départemental d\'Énergie de la Haute-Garonne (SDEHG)'],
    ['AYUNTAMIENTO DE PADULES . .', 'Ayuntamiento de Padules'], ['BMW AG', 'BMW'], ['BEC', 'BEC'], ['char.gy', 'char.gy'], ['VISACASA - ASSISTÊNCIA E MANUTENÇÃO', 'Visacasa - Assistência e Manutenção'],
    ['Électricité de France', 'Électricité de France'], ['AUTRE', ''], ['', '']]) assert.equal(operatorDisplayName(source), expected, source);
});

test('the register wording stays available, escaped, only when the card says something else', () => {
  assert.match(registerWording(st('FR', 'Tohmo/d8f26cc4-fe55-418e-a3b0-7017e6495089', 'CHARGEPOINT AUSTRIA GMBH | FR*CG0', 'Route de Valmont, Goderville')),
    /Nom au registre : Tohmo\/d8f26cc4.*Opérateur au registre : CHARGEPOINT AUSTRIA GMBH \| FR\*CG0/u);
  assert.match(registerWording(st('ES', '<B>PLAZA MAYOR</B>', 'ZUNDER, S.L.', 'Plaza Mayor')), /&lt;B&gt;PLAZA/u);
  assert.equal(registerWording(st('NL', 'Kerkstraat 4', 'Vattenfall InCharge', 'Kerkstraat 4')), '');
});
