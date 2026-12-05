# G7 — Classement séparé des offres à compléter

Qualification locale, candidat de reconstruction uniquement. Aucun tarif admis,
aucun déploiement, aucun changement de la carte ou du classement vérifié.

- Pendant les mêmes lots spatiaux que le classement vérifié, conserver une
  synthèse pour chaque offre à base calculable dont le supplément après charge
  reste à confirmer. Ce n'est pas un calcul sur les seules fiches affichées.
  Les identifiants station, EVSE, prise, offre et canal sont tous nécessaires.
  Une ambiguïté qui atteint la base, un EVSE non identifié ou un conflit de
  contexte ne donnent pas de rang secondaire.
- Les bases seules et les estimations éditées sont triées et paginées séparément
  (20 par section), par devise. L’éditeur d’une offre fonctionne indépendamment
  de la page des fiches ; la saisie est conservée en mémoire pour le résultat
  exact et ne change ni les tarifs officiels, ni leur ordre, ni la carte.
  Un changement des paramètres de calcul invalide ce contexte.
- Le mode de synthèse par lot ne calcule la décomposition qu’en cas de total
  incomplet. Les fiches détaillées continuent à permettre les simulations
  des frais connus, séparément de leur total vérifié.

L’oracle Node `tests/v9-global-post-charge-scenarios.test.mjs` place des offres
à compléter sur la dernière des trois pages de 321 stations, teste le retrait
d’une base ambiguë, l’isolation de deux canaux sur la même prise, la comparaison
des classements, la persistance entre pages/tris et la réinitialisation dès
changement d’horaire. Les tests de qualification locale du bridge et du
moteur ne valent pas recette Firefox. Reste notamment la navigation du panneau
et de la carte, l’édition des deux formes, le rapport, l’accessibilité et le
rayon sur le candidat agrégé à 1280 et 390 px, ainsi que l'échantillon multi-pays
et la non-régression des usages courants.

Retour arrière de ce lot non déployé : revenir aux fichiers du parent
`f6c7e7a816276dae4bb49bc40b78cb8965df0819` sur la branche de qualification ;
ne pas modifier les références du site public.
