# PHOENIX-004 — Qualification indépendante de la remédiation transactionnelle

## Périmètre

Commit audité : 0f4a1077e04d25206a96e5f59a0df993ffd02e5b.

Branche : audit/phoenix-004-transactional-assurance.

Base : development/phoenix-003-transactional-remediation.

Environnement : Linux, Python 3.12.14, pytest 9.2, mode DRY_RUN. Les tests n’utilisent aucun secret et aucun réseau réel.

Commandes :

    .venv/bin/python -m pytest -q
    .venv/bin/python -m pytest -q tests/test_phoenix002_adversarial.py
    .venv/bin/python -m pytest -q tests/test_phoenix003_transactional.py
    .venv/bin/python -m pytest -q tests/test_phoenix004_transactional_assurance.py

## Résultats

Suite historique complète : 72 réussites.

PHOENIX-002 : 11 réussites.

PHOENIX-003 : 7 réussites.

PHOENIX-004 indépendant : 9 réussites et 2 échecs sur 11 tests.

Les contrôles de temps, seuils financiers, drawdown, pureté de RiskGuard, refus LIVE, reprise d’intention de base, verrou valide, verrou malformé, expiration et compétition multiprocessus normale passent.

## Anomalies

### PHX004-01 — Course TOCTOU pendant la récupération d’un verrou expiré

Sévérité : P0.

Fichier/fonction : src/state_manager.py, StateManager.heartbeat_lock.

Précondition : le fichier heartbeat.lock est considéré expiré et un autre propriétaire le remplace entre la lecture de son contenu et unlink.

Reproduction : tests/test_phoenix004_transactional_assurance.py::test_expired_lock_recovery_cannot_delete_a_new_owner.

Résultat attendu : le nouveau verrou reste intact et la récupération échoue sûrement.

Résultat observé : le fichier remplacé est supprimé, puis un nouveau propriétaire est créé. La suppression peut donc viser un verrou qui n’appartient pas au processus récupérateur.

Impact : deux Heartbeats peuvent obtenir successivement le droit financier ou un verrou valide peut être détruit. Cela viole l’invariant de sérialisation.

Correction minimale : remplacer la suppression conditionnelle par une opération de récupération atomique qui compare l’identité inode/contenu au moment du retrait, ou utiliser un mécanisme de verrouillage noyau avec métadonnées séparées.

### PHX004-02 — Aucun registre simulé durable par client_order_id

Sévérité : P1.

Fichier/fonction : src/state_manager.py et src/main.py.

Précondition : reprise après état SUBMITTED sans snapshot, ou répétition d’un même client_order_id.

Reproduction : tests/test_phoenix004_transactional_assurance.py::test_client_order_id_has_durable_simulated_registry.

Résultat attendu : un registre durable permet de retrouver l’exécution DRY_RUN et empêche un second débit ou crédit.

Résultat observé : StateManager ne possède aucun chemin simulated_orders_path ni registre par client_order_id. L’intention conserve l’identifiant, mais l’exécution simulée ne l’enregistre pas séparément. Une intention SUBMITTED sans snapshot bloque avec une exception et ne peut pas être rapprochée.

Impact : une reprise après panne au mauvais moment ne peut pas démontrer l’idempotence d’exécution. La situation est bloquée de façon sûre, mais la reprise récupérable n’est pas qualifiée.

Correction minimale : ajouter un registre atomique DRY_RUN indexé par client_order_id, avec résultat immuable et rapprochement avant tout nouvel appel simulé.

## Concurrence et GitHub Actions

Dix processus concurrents n’obtiennent qu’un propriétaire pendant que le premier détient le verrou. Les verrous valides ne sont pas volés et les exceptions libèrent le verrou. La course de récupération expirée reste P0.

heartbeat.yml, daily_report.yml et heartbeat-recovery-relay.yml utilisent le groupe phoenix-50-state avec cancel-in-progress false. Le relais termine après avoir demandé le workflow heartbeat, ce qui peut créer un délai mais pas un interblocage observé. Le groupe GitHub coordonne les runners, tandis que le verrou local protège les processus partageant le même système de fichiers. Un verrou local seul ne coordonne pas des runners avec des stockages séparés.

## Intentions et frontières de panne

PREPARED sans snapshot et SUBMITTED sans snapshot bloquent l’action avec diagnostic. CONFIRMED avec snapshot est appliqué une fois par checkpoint et la seconde récupération est idempotente. COMMITTED est supprimé sans nouveau traitement. Les tests fournis ne couvrent pas un registre d’exécution simulée séparé, et les frontières réseau Binance ne sont pas exercées.

## Anciennes données et LIVE

Les anciennes lignes sans event_id restent lisibles et comptées. La migration du sommet est répétable dans les tests disponibles. Le point d’entrée rejette LIVE avant StateManager, verrou ou client externe. Aucun ordre, secret, Gemini, Binance ou Telegram réel n’a été utilisé.

## Limites

L’audit n’a pas modifié la production et n’a pas injecté d’ordre réel. Les deux échecs sont indépendants et reproductibles. Les frontières de panne qui dépendent d’un registre client simulé ne peuvent pas être qualifiées comme réussies en son absence.

## Verdict

**FAIL**

Décision fusion dans PHOENIX-001 : **NO-GO**.

Décision simulation longue : **NO-GO** tant que PHX004-01 n’est pas corrigé. La simulation courte reste testée avec 72 tests historiques passants, mais la course TOCTOU interdit une qualification financière.

Décision LIVE : **NO-GO**. LIVE doit rester bloqué jusqu’à qualification d’un rapprochement Binance réel et correction des défauts ci-dessus.
