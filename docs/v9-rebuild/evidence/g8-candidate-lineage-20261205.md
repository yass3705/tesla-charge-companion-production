# G8 — filiation du candidat, contrôles préliminaires

G8 **en cours**. Code de recette `807ddae1cdd7b6d8958fef8b8b5b45fe0a3482de`,
paquet local `fcd75fcff55d9d93f43c18dea57ce76042a65172a75fc4ebf626d1a397499645`.
Le manifeste intégral confirme que seuls les trois modules prix/session/interface
diffèrent du [brouillon de référence](https://6b116b372a2e92a464254044--tcc-v9-preproduction-20261028.netlify.app).
Le bundle de données est `4af0ba2ab62f820889020866b69068d4c0a2ac3959110f01bddb5662422029b3`
(42 sources admises dans ce paquet). Aucun nouveau tarif ou statut n’est admis
par un changement d’interface.

## Relecture des entrées exactes

Le [run Data Lab 47107871283](https://github.com/yass3705/tesla-charge-companion-data-lab/actions/runs/47107871283), première tentative, main `7cd76625`,
est la filiation inscrite au [reçu du brouillon](../evidence/private-scheduled-preview-20261203.json).
Les ZIP suivants ont été retéléchargés et contrôlés le 5 décembre :

- Dérivation 15720488072, SHA-256 `68cfa4b066b4b6df101b97cd86f778292c1e0c11d4f947cd4d82176101c1a948` :
  CRC et 320 empreintes du manifeste d’état vérifiées ; le manifeste rattache
  l’ensemble au run exact, 136 reçus appliqués.
- Import isolé 15720209546, SHA-256 `cea5de58af1d6607182c1cdc37a19ae9ce3fc607f77d3da5f4e5bda52bc5adb8` :
  CRC, 2/29 candidats, 27 dispositions conservées. Les objets CH
  et DRIVECO sont identiques octet pour octet entre export et import, sans
  publication et sans admission runtime automatique. L’écart CH est
  explicitement retenu hors admission dans le reçu ; DRIVECO était identique.
- Collecte La Borne Bleue 15720747225, SHA-256 `0f50847cba826a2a49532894d2f6fe2c6ff40b0714c988919c0137473d85afa0` :
  CRC, une tentative complète, objet gzip de 34 329 octets, SHA-256
  `58acfcc6f5cf9a3a19fdf70c3ff7510f34a18a26f74cd6bb15925f016a29d55b`,
  contenu JSON lisible. Le reçu d’admission conserve la portée exacte des
  2 364 offres admissibles et des 12 DC incalculables.

La vérification ne transforme pas les autres nouveaux imports Data Lab en
données servies. Pas de nouvelle collecte pour cette relecture.

## Isolation et rollback

Les manifestes des brouillons [de référence](https://6b116b372a2e92a464254044--tcc-v9-preproduction-20261028.netlify.app),
[de rollback 1](https://6b1092f0b4f9f752fd7dcb81--tcc-v9-preproduction-20261028.netlify.app)
et [de rollback 2](https://6b108d44080c2b968639e966--tcc-v9-preproduction-20261028.netlify.app)
répondent HTTPS 200 et `noindex, nofollow`. Le site public de référence
répond 200 et les SHA-256 de `index.html` et `manifest.json` restent
respectivement `36ded0763fd1dac257b2e019180730e9ed0d3a6668705a5b14fdcee3a3c37aa1`
et `965a4570ec9724cdcfeeace9f927107e3619b5c127622a2b5c43cde8259237e9`.

**Reste :** intégration Firefox sur le candidat local exact, vérification
par famille représentative, préparation du nouveau brouillon distant sans
changer le site public, vérification exacte du manifeste servi et recette
distante. Aucun PASS G8/G9 et aucune publication dans cette preuve.
