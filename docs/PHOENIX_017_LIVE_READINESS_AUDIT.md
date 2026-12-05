# PHOENIX-017 — Audit de préparation LIVE sans activation

Base : `7dd6c379691982f062b3069cce5631cde0676966`.

Le parcours LIVE est protégé par la validation explicite de `TRADING_MODE`, l'interdiction des modes inconnus, la vérification des permissions Binance (retraits désactivés), les filtres/notionals et le RiskGuard. Le refus LIVE dans `run_heartbeat` intervient avant état, verrou ou réseau. Les méthodes d'ordre DRY_RUN retournent maintenant un fill déterministe sans charger marchés, ticker, proxy ou API; les méthodes LIVE restent séparées.

Le canary simulé utilise 50 USD, une position, frais papier et mock d'ordre; aucun appel d'ordre réseau n'est possible. Les erreurs proxy/Binance/Gemini/Telegram sont traitées par les chemins d'arrêt/reprise existants; Telegram exige HTTP OK, `ok=true` et `message_id`.

Tests ajoutés : credentials absents/invalides, retrait activé, refus LIVE, ordre DRY_RUN intercepté, canary sans réseau. Suite complète : **163 passed, 0 failed, 0 skipped**, 61,29 secondes; compileall réussi.

Verdict : préparation LIVE **NO-GO** tant qu'une revue opérationnelle humaine et un environnement canary séparé n'ont pas validé les paramètres; DRY_RUN qualifié. Aucun ordre réel, secret, compte Binance, Telegram ou `main` n'a été modifié.
