# PHOENIX-009 — Crash recovery et exactitude comptable

La branche `development/phoenix-009-crash-accounting-remediation` est dérivée du commit PHOENIX-008 `b076b3fc5d73e75f85c54935309695ccc91ba7bb`.

Le checkpoint transactionnel porte désormais un `event_id` et n'est supprimé qu'après réapplication et vérification dans `trades.json`. La reprise suit CONFIRMED → APPLIED → COMMITTED; une intention ne peut donc plus annoncer COMMITTED avant la preuve durable.

Les écritures simulées valident les nombres finis, la cohérence coût/prix/quantité et les champs symbol/side avant tout effet comptable. Les positions conservent `entry_fee_remaining_usd`; les ventes partielles allouent les frais d'entrée proportionnellement et la dernière vente consomme exactement le reliquat. Les anciens trades sans event_id reçoivent un identifiant legacy déterministe.

Tests ajoutés dans `tests/test_phoenix009_crash_accounting.py`. Le mode LIVE reste refusé en amont, aucune clé ni commande réelle n'est utilisée.

Limites restantes : les tests d'intégration Binance restent simulés; la disponibilité réseau et les limites d'exchange ne sont pas garanties par ce dépôt.
