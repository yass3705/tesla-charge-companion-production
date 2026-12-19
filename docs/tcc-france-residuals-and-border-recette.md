# Recettes TCC France et transfrontalière

## France, diagnostic sans écriture
L'audit sépare identification et admission d'un tarif. Il n'écrit ni données d'exécution ni offres.
Utiliser les sources déjà autorisées et vérifier les empreintes des fichiers avant l'exécution :
`python scripts/audit_electra_france_residuals.py archive.zip all.json.gz`.
Rejeu de l'archive Electra du 14 décembre : 1 209 candidats, dont les deux prises 22 kW du Bump Leroy Merlin Bois-d'Arcy. Ni la proximité seule ni une grille unique ne constituent une preuve suffisante : vérifier site, opérateur, prise, puissance et portée de la grille avant comparaison à l'existant. Distinguer une source inaccessible d'un tarif réellement absent.

## Frontière, avant tout changement du moteur
- Irun puis Hendaye, rayon 10 km : mêmes règles de distance, bornes françaises et espagnoles sur carte et liste, sans doublons.
- Une offre ESP ne doit jamais s'appliquer à une borne FR, même après conversion de devise. Conserver fuseau et droits d'abonnement de la station.
- Tester AC/DC, réseaux, tri coût/km, pagination continue et origine intérieure. Ajouter une autre frontière avec devises différentes si les deux pays sont couverts.
- Aucun de ces parcours ne vaut autorisation de déploiement.
