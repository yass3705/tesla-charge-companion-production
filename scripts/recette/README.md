# Carrefour Fécamp • historique IRVE en recette

Aucun import du pilote dans le site. Le fichier history.json reprend exclusivement les huit paires du [rapport Data Lab](https://github.com/yass3705/tesla-charge-companion-data-lab/blob/8a6af280b971545910bc56a2e8e29b619cfb0549/docs/v9-rebuild/irve-alias-pilot-carrefour-fecamp.md). Les identifiants TCC sont techniques et persistants. Conserver les entrées lors de futures observations, sans renuméroter les prises. Les dates du 5 mars et du 10 décembre 2026 sont celles des déclarations. Les deux fiches sont observées ensemble le 19 décembre. La date de remplacement reste inconnue.

G5. Même point de livraison, aménageur, opérateur, rue, mise en service et profils selon le PAN. La distance de 52 m seule ne démontre aucune correspondance. Les deux codes doivent rester uniques par station et présenter les profils attendus. Le suffixe ne produit jamais un alias. Toute collision dans le registre ou dérive d’un profil neutralise les paires concernées. Les déclarations AC à double profil EF et Type 2 restent intactes.

La recherche par canal conserve les règles déjà admises par le chargeur TCC et exige une preuve de connecteur séparée. connector-evidence.json identifie uniquement les huit références Electroverse du cache historique du 4 octobre, sans prix. La simulation réutilise la règle originale sur sa cible IRVE d’origine et compare le total pour 5 kWh et 60 minutes. Aucune extension à EF. Cette recette ne confirme pas la validité commerciale actuelle. Aucun usage de la liste de #206.

La recherche positive Electra est synthétique et ne contient aucun montant. Dans les données publiques, les deux grilles de Fécamp ne sont pas affectées aux prises. Bois-d’Arcy ne figure pas dans le registre. Aucune reprise du tarif direct. Les contrôles négatifs comprennent un voisin, un point EF 4 kW, un changement de puissance, une collision, des canaux incompatibles et une règle contradictoire.

Rejouer le workflow irve-alias-pilot.yml sur la sélection épinglée. Les empreintes des données publiques sont vérifiées avant les tests. Les sources PAN et le cache sont documentés par provenance, sans appel fournisseur. Un changement de pointeur impose une nouvelle vérification.

## Carrefour Fécamp, énergie seule en recette

La transcription de « Prix du jour » du 19 décembre 2026 vers 10 h 29 à Paris
(identifiant du message dans fecamp.json) distingue quatre CCS 150 et quatre Type 2 7.
L'[archive du 14](https://github.com/yass3705/tesla-charge-companion-data-lab/actions/runs/50471033928)
corrobore le site, huit références physiques uniques et les deux unités, sans fournir
de clé de grille par EVSE. La correspondance CCS repose sur le groupe homogène
unique de la capture et sur la bijection complète contrôlée par le pilote #207.
Le jour parisien borne la recette, sans garantir la stabilité intrajournalière.

Pour 5 et 20 kWh, le moteur teste 2,45 et 9,80 EUR d'énergie uniquement.
Les frais restent inconnus. Aucun total comparable ni tarif Direct ajouté.
Les 0,36 EUR/kWh restent une observation collective. Le désaccord 7/22 kW
interdit ici une attribution individuelle AC ou une durée déduite.
Les tuples historiques parkingRaw sont les bornes minDuration et maxDuration
et le prix brut PARKING_TIME. Valeurs non nulles 27 entre 2700 et 13500,
3 entre 3600 et 18000. Ni ces bornes ni ces valeurs ne sont injectées.
Le +3 EUR/h observé le 19 ne précise ni groupe ni condition de départ.
Les zéros historiques sont uniquement des traces de lecture.
Le script reste hors chargement du site. Le workflow contrôle les fichiers
publics, exécute tests/alias-pilot.cjs et joint alias-proof.json.

### Convention de stationnement TCC en recette

Décision Sentinel_26b994c1284481918b2ca79bcd8a1dd3. Lorsque le frais est
mentionné et applicable au canal et groupe, sans autre règle de départ,
seul le temps encore branché dès la fin de charge est facturable.
Une franchise ou un seuil explicite prime. Un déclenchement illisible
reste à qualifier. tests/parking-convention.cjs utilise un tarif fictif
de 6 EUR/h pour isoler le comportement du moteur. Le +3 EUR/h de Fécamp
reste sans portée prouvée et ne participe à aucun des calculs.
