# PHOENIX-011 — Publication, correction et validation

## Référence

Branche créée depuis PHOENIX-009B `e589e31ecb16aaf6777a67e833f40849db29e13f`, sans modification de `main`.

## Correction

`SurvivalEngine.execute_euthanasia()` utilise désormais `src.transaction_recovery.reduce_transaction()` pour chaque liquidation complète ou partielle. Les frais d'entrée restants, frais de sortie, P&L, solde et position sont donc calculés par le même réducteur que la reprise. Chaque liquidation reçoit un `event_id` et un `client_order_id` durables; le checkpoint est vérifié avant nettoyage.

Les tests PHOENIX-011 couvrent liquidation, rejeu idempotent, montants Decimal (`5`, `5.0`, `"5"`, `"5.000"`), NaN/infinis/booléens/négatifs, corruption de checkpoint et intention PREPARED incomplète.

## Validation

Commandes exécutées :

```text
.venv/bin/pytest -q
python -m compileall -q src tests
```

Résultat : **149 passed, 0 failed, 0 skipped**, 38,38 secondes; compilation réussie. Aucun accès réseau Binance d'écriture et aucun workflow Heartbeat n'ont été déclenchés.

## Limites et décision

Le flux normal de `main.py` conserve encore une fonction historique `commit_fill` et des mutations de position antérieures à l'appel du réducteur. La centralisation complète de tous les chemins BUY/SELL ordinaires reste donc à finaliser dans PHOENIX-012; ce résidu est P1. La simulation longue n'a pas été lancée car aucun runner local sûr et borné n'est fourni dans le dépôt; seul le DRY_RUN a été testé.

Verdict branche : **NO-GO conditionnel P1**. Verdict PR vers `main` : brouillon uniquement, ne pas fusionner. Verdict simulation longue : NO-GO en l'absence de runner reproductible. Verdict LIVE : **NO-GO absolu**.

Aucun secret, réglage GitHub, paramètre LIVE, fichier de `main` ni ordre réel n'a été modifié.
