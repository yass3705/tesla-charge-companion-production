# Recette du 19 décembre 2026

[Pages](https://github.com/yass3705/tesla-charge-companion-production/actions/runs/50550615037) a été testée dans Chrome sans accès fournisseur. Pays prérempli, coordonnées et rayon 5 km, batterie 20 à 80 %. Révision d83df8eafea383366da0c35a7eb159f551be1a99. Les [93 empreintes lues](https://github.com/yass3705/tesla-charge-companion-production/actions/runs/50550615037/artifacts/17335086313) correspondent au manifeste 9336cd24e5a89869c4fda3d053f6ce0045a65d9fb1448f36d3c71fe3ea667bef. Les deux grosses réponses évincées de Chrome ont été contrôlées par les empreintes calculées par le moteur lui-même.

|Ville|Stations renvoyées|Avec meilleur devis|Preuve ou limite|
|---|---:|---:|---|
|Paris|160|160|PAN du 19 intégré, catalogues Electra et Electroverse historiques|
|Londres|160|160|Source EV, Blink, Gridserve et Allego actualisés, flux ouverts partiels|
|Amsterdam|160|160|DOT-NL du 19|
|Bruxelles|160|160|NAP du 13 et EnergyVision du 19|
|Berlin|160|2|BNetzA et tarifs épinglés sans reçu récent|
|Madrid|160|160|REVE partiel, 28 753 offres, run 50538693757. Les lots 50545143405 et 50547055665 sont plus récents, sans preuve de changement de prix à propager|
|Rome|169|169|PUN du 30 août, parité avec une extraction récente non établie|
|Zurich|160|160|Dernière base conservée du 15 octobre|
|Casablanca|10|6|EVGO servi à 10 h 50 UTC, extraction du 19 à 19 h 51 UTC non reprise. Les 45 EVSE de chaque version ont isFree faux, tariffId 2, priceMAD absent. Aucun prix à déduire.|

Les devis sont toutes sources confondues. Les limites de page interdisent toute extrapolation nationale. Les 65 lignes de sources.csv distinguent références, reçus actifs, replis et sources désactivées. Depuis la racine, récupérer le commit de données puis lancer python docs/live19/verifier.py avec accès GitHub Data Lab. Les archives homonymes plus récentes nécessitent un contrôle de contenu.

jobs.csv couvre les 49 runs schedule et workflow_dispatch du workflow 425938005 du 19 jusqu’à 22 h 56 UTC, première tentative, jobs non ignorés. Sur 31 planifications, 13 échecs de préparation avant #406, 2 succès après #406 puis 16 succès à 9037c96, y compris les 16 jobs import-canonical-candidates. Les cinq erreurs de collecte à cette dernière révision concernent SICECO, Ionity, Atlante, Driveco et Zunder. Un succès du job d’import ne garantit pas la présence de chaque entrée dans Pages.

Pour reproduire les contrôles de volume, exécuter PYTHONPATH=. python docs/live19/coverage.py puis node --test tests/v9-source-volume-drift.test.cjs et les suites unittest test_uk_dynamic_coverage, test_uk_direct_source_isolation, test_zephyre_offer_handoff, test_zewatt_offer_handoff et test_v9_evgo_refresh. 8 décisions génériques et 32 tests de régression réussis. Une archive vide reste bloquée. Des comparaisons entre pages d’un même lot et son total annoncé restent nécessaires.
