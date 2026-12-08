# PHOENIX-006 — Assurance indépendante finale du verrou et du registre DRY_RUN

## Sources et environnement

Commit audité : 1aaae120fbd30c9041b93a92b550817ea2968daa.

Branche : audit/phoenix-006-lock-registry-assurance.

Base : development/phoenix-005-lock-registry-remediation.

Python 3.12.14, pytest 9.2, Linux. Aucun secret, réseau réel, Binance, Gemini, Telegram ou Heartbeat opérationnel n’a été utilisé.

Commandes :

    .venv/bin/python -m pytest -q
    .venv/bin/python -m pytest -q tests/test_phoenix002_adversarial.py
    .venv/bin/python -m pytest -q tests/test_phoenix003_transactional.py
    .venv/bin/python -m pytest -q tests/test_phoenix004_transactional_assurance.py
    .venv/bin/python -m pytest -q tests/test_phoenix005_lock_registry.py
    .venv/bin/python -m pytest -q tests/test_phoenix006_lock_registry_assurance.py

## Résultats

Les suites historiques et précédentes passent :

- Suite complète avant les tests PHOENIX-006 : 92 réussites.
- PHOENIX-002 : 11 réussites.
- PHOENIX-003 : 7 réussites.
- PHOENIX-004 : 11 réussites.
- PHOENIX-005 : 9 réussites.

Les tests indépendants PHOENIX-006 comptent 13 tests, dont 6 réussites et 7 échecs.

## Anomalies

### PHX006-01 — Double exécution par accès concurrent direct au registre

Sévérité : P0.

Fichier/fonction : src/state_manager.py, StateManager.execute_simulated_order.

Deux StateManager distincts lisent le registre vide simultanément, exécutent chacun l’exécuteur et écrivent ensuite leur propre version. Le test test_direct_registry_concurrency_is_serialized_or_rejected observe deux appels à l’exécuteur.

Impact : double achat ou vente possible si cette API publique est appelée sans le verrou heartbeat. Le chemin principal acquiert le verrou, mais l’API elle-même n’impose pas cette propriété.

Correction minimale : intégrer le registre dans une API qui exige un verrou détenu, ou prendre le même flock dans execute_simulated_order avant le cycle load/execute/save.

### PHX006-02 — Validation de schéma incomplète

Sévérité : P1.

Fichier/fonction : src/state_manager.py, load_simulated_orders.

Des entrées incomplètes, status inconnus, résultats absents, montants négatifs et valeurs NaN sont acceptés par load_simulated_orders. Les tests test_incomplete_registry_entries_are_rejected et test_nonfinite_and_negative_order_entries_are_rejected échouent.

Impact : registre valide en apparence mais inexploitable ou incohérent à la reprise.

Correction minimale : valider chaque entrée, les champs obligatoires, les états autorisés, les types numériques finis et les bornes positives avant toute opération.

### PHX006-03 — Empreinte incohérente pour montants équivalents

Sévérité : P1.

Fichier/fonction : src/state_manager.py, _order_fingerprint.

Les représentations 5 et 5.0, ainsi que la chaîne numérique "5" et le nombre 5, produisent des empreintes différentes. Le test test_equivalent_numeric_amounts_have_same_fingerprint échoue.

Impact : une même demande sémantique peut être considérée comme différente, ou déclencher un refus d’idempotence inutile.

Correction minimale : normaliser les montants vers une représentation décimale canonique avant la sérialisation SHA-256. Refuser les chaînes ambiguës et les valeurs non finies.

### PHX006-04 — Reprise PREPARED/SUBMITTED sans snapshot indisponible

Sévérité : P1.

Fichier/fonction : src/state_manager.py, recover_intent.

Une intention PREPARED ou SUBMITTED avec un résultat EXECUTED dans le registre n’est pas reconstruite par recover_intent. L’intention sans snapshot reste bloquante.

Impact : absence de double débit, mais disponibilité transactionnelle insuffisante après une panne récupérable. La simulation longue peut rester arrêtée jusqu’à intervention manuelle.

Correction minimale : reconstruire un snapshot déterministe depuis l’intention, l’entrée de registre et l’état courant, puis appliquer ce snapshot une seule fois.

## Verrou et GitHub Actions

Les processus concurrents ne chevauchent pas la section protégée. Le fichier est stable, aucun unlink n’est utilisé et les métadonnées anciennes ou prétendument expirées ne contrôlent pas la possession kernel. Une mort du processus libère flock automatiquement.

heartbeat.yml, daily_report.yml et heartbeat-recovery-relay.yml utilisent phoenix-50-state avec cancel-in-progress false. Le relais peut attendre la libération du groupe avant que le Heartbeat demandé commence. Aucun interblocage durable n’a été observé. Le verrou local ne coordonne que les processus partageant le même système de fichiers.

## Frontières de panne et compatibilité

Les états CONFIRMED avec snapshot et COMMITTED sont idempotents dans les tests précédents. Les états PREPARED/SUBMITTED sans snapshot s’arrêtent sûrement. Le registre absent reste compatible. Les états historiques et trades sans event_id restent lisibles.

Les frontières d’écriture et la concurrence directe montrent toutefois que la protection complète dépend du verrou du moteur appelant. Le registre n’est pas intrinsèquement sérialisé et sa validation ne garantit pas encore l’absence de NaN ou de montants invalides.

## Verdict

**FAIL**

Décision fusion : **NO-GO**.

Décision simulation longue : **NO-GO** jusqu’à correction de PHX006-01 et PHX006-04. Une simulation courte DRY_RUN reste techniquement testable, mais elle ne constitue pas une assurance transactionnelle complète.

Décision LIVE : **NO-GO**.

Recommandation PHOENIX-007 : rendre l’API du registre intrinsèquement sérialisée, ajouter la validation stricte du schéma et implémenter la reconstruction PREPARED/SUBMITTED avant toute nouvelle qualification.
