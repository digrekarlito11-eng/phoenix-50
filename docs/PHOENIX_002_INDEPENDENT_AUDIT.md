# PHOENIX-002 — Audit indépendant des contrôles financiers

## Périmètre et méthode

Commit audité : 2347510bef9b77062141eaaa13c0485923a78b61.

Branche d’audit : audit/phoenix-002-risk-controls.

Base de production : development/phoenix-001-risk-controls.

Environnement : Python 3.12, pytest 9.2, Linux, mode DRY_RUN. Aucun heartbeat opérationnel n’a été lancé et aucun secret n’a été lu.

Commandes exécutées :

    .venv/bin/python -m pytest -q
    .venv/bin/python -m pytest -q tests/test_phoenix002_adversarial.py

Les tests historiques ont donné 54 réussites et 0 échec. Les tests indépendants ont donné 8 réussites et 3 échecs sur 11 tests. Les échecs sont des assertions adverses attendues et reproductibles.

## Anomalies

### PHX002-01 — Future transaction prise en compte par le cooldown

Sévérité : P1.

Fichier/fonction : src/risk_guard.py, RiskGuard.evaluate.

Précondition : deux ventes avec realized_pnl_usd négatif, dont une horodatée dans le futur.

Reproduction : tests/test_phoenix002_adversarial.py::test_old_loss_is_excluded_and_future_loss_is_excluded.

Résultat attendu : une transaction future est exclue de toutes les fenêtres et contrôles temporels.

Résultat observé : la future transaction est exclue des fenêtres de pertes, mais reste dans closed_with_pnl et déclenche le cooldown de pertes consécutives.

Impact financier : suspension d’achats non déterministe selon une donnée future.

Correction minimale : filtrer les transactions sur timestamp <= now_utc avant le calcul du cooldown.

### PHX002-02 — Déduplication destructive des clôtures sans identifiant

Sévérité : P1.

Fichier/fonction : src/risk_guard.py, RiskGuard._unique_closed_trades.

Précondition : deux exécutions réelles distinctes sans trade_id, avec contenu identique.

Reproduction : tests/test_phoenix002_adversarial.py::test_distinct_identical_legacy_closures_are_both_counted.

Résultat attendu : les deux transactions restent comptabilisées.

Résultat observé : la clé de secours timestamp, symbol, action, quantity, realized_pnl_usd supprime la seconde transaction si son contenu est identique.

Impact financier : pertes réalisées sous-comptées, seuils 0,75 USD et 1,50 USD contournables.

Correction minimale : utiliser un identifiant d’événement stable généré lors de l’écriture historique. Ne pas dédupliquer deux lignes sans identifiant par égalité de contenu.

### PHX002-03 — Mutation de l’état par une évaluation pure

Sévérité : P2.

Fichier/fonction : src/risk_guard.py, RiskGuard.evaluate.

Précondition : real_binance_equity_usd supérieur au sommet mémorisé.

Reproduction : tests/test_phoenix002_adversarial.py::test_evaluation_does_not_mutate_caller_state.

Résultat attendu : une évaluation ne modifie pas le dictionnaire fourni.

Résultat observé : historical_highest_equity_usd est modifié directement pendant evaluate.

Impact financier : mutation non persistée possible en cas de refus, d’exception ou d’exécution concurrente.

Correction minimale : calculer le sommet dans une valeur de sortie dédiée, puis le persister dans une transaction de cycle unique.

### PHX002-04 — Absence de verrouillage inter-Heartbeat

Sévérité : P0.

Fichier/fonction : src/main.py, run_heartbeat, et src/state_manager.py.

Précondition : deux processus démarrent avec le même state.json et lisent avant leurs écritures.

Reproduction statique : run_heartbeat ne prend aucun verrou de fichier ou verrou inter-processus. Les écritures atomiques ne sérialisent pas la décision et l’appel d’ordre.

Résultat attendu : un seul achat et un état cohérent.

Résultat observé : deux processus peuvent observer zéro position et appeler chacun place_market_buy avant l’écriture de l’autre.

Impact financier : deux achats, dépassement de la position unique, frais et portefeuille divergents.

Correction minimale : verrou distribué ou verrou de fichier acquis avant la récupération du checkpoint et conservé jusqu’à la persistance de l’état et du journal.

### PHX002-05 — Rejeu financier possible entre ordre externe et checkpoint

Sévérité : P0.

Fichier/fonction : src/main.py, commit_fill.

Précondition : l’ordre est accepté, puis le processus tombe avant la persistance complète du checkpoint.

Reproduction statique : place_market_buy ou place_market_sell précède save_trade_checkpoint. Aucun rapprochement d’un order_id déjà exécuté n’est effectué avant un rejeu.

Résultat attendu : une reprise idempotente sans ordre ni frais supplémentaire.

Résultat observé : une nouvelle exécution peut être soumise après redémarrage si l’ordre externe a réussi mais que le checkpoint est absent.

Impact financier : double exécution, frais en double et divergence entre portefeuille local et venue.

Correction minimale : persister une intention avec identifiant idempotency avant l’appel externe, puis rapprocher cet identifiant avant tout rejeu.

## Limites

Les défauts P0 de concurrence et de rejeu ont été établis par inspection des chemins d’écriture, sans déclencher d’ordre. Aucun secret, appel réseau opérationnel, workflow GitHub ou paramètre GitHub n’a été utilisé. Les contrôles Binance et Gemini réels ne sont pas validés par cet audit.

## Verdict

**FAIL**

Décision : **NO-GO** pour poursuivre la simulation tant que PHX002-04 et PHX002-05 ne sont pas corrigés. Les contrôles de seuil, de drawdown, de confiance, de données invalides et de sorties restent démontrés dans les cas unitaires couverts, mais ils ne compensent pas les risques d’exécution concurrente et de rejeu.
