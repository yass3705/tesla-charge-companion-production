# Préparation Electroverse France

Cette proposition est indépendante de la PR de recette #225. Elle ne modifie ni le workflow global, ni les commandes de publication, ni les droits du dépôt. Le déclenchement push est limité à la branche de simulation. Après revue et autorisation seulement, un premier lancement manuel par le propriétaire sur main peut produire des preuves de préparation.

## Entrées et sorties

Le lecteur Data Lab est épinglé comme code. Le run fournisseur et les montants ne sont jamais des paramètres. Le workflow relit le dernier état archivé, vérifie le job, la filiation du checkpoint, l’intégrité des groupes terminés et le pointeur public. Un état sans groupe complet exploitable de cycle full est refusé. Une autre empreinte de moteur nécessite une nouvelle revue. Les trois sites réservés sont reconnus par empreinte des références station IRVE ou emplacement fournisseur.

La fenêtre de sept jours part de checkedAt par emplacement. Seuls les prix unitaires positifs plus récents peuvent remplacer un prix existant à portée et conditions identiques. La recette compare les tuiles, le détail des prises et les autres canaux sur Chrome, à 390 et 1366 px. Le contrôle hors France porte sur les compteurs dans huit villes.

Les deux modes ne transmettent que des reçus JSON. Le candidat et sa copie de repli sont temporaires. La branche produit ev-fr-simulation-only, jamais recevable en promotion. Le mode manuel produit ev-fr-preparation-not-published. Il ne crée pas de paquet Pages. Aucun autre workflow ne consomme ces reçus.

## Frontière de promotion

Aucune action de promotion dans cette PR. Une future voie protégée devra recalculer sur le dernier reçu sous verrou, vérifier à nouveau les entrées et comparer les octets reconstruits au manifeste approuvé. Elle devra conserver la vérification du propriétaire, du SHA courant, des approbations et des empreintes du workflow protégé. Le contrôle before_promotion est une condition supplémentaire, pas un mécanisme d’autorisation.

Si le pointeur, la source, la fenêtre, la filiation ou le résultat change, jeter la préparation et recommencer. Une restauration réelle exigerait le même verrou et une comparaison de la dernière base avant de restaurer les seules données concernées. Aucun retour forcé sur un ancien commit ni écrasement de REVE.
