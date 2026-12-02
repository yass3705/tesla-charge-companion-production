> État actualisé du 2 décembre : [réception multi-pays, préproduction et suivi des portes](CLI_MULTICOUNTRY_20261202.md). Les lignes datées ci-dessous restent des preuves historiques.

> Décision utilisateur du 28 novembre 2026. La latence du test de charge à 100 km en zone très dense relève désormais du [backlog post-finalisation](POST_FINALIZATION_BACKLOG.md). Les anciennes mentions de blocage lié à cette latence sont des constats historiques. La recette des usages courants et les contrôles de couverture et de précision restent applicables.

## 28 novembre — Electric 55 Direct sur le catalogue national

L’artefact 15273375355 contient 690 stations, 2 069 PDC et 2 028 tarifs structurés issus de cinq profils. La projection ajoute 1 990 offres Direct à 673 stations IRVE existantes. Il reste 37 tarifs structurés sans PDC IRVE exact et un tarif mis en réserve pour divergence entre les deux identifiants source. Les 41 PDC sans tarif source restent couverts par le catalogue national lorsqu’ils y figurent. Les prises restent celles de l’IRVE et la projection conserve les identifiants, les standards et la portée prouvée. Les données source intégrales et les motifs d’écart sont conservés hors checkout.

Les cinq profils réutilisent le moteur commun, avec prix TTC, frais fixes uniques par session, énergie ou temps de recharge, fenêtres locales et stationnement séparé. Quinze scénarios passent sur le moteur empaqueté. Sur le brouillon, Firefox a exercé les cinq profils et un PDC sans tarif à deux largeurs. Les onze recherches sur neuf pays et les 24 scénarios tarifaires de référence ont les mêmes résultats que sur le brouillon précédent. Les dix libellés sont associés à leurs champs sur ordinateur et à 390 px. Les 83 nouveaux fragments, le journal national, les actifs critiques et les deux points de retour arrière ont été vérifiés. Ces preuves portent sur le candidat et l’artefact épinglé. Les transferts et cadences Data Lab conservent leur propre suivi. [Reçu de recette](evidence/g9-electric55-netlify-20261128.json).

## 28 novembre — Recette du brouillon optimisé pour les recherches courantes

[Brouillon isolé](https://6b0b0a928b626934e4f9cacf--tcc-v9-preproduction-20261028.netlify.app). Le snapshot `bcf66be21850606181e56835af142029fe0d352a2f883a66029ccac3b60b290c` conserve le bundle à 33 sources du brouillon de retour arrière. À froid sur Firefox, Paris à 20 km prend 19,341 s sur ordinateur et 18,736 s à 390 px. Les 3 746 stations figurent dans le classement et sur la carte. Amsterdam à 20 km prend 9,288 s sur ordinateur et Londres à 10 km 6,211 s à 390 px. Les durées incluent le chargement sur Netlify et le premier rendu de la carte à partir du lancement de la recherche.

| Porte | Preuve acquise sur cette composition | Limite de cette recette |
|---|---|---|
| G3 | Neuf pays, catalogue Tesla autonome, six EVSE à Buc et huit à Fécamp | Les nouvelles données suivent la qualification source par source |
| G4 | Manifeste, provenances, fragments servis et version précédente contrôlés | Les renouvellements et transferts GitHub restent suivis par leurs propres reçus |
| G5 | Journal France et génération Electroverse épinglés, portée de la prise vérifiée à Béthune, Fécamp sans attribution | Les futurs changements de catalogue nécessitent une nouvelle preuve d’identité |
| G6 | 24 parcours tarifaires distants, cas de frais Electroverse à Ajaccio et trois canaux à Béthune | Résultats liés aux entrées et scénarios du paquet |
| G7 | Onze recherches sur neuf pays avec les mêmes signatures sur ordinateur, à 390 px et en local, carte et pagination 20 + 20, cinq modes éprouvés en comparaison locale | L’association de dix champs à leur libellé a été corrigée et testée sur un paquet local distinct |
| G8 | Recette HTTPS/noindex, SHA, témoin public et rollback vérifiés | Clôture globale conditionnée aux preuves de la chaîne et à la recette de la prochaine composition |

La recette visuelle G9 reste à l’utilisateur. [Reçu technique et empreintes](evidence/g9-paris-netlify-20261128.json).

## 28 novembre — Recette distante du candidat Electroverse, IONITY et FX

[Brouillon Netlify vérifié](https://6b0ad1b2d87666f9aec31b2a--tcc-v9-preproduction-20261028.netlify.app). Bundle `0402c18fb416e552ffa79d132852d7712eb8bd8758eb05d2c3cf1ccb55ef03ff`, snapshot `5e482c97a3336c900f59bf1894aa2453903bc44f063fa1d6ded7f021676356f0`. 3243 fragments et les ressources du moteur contrôlés sur HTTPS avec noindex. Firefox : 24 parcours tarifaires, 11 recherches sur neuf pays, contrôles G9, mobile à 390 px et Tesla autonome. À Ajaccio, la session de recette restitue 21,60 € d’énergie et 1,20 € de frais Electroverse. À Béthune, la fiche Bump – Vivalto Santé affiche les trois montants sur le même PDC. Fécamp et Buc conservent leurs PDC nationaux. Le retour arrière et les deux ressources témoins publiques ont été vérifiés. [Preuve](evidence/g9-served-electroverse-20261128.json).

La recherche Amsterdam 100 km prend 53.5 s à froid avec les signatures du classement déterministe approuvé le 26 novembre (e500517). Les 64 019 identités et leurs montants ont également été comparés individuellement au brouillon du 21 novembre. Seules les positions à égalité stricte diffèrent de son ordre historique. G2–G8 restent ouverts : 58 transmissions inscrites comme non vérifiées, extension permanente des cadences soumise à autorisation distincte, checkpoint REVE partiel, rapprochement invité Connected Kerb refusé. Le fonctionnement de ce brouillon est démontré pour le bundle épinglé. G9 attend la recette visuelle de l’utilisateur. Prochaine opération d’exploitation : soumettre à autorisation le nettoyage des enregistrements GitHub archivés et l’extension progressive de la cadence prévue après validation des dépendances ; conserver le dernier état valide des sources.

## 28 novembre — Import planifié dans le candidat de recette

Candidat consolidé `0402c18fb416e552ffa79d132852d7712eb8bd8758eb05d2c3cf1ccb55ef03ff`. Les quatre canoniques IONITY correspondent octet pour octet à l’import Production du run planifié 46143979010. Le paquet doit utiliser le FX du même run et conserver les empreintes IRVE/registre Electroverse. L’archive REVE progresse de (100, 67) à (103, 69) lors de cinq requêtes, toujours partielle. Le ZIP Connected Kerb 14711076512 a été téléchargé ; le validateur de contenu a refusé la réconciliation invité incomplète malgré le job réussi. Les deux lots restent hors promotion. Preuves dans `docs/v9-rebuild/evidence/candidate-renewals-20261128.json`. Prochaine opération : recette du paquet consolidé, brouillon Netlify et vérification distante.

## 28 novembre — Catalogue national complet et périmètre Electroverse distincts

La recette a refusé le paquet local expérimental `d791233d` car son catalogue national était réduit aux PDC en service audités, masquant Carrefour Fécamp. Ce paquet a été écarté avant déploiement. Le bundle de remplacement `6e49cc1d5ab35d00ae79078cbf81e1a8b55fe40f69cc63fa2ca101591d791f8b` conserve tout le catalogue statique du même artefact IRVE 14937133575. Les identités, la puissance, la prise et la portée Electroverse des enregistrements audités sont contrôlées contre cette base complète. Fécamp retrouve ses huit EVSE, Buc ses six. Aucune liaison Electroverse n’y est prouvée. Les empreintes du catalogue complet et du sous-ensemble tarifaire figurent dans `docs/v9-rebuild/evidence/g66-full-irve-20261128.json`.

## Recette distante du candidat suisse du 21 novembre

## 28 novembre 2026 — Intégration locale de la génération Electroverse au candidat complet

Le bundle `d791233d815fbee6e5f1b7bed3ff95028d79d7d0fef621102dce27330cba0987` reprend 32 sources inchangées et le canonique IRVE utilisé pour G6.6b-6e. La projection a vérifié les 24 115 paires du journal SQLite G5. 24 102 disposent de la portée requise pour le calcul. Les 13 autres restent sans attribution calculable. Les entrées privées restent dans la sauvegarde hors Git. Preuve : `docs/v9-rebuild/evidence/g66-full-candidate-20261128.json`.

Prochaine vérification : tester le moteur dynamique dans la carte complète, puis contrôler les octets et les parcours sur le nouveau brouillon isolé. Les portes globales et la recette utilisateur restent ouvertes.


[Ouvrir le brouillon de recette](https://6b01a403ef31f5a551927fa2--tcc-v9-preproduction-20261028.netlify.app). Le manifeste servi et les 3 242 fragments ont été comparés aux octets locaux. Firefox a vérifié 24 parcours tarifaires, onze recherches ordinaires dans les neuf pays, les neuf parcours Tesla, les contrôles G9 et le mobile. Les deux stations suisses qui partagent un identifiant EVSE sont distinctes et aucun prix ne leur est attribué par cet identifiant ambigu. Le brouillon précédent reste accessible et les deux ressources témoins du site public ont conservé leur SHA.

Amsterdam à 100 km conserve les 64,019 stations, les montants, la carte, la pagination et le classement de l’oracle de comparaison. La mesure distante isolée est de 56.796 s à froid. Ce délai demeure une limite G7/G8. Les cadences installées et les dernières acquisitions britanniques sont suivies séparément du contenu servi. G2–G8 restent ouverts. [Preuves de la recette](evidence/restoration-20261121/swiss-consolidated/remote-integrity.json).

## Recette distante du 21 novembre — candidat 6b019c9c

[Brouillon Netlify](https://6b019c9cdd3d0f7827ea0491--tcc-v9-preproduction-20261028.netlify.app). Vérification HTTPS, noindex, manifeste, ressources critiques et 3 244 fragments signés. Firefox a vérifié les 24 parcours tarifaires, onze recherches sur neuf pays, les fiches Tesla de neuf pays, les contrôles G9 et le mobile. Le brouillon précédent répond toujours avec son bundle identifié. Les empreintes du site public sont conservées. [Preuves distantes](evidence/restoration-20261121/consolidated/remote-integrity.json).

Amsterdam à 100 km : 64 019 stations, mêmes signatures de carte, classement, pagination et évaluations ; 52,961 s à froid sans autre session Firefox, 114,465 s pendant les recettes concurrentes. Le délai reste une limite utilisateur. [Mesure isolée](evidence/restoration-20261121/consolidated/dense-remote-isolated.json).

Les collectes IONITY, les connecteurs EVGO et l’import du dernier catalogue Tesla/Mac ont alimenté ce candidat. La couverture et la fraîcheur des trois canaux restent propres à chaque source. Les autres cadences et transferts ouverts, le cache Electroverse incomplet et la latence dense empêchent la clôture globale G2–G8.

## Recette du lot Tesla/Mac et EVGO

Le bundle 9dd05c6d réutilise les 32 sources identiques du lot précédent et remplace uniquement EVGO. Le catalogue Tesla/Mac autonome, importé séparément, a sa propre empreinte 5794c764. Le scénario du Chesnay à 14 h pour 45 kWh donne 18,00 € sur cette entrée, contre 18,90 € sur l’archive antérieure. Le contrôle vérifie la tranche de la configuration source, sa devise et ses frais avant de comparer le résultat Firefox. L’oracle antérieur reste associé à son SHA. Les deux entrées ont des règles différentes. La recette Tesla locale couvre les neuf pays. [Parcours](evidence/restoration-20261121/consolidated/tesla-nine-local.json).

## Nouveau candidat isolé : catalogue Tesla/Mac et classement

L’empaquetage accepte le catalogue Tesla/Mac autonome sous réserve de vérification de son manifeste d’origine et de son SHA attendu. Les deux chemins servis reçoivent les mêmes octets. La version précédente reste intacte. Le classement réutilise les listes de candidats par canal lors des évaluations par PDC, tout en vérifiant les ambiguïtés sur chaque PDC. Firefox sur les entrées locales de comparaison : 50,015 s et mêmes empreintes pour les 64 019 stations. Les cinq modes passent leur oracle. [Mesure locale](evidence/restoration-20261121/dense-rankable-local.json).

## Import du catalogue Tesla/Mac

Le constructeur Production vérifie le contenu et les SHA du manifeste Mac, l’origine, les identités, les configurations et les dates des pays déclarés. Le plancher de 1 100 stations et la liste fixe des pays historiques ont été retirés. L’archive réelle et le cas d’un lot à une seule station passent. Les altérations du contenu, du compteur, de la provenance et de la portée datée sont rejetées. Le collecteur Mac reste autonome. Ce contrôle porte sur l’import et le dernier catalogue disponible ; aucune nouvelle acquisition Mac n’en découle.

## Catalogue des abonnements pendant le classement

Le balayage de classement évalue toujours les abonnements sélectionnés. Seule la construction du menu des abonnements est réservée à la page visible. Le runtime réutilise aussi le même index des stations pour le routage. Les tests du runtime et des cinq modes de classement passent. Sur le paquet local de comparaison, Firefox mesure 52,610 s avec les mêmes stations, classements, évaluations et cartes. Ce changement postérieur au brouillon reste validé localement. [Mesure et empreintes](evidence/restoration-20261121/dense-summary-subscriptions-local.json).

## Amsterdam à 100 km sur le brouillon du 21 novembre

Firefox a mesuré 51,419 secondes à froid sur le brouillon 6b01917b. Les 64 019 stations, le classement, les évaluations, la carte et la page ont les mêmes empreintes que dans le paquet local aux mêmes entrées. Le premier essai distant avait renvoyé un résultat nul sans motif exploitable. Le banc de mesure restitue désormais le message de l'application dans ce cas. La répétition a abouti, avec zéro erreur de source. La latence reste une limite G7/G8. [Mesure distante](evidence/restoration-20261121/renewed-ionity/dense-amsterdam.json).

## Candidat IONITY renouvelé — recette distante du 21 novembre

Le brouillon https://6b01917b60790d93e2aff701--tcc-v9-preproduction-20261028.netlify.app sert le bundle 96bfbdaf4210a72e96fd85ca41b483deffd5d33663572965e7822ca057c6c8f2. Les quatre jeux IONITY issus du run 44902592666, importés par le run 44903986822, remplacent leurs versions antérieures. Les 29 autres sources sont conservées. Vérification distante du paquet, des fragments, des parcours tarifaires, des neuf pays et du mobile réussie. Le brouillon c49ade5f est disponible en retour arrière. Les nouveaux horaires Data Lab doivent encore être observés sur leur événement réel ; REVE est partiel. La couverture complète et la performance dense restent ouvertes. [Preuves](evidence/restoration-20261121/renewed-ionity/remote-integrity.json).

## Import automatisé vérifié — 21 novembre

Le run 44903986822 du workflow permanent importe la collecte IONITY précédente via le code Production fd9adbe. Les dix fichiers de son artefact 14707341515 sont identiques à une reproduction locale indépendante. Les quatre pays FR, DE, IT et GB et leurs relations et SHA passent. Huit tests d’import et un essai d’altération de la collecte passent. Cette preuve porte sur un rejeu manuel distant. La cadence reste à démontrer sur son propre événement et le brouillon c49ade5f précède ce renouvellement. [Reçu de l’import](evidence/restoration-20261121/github-import-ionity.json).

## 21 novembre — brouillon groupé et renouvellement isolé

Le déploiement `6b0189a12171bc09025b975d` sert le bundle `c49ade5f92a4f185b5e67ccd4a4e7dca32c06479285c6ac29d0c4ff802dbcb96`. Le contrôle HTTPS/noindex et les SHA de 3 242 fragments passent, de même que 24 parcours tarifaires Firefox, 11 recherches sur neuf pays, la pagination et le mobile. Le brouillon précédent reste accessible. Les deux ressources de contrôle du site public conservent leurs SHA.

La version locale du shell évite les comparaisons de prix entre alternatives lorsqu’une seule offre existe. Les états ambigu et non calculable restent testés avant classement. Sur le même paquet à Amsterdam 100 km, les SHA de classement, carte, montants et page sont identiques. Les deux mesures Firefox sont de 59,4 s puis 54,5 s, chargement compris. La performance dense reste ouverte. Ce changement local est postérieur au paquet distant.

Le workflow permanent IONITY a réussi son premier déclenchement manuel. Le nouvel import isolé FR/DE/IT/GB issu du run 44902592666 reste distinct du bundle servi. La première exécution programmée et les autres sources restent à vérifier. G2 à G8 restent ouverts.

## 21 novembre — compilation UK sur branche de reconstruction

Le run historique 44892028748 échouait sur un effectif IONITY figé. Le compilateur accepte désormais les évolutions de volume et vérifie les compteurs internes de chaque archive IONITY, son périmètre Direct GBP, ses tarifs et les identités des prises. Un identifiant fournisseur reste un uid quand le fournisseur ne donne pas d’EVSE_ID. Les quarantaines Shell, Wenea, Monta et ParkRecharge conservent leurs critères individuels. Deux tests ciblés et l’archive réelle de 84 stations / 878 prises passent. Correctif préparé uniquement sur la branche de reconstruction. La recette du brouillon c49ade5f porte sur les données déjà empaquetées le 14 novembre.

## État vérifié — 14 novembre 2026, renouvellement FR/UK

Brouillon isolé https://6af855c43ab7f937570c2a74--tcc-v9-preproduction-20261028.netlify.app ; bundle33 b87a89b7. Contrôle distant exhaustif3241fragments/SHA/manifeste/ressources critiques, HTTPS/noindex PASS ;23parcours tarifaires et11recherches ordinaires/neufpays concordent exactement entre local et distant. Contrôles G9 ordinateur/mobile, pagination20/+20, filtres, carte, Tesla autonome et Buc PASS. Les valeurs transitoires des rapports de contrôles ne sont pas revendiquées identiques.928offres FR renouvelées vérifiées par oracle indépendant, GRIDSERVE TVA20 couvert par oracle distinct. Autres données historiques explicitement conservées.

Preuves [FR/UK](evidence/restoration-20261114/fr-uk-renewal/README.md). Rollback6af8470a intact et ressources critiques revérifiées ; site public identique avant/après, aucun déploiement publié ni liaison Git Netlify. **G2–G8 restent FAIL globalement** : renouvellements/handoffs restants, cadence non activée, exceptions fournisseur et latence dense. Les pilotes OZECAR/IZIVIA/SourceEV suivants restent séparés de ce paquet.

---

## Préproduction vérifiée — renouvellement du 14 novembre 2026

URL : **https://6af8470ab1f6ac03083a27f4--tcc-v9-preproduction-20261028.netlify.app**. Déploiement6af8470ab1f6ac03083a27f4 ready/deploy-preview, published_at=null, sans connexionGit. Bundle33 `29ab85449b08a68376e1b6b726476614a771aa96b12452f4d2e4014451d3e7f1`, paquet `site-national-direct-20261114` horscheckout. Seuls FR:irve_static,BE:nap_static etFR:allego_direct changent depuis le précédent brouillon ;30sources sont identiques. Acquisitions réelles du14novembre, aucune fraîcheur générale des autres archives prétendue.

**Vérifications exécutées sur cette URL :** HTTPS/200/noindex, manifestes et **3245fragments signés**, ressources critiques dont crosswalk11669931octets et ledger16352606octets ;20parcours tarifaires et11recherches/neufpays exactement identiques au local ; contrôles utilisateur/mobile,20/40/60fiches,carte,pagination,filtres,abonnements,simulation,Buc unique/sixEVSE,TeslaMilan/Chesnay autonomes,Fécamp sans prix inventé. Audit de portée des neuf pays PASS avec le même moteur que le paquet servi. Preuves : [recette et reçus](evidence/restoration-20261114/national-renewal/README.md).

Rollback6af8365acf7552d1d9e1768a toujours ready et accessible, ressources critiques revérifiées ; son contrôle complet antérieur reste conservé. Paquets/bundles précédents et sitepublic inchangés. Bump : renouvellement refusé après réponses fournisseur « Too many requests » ; le SHA du dernier canonique valide est inchangé dans ce nouveau bundle. Aucun résultat partiel importé.

**Candidat partiel, G2–G8 restent FAIL globalement.** Les transmissions restantes, la cadence non démontrée, REVE partiel, Electroverse national13/16, les exceptions fiscales/portée internationales et la latence dense restent ouverts. Aucune activation permanente d’Actions ni publication publique. Les pilotes UK suivants sont distincts de ce paquet ; consulter le journal DataLab pour leur état actuel. Les preuves de classement dense sont réutilisées sur le catalogueNL et le moteur inchangés ; aucune amélioration de performance revendiquée.

---

## État courant — 14 novembre 2026 (remplace les constats datés ci-dessous)

Nouveau brouillon isolé https://6af8365acf7552d1d9e1768a--tcc-v9-preproduction-20261028.netlify.app .19parcours tarifaires,11recherches/neufpays et contrôlesG9/mobile exécutés à distance PASS ; contrôleSHA exhaustif3247fragments/ressources critiques PASS, classementdense exact64019résultats ;latence66.7s encorelimitante. Bundle33 `0bce189c…`,31sources inchangées, Atlante FR/IT acquis le5novembre. Preuves : `docs/v9-rebuild/evidence/restoration-20261114/README.md`. Anciennes URL inchangées ; aucune promotion globale G2–G8,122handoffs ouverts après troisreplaysréels d’archives,13prouvés. Les sections suivantes sont historiques et ne décrivent pas une collecte fraîche du14novembre.

---

## État du lot tarifaire en cours, 5 novembre

G2–G8 restent FAIL global. Ne pas confondre la recette Netlify antérieure avec le candidat restauré en préparation. Les pertes eMSP, Belib, Suisse, Allego, UK Ubitricity et profils exacts Ze-Watt/Zephyre sont corrigées/testées localement ; détails et oracles dans `evidence/emsp-restoration-20261105/`. Electra/Belib/Driveco et DOT-NL renouvelés par les méthodes existantes ; Suisse transport d'archives signées seulement. Actions DataLab désactivé après chaque fenêtre. Le décompte exhaustif G2 est126non vérifiés sur135instances : le117historique n'incluait pas15entrées sans champ de statut. Ce défaut de suivi a été corrigé, sans retirer aucune méthode utile.

Nouveau brouillon pas encore déployé : les PASS distants ci-dessous restent attachés à leurs anciennes URL. Performance dense toujours ouverte. Les autres sources/canaux à preuve insuffisante restent hors calcul, aucune couverture globale inventée.

> Complément du 5 novembre 20:00 UTC : les preuves locales eMSP/Belib/Suisse/Allego ont progressé depuis le candidat distant décrit ci-dessous. Voir `evidence/emsp-restoration-20261105/README.md`. Le pilote Electra42093326295 a échoué, Actions redésactivé, 115 handoffs restent ouverts. Aucune promotion globale G2–G8, ni nouveau déploiement à ce point.

# Actualisation du 5 novembre : Tesla autonome et renouvellement borné

Le mandat actuel autorise les tests Actions contrôlés. Deux runs réels (push42076511189, manuel42076753318) ont renouvelé IONITY, FX et Kilowatt ; Actions est de nouveau désactivé. IONITY FR/DE/IT/GB et FX sont importés dans le nouveau candidat ; Kilowatt est validé au niveau transfert seulement. 117 autres handoffs restent non vérifiés ; aucun schedule quotidien ni déploiement public n’est activé.

Tesla/Mac est autonome dans les neuf pays, sans jointure nationale. Les entrées nationales explicitement Tesla sont retirées du catalogue affiché, conservées dans les archives. La règle nationale exclusive demeure pour les autres réseaux. Tests neuf pays Tesla, catalogue national intégral, Buc, classements et moteur sont consignés dans `evidence/renewal-20261105/`.

Amsterdam100 : 62 770 résultats, ordre/montants/canaux/page/carte identiques à l’oracle de référence ; 68 981 → 49 102 ms sur le même scénario. Réutilisation de la préparation immuable des offres ; aucun cache de total tarifaire. La mesure reste une limite de performance, pas un PASS G7. La recette distante du nouveau candidat https://6aecc65c572ac7778d850e91--tcc-v9-preproduction-20261028.netlify.app est exécutée : SHA/2526fragments, treize parcours ciblés, Tesla neuf pays, recherches ordinaires/mobile et rollback PASS. Mesure Amsterdam100 distante52,336s, mêmes empreintes exactes. G2–G8 restent FAIL au niveau global.

# Conformité du candidat de finalisation — 5 novembre 2026

Le mandat du 5 novembre autorise les quatre correctifs G9, les travaux réversibles de reconstruction et un nouveau brouillon Netlify. Le mandat élargi autorise les tests Actions bornés réalisés ci-dessus ; il n’autorise ni fusion main ni publication publique. Le candidat G9 précédent `6aec9f2fb223d58706efe5b5` et le bundle `29e2a5e9331a9d2949e342d245128d45480647f4eed1fc37977f83bc67e059fb` restent immuables.

Cette matrice relie les critères du CDC permanent à leur implémentation et à leurs preuves. **PASS local** ou **PASS historique** ne signifie jamais PASS distant ni promotion de porte. Les preuves distantes actuelles figurent dans `evidence/renewal-20261105/`. Les portes globales G2–G8 restent FAIL tant que les lignes bloquantes sont ouvertes ; G9 attend l’utilisateur.

| Exigence CDC | Implémentation / preuve | Résultat applicable et limite |
|---|---|---|
| G0 branches, modifications préservées | HEAD départ Data Lab `0cb384e8d`, Production `3e68f6f`, fetch, arbres propres ; Stable et Updater consultés sans modification | PASS |
| G0 sauvegarde et retour arrière workflows | Data Lab `check_v9_neutralized_main.py` : 1 207 blobs restaurables, main `c7204b3ef`, zéro YAML actif ; Production archive 64 blobs à SHA et manifeste sur branche seulement | PASS local, main Production inchangé |
| G0 anciens déclencheurs Data Lab neutralisés | API `enabled=false`, main sans workflow ; pilote unique terminé | PASS, réactivation bornée autorisée puis désactivation vérifiée |
| G1 toutes méthodes/destinations, exceptions | registres `migration/v9`, validation G1 acquise ; G2 actuel : zéro méthode utile en attente | PASS historique, pas de réinventaire |
| G1 Ubitricity NL | `legacy_method_unavailable`, acquisition désactivée, last-good conservé | N/A renouvellement, exception nominative |
| G2 modules indépendants et workflows mutualisés | deux workflows Data Lab ; un workflow Production de vérification en lecture seule ; archives exactes des anciens YAML | PASS architecture branche, pas déployée sur main Production |
| G2 orchestration, erreurs, reprise, concurrence | `test_v9_orchestrator.py` 14 tests ; `test_v9_artifact_selection.py` 13 tests | PASS local rejoué |
| G2 pagination, secrets nommés, compatibilité méthodes | preuves fixtures par module dans registres et tests existants ; pagination/compteurs internes et SHA, aucun seuil historique accepté | PASS fixtures existantes, renouvellement réel global NOT TESTED |
| G2 handoffs GitHub réels | pilote IONITY `40753241945`, ZIP local conservé, import quatre pays ; nouveaux runs42076511189/42076753318 et artefacts téléchargés validés ;117autres handoffs non vérifiés | FAIL global ; archive locale ne prouve pas disponibilité actuelle GitHub |
| G2 absence de push main / secrets publication | workflows reconstruits contents:read, sans publication ni workflow_run ; API Data Lab désactivée | PASS local ; CI Production read-only42081476692 PASS ; acquisitions Data Lab documentées séparément |
| G3 schémas / IDs stables / champs source | normaliseurs canoniques, `snapshot.prepare`, import strict, sources brutes préservées | PASS sur sources du candidat ; familles hors candidat pas réputées intégrées |
| G3 collisions, relations, provenance | SHA de chaque source, connecteur→EVSE→station, test import 8 cas ; index national d’ambiguïté globale signé | PASS local ; aucune comparaison aux volumes historiques |
| G3 valeurs absentes / nouveaux ou anciens sites | tests schémas, monnaie/énergie absentes, pas de filtre par variation de quantité | PASS local |
| G3 neuf pays | FR/BE/CH/DE/ES/NL nationaux ; IT/GB/MA CPO qualifiés, aucune base nationale absente inventée | PASS navigation distante des neuf pays, rapport ordinary-remote.json |
| G3 archives non qualifiées | PUN IT non reconstructible au pin ; Repower/Neogy candidats non qualifiés ; UK Eco-Movement ne devient pas base nationale par défaut | Exceptions conservées, aucune nouvelle enquête |
| G4 manifestes / versions / SHA / immutabilité | `snapshot.prepare`, `import_v9_bundle.py`, extension vérifiée des fragments | PASS local et distant ;28sources canoniques inchangées,4IONITY renouvelées et FX épinglé séparément |
| G4 isolation source en échec / last-good / rollback | `test_import_v9_bundle.py`, `test_extend_v9_prepared_candidate.py`, candidats précédents conservés | PASS local, restauration logique vérifiée sans remplacer de déploiement sain |
| G4 acquisition séparée de publication | aucun collecteur ne modifie Production ; paquets isolés, Netlify manuel sans Git | PASS architecture de reconstruction |
| G4 Tesla Mac préservé | catalogue Tesla épinglé SHA `363af2e8…`, acquisition inchangée ; runner Mac hors ligne à l’audit | Import PASS historique ; acquisition nouvelle NOT TESTED |
| G4 renouvellement par famille + import réel | IONITY et FX renouvelés puis servis par le candidat ; Kilowatt transport prouvé, UI non raccordée ; autres familles non démontrées | FAIL global, Actions désactivé / dépendances externes |
| G5 catalogue national exclusif hors Tesla | `consolidateNational`, politique par pays et index global SHA ; aucun CPO non-Tesla ne crée de station/PDC national ; catalogue Tesla/Mac autonome | PASS fixtures et archives complètes du candidat renouvelé32, tests Tesla autonomes neuf pays |
| G5 Buc IRVE/Powerdot | station `FRPD1PITMBUC`, six EVSE officiels conservés ; `DL002019` non autonome ; sept offres Powerdot restent archivées sans attribution | PASS local archive + navigateur |
| G5 exact/absent/ambigu/multiple | tests `v9-national-catalogue-policy`, unicité mondiale avant découpage spatial, connecteur exact ou même identité canonique dérivée | PASS local, aucune jointure GPS/nom/puissance |
| G5 canaux et déduplication | offres remappées sur cibles exactes, source/proof conservés ; aucun remplacement de puissance nationale | PASS local |
| G5 Electroverse | Archive complète signée et normalisation historique exacte ; 31 270 offres attribuées, 31 155 acceptées par le moteur, autres conservées avec motif | PASS archives, oracles et navigateur ciblé ; 128 shards conservés, statuts nationaux incomplets donc renouvellement national non prouvé |
| G5 Electra eMSP | Archive signée : 95 417 offres attribuées, 86 338 raccordées ; restrictions perdues et conflits conservés hors calcul | PASS local archive + navigateur ; collecte Electra42101119558 en cours, ne pas la présenter comme renouvelée |
| G5 autres correspondances historiques | pas de migration automatique des rapprochements de proximité ; CPO sans contrat national reste archivé | Couverture globale FAIL ; limite visible, aucune fabrication |
| G6 énergie, minute, frais session | oracles OCPI et session combinée empaquetée | PASS mécanismes |
| G6 connexion / stationnement / après charge | gardes de durées distinctes, `v9-after-minutes-cap`, Bump, Belib Flex | PASS mécanismes, données manquantes incalculables |
| G6 congestion / SOC / conditions | `v9-congestion-soc80`, conditions non démontrées non facturées ; métadonnées Tesla congestion conservées | PASS scénarios couverts, pas de disponibilité live inventée |
| G6 seuils / paliers / plafonds / minima | oracles OCPI, après seuil, Midhope | PASS scénarios historiques et représentatifs |
| G6 pas de facturation / arrondis | oracles NL, OCPI step_size, Midhope 64 | PASS mécanismes |
| G6 heures / jours / DST / fuseaux | Belib Flex, timezone, Tesla MAD, Midhope | PASS mécanismes ; fuseaux Tesla par pays conservés |
| G6 TVA / devises / FX | natif et conversion explicite, tests devise inconnue et oracle combiné GBP | PASS mécanismes ; conversion manquante non inventée |
| G6 abonnements / éligibilité | offer-engine/session-engine, oracle Direct/Electra/Electroverse + sélection | PASS représentatif ; offre commerciale sans portée reste non classable |
| G6 préautorisation | Midhope 25 GBP exclu des frais ; 64/64 entrées identiques rejouées | PASS historique empaqueté |
| G6 composantes imbriquées / total partiel | gardes simple/rules/component_groups, mutation d’une composante ou restriction supplémentaire Electra → brut | PASS tests de refus |
| G6 absence énergie/durée/devise | tests `v9-missing-energy-session`, `v9-currency-guard`, planificateur | PASS |
| G6 Tesla Milan/Le Chesnay | exclusion Maroc-only du chargeur corrigée ; archives identiques : 10 kWh → 4,80 EUR Milan / 4,20 EUR Chesnay au scénario fixé | PASS moteur et navigateur local : Milan et Le Chesnay autonomes via Tesla/Mac, sans EVSE national requis |
| G6 721 lignes / couverture exhaustive | sorties historiques sans toutes entrées, non reproductibles comme parité exacte ; matrice `g6-mechanism-coverage-20261028.md` conservée | Exception replay 721 ; qualification de toutes cohortes reste partielle, pas de PASS global |
| G7 une fiche / puissances / PDC / prises | catalogue national + cartes regroupées ; ID officiel affiché au lieu du faux libellé manquant | PASS local, six PDC Buc et Fécamp conservés |
| G7 adresse de départ | bouton de sauvegarde déplacé avec Position actuelle, même handler/localStorage | PASS navigateur local |
| G7 20 initiales +20 / pagination / cinq classements | oracle complet cinq modes, test Paris 20/40/60, aller-retour dernière page | PASS local |
| G7 carte densité/zoom / rayon100 | inventaire carte = classement, zoom/pagination, rayon inchangé | PASS fonctionnel ; performance dense ouverte |
| G7 filtres multiples / véhicule / abonnements | preuves précédentes + recette pays et session sur code pertinent | PASS distante controls-remote.json ; catalogue abonnement non qualifié exclu, aucune promesse de couverture commerciale |
| G7 trois canaux / coûts / durée / coût-km / frais / provenance | gardes par offre exacte, oracle session, parcours tarifaires et source/date visibles | PASS local sur mécanismes prouvés, prix absents explicités |
| G7 mobile / accessibilité / aide / signalement | commandes natives, clavier, labels, iframe réel 390px, formulaire local | PASS distante controls-remote.json, 390 px sans débordement et signalement accessible |
| G7/G8 performance Amsterdam 100km | Profils CPU et réutilisation du classement entre cinq modes, pagination et invalidation session testées | Limite persistante ~49 s à froid ; mesure du correctif de tri en cours, aucun PASS performance |
| G8 intégration locale / import / SHA | nouveau bundle, fragments conservés et nouvel Electra, tests des échecs et reprise | PASS locale et distante sur le candidat 32 ; integrity-remote.json |
| G8 sécurité / site public intact | branches isolées, scan public, aucune fusion/activation Data Lab, Netlify sans prod | PASS scans publics et ressources publiques inchangées ; public-before.json / rollback-remote.json |
| G8 HTTPS/noindex/SHA/navigateur distant/rollback | nouveau brouillon autorisé ; tests stricts du paquet exact sur URL | PASS distante : 6aecc65c572ac7778d850e91, 2 526 fragments, recettes Firefox ; rollback antérieur accessible |
| G8 chaîne automatique complète | renouvellements contrôlés IONITY/FX/Kilowatt effectués,117handoffs ouverts, cadence absente ; main Production conserve architecture historique | FAIL, aucune assimilation aux tests G9 |
| G9 URL + parcours + anomalies | guide et formulaire intégrés ; brouillon immuable distinct attendu | PASS URL et guide accessibles ; validation utilisateur reste NOT TESTED |
| G9 validation utilisateur / promotion publique | accord visuel après nouveau candidat ; promotion exige accord séparé | NOT TESTED ; aucune promotion publique autorisée |

## Choix et diagnostics fermés

La consolidation applique la règle nationale même lorsqu’elle retire une fiche CPO auparavant visible. Les données sources et offres non attribuables restent intégralement dans le bundle ; elles ne donnent pas un prix à une autre prise. À Milan, sans base nationale IT qualifiée dans le paquet, la configuration Tesla retrouve son tarif. Au Chesnay, l’exigence d’identité EVSE nationale était une régression de consolidation : elle est supprimée. La configuration source Tesla/Mac s’applique uniquement à son catalogue autonome. Le scénario historique fixé donne 4,20 EUR pour 10 kWh ; la recette navigateur à 45 kWh donne 18,90 EUR. Cela ne généralise pas le tarif à d’autres horaires/configurations.

Le canal Electra manquait pour une raison technique démontrée : le collecteur historique `electra_france_platform_snapshot.mjs` utilisait déjà `norm()` sur les EVSE tandis que le dérivé V9 comparait les chaînes littéralement. Le nouveau dérivé conserve l’identifiant fournisseur étoilé et l’identifiant national sans étoiles, exige unicité globale et présence dans la même localisation source. Le garde moteur exige le tarif ENERGY complet identique à la preuve capture ; toute composante, restriction, devise ou montant différent reste brut. Aucune collecte fournisseur ni recherche de prix effectuée.

L’indice d’ambiguïté national est construit sur toutes les partitions avant sélection spatiale et épinglé par SHA dans le shell. Un EVSE répété ailleurs ne devient donc pas artificiellement unique dans une petite recherche.

## État antérieur des opérations distantes (supplanté par la reprise autorisée ci-dessus)

Actions Data Lab reste désactivé. L’autorisation historique portait sur un seul pilote déjà achevé ; elle ne vaut pas activation permanente. Le nouveau mandat n’autorise pas explicitement cette activation administrative. Les 119 handoffs ne sont ni supprimés artificiellement ni déclarés testés. Production peut vérifier la branche en lecture seule avec son workflow commun ; ce run ne prouve pas une collecte Data Lab.

Avant une reprise quotidienne : autoriser une fenêtre bornée Data Lab après préflight des SHA/déclencheurs, exercer les familles réellement renouvelables et leur last-good, puis importer un candidat explicitement épinglé. La bascule des workflows main et la publication du site public sont deux décisions distinctes. Aucun succès Netlify ne clôture ces points.

Preuves finales de ce lot : [recette distante](evidence/g9-finalization-preview-20261105.md). Les onze parcours ciblés ne signifient pas onze tarifs calculables : trois anciennes fiches CPO autonomes sont volontairement exclues faute de portée nationale démontrée ; deux cohortes restent brutes. Les offres exactes restantes sont évaluées, dont Electra et Electroverse.

## Recette locale du 28 novembre après optimisation du classement

Firefox a vérifié 11 recherches sur neuf pays, 24 parcours tarifaires, le catalogue Tesla autonome et les contrôles G9 sur ordinateur et mobile. Le candidat local utilise le code Production 19c90bb. La mesure Amsterdam à 100 km reste de 51,432 s à froid. G8 reste ouverte. [Mesures et empreintes des rapports locaux](evidence/dense-ranking-local-20261128.json)

Une seconde mesure locale Firefox réduit Amsterdam à 50,281 s à froid (51,432 s sur le candidat local précédent). Le calcul des groupes de puissance sans filtre et la sélection locale des itinéraires quand l’itinéraire global s’applique sont évités uniquement dans les lots de classement. Les signatures des 64 019 stations, des montants, du classement, de la carte et de la pagination sont identiques. Les quatre suites ciblées de classement, de périmètre national et de transport G6.6b passent. La latence reste une limite G8.

L’import isolé du taux de change planifié a été exécuté sur l’artefact GitHub 15262654180. La table datée du 28 novembre conserve son SHA de source. Un reçu au SHA erroné est rejeté sans créer de nouvel état et le dernier import vérifié reste lisible. Le déclenchement automatique de cet import reste à raccorder. [Reçu Production](evidence/scheduled-fx-isolated-import-20261128.json)

## 28 novembre — Candidat Mac et comparaison Amsterdam

Les requêtes d’Amsterdam à 100 km sur Firefox passent de 55,585 s à 48,202 s lors d’une comparaison locale à froid. Les 64 019 stations, le classement, la page, les montants et la carte ont les mêmes empreintes. Le coût mesuré dans l’évaluateur tarifaire passe de 5 277 à 3 544 ms pour 100 749 appels. Cette paire instrumentée n’établit pas encore une latence réseau acceptable.

Le paquet local comporte 33 sources et 4 516 fichiers. Le catalogue, les fragments et la projection Electroverse ont les mêmes SHA que le brouillon de recette. Quatre fichiers d’exécution changent. Les 31 suites Node du périmètre actif, les 27 tests Python ciblés, les 588 évaluations historiques et l’oracle du moteur empaqueté passent. Firefox confirme onze recherches dans neuf pays, 24 parcours tarifaires, Tesla autonome, les contrôles utilisateur sur ordinateur et mobile et les trois canaux sur le même PDC à Béthune. Ajaccio confirme le résultat et la ventilation du tarif Electroverse. Les tests historiques à entrées imposées restent suivis séparément.

Le candidat est local. G7/G8 restent ouverts pour le prochain renouvellement intégré, les contrôles des usages courants sur ce candidat et la recette distante du prochain brouillon. Les reçus de nouvelles sources s’intègrent selon la procédure Mac. [Preuves](evidence/mac-prepreview-20261128.json) · [Procédure](MAC_PREVIEW_ACCEPTANCE.md)

Une seconde comparaison Firefox confirme les mêmes listes, montants et pages de carte pour chacun des cinq modes de tri. Chaque mode couvre les 64 019 stations.

La mesure de l’interface par paliers part de 100 km et confirme à chaque rayon l’intégralité des résultats, l’absence de recouvrement entre les pages et la conservation du zoom. À 100 km, le premier rendu avec carte prend 42,248 s et le changement de page 715 ms, sans instrumentation par appel. Le manifeste et tous les fichiers du paquet de rollback ont été revérifiés localement.

La recette des usages courants confirme la couverture complète et la pagination locale sur Paris à 20 km, Amsterdam à 20 km et Londres à 10 km sur mobile. Les premiers rendus ont pris respectivement 44,5 s, 10,6 s et 5,7 s sur Firefox. Paris reste un point de performance à traiter et à mesurer de nouveau, avec contrôle des montants et du classement. [Mesures locales](evidence/mac-prepreview-20261128.json)

Le profil de reprise Paris à 20 km mesure 31,8 s pour 3 746 stations. Les fragments arrivent jusqu’à 7,4 s, les ressources observées du moteur Electroverse jusqu’à 10,0 s et les itinéraires prennent 0,9 s. Ce profil laisse une part importante après les chargements. Mesurer séparément la préparation et l’évaluation des lots FR lors de la prochaine recette des usages courants.

Le Mac a téléchargé et vérifié le ZIP Vianeo 15269107003, son CRC, son manifeste et les SHA de ses deux fichiers. Le document officiel exige une preuve tarifaire locale à la station et exclut un tarif public national garanti. Il est conservé comme preuve documentaire. La composition du paquet reste identique.

## 28 novembre — Paris à 20 km et nouveaux reçus

La comparaison locale appariée Firefox sur Paris à 20 km donne 23,711 s puis 19,007 s. Les 3 746 stations, la carte, les évaluations, les montants et les cinq classements conservent leurs signatures. Le profil initial situe la fin du chargement des 53 fragments à 5,55 s et mesure 0,86 s pour les itinéraires. Le calculateur Electroverse engage 93 échanges et 1 849 demandes, pour 9,57 s de temps aller-retour qui comprend son initialisation. La version optimisée initialise le calculateur en parallèle du chargement spatial, groupe les échanges et réutilise les réponses de session exactes. Elle envoie 1 610 demandes dans 27 échanges, dont une initialisation vide. Le nombre d’évaluations JavaScript passe de 25 072 à 14 675. Les premiers résultats apparaissent à 18,852 s et les ressources externes d’itinéraire prennent 0,91 s.

Le paquet local change deux fichiers d’exécution sur 4 515, avec les mêmes données, projection et moteur signés. Firefox valide de nouveau onze recherches sur neuf pays, 24 parcours tarifaires, le catalogue Tesla autonome, la carte, les filtres, les simulations, la pagination et la recette ordinateur/mobile. Les cas Ajaccio et Béthune vérifient la projection signée et les trois canaux. La CI Production de reconstruction réussit.

Le Mac a vérifié le SHA des ZIP Qwello 15270094627 et TotalEnergies 15270882003, les CRC, les manifestes, chaque fichier et les empreintes d’ensemble. Qwello confirme le tarif initial à 22 kW, avec prix actuel par station à prouver. TotalEnergies distingue station-service, concessions locales et Charge+. Les deux sources sont conservées comme preuves documentaires, en attente d’une attribution actuelle par station ou prise. La composition tarifaire est identique au candidat précédent. La recette distante du prochain brouillon et la mesure des usages courants sur cette composition restent ouvertes. [Preuves](evidence/mac-paris-worker-20261128.json)
