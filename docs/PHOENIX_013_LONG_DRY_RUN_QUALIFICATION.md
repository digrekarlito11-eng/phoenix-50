# PHOENIX-013 — Qualification longue DRY_RUN

Runner borné : `scripts/long_dry_run.py`. Il utilise une graine fixe, un scénario sans réseau et le même `reduce_transaction` que le bot. Chaque cycle vérifie solde/position, unicité des événements, cohérence des reprises et limite d'une position.

Campagnes avec seed `20261204` :

| cycles | BUY | SELL | frais | P&L brut | P&L net | crash/reprises/rejeux | invariants |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 000 | 100 | 100 | 2.000000 | 5.434013 | 3.434013 | 5/5/5 | 1 000 |
| 5 000 | 500 | 500 | 10.000000 | 19.550370 | 9.550370 | 27/27/27 | 5 000 |
| 10 000 | 1 000 | 1 000 | 20.000000 | 50.800006 | 30.800006 | 54/54/54 | 10 000 |

Les trois campagnes se terminent sans erreur ni arrêt prématuré. Métabolisme simulé : 0.0 USD (runner comptable isolé, sans heartbeat réseau). Aucun secret, proxy, clé Binance ou workflow de production n'est utilisé.

Validation locale : `python -m pytest -q` et `python -m compileall -q src tests`. LIVE reste NO-GO; aucune fusion de PR #26 n'est effectuée.
