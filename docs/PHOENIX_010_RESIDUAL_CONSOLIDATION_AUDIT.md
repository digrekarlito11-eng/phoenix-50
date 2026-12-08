# PHOENIX-010 — Audit de consolidation des résidus

## Référence et méthode

Audit read-only de `main` (`aa0b91c1a21ee49ad7daf3bd45b24df1fb66da28`) contre le candidat PHOENIX-009B (`e589e31ecb16aaf6777a67e833f40849db29e13f`). Les PR ont été interrogées via GitHub sans modification. Aucun secret, workflow Heartbeat, ordre, ou fichier de `main` n'a été modifié.

## Inventaire de lignée

PR #2 reste ouverte vers `main` (branche simulation qualité). PR #6→#13 forment la lignée PHOENIX : #6 vers `development/binance-live-readiness`, #8 vers PHOENIX-001, #10 vers PHOENIX-003, #12 vers PHOENIX-005 et #13 vers PHOENIX-007. PR #14→#19 sont une lignée distincte `phoenix-scalper` et ne doivent pas être empilées sur PHOENIX. PR #20 est PHOENIX-009 vers PHOENIX-008; PR #21 est PHOENIX-009B vers PHOENIX-009. Toutes ces PR sont ouvertes et non fusionnées, sauf les PR historiques #1, #3 et #4.

## Matrice de traçabilité

| Anomalie | Première apparition | Correction annoncée | Preuve | État réel / risque |
|---|---|---|---|---|
| Entrées risquées, LIVE et seuils faibles | PHOENIX-001 | `src/risk_guard.py`, config | tests risk/P001 | Présent dans le candidat; non démontré sur `main` actuel |
| Écritures non transactionnelles | PHOENIX-002 | intent + checkpoint | PHX003/004 | Corrigé partiellement; `survival_engine.py` conserve un chemin comptable séparé (P1) |
| TOCTOU verrou/registre | PHOENIX-004 | flock stable + registre | PHX005/006/007 | Corrigé pour le registre; refus concurrent sûr, pas d'attente |
| Reprise PREPARED/EXECUTED | PHOENIX-006 | PHX007/008 | recovery tests | Présente et idempotente dans le candidat |
| COMMITTED/checkpoint trop tôt | PHOENIX-009 | PHX009/009B | checkpoint tests | Amélioré, mais transition complète non centralisée (P1) |
| Frais de ventes partielles | PHOENIX-009 | PHX009B reducer | partial-sale tests | Corrigé dans reducer; ancien calcul toujours dans `survival_engine.py` (P1) |
| Validation résultat opaque | PHOENIX-009 | PHX009B | adversarial tests | `execute_simulated_order` accepte encore payload opaque historique; à refuser en comptabilité (P1) |
| Checkpoint hash et preuve | PHOENIX-009B | version/event/hash | corruption test | Corrigé dans candidat; couverture des pannes d'écriture encore partielle |

## Comparaison main / candidat

Le candidat contient les contrôles, registre, reducer, rapports et tests PHOENIX. `main` contient des commits Heartbeat postérieurs (`aa0b91c`) et des snapshots opérationnels plus récents; il a supprimé la majorité des contrôles PHOENIX du candidat (`git diff HEAD..origin/main` : 37 chemins, 2724 suppressions). La conservation de `data/state.json` ne peut donc pas être conclue par simple comparaison de branche : les valeurs de `main` ont évolué indépendamment.

Comptabilité, transactions, checkpoints, reprise et verrouillage : avantage candidat. Heartbeat, Telegram, marché, proxy et Gemini : composants présents sur les deux lignées mais comportements non équivalents; aucune validation réseau n'a été exécutée. CI : le candidat ajoute la simulation, mais la preuve GitHub n'a pas été observée dans cet audit. Les workflows Heartbeat utilisent une concurrence de groupe; le déclenchement n'a pas été lancé.

## Défauts résiduels et plan PHOENIX-011

P1 — centraliser réellement le flux normal (`main.py`) et la liquidation (`survival_engine.py`) sur `reduce_transaction`; supprimer les calculs de frais dupliqués. Refuser tout payload financier incomplet, même dans le registre, lorsque l'opération est comptable. Formaliser une machine d'états avec transitions autorisées et empreinte client/fingerprint dans chaque checkpoint. Ajouter fault-injection après chacune des 12 frontières et tester deux processus récupérant la même intention.

P2 — les branches historiques et snapshots `main` restent divergents; aucune consolidation automatique n'est sûre. P2 — aucune preuve de test CI distante ni de test réseau/proxy/Gemini n'est disponible. P3 — certains messages restent génériques par conception.

## Tests et preuves reproductibles

Commande : `.venv/bin/pytest -q`. Résultat sur le candidat : **143 passed, 0 failed, 0 skipped**, durée à consigner dans le journal CI local (la suite PHOENIX-009B précédente était 138 tests; PHOENIX-010 ajoute 5 adversariaux). Tests ajoutés : concurrence multiprocess, corruption checkpoint, refus LIVE avant accès, legacy/future transaction, rejeu du registre.

## Verdicts

- Branche de consolidation : **NO-GO conditionnel** jusqu'au plan PHOENIX-011 (P1 résiduel).
- Simulation longue DRY_RUN : **NO-GO** faute de preuve indépendante et de CI distante.
- Fusion vers `main` : **NO-GO**; lignée et snapshots sont divergents.
- Trading LIVE : **NO-GO absolu**.

### Limites

L'audit n'a pas utilisé de clés Binance, n'a pas appelé d'API d'écriture, n'a pas exécuté Heartbeat, n'a pas vérifié les secrets GitHub, et n'a pas pu attester les résultats d'une exécution CI distante. Le rapport est donc une consolidation statique et locale reproductible, pas une autorisation opérationnelle.
