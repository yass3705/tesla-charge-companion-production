# Raccord des données publiques France — recette hors production

La base publique au tip `683c03380961ece3e0fe5e702b9945928a92d855` cible `d58ae1f5eebfb8e95f6d308f70b70e8639315d1f`. Le shell réellement déployé par le run **50411484641** annonce **2026-12-19-r50409687671**, moteur `fa78c1ce5b1c38a460d00cfaf352d82161b46f42386c8c911346944c180d6cf6`. Le SHA du manifeste Pages est `2b2f8d9d6f460c33b8e5d14f7acffb58c2bf269166e811af5c8abb1a6f47e28d`.

Le script de qualification compare les 2 185 empreintes de données. Le seul fichier différent est `snapshot-inputs/FR/irve-source-review.json.gz`, octets vérifiés sur Pages. 84 fichiers offres REVE et 86 fichiers d’identité Espagne sont préservés, aucune suppression. SHA du manifeste candidat : `bb9b4d38d93b1460b3a0c4501955f296dcd0e0b5243e26deb658f3b83f9d0ef2`.

## Rejeu réel REVE, sans publication

- Run Data Lab **50417443393**, artefact actif **17280645122** (ZIP SHA-256 `d311593fda5cd83b009cd4245bc8aa91f2a876a311e9b003410cf3cf7796f765`).
- Les 84 fichiers d’offres Espagne de la base exacte ont été revérifiés. Le script de production `stage_reve_public_delta.py` a relu hors ligne les réponses GitHub exactes, le ZIP authentifié et le pont d’identité #628 exact. Aucun appel au fournisseur.
- Le script et le writer de production non modifiés ont appliqué le delta à une copie de travail : **8 tarifs changés, 28 753 offres avant et après**, neuf fichiers REVE modifiés dont l’index. Aucun changement de France, d’une autre source, de moteur, de snapshot ou de l’ensemble des chemins énumérés. Ce test local ne modifie aucun pointeur distant.

Reste à qualifier le chemin de synchronisation GitHub : publier séparément le seul candidat France rattaché à la base actuelle, via le verrou partagé `v9-public-data-publication` et une comparaison du tip attendu, puis vérifier un delta REVE réellement chargé par le site. Si l’un des deux manifests ou le tip évolue, requalifier le couple courant. Pas de publication depuis cette branche, pas de changement du garde-fou EVGO et pas d’arrêt de la collecte.
