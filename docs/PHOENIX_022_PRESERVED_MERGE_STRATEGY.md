# PHOENIX-022 — Stratégie de fusion préservée

## Objectif

Préserver intégralement les contrôles PHOENIX-001 à PHOENIX-021 tout en analysant la divergence avec `main`, sans fusion automatique ni activation LIVE.

## Diagnostic

`main` actuel est `a403220a42cbbd5ebd1b2cf9565a9ec5b8a757b`. Par comparaison d'arbres avec `b9d4d9553ea8c3b37fb0825e161f5dec02982f82`, il supprime `src/transaction_recovery.py`, `scripts/long_dry_run.py`, `src/rollback.py`, les tests PHOENIX et les rapports de qualification, et retire le workflow de simulation. L'absence de conflit textuel vient de chemins supprimés/modifiés par la branche de production : Git considère ces opérations compatibles alors qu'elles détruisent des contrôles sémantiques.

## Stratégie

1. Sauvegarder les SHA et arbres des deux références.
2. Construire une copie candidate hors `main`.
3. Comparer `git ls-tree` et les fonctions sensibles avant chaque étape.
4. Appliquer les changements de `main` par petits lots, jamais par fusion aveugle.
5. Exécuter `scripts/check_preservation.py`; toute suppression, remplacement sémantique ou contrôle LIVE/DRY_RUN absent provoque un échec immédiat.
6. Conserver les tests, rapports, réducteur, checkpoints, registres, verrous et runner; arrêter en cas d'ambiguïté.

## Qualification

Le candidat local reste DRY_RUN et les barrières LIVE sont testées par mocks. Les campagnes 1k/5k/10k, rejouages, rollback falsifié, Telegram en erreur et Binance 451 proviennent des tests PHOENIX précédents; aucun service réel n'est contacté.

Validation finale : `171 passed`, compilation `src tests scripts` réussie. Verdict stratégie de fusion : **NO-GO automatique**, revue humaine obligatoire. DRY_RUN : GO conditionnel. LIVE : NO-GO absolu.
