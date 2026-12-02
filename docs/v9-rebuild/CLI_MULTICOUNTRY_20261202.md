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
