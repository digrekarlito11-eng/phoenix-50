# PHOENIX-008 — Reprise transactionnelle et comptable complète

## Sources

- Commit source : 710d1fd0f81a54faa3ec87b317ba82c9140b6698.
- Branche : development/phoenix-008-transaction-recovery.

## Conception

Le module src/transaction_recovery.py fournit le réducteur pur reduce_transaction. Il reçoit un état et un journal avant opération, une intention et un résultat immuable. Il retourne un nouvel état, un nouveau journal et un identifiant de transaction. BUY et SELL sont traités avec frais, quantités, solde USDT et realized_pnl_usd. Les arguments reçus ne sont jamais modifiés. Un event_id déjà présent rend l’application idempotente.

Les nouvelles intentions conservent recovery_context avec state_before, trades_before, symbole, côté, montant canonique, event_id, client_order_id et templates métier. Au redémarrage, une intention PREPARED ou SUBMITTED dont le registre contient EXECUTED est vérifiée par fingerprint, réduite sans exécuteur, persistée via checkpoint puis finalisée. Une intention sans contexte ou sans résultat reste bloquée avec diagnostic explicite.

Le registre et le checkpoint restent protégés par l’ordre heartbeat.lock puis simulated_orders.lock. Les écritures JSON sont atomiques et allow_nan=False. Le registre durable est la source du résultat d’exécution, tandis que le checkpoint persiste le portefeuille et le journal ensemble.

## Validation

La suite complète compte 131 tests réussis.

- PHOENIX-002 : 11 réussis.
- PHOENIX-003 : 7 réussis.
- PHOENIX-004 : 11 réussis.
- PHOENIX-005 : 9 réussis.
- PHOENIX-006 : 13 réussis.
- PHOENIX-007 : 21 réussis.
- PHOENIX-008 : 5 réussis.

Les tests PHOENIX-008 couvrent les réductions BUY et SELL, frais et realized_pnl, immutabilité, idempotence, incohérences de résultat, reprise PREPARED depuis EXECUTED et intentions historiques incomplètes.

## Limites

Une intention historique sans recovery_context ne peut pas être reconstruite sans inventer de données et reste donc bloquée. Les frontières de panne réseau Binance ne sont pas exercées et LIVE reste interdit. La coordination inter-runner dépend toujours de GitHub Actions, tandis que flock couvre le système de fichiers local.

## Décisions

- Fusion : GO.
- Simulation longue DRY_RUN : GO, avec arrêt sûr sur contexte incomplet.
- LIVE : NO-GO.

Recommandation PHOENIX-009 : qualifier séparément le rapprochement externe Binance en lecture seule et conserver la machine LIVE bloquée jusqu’à cette qualification.
