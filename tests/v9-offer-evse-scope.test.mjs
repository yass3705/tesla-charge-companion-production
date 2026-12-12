import assert from 'node:assert/strict';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { dedupeOffers } = require('../runtime-owned/assets/v9/offer-engine.js');
const tariff = {
  provider: 'Telpark',
  kind: 'direct',
  countries: ['ES'],
  currency: 'EUR',
  pricing: { type: 'rules', rules: [{ scope: 'allDay', pricePerKwh: 0.39 }] }
};
const first = { ...tariff, id: 'one', evseIds: ['ES*EPK*ESER0001*1'] };
const second = { ...tariff, id: 'two', evseIds: ['ES*EPK*ESER0002*1'] };
assert.deepEqual(
  dedupeOffers([first, second], { countryCode: 'ES' }).map(offer => offer.id).sort(),
  ['one', 'two']
);
assert.equal(dedupeOffers([first, { ...first, id: 'duplicate' }], { countryCode: 'ES' }).length, 1);
assert.equal(dedupeOffers([first, { ...first, validThrough: '2027-01-01' }], { countryCode: 'ES' }).length, 2);
assert.equal(dedupeOffers([
  { ...first, connectorIds: ['type-2'] },
  { ...first, connectorIds: ['domestic'] }
], { countryCode: 'ES' }).length, 2);
