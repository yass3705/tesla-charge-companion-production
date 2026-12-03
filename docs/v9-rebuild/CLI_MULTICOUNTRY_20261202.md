# Réception Production des candidats multi-pays

Le [reçu Data Lab de clôture](https://github.com/yass3705/tesla-charge-companion-data-lab/blob/87408b5654a8260eb194d4d7e4234491c4daf429/docs/v9-rebuild/evidence/renewal-20261128/g2-multicountry-closeout-46834095319.json) fixe les 17 enveloppes opérateur, les trois agrégats, les 319 fichiers d’état et le ZIP 15582011867. Production vérifie les empreintes et importe les générations dans un espace immuable isolé. Le ZIP 15539678026 du run de qualification démontre 17 contrats canoniques, dont sept identiques octet pour octet au dernier bundle servi. Les autres restent candidats indépendants. L’[inventaire de réception](evidence/cli-multicountry-intake-20261202.json) donne la disposition par route, les générations et les empreintes.

Le run planifié [46829381231](https://github.com/yass3705/tesla-charge-companion-data-lab/actions/runs/46829381231) a réellement exécuté la préparation, la dérivation et l’import canonique isolé. Le récepteur Production a récupéré les deux sorties exactes de la même tentative, vérifié l’état intermédiaire et réimporté les fichiers suisses et DRIVECO. Ces deux fichiers diffèrent du runtime de référence. Le récepteur ne possède aucune action de publication et conserve le dernier snapshot servi. Le branchement de l’admission automatique du snapshot en aval reste ouvert.

## Dispositions par opérateur

| Famille | Admission du lot et suite |
| --- | --- |
| Allego | Fragments Direct FR et GB vérifiés et regroupés. Les candidats Italie et GB modifiés ne remplacent pas les contrats existants. |
| Atlante | Le même fichier FR/IT reproduit exactement pays, opérateurs, stations, EVSE, prises et offres avec le normaliseur existant. Les fragments examinés sont servis dans un seul fichier. |
| AVIA | Inventaire FR indépendamment du CH et sans tarif. Les 591 EVSE exacts sont présents dans Swiss bundle et absents de la base suisse servie ainsi que de la nouvelle Swiss integration. Le rattachement exige un référentiel national compatible et un rejeu des dépendances. |
| Electra | Direct NL regroupé. Le canal eMSP FR et ses règles exactes restent inchangés. Les composants directs supplémentaires restent en qualification. |
| Fastned | Direct CH qualifié regroupé. Les autres périmètres et projections restent à comparer au contrat par EVSE. |
| Indigo | Règles FR/BE importées. Leur présence ne prouve pas l’éligibilité ou le tarif d’une prise. |
| IONITY | Direct DE, FR, GB et IT regroupés. Les quatre routes historiques automatisées sont conservées. |
| Lidl | Enveloppe multi-pays importée. Les traces LU restent hors des neuf pays servis. Les références UK et les restrictions d’offre restent distinctes. |
| Plenitude | L’archive qualifiée reste prioritaire sur les sources suisses plus étroites. Les frais non résolus restent incalculables. |
| Powerdot | Fragments FR et BE regroupés avec leurs portées distinctes. Buc conserve sa station IRVE. |
| Qwello | Les règles FR et la référence GB restent distinctes. Le tarif initial territorial n’établit aucun tarif actuel par station. |
| Road | Overlay FR et tarifs BE conservés comme candidats. Aucun élargissement sans contrôle de l’EVSE et des composantes. |
| Shell | Cinq échantillons FR autorisés, énergie seule, frais inconnus. Le lien individuel avec les PDC du catalogue servi reste à prouver. Aucune extrapolation. |
| TotalEnergies | Règles FR locales, overlay NL et inventaire GB importés dans des périmètres distincts. Aucune équivalence automatique entre concessions, Charge+ et stations-service. |
| Ubitricity | Direct GB dernier état qualifié regroupé. L’overlay NL renouvelé et les références FR restent des candidats distincts. |
| Wenea | Règles ES et archive GB/ES conservées par provenance. Pas de propagation d’un profil public à des PDC non qualifiés. |
| Zunder | Règles ES et FR distinctes. Un profil de réseau ne suffit pas à attribuer un prix à un PDC. |

## Agrégats

France canonical est un rapport de sources. Le catalogue national maître reste IRVE et sa projection Electroverse conserve sa génération. Swiss bundle et Swiss integration ont des périmètres et dates différents. Swiss bundle contient notamment les 591 identifiants AVIA acceptés, mais son remplacement global de la base comparée supprimerait les garanties des jointures suisses actuelles. Les trois objets restent versionnés comme candidats avec leur provenance.

## Reprise

Commande de réception à partir d’un run planifié éligible, depuis la branche de reconstruction Production.

```bash
python3 scripts/receive_v9_scheduled_handoff.py 46829381231 --baseline "$BUNDLE_VALIDE" --output "$STOCKAGE_ISOLE"
```

Le rejeu du même couple d’artefacts compare la génération immuable existante. Une empreinte incorrecte, un jeu incomplet ou des fichiers d’une autre provenance interrompt la réception. Le prochain changement d’admission doit valider séparément les routes modifiées, les dépendances nationales et les journaux de rapprochement contre la génération servie. Il peut ensuite préparer un nouveau snapshot isolé et exécuter la recette locale puis distante sans affecter le site public.

## Candidat de recette G9

- [Ouvrir TCC V9](https://6b107cee072211478eaa4963--tcc-v9-preproduction-20261028.netlify.app).
- [Revenir au brouillon précédent](https://6b0b41cdf81a60260b637754--tcc-v9-preproduction-20261028.netlify.app). Cette URL immuable reste accessible. Paquet précédent et nouveau paquet conservés hors Git.
- Snapshot `786f1e314b99e213f30460d2fc9e8036e57f7b67692aa7f8b34f43aada7df509`. Bundle canonique inchangé `ffb03ad1946c4d543e84ffd37d8d039f059795c8b2a26e86881a233d7f02c321`, 41 sources et 3 338 fragments logiques. La comparaison directe du brouillon précédent, du paquet local et du nouveau Netlify, tous rejoués dans la même session de recette, confirme les mêmes signatures de classement et les mêmes comptes d’offres sur onze recherches. Les signatures historiques du 28 novembre ne sont pas toutes reproductibles sur le brouillon précédent rejoué le 2 décembre. La parité du nouveau paquet a donc été contrôlée avec l’ancien paquet rejoué dans les mêmes conditions.
- Firefox vérifie les neuf pays, les 24 parcours tarifaires, la recherche, la carte, les trois canaux, le détail des prises, les filtres, la simulation, les libellés accessibles, le catalogue Tesla autonome et la pagination de 20 puis 20. Cas ciblés Ajaccio/Béthune, Electric 55, WAAT et exclusions suisses. HTTPS, noindex, manifestes, sept fichiers opérateur et journaux réutilisés par empreinte vérifiés. [Reçu du candidat](evidence/cli-multicountry-preview-20261202.json).
- Pour la recette visuelle, rechercher Buc, ouvrir les prises de la fiche Intermarché et vérifier l’absence de doublon. Rechercher ensuite Le Chesnay ou Milan pour Tesla, puis Ajaccio ou Béthune pour les canaux eMSP. Changer les paramètres de recharge, essayer un filtre et afficher la page suivante. Le bouton de signalement de l’application reste accessible. La validation de ce brouillon revient à l’utilisateur.

Le run planifié [46934897964](https://github.com/yass3705/tesla-charge-companion-data-lab/actions/runs/46934897964), plus récent que le run de référence, a aussi été reçu. Pour DRIVECO, seules la date source et son empreinte changent. Le contenu canonique des 1 601 offres est identique et aucune composante incomplète ne devient classable. En Suisse, six offres de même identité ont changé de contenu, 637 offres du dernier état n’ont pas d’équivalent et 195 n’y figuraient pas. Le changement de référentiel et l’impact sur les dépendances doivent être réconciliés avant admission. Ces nombres exposent les différences effectivement constatées, sans seuil de validation.

| Porte | État au 2 décembre |
| --- | --- |
| G0–G1 | Acquis sur les preuves historiques, inchangés. Aucun changement de main, des acquisitions ou du site public dans ce lot. |
| G2 | 135 transferts traités selon les dispositions Data Lab. La validation stricte exhaustive du renouvellement reste ouverte. |
| G3 | Réception intègre des 17 enveloppes et trois agrégats. 41 sources servies sans changement canonique. Les générations nationales modifiées requièrent une qualification supplémentaire. |
| G4 | Canal planifié réel jusqu’à l’import isolé. Récepteur Production attesté sur deux runs, rejeu identique et artefacts invalides rejetés. Admission automatique en aval jusqu’au snapshot non démontrée. |
| G5 | Parité des identités et des journaux de rapprochement signés sur ce candidat. Les nouveaux périmètres sans correspondance qualifiée restent isolés. |
| G6 | Oracles existants rejoués sur ce paquet, dont 64 Midhope. La parité exacte des 721 sorties historiques reste non reproductible faute d’entrées complètes. Aucune promotion de la simulation G5 v6. |
| G7 | Recette navigateur du candidat réussie sur les neuf pays. La charge extrême à 100 km reste au backlog décidé le 28 novembre. |
| G8 | Recette distante de ce candidat, preuves d’intégrité et rollback. La conformité globale reste ouverte pour la chaîne d’admission et la qualification des générations modifiées. |
| G9 | En attente de la recette visuelle de l’utilisateur. |

## Génération planifiée du 2 décembre admise en construction privée

Le run 46934897964 alimente le bundle `c9b88153ddc8023e9f0a7a2dc80e0ede2430d9d90f7f45d474fda4e2a60f3e1a`. L’admission reprend la génération DRIVECO vérifiée et le catalogue suisse public. La provenance du catalogue distingue sa construction de la collecte de chacun des fichiers tarifaires. Les 591 entrées AVIA écartées du catalogue public ont toutes le statut « Restricted access ». Les anciens tarifs suisses retirés ont tous perdu leur EVSE dans le nouveau catalogue national public. Le rattachement des trois sources suisses dépendantes a conservé l’identité de chaque prise.

Pour Atlante et IONITY, les lecteurs reconstruisent les six routes nationales en mémoire à partir des deux seuls fichiers opérateur de cette génération. Le contrôle par identifiant retrouve la parité complète Atlante. Les quatre sources IONITY portent les dates du 1er décembre. Toutes les offres des EVSE conservés passent la comparaison avec le dernier état valide. Les sources sans évolution conservent leurs objets. Le reçu distingue les données de l’ancienne préproduction des résultats de la construction locale. [Reçu d’admission](evidence/scheduled-runtime-admission-20261202.json).

Le point d’entrée Production `scripts/prepare_v9_scheduled_preview.py` accepte le numéro d’un run, le bundle et le site précédemment vérifiés, et un stockage privé. Son exécution prépare un snapshot isolé. Le déclenchement récurrent et le service distant d’une nouvelle génération nécessitent des preuves séparées.

Le rapprochement de l’acquisition britannique Ubitricity avec l’enveloppe consolidée a retrouvé les deux fichiers de même génération dans l’artefact 15534625948. Les données compilées sont identiques au composant opérateur. Le compilateur historique rejoue hors ligne les tarifs du fichier OCPI brut et vérifie leur portée sur chaque prise. Sur les entrées du 1er décembre, 11 748 offres prouvées arrivent au moteur avec les paramètres tarifaires du compilateur et un calcul complet en GBP pour la session de contrôle. Les 2 519 autres offres restent hors de ce calcul. Le job producteur 142943862200 a réussi dans le run 46731516547. L’échec global de ce run n’est pas assimilé à un échec du job britannique.

Pour Allego, les données France reconstituent à l’identique les objets canoniques existants. Sur le sous-ensemble britannique, six offres apparaissent sur la nouvelle génération et les conditions commerciales de toutes les offres conservées restent identiques après comparaison par identité de prise. La date de mise à jour des enregistrements a évolué. Le bundle local après ces admissions est `9ec949b7f8d5c1c8d6c55f0aa99676d0d09a325735988f5372ce7adb80e037ae`.

## Recette distante de la génération du 2 décembre

[Tester les données renouvelées](https://6b108d44080c2b968639e966--tcc-v9-preproduction-20261028.netlify.app). [Restaurer la vue précédente](https://6b107cee072211478eaa4963--tcc-v9-preproduction-20261028.netlify.app).

Le brouillon sert le snapshot `715a1ba0b4caad51bb2c7836100e83e6a4b6599656a4b9cf789153170efe4083` de 41 sources. Les 661 fragments modifiés ont été vérifiés à distance et les 2 676 autres réconciliés par empreinte. Les onze recherches dans neuf pays ont donné les mêmes signatures de classement en local et à distance sur Firefox, sur ordinateur et à 390 px. Londres passe de 636 à 2 126 stations tarifées sur la recherche de référence et Zurich de 25 à 28. Les neuf autres recherches conservent leurs signatures. Les 24 parcours tarifaires, la prise GBP renouvelée, les cas imposés et les contrôles d’interface ont réussi. Paris à 20 km a pris 22,6 s sur ordinateur et 21,3 s en vue mobile distante pour 3 746 stations. Londres à 10 km en vue mobile a pris 7,4 s pour 8 073 stations. Le contrôle final des deux ressources témoins du site public retrouve leurs empreintes antérieures.

Le même run planifié a alimenté le consommateur privé Production avec rotation atomique. Le rejeu confirme la même empreinte du snapshot. L’exécution récurrente de ce consommateur privé reste à démontrer. L’overlay néerlandais TotalEnergies et les nouveaux rapprochements Electroverse sont en qualification séparée. Le moteur Electroverse du brouillon utilise la dernière projection qualifiée. [Preuves de recette](evidence/scheduled-runtime-admission-20261202.json).

Le rejeu privé de la règle exacte v5 sur le journal du 2 décembre réutilise le contrôle historique des divergences de puissance, des prises concurrentes, de la propriété de la référence et des restrictions tarifaires. Il retrouve 14 966 couples de la cohorte précédemment approuvée. Deux anciens connecteurs sont absents. Chaque prise a une décision conservée dans un export privé signé. Les 9 147 identités de simulation v6 restent un périmètre distinct. La génération visible d’Electroverse ne change pas par cette opération. [Reçu du rejeu v5](evidence/electroverse-v5-renewal-20261202.json).

## 3 décembre — Reprise du brouillon TotalEnergies NL

Le PAYG visiteur historique du 19 octobre est rattaché à 4 068 prises exactes de DOT-NL, dont les identités restent inchangées. Les 346 correspondances sans prise dans la base nationale restent hors affichage. Les 4 068 calculs ont été vérifiés avec le moteur du paquet et le parcours d’Utrecht a réussi dans Firefox local et distant, sur ordinateur et à 390 px. Les recherches distantes dans neuf pays sont comparées à la génération précédente. Seul le résultat de référence aux Pays-Bas évolue, de 297 à 308 stations tarifées. [Brouillon de 42 sources et preuves](evidence/dutch-payg-preview-20261203.json).

Une projection Electroverse distincte a relié les prises déjà calculables et attestées par v5 aux identifiants du nouveau journal. Deux prises disparues et 9 147 liaisons historiques issues de la simulation v6 restent hors de cette projection. Les taux réutilisés portent les mêmes signatures de composantes. La projection et le rejeu privé du dernier run planifié sont en qualification. Aucun changement de la version publique.

## Premier cycle programmé du consommateur privé, 3 décembre

Le premier déclenchement macOS par intervalle a terminé avec le code 0. Le consommateur a reçu les artefacts vérifiés de Data Lab du [run 47098815511](https://github.com/yass3705/tesla-charge-companion-data-lab/actions/runs/47098815511) et a déplacé atomiquement le pointeur privé vers `b379ea9d376a7afbc6834d921dcdb1795ff2c0ba148d8de921559eafc6b55856`. Il a intégré les générations Direct Atlante FR/IT, IONITY DE/GB/IT, DRIVECO et Ubitricity UK, le référentiel suisse et Electric 55. La source IONITY FR de ce premier cycle est restée en dernier état valide. Les six offres modifiées sur des prises conservées changent uniquement de prix unitaire dans le même contrat. Leur intégration est désormais admissible et sera vérifiée avec le prochain snapshot. [Reçu du premier cycle](evidence/private-scheduled-first-cycle-20261203.json).

La projection Electroverse v5 et le complément exact v4 sont vérifiés avec le journal privé du 2 décembre. Les 14 956 liaisons tarifées réutilisent des modèles dont les conditions tarifaires ont une empreinte identique. Un identifiant de prise fournisseur a changé sans transfert entre PDC. Deux nouveaux couples exacts ont un tarif sans restriction de puissance. La prise DC dont la correspondance a disparu ne reprend aucun tarif par proximité. Le journal et les décisions sont sauvegardés hors Git avec leurs empreintes. INDIGO BE reste hors runtime tarifaire pour ce lot car les 2 332 entrées de l’inventaire tarifaire de l’exploitant ne retrouvent aucun EVSE dans NAP BE, y compris après normalisation des séparateurs.

Le [run 47107871283](https://github.com/yass3705/tesla-charge-companion-data-lab/actions/runs/47107871283) a renouvelé La Borne Bleue. Le ZIP et l’empreinte sont vérifiés dans la fenêtre du job producteur 144258394274. Le rejeu national retrouve exactement les stations, EVSE, prises et offres de l’état précédent. Les 2 364 offres admissibles et les 12 profils DC encore incalculables restent distincts. Seules la date source et la provenance changent dans le canonique. [Reçu du nouvel import](evidence/labornebleue-renewal-20261203.json).

## Écart de couverture Ubitricity du 3 décembre

Le rapport de validation PAYG du run 47008205065 documente des contradictions d’identité de lieu et des prises sans tarif individuel corroboré. Le rejeu du calcul retrouve 141 offres dont la qualification a réussi. Le candidat conserve les autres données hors classement, y compris les références correspondant à une ancienne preuve dont le tarif fournisseur brut est resté identique mais dont la nouvelle preuve d’identité contredit l’ancienne. Londres conserve 2 434 résultats sur la recherche de référence et passe de 2 126 à une station tarifée. La date de collecte ne justifie aucun prix sur une prise qui échoue au contrôle fournisseur. Le brouillon précédent reste disponible pour comparaison historique. [Preuve de la disposition](evidence/ubitricity-renewal-scope-20261203.json).

## Consommateur privé régulier et retour arrière

L’essai par intervalle a réellement consommé les runs Data Lab 47098815511 et 47107871283. Le rejeu planifié de la seconde génération retrouve le même snapshot et le même pointeur. Le service utilisateur macOS `org.tcc.v9.private-snapshot-renewal` est installé à un intervalle de 30 minutes. Un lancement de vérification du service installé s’est terminé avec code 0. Le service consulte GitHub et renouvelle le paquet privé. Netlify utilise toujours une recette et un déploiement distincts. Le stockage privé conserve les deux snapshots, les paquets antérieurs et la projection Electroverse. Il diffère un renouvellement lorsqu’il reste moins de 1 Gio pour construire le prochain paquet.

Le réglage est conservé dans `~/Library/LaunchAgents/org.tcc.v9.private-snapshot-renewal.plist`. Le consommateur nécessite une session Mac active et un accès GitHub valide. Ses journaux sont conservés dans le stockage privé de renouvellement. Arrêt contrôlé avec `launchctl bootout gui/$(id -u)/org.tcc.v9.private-snapshot-renewal`. Le fichier demeure disponible pour une reprise locale. Aucun déclencheur d’acquisition fournisseur ni règle de publication n’est modifié.

## 3 décembre — Recette distante du renouvellement programmé

[Préproduction vérifiée de 42 sources](https://6b116b372a2e92a464254044--tcc-v9-preproduction-20261028.netlify.app). [Retour au brouillon antérieur](https://6b1092f0b4f9f752fd7dcb81--tcc-v9-preproduction-20261028.netlify.app). Le snapshot `20c7b900ec9d797299782db8a6be6d219502df8a8daf09e1f5647bd048afa21c` et le bundle `4af0ba2ab62f820889020866b69068d4c0a2ac3959110f01bddb5662422029b3` correspondent au paquet du second cycle planifié. Huit fichiers opérateur sont utilisés dans le paquet. Les 17 enveloppes consolidées ont une disposition documentée. Leurs périmètres non admissibles restent en amont du runtime.

Le brouillon répond en HTTPS avec `noindex`. Contrôle distant de 752 fragments modifiés, des 12 autres ressources modifiées et de la chaîne d’empreintes des 2 606 fragments réutilisés. Firefox a retrouvé les mêmes signatures de résultat en local et à distance sur 11 recherches dans les neuf pays, sur ordinateur et à 390 px. Les 24 parcours tarifaires, la carte, les filtres, les contrôles G9, la pagination 20 +20 et l’autonomie Tesla ont réussi. Paris à 20 km a pris 19,7 s sur ordinateur et 18,9 s en vue mobile distante pour 3 746 stations. Les deux ressources témoins du site public ont conservé leurs empreintes. [Preuve du paquet effectivement servi](evidence/private-scheduled-preview-20261203.json).

| Porte | État au 3 décembre |
| --- | --- |
| G0–G1 | Acquis sur les preuves historiques inchangées. |
| G2 | Dispositions enregistrées pour les 135 transferts. Récurrence attestée pour les deux runs consommés. Validation stricte de toutes les routes et exceptions encore ouverte. |
| G3 | Normalisation et provenance vérifiées pour les entrées admises du candidat. Les enveloppes documentaires et portées insuffisantes gardent leurs dispositions. |
| G4 | Deux cycles planifiés réels ont alimenté Production privé. Rotation, rejeu idempotent et last-good vérifiés. Le second snapshot est servi par le brouillon. Une nouvelle projection Electroverse doit être qualifiée avant de remplacer sa génération de référence. |
| G5 | Portées exactes vérifiées sur les nouvelles admissions. Le journal Electroverse reste séparé des résultats de simulation v6. Les contradictions de lieu Ubitricity empêchent la réadmission des prises concernées. |
| G6 | Le moteur empaqueté passe les 24 parcours et les 64 oracles Midhope. La comparaison exacte des 721 sorties historiques reste non reproductible faute d’entrées complètes. |
| G7 | Recette distante desktop et mobile réussie pour le candidat. Charge extrême à 100 km au backlog selon la décision du 28 novembre. |
| G8 | Recette technique et intégrité du brouillon démontrées. Clôture globale ouverte sur les preuves de renouvellement et d’admission encore nécessaires. |
| G9 | Recette visuelle réservée à l’utilisateur. |

Pour la recette visuelle, ouvrir Ajaccio ou Celles-sur-Durolle pour Electroverse, Le Chesnay ou Milan pour Tesla et Utrecht pour le tarif visiteur Direct TotalEnergies. Modifier le véhicule ou l’heure de charge, appliquer un filtre et afficher les 20 suivants. Utiliser le mécanisme de signalement en cas d’écart. À Londres, le candidat affiche les seules offres dont le dernier contrôle PAYG confirme l’identité. Le lien de retour expose la génération historique à titre de comparaison.
