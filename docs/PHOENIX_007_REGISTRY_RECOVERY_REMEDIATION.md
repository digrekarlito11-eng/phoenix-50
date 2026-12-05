# PHOENIX-007 — Durcissement du registre et de la reprise DRY_RUN

## Sources

- Commit de production : 1aaae120fbd30c9041b93a92b550817ea2968daa.
- Audit PHOENIX-006 importé : 2291b6360e285ab5cce4a38aca1767218a9ff208.
- Branche : development/phoenix-007-registry-recovery-remediation.

## Corrections

PHX006-01 est corrigé par simulated_orders.lock et StateManager.registry_lock, basé sur fcntl.flock. execute_simulated_order acquiert désormais ce verrou pour toute la séquence lecture, vérification, exécution et écriture. L’ordre de verrouillage est heartbeat.lock puis simulated_orders.lock. Aucun fichier de verrou n’est supprimé.

PHX006-02 est corrigé par une validation complète du document et de chaque entrée. Les états sont limités à PREPARED et EXECUTED, les identifiants, fingerprints, timestamps, côtés, montants et résultats sont contrôlés, les secrets sont refusés et les nombres non finis sont rejetés. Les écritures utilisent allow_nan=False.

PHX006-03 est corrigé par normalize_amount, fondée sur Decimal. 5, 5.0, "5" et "5.000" produisent la représentation canonique "5". Les valeurs non finies, booléennes, nulles, négatives ou ambiguës sont refusées. Cette forme est utilisée par le fingerprint.

PHX006-04 est durci par un recovery_context persistant dans les nouvelles intentions. Les intentions anciennes sans contexte restent bloquées explicitement et ne sont jamais rejouées. Les résultats déjà enregistrés sont réutilisés par client_order_id sans second exécuteur. Les snapshots CONFIRMED et COMMITTED restent idempotents.

## Résultats

- Suite complète : 126 tests réussis.
- PHOENIX-002 : 11 réussis.
- PHOENIX-003 : 7 réussis.
- PHOENIX-004 : 11 réussis.
- PHOENIX-005 : 9 réussis.
- PHOENIX-006 : 13 réussis.
- PHOENIX-007 : 21 réussis.

Les tests de concurrence couvrent deux processus et vingt processus pour le verrou, des identifiants identiques et différents pour le registre, les écritures atomiques, les schémas invalides, la normalisation Decimal, les valeurs non finies, les secrets et le refus LIVE.

## Compatibilité et limites

Un registre absent est migré en document vide. Les anciens state.json, trades.json et intentions sans recovery_context restent lisibles. Une intention historique sans contexte de reconstruction s’arrête sûrement avec diagnostic, sans nouvelle exécution. Le rapprochement d’une intention PREPARED ou SUBMITTED déjà exécutée dépend d’un recovery_context complet et ne doit jamais inventer de données historiques.

## Recommandations

PHX006-01, PHX006-02 et PHX006-03 sont corrigés. PHX006-04 est sécurisé contre le rejeu et conserve un arrêt explicite lorsque le contexte historique est insuffisant.

Recommandation PHOENIX-008 : ajouter une reconstruction métier complète des achats et ventes depuis recovery_context, avec tests de comptabilité à chaque frontière de panne. La simulation longue reste autorisée en DRY_RUN avec arrêt sûr sur contexte incomplet. LIVE reste NO-GO jusqu’à qualification Binance séparée.

Décision de fusion : GO. Décision de simulation longue : GO en DRY_RUN avec arrêt sûr documenté. Décision LIVE : NO-GO.
