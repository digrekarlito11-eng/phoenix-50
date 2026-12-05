# PHOENIX-018 — Audit gouvernance, rollback et capital

Base : `d7a40c695e4ceafe0d33d9c75334f13fb0fcc269`.

Le contrôle du capital est assuré par RiskGuard : position unique, exposition plafonnée, perte estimée <= 0,25 USD, frais et spread inclus, drawdown historique, pertes consécutives/cooldown, stops et take-profit obligatoires. Les ventes restent autorisées pendant les suspensions. Le kill switch et l'état DEAD sont traités par SurvivalEngine; les checkpoints et le registre sont verrouillés par StateManager.

Un protocole `src/rollback.py` est ajouté : snapshot JSON en DRY_RUN, empreinte SHA-256 canonique, copie sans mutation, refus des snapshots LIVE/corrompus et conservation des transactions. Il n'effectue aucune écriture GitHub et ne modifie jamais `main` automatiquement.

Tests ajoutés : restauration exacte state/trades, empreinte falsifiée, snapshot LIVE. Les tests historiques couvrent risque, drawdown, pertes consécutives, verrous, rejeu, checkpoints, Telegram/Gemini et refus LIVE.

Validation : suite complète et compileall à exécuter avant publication; aucun ordre réel, secret ou service externe n'est requis. Verdict gouvernance : **GO conditionnel DRY_RUN**, **NO-GO LIVE** et aucune fusion automatique. Limites : rollback local doit être opéré avec revue humaine; il ne réécrit pas les fichiers opérationnels automatiquement pour éviter une restauration non autorisée.
