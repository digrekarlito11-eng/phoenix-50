"""Moteur de survie ("EAT OR DIE") de PHOENIX-50.

Gère :
- Le calcul exact du métabolisme (tokens Gemini + micro-taxe cycle + frais Binance).
- Le statut vital : ALIVE | CRITICAL | DEAD.
- Le Kill Switch irréversible (liquidation, autopsie OBITUARY.md, auto-désactivation GitHub Actions).
- L'évolution par paliers (+25%, +50%, +100%) et la génération de OFFSPRING_BLUEPRINT.json à 100 USDT.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

import requests

from src.binance_client import BinanceSpotClient
from src.brain import PhoenixBrain, TokenUsage
from src.config import Config
from src.state_manager import StateManager, utc_now_iso

logger = logging.getLogger(__name__)

EVOLUTION_STAGES: List[Tuple[float, int, str]] = [
    (100.0, 3, "PHOENIX_APEX"),
    (50.0, 2, "PREDATOR"),
    (25.0, 1, "SURVIVOR"),
    (-1000.0, 0, "HATCHLING"),
]


class SurvivalEngine:
    """Contrôle la vie, l'évolution et la mort définitive de PHOENIX-50."""

    def __init__(self, config: Config, state_manager: StateManager) -> None:
        self.config = config
        self.state_manager = state_manager

    def calculate_token_cost_usd(self, usage: TokenUsage) -> float:
        input_cost = (usage.prompt_tokens / 1_000_000.0) * self.config.gemini_input_cost_per_1m_usd
        output_cost = (usage.candidates_tokens / 1_000_000.0) * self.config.gemini_output_cost_per_1m_usd
        return round(input_cost + output_cost, 6)

    def apply_metabolism(
        self,
        state: Dict[str, Any],
        real_equity_usd: float,
        usdt_free_usd: float,
        positions: Dict[str, Any],
        token_usage: TokenUsage,
        trading_fee_usd: float = 0.0,
        deep_research_triggered: bool = False,
    ) -> Dict[str, Any]:
        """Met à jour les métriques vitales après un battement de cœur (avec surtaxe Deep Research si activée)."""
        token_cost = self.calculate_token_cost_usd(token_usage)
        deep_surcharge = (
            self.config.deep_research_metabolism_surcharge_usd
            if deep_research_triggered
            else 0.0
        )
        cycle_cost = round(
            token_cost + self.config.metabolism_cost_per_cycle_usd + deep_surcharge,
            6,
        )

        cum_meta = round(
            float(state.get("cumulative_api_and_metabolism_cost_usd", 0.0)) + cycle_cost,
            6,
        )
        cum_fees = round(
            float(state.get("cumulative_trading_fees_usd", 0.0)) + float(trading_fee_usd),
            6,
        )
        net_balance = round(real_equity_usd - cum_meta, 4)

        initial = float(state.get("initial_capital_usd", self.config.initial_capital_usd))
        pnl_pct = round(((real_equity_usd - initial) / initial) * 100.0, 2) if initial > 0 else 0.0

        cycles = int(state.get("lifespan_cycles", 0)) + 1
        now = utc_now_iso()

        state["real_binance_equity_usd"] = round(real_equity_usd, 4)
        state["usdt_free_usd"] = round(usdt_free_usd, 6)
        state["positions"] = positions
        state["cumulative_api_and_metabolism_cost_usd"] = cum_meta
        state["cumulative_trading_fees_usd"] = cum_fees
        state["net_survival_balance_usd"] = net_balance
        state["pnl_pct"] = pnl_pct
        state["lifespan_cycles"] = cycles
        state["last_heartbeat_utc"] = now
        state["last_cycle_deep_research"] = deep_research_triggered
        if deep_research_triggered:
            state["deep_research_count"] = int(state.get("deep_research_count", 0)) + 1

        # Historique d'équité (max 500 points pour le dashboard)
        history = list(state.get("equity_history", []))
        history.append(
            {
                "timestamp": now,
                "equity_usd": round(real_equity_usd, 4),
                "net_survival_balance_usd": net_balance,
                "cycle": cycles,
            }
        )
        state["equity_history"] = history[-500:]

        # Statut vital (avant vérification Kill Switch)
        if real_equity_usd <= self.config.critical_threshold_usd or net_balance <= self.config.critical_threshold_usd:
            state["status"] = "CRITICAL"
        else:
            state["status"] = "ALIVE"

        return state

    def check_death_condition(
        self,
        state: Dict[str, Any],
        dynamic_min_notional: Optional[float] = None,
    ) -> Tuple[bool, Optional[str]]:
        """Vérifie si l'agent doit mourir définitivement."""
        equity = float(state.get("real_binance_equity_usd", 0.0))
        net_balance = float(state.get("net_survival_balance_usd", 0.0))
        threshold = max(self.config.death_threshold_usd, float(dynamic_min_notional or 0.0))

        if equity <= threshold:
            return (
                True,
                f"Équité réelle ({equity:.2f} USDT) <= seuil de mort ({threshold:.2f} USDT).",
            )
        if net_balance <= 0.0:
            return (
                True,
                f"Solde net de survie ({net_balance:.2f} USDT) <= 0.00 USDT (métabolisme fatal).",
            )
        return False, None

    def execute_euthanasia(
        self,
        state: Dict[str, Any],
        trades: List[Dict[str, Any]],
        memory: Dict[str, Any],
        death_reason: str,
        binance_client: BinanceSpotClient,
        brain: PhoenixBrain,
    ) -> Dict[str, Any]:
        """Protocole d'euthanasie irréversible en 6 étapes."""
        logger.critical("PROTOCOLE D'EUTHANASIE DÉCLENCHÉ : %s", death_reason)

        if self.config.is_live:
            raise RuntimeError("Liquidation réelle suspendue jusqu'à qualification.")

        positions = state.get("positions", {})
        cash = float(state.get("usdt_free_usd", 0.0))
        fees = float(state.get("cumulative_trading_fees_usd", 0.0))
        for symbol, position in list(positions.items()):
            quantity = float(position["quantity"])
            try:
                fill = binance_client.place_market_sell(symbol, quantity)
            except Exception:
                logger.warning("Liquidation simulée de %s en attente.", symbol)
                continue
            filled = float(fill["amount"])
            if not 0 < filled <= quantity:
                continue
            amount_left = round(quantity - filled, 12)
            fee = float(fill["fee_usd"])
            cash += float(fill["cost"]) - fee
            fees += fee
            entry_fee = float(position.get("entry_fee_usd", 0.0))
            entry = float(position.get("entry_price", position["price_usd"]))
            trade = {
                "timestamp": utc_now_iso(),
                "symbol": symbol,
                "action": "SELL_LIQUIDATION",
                "price": fill["price"],
                "quantity": filled,
                "cost_usd": fill["cost"],
                "fee_usd": fee,
                "realized_pnl_usd": round(fill["cost"] - filled * entry - fee - entry_fee * filled / quantity, 6),
                "mode": self.config.trading_mode,
            }
            if amount_left:
                position.update(quantity=amount_left, value_usd=amount_left * position["price_usd"],
                                entry_fee_usd=entry_fee * amount_left / quantity)
            else:
                del positions[symbol]
            state.update(
                usdt_free_usd=round(cash, 6),
                real_binance_equity_usd=round(cash + sum(p["value_usd"] for p in positions.values()), 6),
                cumulative_trading_fees_usd=round(fees, 6),
            )
            state.update(
                status="LIQUIDATION_PENDING",
                death_reason=death_reason,
                net_survival_balance_usd=round(
                    state["real_binance_equity_usd"] - state["cumulative_api_and_metabolism_cost_usd"], 6
                ),
            )
            trades = [*trades, trade]
            self.state_manager.save_trade_checkpoint(state, trades)

        state["net_survival_balance_usd"] = round(
            state["real_binance_equity_usd"] - state["cumulative_api_and_metabolism_cost_usd"], 6
        )
        if positions:
            state.update(status="LIQUIDATION_PENDING", death_reason=death_reason)
            self.state_manager.save_state(state)
            return state

        # 3. Marque DEAD + death_timestamp
        death_ts = utc_now_iso()
        state["status"] = "DEAD"
        state["death_timestamp"] = death_ts
        state["death_reason"] = death_reason

        # 4. Rédige OBITUARY.md via Gemini Flash
        try:
            obituary_md, _ = brain.generate_obituary(state, trades, memory, death_reason)
        except Exception as exc:
            logger.warning("Résumé de fin indisponible (%s).", type(exc).__name__)
            obituary_md = f"# Arrêt de PHOENIX-50\n\n{death_reason}\n"
        self.state_manager.write_obituary(obituary_md)

        # 5. Alerte Telegram instantanée (DEAD + extrait OBITUARY.md)
        try:
            from src.telegram_reporter import send_instant_alert

            state["death_alert_sent"] = send_instant_alert(
                self.config,
                "DEAD",
                {"death_reason": death_reason, "obituary_excerpt": obituary_md},
            )
        except Exception as exc:
            logger.warning("Échec alerte Telegram DEAD: %s", exc)

        # 6. Sauvegarde atomique de state.json
        self.state_manager.save_state(state)

        # 6. Auto-désactivation du workflow GitHub Actions
        self.disable_github_workflow()

        return state

    def disable_github_workflow(self) -> bool:
        """Appelle l'API GitHub pour désactiver automatiquement le workflow heartbeat.yml."""
        token = self.config.github_token
        repo = self.config.github_repository
        workflow_id = self.config.github_workflow_id

        if not (token and repo and workflow_id):
            logger.info(
                "Variables GitHub absentes (exécution locale) : auto-désactivation du workflow ignorée."
            )
            return False

        url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow_id}/disable"
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        try:
            resp = requests.put(url, headers=headers, timeout=10)
            if resp.status_code in (200, 204):
                logger.critical("Workflow GitHub Actions '%s' désactivé avec succès.", workflow_id)
                return True
            logger.error(
                "Échec désactivation workflow GitHub (%s) : %s", resp.status_code, resp.text
            )
            return False
        except Exception as exc:
            logger.error("Erreur réseau lors de la désactivation du workflow GitHub : %s", exc)
            return False

    def check_evolution_and_offspring(
        self,
        state: Dict[str, Any],
        memory: Dict[str, Any],
        trades: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Met à jour le niveau d'évolution (+25%, +50%, +100%) et génère OFFSPRING_BLUEPRINT.json à >= 100 USDT."""
        pnl_pct = float(state.get("pnl_pct", 0.0))
        equity = float(state.get("real_binance_equity_usd", 0.0))
        prev_stage = int(state.get("evolution_stage", 0))

        new_stage, new_label = 0, "HATCHLING"
        for threshold_pct, stage, label in EVOLUTION_STAGES:
            if pnl_pct >= threshold_pct:
                new_stage, new_label = stage, label
                break

        if new_stage > prev_stage:
            state["evolution_stage"] = new_stage
            state["evolution_label"] = new_label
            winning = memory.get("winning_strategies", [])
            winning.append(
                {
                    "timestamp": utc_now_iso(),
                    "stage": new_stage,
                    "label": new_label,
                    "equity_usd": equity,
                    "pnl_pct": pnl_pct,
                    "recent_lessons": memory.get("lessons_learned", [])[-5:],
                }
            )
            memory["winning_strategies"] = winning
            self.state_manager.save_memory(memory)
            logger.info("ÉVOLUTION ! PHOENIX-50 atteint le niveau %d (%s).", new_stage, new_label)

        if equity >= self.config.offspring_target_usd and not state.get("offspring_generated", False):
            winning_trades = [t for t in trades if float(t.get("realized_pnl_usd") or 0.0) > 0]
            blueprint = {
                "parent_agent": "PHOENIX-50",
                "generated_at_utc": utc_now_iso(),
                "parent_equity_usd": equity,
                "parent_lifespan_cycles": state.get("lifespan_cycles", 0),
                "recommended_initial_capital_usd": self.config.initial_capital_usd,
                "gemini_model": self.config.gemini_model,
                "whitelist_symbols": list(self.config.whitelist_symbols),
                "risk_dna": {
                    "min_confidence": self.config.min_confidence,
                    "max_position_size_pct": self.config.max_position_size_pct,
                    "max_stop_loss_pct": self.config.max_stop_loss_pct,
                    "max_trades_per_24h": self.config.max_trades_per_24h,
                },
                "inherited_lessons": memory.get("lessons_learned", [])[-10:],
                "winning_strategies": memory.get("winning_strategies", []),
                "winning_trades_count": len(winning_trades),
            }
            self.state_manager.write_offspring_blueprint(blueprint)
            state["offspring_generated"] = True
            logger.info("REPRODUCTION ! OFFSPRING_BLUEPRINT.json généré à %.2f USDT.", equity)

        return state
