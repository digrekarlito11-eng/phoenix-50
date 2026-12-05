# PHOENIX-016 — Isolation des secrets et durcissement DRY_RUN

Base : `bea04c909ae526d4562f716b47adc2f6899d52a9`.

Les workflows de simulation n'injectent plus `BINANCE_API_KEY`, `BINANCE_API_SECRET` ni `BINANCE_PROXY_URL`. `daily_report.yml` force désormais littéralement `TRADING_MODE=DRY_RUN`; aucune valeur LIVE ne provient d'un secret. `Config` refuse les modes inconnus et l'apparition de credentials Binance/proxy en DRY_RUN.

Le runner long reste pur, borné et sans accès à l'environnement, aux secrets, à Binance, au proxy ou à Telegram. Gemini et Telegram restent configurables uniquement pour les workflows qui en ont besoin. Les messages de logs et exceptions ne contiennent pas les valeurs de credentials.

Tests ajoutés : DRY_RUN sans clés/proxy, refus de credentials LIVE en DRY_RUN, runner sans secrets, mode contradictoire et absence de secret dans les logs.

Validation : `159 passed`, `0 failed`, `0 skipped`; `python -m compileall -q src tests scripts` réussi. Aucun workflow de production n'a été déclenché et aucun secret n'a été lu ou modifié. LIVE : NO-GO.
