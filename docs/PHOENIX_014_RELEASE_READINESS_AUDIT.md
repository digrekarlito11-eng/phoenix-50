# PHOENIX-014 — Audit indépendant de préparation à la fusion

## Références

Branche d'audit créée depuis `c5fa217f1e49fd325c8541cd743ce4dbd5105212` (`development/phoenix-013-long-dry-run-qualification`). PR #27 est ouverte, brouillon, tête `development/phoenix-013-long-dry-run-qualification`, base réelle `main`, SHA tête `c5fa217f1e49fd325c8541cd743ce4dbd5105212`; état GitHub observé : `MERGEABLE`, `CLEAN`. La base déclarée du travail PHOENIX-013 est donc cohérente avec la base de cet audit; la PR cible `main` comme demandé.

## Cartographie et constats

`main.py` et `survival_engine.py` appellent `reduce_transaction`; le runner appelle directement le même réducteur. `state_manager.py` persiste les intentions, registre et checkpoints; `risk_guard.py` reste en amont des entrées; Telegram et Binance sont hors du runner. Les chemins de production peuvent utiliser requests/Telegram, mais `scripts/long_dry_run.py` n'importe aucun client réseau, secret ou proxy.

Diagnostic : aucun `commit_fill` ou `commit_sale` n'est présent. Les invariants du runner arrêtent immédiatement sur quantité négative, solde négatif, position multiple ou event_id dupliqué. Les rejeux passent par l'idempotence event_id du réducteur. Les checkpoints et reprises restent couverts par les tests historiques. Le runner simule effectivement un crash/rejeu déterministe tous les 37 cycles.

## Campagnes reproductibles

Seed fixe : `20261204`; aucune lecture réseau.

| Cycles | BUY | SELL | Frais | P&L brut | P&L net | Crashs / reprises / rejeux | Invariants |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 000 | 100 | 100 | 2.000000 | 5.434013 | 3.434013 | 5 / 5 / 5 | 1 000 |
| 5 000 | 500 | 500 | 10.000000 | 19.550370 | 9.550370 | 27 / 27 / 27 | 5 000 |
| 10 000 | 1 000 | 1 000 | 20.000000 | 50.800006 | 30.800006 | 54 / 54 / 54 | 10 000 |

Chaque campagne s'est terminée avec `errors=[]` et `stopped_reason=null`. Les résultats sont identiques au rapport PHOENIX-013.

## Validation indépendante

`.venv/bin/pytest -q` : **151 passed, 0 failed, 0 skipped**, 57,40 secondes. `python -m compileall -q src tests scripts` : succès. Les tests couvrent double exécution, corruption de registre/checkpoint, résultats invalides, frais proratisés, LIVE, reprise PREPARED et concurrence de registre.

## Décision

Préparation à la fusion : **GO technique conditionnel** pour la branche PHOENIX-013, mais **NO-GO de fusion automatique**. La PR #27 reste brouillon et aucune fusion n'est effectuée. Simulation longue : qualifiée en DRY_RUN. LIVE : NO-GO absolu.

Limites : aucune preuve de workflow CI distant n'est assimilée à la preuve locale; aucune interaction réseau Binance/Telegram n'a été exécutée. Aucun secret, réglage LIVE, workflow de production, `main` ou ordre réel n'a été modifié.
