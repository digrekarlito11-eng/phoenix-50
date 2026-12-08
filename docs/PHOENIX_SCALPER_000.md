# PHOENIX-SCALPER-000 — Fondation expérimentale
Statut : cadrage, DEMO uniquement. Aucun ordre réel, aucun secret, aucun déploiement, aucune fusion main.
## Architecture
Adaptateurs publics Binance et OKX indépendants; normalisation UTC des ticks, bid/ask, volumes et règles instrument; moteur de signaux déterministe; filtre de coûts; contrôle du risque avec veto; simulateur de fills; journal durable et métriques. Portefeuilles virtuels séparés de 50 USDT, jamais mutualisés avec PHOENIX-50. Aucun import du moteur LIVE existant.
## Hypothèses provisoires
Spot long/flat, sans levier ni short. Univers initial BTC/USDT et ETH/USDT sous réserve de disponibilité et liquidité. Analyse tick/M1/M5/M15; momentum, tendance, breakout et retour à la moyenne évalués séparément. Frais simulés 0,10 % par côté, spread et slippage additionnels, paramètres spécifiques à chaque exchange. Risque cible 0,25 % du capital par trade, plafond perte quotidienne 2 %, une position par portefeuille, pas de martingale. Refuser si taille minimale, données périmées, coûts ou risque incompatibles. Ces seuils sont des hypothèses à tester, pas des garanties.
## Qualification
Tests unitaires des frais, arrondis, taille minimale, données obsolètes, doublons, kill switch, séparation des portefeuilles et absence de route LIVE. Backtest chronologique sans fuite, validation hors échantillon et walk-forward, stress des frais et latences. Mesurer P&L net, profit factor, drawdown, nombre de trades, espérance, taux de refus et incertitude. Aucun objectif de gain garanti. Critères provisoires: espérance nette positive hors échantillon, profit factor >1,5, drawdown <=10 %, au moins 200 trades hors échantillon; audit indépendant avant DEMO cloud. 
## Cloud
GitHub pour code et CI, pas pour boucle tick permanente. Aucun workflow ajouté en phase 000. Étudier service permanent et coût avant activation; ne pas contourner les restrictions géographiques. Notifications futures sans secrets dans les journaux.
## Suite
001 moteur de signaux et fixtures; 002 sélection des stratégies sans apprentissage live; 003 risque et comptabilité; 004 backtests; 005 cloud DEMO; 006 notifications; 007 audit indépendant.
## Rapport 000
Ce document est un cadrage uniquement. Aucun moteur, test, backtest ou déploiement livré. Vérification du code existant et des contraintes exchange à effectuer avant réutilisation. Aucun ordre réel autorisé.
