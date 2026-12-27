# PHOENIX-024 — Dossier de décision de fusion

## Résumé exécutif

Le candidat `d1c2ce98b11e87e7e73f53eade57a43997b85f1e` a été audité contre `main` réel `6358671465f00ee674d9178251efba8a8dec78b5`. La répétition obligatoire `git merge --no-commit --no-ff origin/main` s'est terminée sans conflit textuel puis a été annulée immédiatement. Le candidat conserve ses contrôles; la décision de fusion reste humaine et **NO-GO automatique**.

## Manifeste critique

| Fichier | SHA candidat | SHA main | Statut/action | Risque / décision |
|---|---|---|---|---|
| `src/transaction_recovery.py` | `f22fc105…` | absent | conservé, main le supprime | P0; préserver obligatoirement |
| `src/state_manager.py` | `ba04f09a…` | `d94c0256…` | modifié | P1; revue fonctionnelle |
| `src/risk_guard.py` | `2bfe38c0…` | `00ceac27…` | modifié | P1; comparer limites |
| `scripts/long_dry_run.py` | `8ea08f11…` | absent | conservé | P0; préserver |
| `scripts/check_preservation.py` | `1083e424…` | absent | conservé | P0; gate requis |
| `.github/workflows/heartbeat.yml` | `b34f4871…` | `dcbaea8e…` | modifié | P1; revue humaine |

Les SHA complets sont reproductibles avec `git hash-object` et `git ls-tree origin/main`. Les rapports, tests PHOENIX et `src/rollback.py` sont également absents de main mais présents dans le candidat.

## Méthode et résultats

Gate de préservation exécuté avant/après la simulation : OK. Fusion testée puis `git merge --abort`; aucune écriture durable de fusion. Suite : **174 passed, 0 failed, 0 skipped**, 52,01 s; compileall réussi. Campagnes seed `20261204` : 1k (100/100, 5 crashs/reprises/rejeux, 1k invariants), 5k (500/500, 27, 5k invariants), 10k (1000/1000, 54, 10k invariants), toutes sans erreur.

## Échecs, limites et rollback

La fusion directe est refusée non pour conflit textuel, mais parce que main représente une lignée qui retire des contrôles PHOENIX. Les contrôles GitHub distants et les services Binance/Gemini/Telegram réels n'ont pas été sollicités. Rollback : `git merge --abort` avant commit; sinon restaurer la branche candidate par SHA, sans force-push ni modification de main.

## Checklist humaine obligatoire

- comparer chaque SHA du manifeste;
- exécuter le gate de préservation sur l'arbre final;
- vérifier les contrôles LIVE/DRY_RUN et secrets;
- revoir les workflows et permissions;
- vérifier les tests requis et la CI;
- approuver explicitement tout rapprochement de `main`.

Verdicts : préservation fichiers **GO**; contrôles **GO conditionnel**; tests **GO**; DRY_RUN **GO conditionnel**; qualification LIVE réelle **NO-GO**; candidat release **NO-GO avant revue**; fusion main **NO-GO**; trading LIVE **NO-GO absolu**.
