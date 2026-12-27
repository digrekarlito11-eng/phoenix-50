# PHOENIX-015 — Gate de résilience opérationnelle

## Périmètre

Audit réalisé depuis `9cf11638843d15f7f36865b559445b2de717671c` sur les flux `main.py`, `transaction_recovery.py`, `state_manager.py`, `survival_engine.py`, `risk_guard.py`, le runner long et les deux workflows Heartbeat. Aucun workflow n'a été déclenché.

## Constats

- Le verrou `phoenix-50-state` est partagé par Heartbeat et le relais, avec `cancel-in-progress: false`; deux exécutions concurrentes sont donc sérialisées.
- Le relais ne pousse pas dans `main`; il lit son signal et demande un `workflow_dispatch` sur `main`.
- Le runner long n'importe aucun client réseau, secret, proxy, Telegram ou Gemini. Il utilise la graine `20261204`, est borné à 100000 cycles, vérifie les invariants à chaque cycle et injecte un rejeu tous les 37 cycles.
- Telegram ne retourne vrai qu'après HTTP OK, `ok=true` et `message_id` entier. Les réponses HTTP 400/429/503 et les réponses JSON incomplètes sont refusées.
- Le refus LIVE intervient avant construction du `StateManager` ou accès réseau.

Risque P2 : le workflow Heartbeat expose des secrets dans l'environnement même en DRY_RUN; le code de simulation ne les utilise pas pour des ordres, mais une réduction future de cette surface est recommandée. La réception Telegram sur téléphone reste invérifiable.

## Tests

Tests de résilience ajoutés : acceptation Telegram stricte, erreurs 400/429/503, refus LIVE avant réseau/état. Les tests historiques couvrent Gemini, proxy, Binance 451, reprise, verrous et registre.

Validation locale : `151 passed` avant ajout des tests PHOENIX-015; les tests ajoutés portent le total à 154. Compilation `python -m compileall -q src tests scripts` requise. Aucun secret ou service externe n'a été contacté.

## Décision

Gate technique : **GO conditionnel** en DRY_RUN. Fusion vers `main` : non effectuée et non autorisée par cette mission. LIVE : **NO-GO**. Les limites restantes sont documentées comme P2 (surface d'environnement des secrets et réception Telegram non observable).
