# Real-byte review proof: Wirelane 24 December

Actual replay of the retained source archive against signed public revision 9b8c92fdf8bc6fd6b770c48e00514e11ee5d0148 and national artifact 17664120153 (run 51334497066, CRC verified; exact ZIP/CSV SHA and source receipt binding). Current public manifest digest, all.json.gz and tile digest match; unique physical national IDs across current German data and exact agreement of both source/native profiles. No current incumbent direct CPO tariff. The 710 negative control remains unpriced despite the same site, type, and power.

Reproduce with:
```
python3 scripts/v9/de_mobidata_scoped_review.py <raw-archive-dir> <native-zip> <public-revision-dir> 9b8c92fdf8bc6fd6b770c48e00514e11ee5d0148 d5186341cacebd8791f0fce50eddb09f525a154064f1a93bbd378edeaae2bcac 00016dd506f427ec13ef45e46e2c5b6fa9d981c0632c7f03d122b9fcd11b0d0c 99a321c3ae6014b97be267282f8d15a98333d47d9bf373b8fefd4248135ae43d 51334497066 > review.json
node tests/v9/de-mobidata-scoped-real.test.cjs review.json <public-revision-dir>/data-manifest.json <public-revision-dir>/snapshot-inputs/DE/tiles/t_104_21.json.gz
```
Python wrapper on actual bytes: PASS, one exact candidate, two profiles; 38 association / 38 tariff rows, exact retrieval timestamp on the tariff record. Node adapter exercised directly with actual site + generated review result: PASS, one EVSE-qualified offer, both AC22 profiles, original site unchanged, invalid/duplicated associations held. Raw GitHub blobs read back and bitwise text-equivalent to the retained files. No provider requests occur in either replay. No national coverage estimate or production data mutation. Native trusted acquisition receipt admission and browser QA still remain.
