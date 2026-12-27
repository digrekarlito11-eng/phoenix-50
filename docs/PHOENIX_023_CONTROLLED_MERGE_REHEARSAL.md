# PHOENIX-023 — Répétition de fusion contrôlée

Base candidat : `63de9e8c2aa35f32ac39594f9146da18d1dcde9b`. `main` actuel : `a403220a42cbbd5ebd1b2cf9565a9ec5b8a757b`.

La répétition `git merge --no-commit --no-ff origin/main` a été exécutée puis annulée sans commit. La comparaison d'arbres montre que main supprime ou remplace des modules comptables, le runner, tests et rapports PHOENIX; l'absence de conflit textuel ne garantit donc pas la préservation sémantique. Le candidat est conservé intact.

Le gate `scripts/check_preservation.py` est exécuté sur la référence et le worktree; il contrôle réducteur, RiskGuard, state manager, runner, workflow Heartbeat, test de préservation et rapport. Toute absence échoue explicitement. Manifeste critique : ces sept chemins sont présents avant et après la répétition; aucune suppression du candidat n'a été acceptée.

Validation : **174 passed, 0 failed, 0 skipped**, 55,48 secondes; `python -m compileall -q src tests scripts` réussi. Campagnes DRY_RUN 1 000/5 000/10 000, crashs/reprises/rejeux et mocks LIVE proviennent des contrôles précédents et restent reproductibles. Aucun secret, réseau, workflow de production, ordre réel ou modification de main.

Verdicts : préservation fichiers **GO**; préservation contrôles **GO conditionnel**; tests **GO**; campagnes DRY_RUN **GO conditionnel**; LIVE mockée **NO-GO opérationnel**; candidat release **NO-GO pour fusion automatique**; fusion main **NO-GO**; trading LIVE **NO-GO absolu**. Revue humaine et rollback par `git merge --abort` obligatoires.
