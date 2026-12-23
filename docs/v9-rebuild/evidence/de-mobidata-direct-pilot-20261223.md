# MobiData BW — Germany read-only qualification, 23 December 2026

**Review only.** No deployment, no inventory modification, no source activation, no deletion. The test data is a narrow verified business-evidence fixture, not a production source receipt. The next step is a signed reproducible collector/importer with source scope, exact national proof and browser tests.

Official dataset: https://mobidata-bw.de/dataset/e-ladesaulen (Datenlizenz Deutschland – Namensnennung 2.0). Documented API/cadence: https://github.com/binary-butterfly/ocpdb/blob/main/docs/access_strategies.md. Source registry: https://api.mobidata-bw.de/ocpdb/api/public/v1/sources (17 entries; Wirelane and Chargecloud CC0, EnBW CC BY 4.0 with EnBW AG named, Eco-Movement CC BY 4.0 with Eco-Movement named). Preserve both dataset attribution and individual source contributor/license. No anonymization of provenance, no identifiers invented.

Pinned TCC data revision 195744b3508c16d8a9d464decdd2a9298f0d6e68. Germany snapshot all.json.gz size 8,237,347 bytes SHA256 f842cd1b68373587a10387b61a4547d965eb74d1e0c31f21802e652244f64800, 64,988 sites. Pinned BNetzA native actual run 51334497066, archive 17664120153 CRC success SHA256 00016dd506f427ec13ef45e46e2c5b6fa9d981c0632c7f03d122b9fcd11b0d0c, register.csv SHA256 99a321c3ae6014b97be267282f8d15a98333d47d9bf373b8fefd4248135ae43d, register date 8 December, checked 23 December 12:40:58 UTC.

## Bounded sample (first 100 returned locations per source)
| source | total source locations | total tariff/association objects | sampled EVSE | exact normalized national ID | strict operator/address/postcode/<=20m | complete current scoped energy candidate |
|--|--:|--:|--:|--:|--:|--:|
| Wirelane | 2305 | 36 / 36 | 200 |108|44|0|
| Chargecloud |9511|389 /389|226|55|16|0|
| EnBW |2483|2 /2|475|4|0|0|
| EcoMovement |19844|802 /802|306|63|4|0|

Only first 100 associations/tariffs per source were requested (all where total <=100); association absence in sampled results does not prove missing source tariff. 400 locations / 1,207 EVSE sampled, 230 unique national ID candidates and 64 strict site identity matches. Across four feeds locations may overlap. This is not a nationwide coverage estimate. No new source prices admitted from these samples. Further Wirelane source-scoped location pagination 1000+1000 locations then HTTP 429 on third page: stop, no further calls, no retry. Full scope not certified. A next run must respect the supplier wait instructions and use documented bounded pagination; no duplicate acquisition, no claim of complete source snapshot.

## Independent exact anchor – positive and negative

BNetzA facility 1151974, current national TCC bnetza-site:579c437054d48825f2fc in tile t_104_21 SHA db730698d920d57285545777a5558d747e14aeb80de828ebea2755ecc474cad7. Operator Wirelane GmbH; Grüner Platz 26, 38302 Wolfenbüttel; coords 52.167753,10.537871; public unrestricted; in Betrieb; BNetzA register row explicitly names AC Type2 socket 22 kW DE*WLN*EP000709 and DE*WLN*EP000710. Current live station has no direct CPO tariff or per-point nativeConnectorProfiles, aggregate 44 kW; do not use aggregate power as per-point proof.

Exact provider location 382083, source datex2_wirelane, published:true, operator Wirelane GmbH, same address/ZIP and coords 52.1677531,10.5378709; source pool 67540861, 2 sockets, 44kW aggregate, both 22kW Type2 AC. Public URL https://api.mobidata-bw.de/ocpdb/api/public/ocpi/3.0/locations/382083 . Exact EVSE UID 262938838, DE*WLN*EP000709, connector 263726914, original tariff ID 68f1f4a5971a3a0db7cbdb4a6f9d6170; tariff object https://api.mobidata-bw.de/ocpdb/api/public/ocpi/3.0/tariffs/133692 contains one ENERGY component 0.69 EUR/kWh VAT 19% included, no restrictions or other components. Explicit AD_HOC_PAYMENT association 140843, active since 2026-05-13, contains the UID. All 36 Wirelane associations read; no duplicate scope found for this anchor. Source tariff updated 2026-12-22T02:32:59Z; location and status source timestamp 2026-12-23T15:32:19Z; not current availability promise. Negative EVSE UID 262938839 DE*WLN*EP000710 same station, type and power, but no connector tariff_ids; not admitted. No extrapolation.

EnBW example tariff 135542 energy net 0.64705882 EUR plus TIME 12.10084034 EUR min_duration 1800, VAT 19%; do not map TIME onto idle. Held because complete fee semantics absent.

## Runtime review

The effective germany-national.js adapter currently has simple station-wide preferred tariff and IONITY exact station scope only. A nonmotor adapter extension on this branch accepts a separately qualified signed data row with precise national per-ID profile; it emits a direct offer restricted to EVSE ID, AC/DC kind and exact power, keeps status unchanged and preserves station-wide or existing direct tariffs. No input row means unchanged outputs. A future trusted writer must independently reconstruct every property from retained complete evidence, including point power, price units/billing, tax, full fee scope, source timestamps, source-specific attribution and all conflicting scopes. The local adapter fixture tested 709 + 710 and invalid scope cases (wrong audience, currency, price, tax, fee completeness, power/kind, site/operator, association, identity, duplicate, no per-point profile, preserved incumbent); 15 checks passed in Node 24. This is **not** browser QA or a production receipt. Real public integration remains held pending collection/qualification workflow and independent browser proof.
