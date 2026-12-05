# G7 — contrôles Firefox et libellés, 5 décembre 2026

Code exécuté : `807ddae1cdd7b6d8958fef8b8b5b45fe0a3482de`. Génération locale vérifiée :
`fcd75fcff55d9d93f43c18dea57ce76042a65172a75fc4ebf626d1a397499645`.
À partir de `20c7b900ec9d797299782db8a6be6d219502df8a8daf09e1f5647bd048afa21c`,
les 3 728 fichiers sont identiques sauf pricing-engine, session-engine et bridge,
avec manifeste réécrit et vérifié. Aucune publication, collecte ou admission.

## Firefox natif (1280 et 390 px)

- Sur le candidat exact : rayon et adresse visibles côte à côte, libellés
  accessibles, plafond 100 km inchangé, coût/km récupéré sélectionné au départ.
- Avec un catalogue synthétique isolé injecté avant le démarrage du même shell
  (aucune insertion dans le paquet) : 321 stations, rayon 5 km appliqué, 20 puis
  40 fiches, 23 offres à compléter, 20 puis 3 dans leur classement secondaire.
  Édition d'une offre de la dernière page, focus du clavier, saisies délai/taux,
  exclusion facultative des frais, groupe des estimations séparé, simulation
  conservée après pagination et invalidée après changement d’heure.
  Rapport préparé sans envoi et carte interactive. Ordre et montants vérifiés
  inchangés. Largeur de la page : 1280/390 px sans débordement.
- Contrôles de non-régression sur données réelles : Fécamp 17 stations dont
  6 tarifées, Madrid 323 dont 2, résultats identiques à la référence pour
  la recette comparée ; 22 offres REVE rejouées et les six Superchargeurs
  marocains vérifiés à chaque largeur. 11 tests Node réussis dans le runner.

## Rejeu des libellés, échantillon de neuf pays

Contrôle Node de la fonction d'affichage du bridge ci-dessus (SHA-256
`14a3b5b92d735db055569c966226501d0a67bec7cbbe97e55af0fcd6eaff9eb1`)
sur neuf fragments réels (empreintes et tailles conformes au manifeste de
la référence), avec les adaptateurs du paquet : huit fragments canoniques,
un fragment PUN Italie compact au schéma 4.
7 300 fiches, 761 libellés améliorés ou nettoyés ; aucune référence interne
nue ni nom uniquement numérique renvoyé par le contrôle, et les enregistrements
restent identiques octet pour octet après sérialisation.

| Pays | Fragment | Fiches | Libellés modifiés |
| --- | --- | ---: | ---: |
| BE | BE__nap_static__0027 | 381 | 0 |
| CH | CH__swiss_integration__0003 | 1 498 | 172 |
| DE | DE__bnetza_afir_archive__0116 | 205 | 4 |
| ES | ES__reve_static__0130 | 13 | 5 |
| FR | FR__irve_static__0325 | 197 | 12 |
| GB | GB__gridserve_pcpr_direct__0000 | 1 | 0 |
| IT | italy-static/tile_45_9 | 4 060 | 68 |
| MA | MA__evgo__0005 | 1 | 0 |
| NL | NL__dotnl_static__0054 | 944 | 500 |

Exemples : `FECAMP` → `Carrefour Fecamp`, nom public attesté à la même adresse
et distinct de Carrefour Market ; `61949051030030` → `ENDESA X WAY, S.L. · Av. Europa`.
`Marjane Mohammedia` et le nom de l’aire de Cornwall sont conservés.
Ce contrôle ne garantit pas la qualité de chaque nom dans tout le catalogue ;
la reconnaissance d'un libellé réduit à la commune à partir du format postal
est limitée au cas FR. Aucune réécriture des sources, jointures, identités,
statuts ou prix et aucune recherche d’enseigne déduite des seules coordonnées.

## Recette ordinaire sur le même paquet — PASS G7

Firefox a exécuté 11 recherches sur la génération ci-dessus, couvrant les
neuf pays, sans erreur de source dans cet échantillon. Tous les contrôles
précédents à 1280 et 390 px ont repassé. Les fiches gardent les trois canaux,
y compris quand un prix n’est pas calculable. Les 17 résultats de Fécamp
incluent la fiche de la rue Charles Leborgne avec `Carrefour Fecamp`, au même
identifiant que la carte. À Paris, le choix de deux opérateurs ne renvoie
pas un autre réseau, le filtre minimum 50 kW réduit la liste à 28 stations,
et le filtre Tesla seul au Chesnay renvoie une station Tesla.

| Recherche | Rayon | Stations | Avec total calculé | Temps jusqu’aux résultats |
| --- | ---: | ---: | ---: | ---: |
| Fécamp | 5 km | 17 | 6 | 1,20 s |
| Paris | 5 km | 604 | 438 | 7,69 s |
| Le Chesnay | 3 km | 28 | 8 | 0,87 s |
| Bruxelles | 5 km | 955 | 119 | 3,47 s |
| Zürich | 5 km | 188 | 28 | 2,51 s |
| Berlin | 5 km | 813 | 2 | 2,35 s |
| Madrid | 5 km | 323 | 2 | 1,86 s |
| Cornwall Services | 5 km | 1 | 1 | 0,18 s |
| Milan | 5 km | 6 | 6 | 0,17 s |
| Rabat | 10 km | 2 | 1 | 0,15 s |
| Amsterdam | 5 km | 1 369 | 308 | 4,45 s |

Ordres de grandeur mesurés dans le même Firefox Linux local, sans garantie
de latence réseau et sans extrapolation au scénario de charge à 100 km.
La référence relue à Paris à 5 km donne 8,37 s pour les mêmes 604 stations
dont 438 tarifées. Ces compteurs ne signifient ni tarif en temps réel,
ni couverture de tous les opérateurs.

**G7 validée sur cette génération isolée.** Le site public et le brouillon
distant précédent restent inchangés. G8 doit encore vérifier la chaîne
technique et le brouillon distant correspondant ; G9 exige la recette
explicite de l’utilisateur. Retour arrière du candidat local : reprendre
le paquet de référence immuable, dont les octets et le manifeste sont
inchangés.
