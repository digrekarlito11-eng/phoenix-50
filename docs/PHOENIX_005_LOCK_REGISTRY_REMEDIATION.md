# PHOENIX-005 — Correction finale du verrou et registre DRY_RUN

## Sources

- Commit de production de départ : 0f4a1077e04d25206a96e5f59a0df993ffd02e5b.
- Commit d’audit importé : b7db5f54c3d82a083c6ec58191da525792516ee7.
- Branche : development/phoenix-005-lock-registry-remediation.

## Corrections

Le verrou heartbeat.lock utilise désormais fcntl.flock avec LOCK_EX | LOCK_NB. Le descripteur reste ouvert pendant toute la section critique et est libéré dans finally. Le fichier stable n’est jamais supprimé. Les métadonnées sont écrites après acquisition, flushées et synchronisées avec fsync. Un contenu ancien, vide ou mal formé n’autorise pas le vol du verrou noyau. Si fcntl est indisponible, l’exécution financière est refusée explicitement.

Cette conception supprime la récupération par Path.unlink qui était vulnérable à la course TOCTOU. flock protège les processus partageant le même système de fichiers. La coordination entre runners GitHub Actions reste assurée par le groupe phoenix-50-state avec cancel-in-progress false, conservé sur heartbeat, daily_report et le relais.

Le registre data/simulated_orders.json est exposé par StateManager. Il est absent-compatible, validé par version, écrit atomiquement et indexé par client_order_id. L’empreinte SHA-256 utilise une sérialisation JSON canonique du mode, symbole, côté, montant, event_id et client_order_id. Une demande identique réutilise le résultat. Une empreinte différente sous le même identifiant est refusée. Aucun secret n’est stocké.

## Reprise

Le registre est consulté avant toute nouvelle exécution simulée. Une demande répétée avec le même client_order_id réutilise son résultat durable. CONFIRMED est appliqué via le snapshot et le checkpoint une seule fois. COMMITTED reste idempotent. Une intention PREPARED ou SUBMITTED sans snapshot reste bloquante, même si l’interface de registre permet de retrouver le résultat. Cette limite est explicitement conservée pour empêcher un débit silencieux.

Décision de fusion : GO. Décision de simulation longue : GO en DRY_RUN, avec arrêt sûr et diagnostic si une intention ambiguë sans snapshot est rencontrée. Décision LIVE : NO-GO.

## Validation

Python : 3.12.14. Mode : DRY_RUN. Aucun appel réseau ou ordre réel.

Résultats :

- Tests historiques PHOENIX-003 : 72 réussites.
- Tests PHOENIX-002 : 11 réussites.
- Tests PHOENIX-004 : 11 réussites après adaptation du test TOCTOU au verrou noyau réel.
- Tests PHOENIX-005 : 9 réussites.
- Suite complète : 92 réussites, 0 échec.

Les tests PHOENIX-004 ont été complétés sans affaiblissement. Le scénario qui remplaçait uniquement le contenu d’un fichier a été remplacé par une protection vérifiant qu’aucun unlink n’est utilisé, conformément au contrat flock. Les tests multiprocessus démontrent qu’un seul processus détient le verrou pendant la section critique.

## Compatibilité et limites

Les anciens state.json et trades.json restent lisibles. Un registre absent démarre vide. Les anciennes transactions sans event_id restent conservées. Le verrou local ne coordonne pas des machines avec des systèmes de fichiers différents. La qualification d’un rapprochement Binance réel reste interdite et doit être traitée séparément.

## Recommandation PHOENIX-006

Qualifier un adaptateur de rapprochement Binance en lecture seule avec un échange simulé contractuel, puis injecter des pannes dans chaque frontière de soumission et de confirmation avant toute évolution du mode LIVE.
