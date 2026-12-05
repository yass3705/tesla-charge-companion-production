# G6 — Firefox et filiation italienne, 5 décembre 2026

## Recette isolée du correctif combiné

Le moteur public de qualification est épinglé à `ded0f959508eb8f828e8cd9c91a01836c27decc8`, SHA-256 `e5adb13ff6d12b8e3febab070d388f3271cbb6ee1a83dc9c4a8e580fac59c4bb`. La recette Linux a restauré le brouillon signé `20c7b900…`, vérifié son manifeste puis construit `23f85bf2cc045e39fffbe1feec282f02b0772560db2a4095ccba2841b5d3d2c6` en modifiant seulement le moteur parmi 3 728 ressources signées. Aucun déploiement.

- Firefox 1280 et 390 px : 22 offres REVE historiques ; 10 refus de contexte manquant, 40 états explicites inchangés sur les 20 offres hors Powy, deux conflits Powy de jour sans montant mais contrôles de nuit à 8,40 EUR, deux Pavapark à 9 EUR pour 20 kWh de jour comme à travers minuit. Classements Fécamp (17/6) et Madrid (323/2) identiques dans les deux formats.
- Six Superchargeurs marocains effectivement calculés et affichés sur les deux formats : 240 segments chacun, 76,629483 MAD pour cinq stations et 82,629483 MAD pour Casablanca (+6 de connexion). Scénario du navigateur distinct du rejeu Node 30→80 %. Ni débordement à 390 px, ni 0 MAD/kWh trompeur, ni erreur de source.
- [Sorties de la recette](g6-firefox-combined-results-20261205.json). Ces sorties documentent ce candidat isolé, pas l’ensemble de G6 ou une qualification G8.

## Italie, lignes historiques #142

[Rapport nominal](g6-italy-static-lineage-20261205.json) : les 20 lignes historiques (18 EVSE distinctes, neuf stations) conservent leurs identités exactes dans le PUN signé, national compact `8cbeeb5d…` de 29 696 stations et adaptateur servi `83d1a05a…`. Le rejeu du normaliseur sur leurs EVSE ne trouve aucune offre statique exacte. L’index préparé signé `79986f7a…` ne contient que deux sources de tarifs IT (Atlante et Ionity) : les 124 fragments emballés ont tous été vérifiés en SHA, taille et longueur décompressée. Aucun des 18 identifiants de borne ni des 20 identifiants d’offre historiques n’y apparaît. Le chemin historique `runtime/data/v9/italy-offers.json` n’est pas publié dans ce manifeste, malgré la déclaration de la famille dans le registre.

**Disposition :** station et EVSE présentes, montant non réadmis sur ces offres historiques. Il n’y a pas de preuve d’un nouveau prix ni preuve que ces opérateurs seraient sans tarif ailleurs. Les 16 cas de frais après charge inconnus et quatre cas A2A archivés sous `missing_tariff_time_zone` restent des contrats de mécanisme à vérifier séparément ; cette filiation ne résout pas la priorité/franchise et ne compte pas comme un rejeu du tarif ancien. Pas de nouvelle collecte, de modification d’entrée, de publication ou de clôture G6.
