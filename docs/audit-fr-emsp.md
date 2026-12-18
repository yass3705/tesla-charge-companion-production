# France · audit eMSP du 18 décembre 2026

Application ed95c2b, données 97fefac2234a3e908f0094d3c26166390aa05104, [recette Pages](https://github.com/yass3705/tesla-charge-companion-production/actions/runs/50326863690).
IRVE du 18 décembre à 08 h 20 UTC (50255678547). Le registre ne comporte aucun reçu courant pour les trois catalogues. Electra Direct du 20 octobre (722 offres directes) est exclu des deux univers eMSP.
Les tests utilisent 5 kWh en 60 minutes le 18 décembre à 12 h UTC. Une offre calculée dans ce scénario peut rester incertaine dans un autre. Les statuts archivés servent uniquement au diagnostic.

| Exigence G0–G9 | Test | Preuve et limites |
|---|---|---|
| G3–G4 provenance | audit_fr_emsp_inputs.py | 655 fichiers contrôlés par SHA-256, inventaire IRVE et plateformes. |
| G5 identité | audit-fr-emsp.cjs | 175 499 couples station/PDC par canal. Les offres sont indexées puis vérifiées par ruleMatchesStation et applyOfferRules sur chaque configuration de prise. |
| G5 rapprochements ambigus | collisions et contradictions de prix par configuration | 608 cas Electra et 604 Electroverse. Les références physiques, déplacements et anciens alias demandent une preuve indépendante avant correction. Aucune promotion G5 v6. |
| G5 portée | replay-fr-emsp.cjs | Le chargeur géographique retrouve 78 configurations avec offre sur les cas témoins. La simulation nationale charge toutes les tuiles ensemble, hors pagination. |
| G6 règles | evaluateStation et tests/fr-emsp-zero.cjs | Prix positif, prix absent, gratuité attestée, tarif expiré, mauvaise prise, mauvais site et mauvais courant. |
| G6 couverture | audit.json par réseau | Les nombres de prises et d’offres ne sont pas interchangeables. Aucun rapprochement géographique ajouté. |
| G7–G9 | Recette du site actuel | La branche candidate reste hors publication. |

Electra eMSP du 19 octobre totalise 104 002 lignes, 101 401 rapprochées et 61 227 calculées. Parmi les 41 378 sites archivés, une grille au site ne démontre pas une attribution individuelle. 27 837 PDC ont un candidat brut avec grille de site sans offre rattachée, 32 sans grille visible. 46 083 restent non vérifiables. Les 39 923 PDC liés sans calcul demandent surtout une qualification du temps facturé. Les diagnostics de distance et puissance sont des alertes, pas des équivalences.

Electroverse du 10 octobre totalise 89 991 lignes dont 83 445 rapprochées. 83 442 donnaient un montant avant correction et 83 263 après. Les 228 configurations modifiées concernent 173 identifiants PDC. Le reçu du lot 223 n'autorise aucune conclusion sur les prix individuels. Le détail brut récent reste inaccessible.

Les 26 PDC E.Leclerc donnent un montant sur les deux voies. ZZWN2 et RGQV2 donnent 1,25 EUR chacune. Carrefour Leborgne a huit références FRALLEGO avec grille de site Electra et huit FREVCE avec offre Electroverse. La similitude des suffixes ne suffit pas pour transférer les tarifs. Les trois prises M2108 perdent leur zéro Electroverse sans preuve de gratuité. Les autres offres sont conservées.

## Rejeu depuis la racine Production

Utiliser un dossier temporaire neuf. Le moteur initial est extrait du commit de base.

```bash
work=$(mktemp -d)
python scripts/audit_fr_emsp_inputs.py "$work"
cp runtime-owned/assets/v9/offer-engine.js runtime-overrides/assets/v9/{pricing-engine,session-engine}.js "$work/"
git show ed95c2bbaf1cc24e0b86902df9b9167751a0725b:runtime-overrides/assets/v9/session-engine.js > "$work/before.js"
node --max-old-space-size=4900 scripts/audit-fr-emsp.cjs "$work" "$work" "$work"
node scripts/replay-fr-emsp.cjs "$work" "$work"
node --test tests/fr-emsp-zero.cjs tests/v9-{offer-evse-scope,tariff-lanes,strict-ranking,pricing-time-zone}.test.mjs
```
