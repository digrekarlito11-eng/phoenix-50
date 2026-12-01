"""Point d'entrée autonome pour l'envoi du tableau de bord journalier Telegram (16h00 GMT)."""

from __future__ import annotations

import logging
import sys
from typing import Optional

from src.config import Config, load_config
from src.state_manager import StateManager
from src.telegram_reporter import send_daily_dashboard, send_instant_alert

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("phoenix50.daily_report")


def run_daily_report(
    config: Optional[Config] = None,
    state_manager: Optional[StateManager] = None,
) -> int:
    """Envoie le bilan journalier Telegram avec protection anti-spam post-mortem."""
    cfg = config or load_config()
    sm = state_manager or StateManager(cfg.data_dir, cfg.initial_capital_usd)

    state = sm.load_state()
    trades = sm.load_trades()
    memory = sm.load_memory()
    intellect = sm.load_intellect()

    if state.get("status") == "DEAD":
        if state.get("death_report_sent", False):
            logger.info("PHOENIX-50 est DEAD et l'ultime rapport a déjà été envoyé. Arrêt anti-spam.")
            return 0

        logger.info("Envoi de l'ultime bilan + autopsie OBITUARY.md sur Telegram.")
        if not state.get("death_dashboard_sent"):
            if not send_daily_dashboard(cfg, state, trades, memory, intellect):
                return 1
            state["death_dashboard_sent"] = True
            sm.save_state(state)
        obituary_text = ""
        if cfg.obituary_path.exists():
            obituary_text = cfg.obituary_path.read_text(encoding="utf-8")
        if not state.get("death_alert_sent") and not send_instant_alert(
            cfg,
            "DEAD",
            {
                "death_reason": state.get("death_reason", "Seuil de mort atteint"),
                "obituary_excerpt": obituary_text,
            },
        ):
            return 1
        state["death_alert_sent"] = True
        state["death_report_sent"] = True
        sm.save_state(state)
        return 0

    return 0 if send_daily_dashboard(cfg, state, trades, memory, intellect) else 1


def main() -> None:
    sys.exit(run_daily_report())


if __name__ == "__main__":
    main()
