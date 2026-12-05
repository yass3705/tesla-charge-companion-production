# G6 — mêmes protections tarifaires pour les différents parcours de calcul

Qualification isolée ; parent `e57250bdd09e85254f6ffb86ae94d509a75e5c0e`. Aucune admission, collecte, modification du brouillon hébergé ou publication. G6 reste ouvert.

## Constats et correctifs

- Le calcul qui verrouille la grille au début d’une session appliquait le prix d’énergie, mais omettait les frais conditionnels et après-charge au niveau de l’offre. Il passe désormais par le moteur tarifaire complet, en conservant la grille de début de session. Oracle synthétique indépendant : 9 kWh × 0,40 + 1 de frais conditionnels + (10 min − 5 min de franchise) × 0,50 = 7,10 GBP, contre 3,60 auparavant.
- Le calcul suivant la courbe au franchissement d’une fenêtre pouvait ignorer un plafond non qualifié ou une réserve tarifaire explicite. Ce parcours ne peut plus réintroduire un montant refusé par le moteur complet. La répartition énergétique vérifiée reste inchangée sur le cas positif : 3 kWh × 0,40 + 6 × 0,20 = 2,40 GBP.
- Une franchise mal formée (faux booléen, tableau, espaces) est maintenant distinguée d’un vrai zéro ou d’une chaîne numérique décimale. Lorsque seul le supplément est ambigu, la simulation conserve la base attestée et ne préremplit pas une franchise inventée. Une offre verrouillée qui comporte un indicateur explicite de frais après-charge inconnus ne produit un prix que si l’absence de stationnement après charge est renseignée ; le chemin ordinaire ne gagne aucune nouvelle admission pour cet indicateur.

## Vérification

38 tests Node passés (31 fichiers, dont 5 nouveaux cas) : DST, OCPI, après-seuil, congestion, abonnement, classement, fenêtre REVE, A2A, 64 comparaisons Midhope à entrées historiques identiques. Oracle de session complète sur copie locale des modules superposés (pas sur un site ni un paquet signé) : composantes, canaux, sélection d’abonnements et FX, PASS.

Comparaison avant/après des offres du [runtime italien archivé](https://github.com/yass3705/tesla-charge-companion-data-lab/blob/b43d028d33320d386a73871e70dc8b19076d42bc/data/italy/validated_runtime/bundle.json), SHA-256 décompressé `a61fc2fb67901c1387a8af4d8e63e54a949a527f190448b5d88d07ff3caa26b8`. Deux scénarios diagnostiques : 20 kWh, 45 min de charge sans stationnement (12:00Z) ou avec 15 min de stationnement (20:50Z), 15/10/2026, Europe/Rome. Comparaison des sorties du moteur/verrouillage, pas des offres ou prix réellement servis ni des filtres d’admission :

| Canal | Offres | Évaluations | Identiques | Différences |
| --- | ---: | ---: | ---: | --- |
| Direct | 54 383 | 108 766 | 104 895 | 3 871 motifs de refus précisés, aucun montant modifié |
| Abonnements | 53 134 | 106 268 | 104 590 | 1 678 montants diagnostiques avec stationnement deviennent refus |
| eMSP | 1 678 | 3 356 | 1 678 | 1 678 montants diagnostiques avec stationnement deviennent refus |

Les 3 356 montants diagnostiques écartés proviennent d’Enel On Your Way et portent explicitement l’indicateur de frais inconnus. Le classement appliquait déjà une garde pour un temps après charge positif ; ce contrôle montre surtout la mise en cohérence des points d’entrée du moteur. Zéro nouveau montant dans les 218 390 comparaisons ; zéro changement avec départ en fin de charge.

Le script historique Data Lab `scripts/seed_italy_v9_runtime.py` conserve les octets d’un bundle préexistant ; il n’explique pas la sérialisation des franchises A2A. Les quatre lignes A2A historiques restent non admises : le tarif opérateur général n’établit pas à lui seul la filiation de leur taux ni la cause du zéro sérialisé. Aucun changement de source ou de grille n’est déduit de cette archive.

SHA-256 : moteur tarifaire `12b75a781754c7493345d711f6f4bf982e71cecd3e9ed4b4c17edb07f138f557`, moteur de session `1da8cbc8244db5e6bb9c7590603e4db196cda367dd79eb81590e24470a365aab`. Prochaine preuve : paquet complet sur navigateur Firefox, avec oracles et refus REVE mis à jour. Pour revenir en arrière en qualification, reprendre le parent épinglé, sans action sur un site.
