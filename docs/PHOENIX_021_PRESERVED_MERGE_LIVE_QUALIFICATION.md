# PHOENIX-021 — Stratégie de fusion préservée

Base : `30384ae1e173d3abb2ac04f57de93da6795d18d0`. `main` actuel : `ede1b783da106e963b4d4a9ca9adb4823dce9718`.

La comparaison des arbres montre que `main` supprime plusieurs contrôles PHOENIX (réducteur, state manager durci, runner long, tests et rapports) sans conflit textuel apparent. La stratégie sûre est donc une fusion par étapes avec liste blanche des modules/rapports/tests indispensables et arrêt immédiat si un contrôle disparaît. Aucun merge automatique n'est effectué.

Le test PHOENIX-021 échoue si le réducteur, RiskGuard, checkpoints, verrous, runner, workflow Heartbeat ou configuration DRY_RUN disparaissent. Il reproduit également la suppression observée de `src/transaction_recovery.py` et `scripts/long_dry_run.py` dans `origin/main`.

Qualification LIVE : aucun ordre, secret ou accès Binance n'est utilisé; le candidat reste DRY_RUN. Décision de fusion : NO-GO jusqu'à une intégration manuelle préservant l'intégralité des contrôles. Compilation et suite complète à exécuter sur ce candidat avant toute revue finale.
