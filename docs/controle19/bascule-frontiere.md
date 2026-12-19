# Bascule transfrontalière • procédure proposée, non exécutée

## Décision et limites

Attendre l’accord explicite de mise en ligne. Ne pas publier border.tar directement. Les deux noms publics (Pages et current.json) ne changent pas atomiquement. Le pont refuse toute empreinte moteur incompatible et se replie sur les fichiers du shell. Vérifier ce repli sur les deux versions avant toute intervention. L'ancien shell peut embarquer des données antérieures aux derniers deltas. Préparer une copie de retour de l'ancien moteur avec les mêmes données que le nouveau. Ne jamais vider ou désactiver le contrôle d’empreinte.

Points d’ancrage vérifiés le 19 décembre 2026

- Pages 8677532441, préparation 50409687671, moteur fa78c1ce5b1c38a460d00cfaf352d82161b46f42386c8c911346944c180d6cf6.
- Branche v9-public-data à 81c47255000ec7006da233e3153a8f64f2859377, sélection c08dc4666e82df99f9617259cffb79525e13e153. Manifeste bb9b4d38d93b1460b3a0c4501955f296dcd0e0b5243e26deb658f3b83f9d0ef2. REVE 50375589833 / 17261892852.
- [Paquet de recette](https://github.com/yass3705/tesla-charge-companion-production/actions/runs/50461484653), moteur 7f1fa132080780638339e59f7e64da9210e4d99274f1fa617a1ec86550988602. Même contenu pour 2 185 fichiers de données. EVGO 17/43. Contrôle global 50461012084 toujours distinct et non satisfait. Aucune dérogation aux contrôles requis.

## Avant autorisation technique

1. Prévoir dans la voie protégée existante une préparation isolée sur main, revue et testée sans publication. Le run de branche ne satisfait pas les conditions de deploy-exact-reve-ui-handoff.yml. Ne pas lui passer le run de recette. Il faut un déclenchement manuel de deploy-v9-global-mac-preview.yml sur main, première tentative, même SHA que le futur déploiement, avec préparation seule, sans rafraîchissement ni publication. L’assemblage doit reprendre le shell vérifié, les deux JS revus et toutes les données sélectionnées. Ne pas demander une reconstruction globale qui importerait EVGO. Vérifier tous les déclencheurs avant fusion. Si cette voie isolée n’est pas disponible ou si un contrôle obligatoire échoue, arrêt.
2. Attribuer au shell une identité de préparation neuve au format AAAA-MM-JJ-r<run>. Ne pas recopier le snapshotId de l'ancien shell. Préserver les dates et reçus des données. Contrôler que la résolution du SHA par le renouvellement global reconnaît le couple préparation et déploiement protégé. Elle exige le titre Guarded Pages handoff from <run>, le même SHA, une seule exécution réussie correspondante et l’étape Verify live shell bytes and engine. Répéter aussi le chemin de retour avec une préparation identifiable. Tester ces conditions hors publication avant de changer Pages.
3. Vérifier la dernière version Pages, les SHA main, les files de publication et les éventuels travaux REVE. Relire le tip par Git et current.json via le chemin public. Vérifier la révision immuable, le SHA-256 du manifeste, les fichiers, le registre, les cours, les reçus, la génération REVE et les offres déjà conservées. Si le tip, le déploiement ou les octets changent, abandonner le paquet et reconstruire depuis la nouvelle sélection. Ne jamais remplacer un delta récent par la copie de recette.
4. Recalculer le manifeste du site après les changements d’identité de préparation. Vérifier le paquet extrait et les SHA de chaque fichier. Préparer séparément le manifeste de données avec la seule empreinte engine remplacée, en conservant snapshotId de données, files et reveOverlay. Vérifier les deux sens avec scripts/check_border_binding.py et comparer réellement les manifestes. Ce script simule une transition en mémoire, il n’écrit rien. Tester quatre couples sur une copie isolée : ancien/ancien et nouveau/nouveau doivent charger la révision distante, nouveau/ancien et ancien/nouveau doivent charger le repli local cohérent. Tester aussi un pointeur périmé, un manifeste corrompu, un renouvellement global et un delta REVE en simulation. Ne jamais présenter un repli local réussi comme la preuve d’une lecture distante.
5. Refaire les 30 parcours sur le paquet final et la copie de retour, avec vérification spécifique des 52 offres Leclerc, des zéros M2108, du Maroc et des trois frontières. Conserver les ZIP et reçus vérifiés hors du seul délai d’expiration Actions selon la voie privée autorisée. Une restauration non testée bloque le départ.

## Ordre futur sous protection

1. Réserver la voie Pages v9-global-pages-publish puis v9-public-data-publication, sans annulation. Une concurrence GitHub peut remplacer un job en attente même sans annulation des jobs actifs. Ne pas entrer en concurrence avec une publication en attente. Ne toucher ni aux planifications ni aux collectes. Refaire les contrôles du tip sous verrou. Les deux workflows actuels ne partagent pas automatiquement un verrou continu entre deux runs. Prévoir une orchestration revue pour la liaison des métadonnées ou une nouvelle vérification stricte sous verrou lors de la seconde étape. Ne pas réemployer le script de modification de données France.
2. Basculer Pages en premier avec le paquet exact et son repli à jour. Garder l’ancien pointeur tant que config, bridge.js, data-engine.js, registre et témoins ne sont pas vérifiés sur Pages avec et sans cache. En cas de doute sur le CDN ou le repli, ne pas déplacer le pointeur.
3. Relire le tip et le moteur servi. Sous verrou, si inchangés, préparer un commit de manifeste uniquement, puis un commit current.json désignant ce premier commit et son SHA-256. Vérifier la liste des chemins et pousser les deux en une avance rapide conditionnée au tip lu, sans forcer. Toute divergence interdit ce push. Repartir du dernier état, y compris un éventuel delta REVE. Ne pas déclarer le succès sur un simple job vert qui aurait ignoré une incompatibilité.
4. Vérifier depuis Pages en contexte neuf et déjà ouvert que le nouveau moteur lit la révision immuable, avec réponses réseau et empreintes du registre, des profils, de FR, ES et MA. Vérifier la tarification, les listes, cartes, devises et parcours PC/mobile. Contrôler au prochain cycle normal la résolution du SHA actif, la publication effective ou le motif de non-changement et la génération REVE. Un échec de source ne doit pas provoquer une restauration globale de données plus anciennes. Consigner les reçus sans valider G9.

## Retour arrière

Avant déplacement du pointeur, restaurer le shell précédent qualifié avec son repli à jour. Après déplacement, préparer le moteur précédent sur la dernière révision valide, y compris tous les deltas intervenus depuis la bascule. Refaire le contrôle inverse et la même séquence Pages puis liaison conditionnelle, sans reset de la branche ni restauration aveugle de current.json. Si le moteur précédent ne comprend plus le nouveau format, bloquer le retour automatique et garder la dernière paire compatible. Vérifier le site et la prochaine actualisation comme à l’aller.

## Preuves acquises en recette, sans publication

[Quatre villes](https://github.com/yass3705/tesla-charge-companion-production/actions/runs/50461899840) et [trajet ciblé](https://github.com/yass3705/tesla-charge-companion-production/actions/runs/50462046079), voir routes-reelles.json. Chrome sur localhost, archive 17298912408 contrôlée par SHA-256. Un inventaire préalable avec coordonnées et pays connus, sans accès externe, sélectionne une destination de TCC. Le test utilise ensuite le géocodeur normal resolveOrigin, son cache de recherche, une session sans pays préchargé et Simuler. Les réponses /search, /reverse et /route sont réelles, toutes HTTP 200. Le navigateur n’autorise qu’une requête OSRM par simulation. La distance et la durée osrm-public ont été retrouvées dans les résultats du moteur pour la station choisie. Les autres trajets sont bloqués dans le test. Ces mesures ne certifient pas le débit, le classement avec toutes les routes, les services externes depuis Pages ni les tuiles cartographiques.

| Départ et destination | km routés | minutes |
|---|---:|---:|
| Irun → FRPKGP64260001, près du centre d’Hendaye | 2,9081 | 5,555 |
| Irun → FRENTP4966704675304598363 | 13,2365 | 13,9733 |
| Hendaye → station espagnole près du centre d’Irun | 4,3559 | 7,265 |
| Genève → FR0NXPOOLKQ44E | 9,206 | 16,0833 |
| Paris → FR505E1234813927 | 4,3828 | 12,0983 |

Le rayon géographique de 10 km ne plafonne pas la distance routière. Ces cinq résultats sont distincts de la comparaison contrôlée des 30 parcours sans réseau. Le pointeur et Pages ont été revérifiés après les essais. La vérification locale du changement de métadonnées a accepté les deux sens sur 2 185 fichiers et refusé cinq variantes, dont un tip divergent. Elle ne vaut ni essai du déploiement ni preuve de renouvellement futur.
