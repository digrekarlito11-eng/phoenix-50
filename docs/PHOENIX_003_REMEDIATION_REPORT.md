# PHOENIX-003 — Rapport de remédiation transactionnelle

## Sources exactes

- Production corrigée comme base : 2347510bef9b77062141eaaa13c0485923a78b61.
- Audit importé : 9526c91939b22403bd8358dca39b62aa9d23aafa.
- Branche : development/phoenix-003-transactional-remediation.

La branche a été créée depuis le commit de production. Les tests adverses et le rapport PHOENIX-002 ont été importés depuis le commit d’audit, sans créer cette branche depuis la branche d’audit.

## Défauts et corrections

PHX002-01 est corrigé par une validation temporelle commune. Les timestamps doivent être valides, timezone-aware et ne peuvent pas être futurs. Cette validation est utilisée pour les fenêtres de pertes et le cooldown.

PHX002-02 est corrigé par event_id interne durable. La déduplication ne s’applique qu’à un identifiant stable non vide. Les anciennes lignes sans identifiant restent toutes comptées, même si leur contenu est identique.

PHX002-03 est corrigé en retirant toute mutation de state dans RiskGuard.evaluate. Le moteur de cycle reste responsable de la persistance du sommet historique.

PHX002-04 est corrigé par StateManager.heartbeat_lock, créé atomiquement avec O_EXCL, propriétaire UUID, PID, horodatage d’acquisition et expiration. Le verrou est libéré dans finally et un propriétaire ne supprime pas le verrou d’un autre. Les workflows heartbeat et daily_report utilisent déjà le groupe GitHub Actions partagé phoenix-50-state avec cancel-in-progress false. Le relais déclenche le workflow heartbeat qui porte ce même groupe.

PHX002-05 est corrigé par transaction_intent.json. Une intention PREPARED est écrite avant l’exécution simulée. Elle passe à SUBMITTED après le résultat, puis CONFIRMED avec un snapshot complet state/trades avant le checkpoint et enfin COMMITTED avant suppression. L’identifiant event_id et le client_order_id restent stables pendant l’opération. Une intention sans snapshot bloque la reprise au lieu de soumettre silencieusement un nouvel ordre.

## Correspondance tests

- PHX002 adversarial : 11 tests, dont les trois régressions précédemment en échec.
- PHX003 transactionnel : 7 tests, incluant deux processus, expiration, impossibilité de vol, finally, reprise d’intention et refus LIVE.
- Tests historiques PHOENIX-001 : 54 tests.
- Suite totale : 72 tests réussis, 0 échec.

## Reprise par état d’intention

- PREPARED sans snapshot : action financière suspendue avec diagnostic explicite.
- SUBMITTED sans snapshot : action financière suspendue, rapprochement requis.
- CONFIRMED avec snapshot : snapshot appliqué une seule fois via checkpoint atomique.
- COMMITTED : intention supprimée sans nouveau traitement.
- Une intention inconnue ou mal formée bloque la reprise.

## Compatibilité et persistance

Les fichiers state.json et trades.json historiques restent lisibles. La migration du sommet historique demeure idempotente. Les nouvelles transactions ajoutent event_id sans supprimer trade_id existant. Les écritures JSON utilisent des fichiers temporaires, fsync et os.replace.

## Validation et limites

Commande exécutée : .venv/bin/python -m pytest -q.

Résultat : 72 passed in 8.36s.

Les tests sont exécutés en DRY_RUN. Le chemin LIVE est refusé avant lecture d’état, acquisition du verrou ou interaction externe. Aucun appel Binance, Gemini ou Telegram opérationnel n’a été déclenché.

La sérialisation locale protège les processus partageant le même système de fichiers. Elle ne remplace pas une coordination distribuée si plusieurs runners utilisent des stockages différents. Le rapprochement Binance réel reste une interface à compléter avant toute activation future de LIVE. Les tests de panne aux frontières sont couverts au niveau des intentions et checkpoints, sans exécution réseau.

## Recommandation PHOENIX-004

Ajouter un adaptateur de rapprochement d’ordres externe en lecture seule, avec tests contractuels contre un échange simulé et une preuve de reprise après chaque frontière persistante. Maintenir LIVE bloqué jusqu’à validation indépendante de cet adaptateur.
