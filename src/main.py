"""Point d'entrée d'un cycle (heartbeat) V2 de PHOENIX-50 avec Cortex de Survie Intellectuelle."""

from __future__ import annotations

import logging
import os
import sys
import copy
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from src.binance_client import (
    BinanceGeoBlockedError,
    BinanceSpotClient,
)
from src.brain import PhoenixBrain, TokenUsage, should_trigger_deep_research
from src.config import Config, load_config
from src.intel_gatherer import collect_intel_snapshot
from src.market_data import collect_market_snapshot
from src.market_scanner import scan_binance_spot_market
from src.risk_guard import RiskGuard
from src.state_manager import StateManager, utc_now_iso
from src.survival_engine import SurvivalEngine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("phoenix50")

MAX_POSITION_HOLD_HOURS = 72


def _parse_utc(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _record_cycle_failure(sm: StateManager, state: Dict[str, Any], reason: str) -> int:
    logger.error("%s", reason)
    state["last_error"] = reason
    state["last_failed_attempt_utc"] = utc_now_iso()
    sm.save_state(state)
    return 1


def run_heartbeat(
    config: Optional[Config] = None,
    binance_client: Optional[BinanceSpotClient] = None,
    brain: Optional[PhoenixBrain] = None,
    state_manager: Optional[StateManager] = None,
    force_wakeup: bool = False,
) -> int:
    cfg = config or load_config()
    if cfg.trading_mode != "DRY_RUN":
        logger.error("Exécution réelle suspendue jusqu'à validation du rapprochement des ordres.")
        return 1
    sm = state_manager or StateManager(cfg.data_dir, cfg.initial_capital_usd)
    with sm.heartbeat_lock():
        return _run_heartbeat_locked(cfg, binance_client, brain, sm, force_wakeup)


def _run_heartbeat_locked(
    config: Optional[Config] = None,
    binance_client: Optional[BinanceSpotClient] = None,
    brain: Optional[PhoenixBrain] = None,
    state_manager: Optional[StateManager] = None,
    force_wakeup: bool = False,
) -> int:
    """Exécute un battement de cœur complet. Retourne le code de sortie (0 = OK)."""
    cfg = config or load_config()
    if cfg.trading_mode != "DRY_RUN":
        logger.error("Exécution réelle suspendue jusqu'à validation du rapprochement des ordres.")
        return 1
    sm = state_manager or StateManager(cfg.data_dir, cfg.initial_capital_usd)
    sm.recover_trade_checkpoint()
    sm.recover_intent()
    state = sm.load_state()

    # 1. VÉRIFICATION POST-MORTEM EN PREMIÈRE LIGNE (zéro appel API si DEAD)
    if state.get("status") == "DEAD":
        logger.info(
            "PHOENIX-50 est DEAD depuis %s. Arrêt immédiat sans aucun appel API.",
            state.get("death_timestamp"),
        )
        return 0

    # 2. SOMMEIL ADAPTATIF (économie de métabolisme)
    now_utc = datetime.now(timezone.utc)
    force = force_wakeup or os.getenv("FORCE_WAKEUP", "0") == "1"
    next_wakeup = _parse_utc(state.get("next_scheduled_wakeup_utc"))
    if not force and next_wakeup is not None and now_utc < next_wakeup:
        remaining = int((next_wakeup - now_utc).total_seconds() // 60) + 1
        logger.info(
            "PHOENIX-50 est en sommeil adaptatif (%d min restantes). Aucun appel API.",
            remaining,
        )
        return 0

    client = binance_client or BinanceSpotClient(cfg)
    ai_brain = brain or PhoenixBrain(cfg)
    guard = RiskGuard(cfg)
    survival = SurvivalEngine(cfg, sm)
    trades = sm.load_trades()
    memory = sm.load_memory()
    memory["recent_trades"] = trades[-10:]
    intellect = sm.load_intellect()

    # Le portefeuille simulé est la seule source des soldes en DRY_RUN.
    try:
        if state.get("trading_mode") == "DRY_RUN" or (
            not state.get("trading_mode") and not state.get("positions")
            and not trades
        ):
            usdt_free = float(state.get("usdt_free_usd", cfg.initial_capital_usd))
            positions = {symbol: dict(position) for symbol, position in state.get("positions", {}).items()}
        else:
            logger.error("Portefeuille sans provenance simulée confirmée.")
            return 1
        for symbol, position in positions.items():
            price = client.fetch_ticker_price(symbol)
            position["price_usd"] = price
            position["value_usd"] = round(position["quantity"] * price, 6)
        real_equity = round(usdt_free + sum(p["value_usd"] for p in positions.values()), 6)
    except BinanceGeoBlockedError:
        return _record_cycle_failure(sm, state, "Binance : accès régional indisponible (451).")
    except Exception as exc:
        reason = (
            "Proxy Binance : authentification refusée (407)."
            if "407" in str(exc) and "proxy" in str(exc).lower()
            else "Binance : données de marché indisponibles."
        )
        return _record_cycle_failure(sm, state, reason)

    state["last_error"] = None
    state["trading_mode"] = cfg.trading_mode
    state["positions"] = positions
    state["real_binance_equity_usd"] = real_equity
    state["usdt_free_usd"] = usdt_free
    state["historical_highest_equity_usd"] = round(
        max(float(state.get("historical_highest_equity_usd", real_equity)), real_equity), 4
    )
    if state.get("status") == "LIQUIDATION_PENDING":
        result = survival.execute_euthanasia(state, trades, memory, state["death_reason"], client, ai_brain)
        return int(result["status"] == "LIQUIDATION_PENDING")

    active_intent: Optional[Dict[str, Any]] = None

    def prepare_intent(
        symbol: str,
        side: str,
        amount: float,
        recovery_context: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        event_id = uuid.uuid4().hex
        client_order_id = "phoenix-" + event_id
        intent = {
            "event_id": event_id,
            "client_order_id": client_order_id,
            "symbol": symbol,
            "side": side,
            "amount": amount,
            "mode": "DRY_RUN",
            "timestamp_utc": utc_now_iso(),
            "status": "PREPARED",
            "recovery_context": {
                "state_before": copy.deepcopy(state),
                "trades_before": copy.deepcopy(trades),
                "symbol": symbol,
                "side": side,
                "amount": sm.normalize_amount(amount),
                "event_id": event_id,
                "client_order_id": client_order_id,
            },
        }
        if recovery_context:
            intent["recovery_context"].update(copy.deepcopy(recovery_context))
        intent["fingerprint"] = sm._order_fingerprint(intent)
        sm.save_intent(intent)
        return intent

    def commit_fill(trade: Dict[str, Any], cash_change: float) -> None:
        nonlocal trades, usdt_free, real_equity
        usdt_free = round(usdt_free + cash_change, 6)
        real_equity = round(usdt_free + sum(p["value_usd"] for p in positions.values()), 6)
        cumulative_fees = float(state.get("cumulative_trading_fees_usd", 0.0)) + trade["fee_usd"]
        state.update(
            usdt_free_usd=usdt_free,
            real_binance_equity_usd=real_equity,
            cumulative_trading_fees_usd=round(cumulative_fees, 6),
            net_survival_balance_usd=round(
                real_equity - state.get("cumulative_api_and_metabolism_cost_usd", 0.0), 6
            ),
        )
        if active_intent is not None:
            active_intent["status"] = "CONFIRMED"
            active_intent["snapshot"] = {"state": state, "trades": [*trades, trade]}
            sm.save_intent(active_intent)
        trades = [*trades, trade]
        sm.save_trade_checkpoint(state, trades, event_id=trade.get("event_id"))
        if active_intent is not None:
            active_intent["status"] = "APPLIED"
            sm.save_intent(active_intent)
            active_intent["status"] = "COMMITTED"
            sm.save_intent(active_intent)
            sm.clear_intent()
        memory["recent_trades"] = trades[-10:]
        try:
            from src.telegram_reporter import send_instant_alert

            send_instant_alert(cfg, "TRADE_EXECUTED", trade)
        except Exception as exc:
            logger.warning("Alerte de transaction indisponible (%s).", type(exc).__name__)

    def commit_sale(
        symbol: str, order: Dict[str, Any], action: str, reason: str, confidence: Optional[float] = None
    ) -> Dict[str, Any]:
        position = positions[symbol]
        quantity = float(position["quantity"])
        filled = float(order["amount"])
        if not 0 < filled <= quantity:
            raise ValueError(f"Quantité simulée incohérente pour {symbol}.")
        entry_price = float(position.get("entry_price") or order["price"])
        entry_fee = float(position.get("entry_fee_remaining_usd", position.get("entry_fee_usd", 0.0)))
        fee_for_fill = entry_fee if abs(filled - quantity) <= 1e-12 else entry_fee * filled / quantity
        left = round(quantity - filled, 12)
        if left > 0:
            position.update(quantity=left, value_usd=left * position["price_usd"],
                            entry_fee_remaining_usd=max(0.0, entry_fee - fee_for_fill),
                            entry_fee_usd=max(0.0, entry_fee - fee_for_fill))
        else:
            del positions[symbol]
        trade = {
            "event_id": active_intent["event_id"] if active_intent else uuid.uuid4().hex,
            "trade_id": order.get("id"),
            "timestamp": utc_now_iso(),
            "symbol": symbol,
            "action": action,
            "price": order["price"],
            "quantity": filled,
            "cost_usd": order["cost"],
            "fee_usd": order["fee_usd"],
            "realized_pnl_usd": round(
                order["cost"] - entry_price * filled - order["fee_usd"] - fee_for_fill, 6
            ),
            "mode": cfg.trading_mode,
            "reasoning": reason,
        }
        if confidence is not None:
            trade["confidence"] = confidence
        commit_fill(trade, order["cost"] - order["fee_usd"])
        return trade

    total_token_usage = TokenUsage(0, 0)
    protected_exits = {
        hit["symbol"]: ("SELL_EMERGENCY_SL", f"Stop atteint ({hit['drawdown_pct']:.2f} %).")
        for hit in guard.check_emergency_stop_losses(state)
    }
    for symbol, position in positions.items():
        entry_price = float(position.get("entry_price") or 0.0)
        target_pct = float(position.get("take_profit_pct") or 0.0)
        opened_at = _parse_utc(position.get("opened_at_utc"))
        if opened_at is None:
            opened_at = next(
                (_parse_utc(t.get("timestamp")) for t in reversed(trades)
                 if t.get("symbol") == symbol and t.get("action") == "BUY"),
                None,
            )
        if opened_at and now_utc - opened_at >= timedelta(hours=MAX_POSITION_HOLD_HOURS):
            protected_exits.setdefault(symbol, ("SELL_TIME_LIMIT", f"Durée maximale de {MAX_POSITION_HOLD_HOURS} h atteinte."))
        elif entry_price > 0 and target_pct > 0 and position["price_usd"] >= entry_price * (1 + target_pct):
            protected_exits.setdefault(symbol, ("SELL_TAKE_PROFIT", "Objectif de gain atteint."))

    sales_to_review = []
    failed_exits = []
    for symbol, (action, reason) in protected_exits.items():
        try:
            active_intent = prepare_intent(
                symbol, "SELL", float(positions[symbol]["quantity"]),
                {"trade_template": {"reasoning": reason}},
            )
            order = sm.execute_simulated_order(
                active_intent,
                lambda: client.place_market_sell(symbol, float(positions[symbol]["quantity"])),
            )
            active_intent["status"] = "SUBMITTED"
            active_intent["exchange_order_id"] = order.get("id")
            sm.save_intent(active_intent)
        except Exception:
            failed_exits.append(f"{symbol} ({action})")
            continue
        sales_to_review.append(commit_sale(symbol, order, action, reason))
    if failed_exits:
        return _record_cycle_failure(sm, state, "Sorties simulées à reprendre : " + ", ".join(failed_exits))

    # 6. KILL SWITCH PRÉ-IA (si déjà sous le seuil de mort avant même de réfléchir)
    is_dead, death_reason = survival.check_death_condition(state)
    if is_dead and death_reason:
        result = survival.execute_euthanasia(state, trades, memory, death_reason, client, ai_brain)
        return int(result["status"] == "LIQUIDATION_PENDING")

    try:
        scanner_result = scan_binance_spot_market(
            client, cfg, open_position_symbols=list(positions.keys())
        )
        selected_symbols = scanner_result["selected_symbols"] or list(cfg.whitelist_symbols)
    except BinanceGeoBlockedError:
        return _record_cycle_failure(sm, state, "Binance : accès régional indisponible (451).")
    except Exception:
        return _record_cycle_failure(sm, state, "Binance : scan des paires indisponible.")
    state["scanner_summary"] = {
        "scanned_at_utc": scanner_result["scanned_at_utc"],
        "stats": scanner_result["stats"],
        "candidates": scanner_result["candidates"],
    }

    # Évite de rouvrir une paire sortie en protection au cours du même cycle.
    entry_symbols = [symbol for symbol in selected_symbols if symbol not in protected_exits]
    if protected_exits:
        logger.info("Sorties de protection traitées : %s", ", ".join(protected_exits))

    intel_snapshot = collect_intel_snapshot(
        cfg, symbols=selected_symbols, previous_intel=intellect.get("last_intel_summary")
    )

    # 7. COLLECTE DONNÉES MARCHÉ (TOP N UNIQUEMENT) + FILTRE D'ÉVEIL + DÉCISION GEMINI FLASH
    try:
        market_snapshot = collect_market_snapshot(client, cfg, symbols=selected_symbols)
    except BinanceGeoBlockedError:
        return _record_cycle_failure(sm, state, "Binance : accès régional indisponible (451).")
    except Exception:
        return _record_cycle_failure(sm, state, "Binance : bougies ou carnet indisponibles.")

    deep_research_triggered, deep_reason = False, "Google Search désactivé."
    if cfg.gemini_web_search_enabled:
        deep_research_triggered, deep_reason = should_trigger_deep_research(
            market_data=market_snapshot,
            intel_data=intel_snapshot,
            state=state,
            intellect=intellect,
            max_interval_hours=cfg.deep_research_max_interval_hours,
            now_utc=now_utc,
        )
    web_briefing: Optional[str] = None
    if deep_research_triggered:
        logger.info("Deep Research Web ACTIVÉ : %s", deep_reason)
        web_briefing, web_usage = ai_brain.run_web_research(market_snapshot, intel_snapshot)
        total_token_usage = total_token_usage + web_usage
        intellect["last_deep_research_utc"] = utc_now_iso()
    else:
        logger.info("Deep Research Web ignoré : %s", deep_reason)

    try:
        decision, dec_usage = ai_brain.decide(
            state=state,
            market_snapshot=market_snapshot,
            memory=memory,
            intel_snapshot=intel_snapshot,
            intellect=intellect,
            web_briefing=web_briefing,
        )
    except Exception as exc:
        code = getattr(exc, "code", None)
        detail = f"HTTP {code}" if isinstance(code, int) else type(exc).__name__
        return _record_cycle_failure(sm, state, f"Gemini : décision indisponible ({detail}).")
    total_token_usage = total_token_usage + dec_usage
    logger.info(
        "Décision Gemini : %s %s (conf=%.2f, wakeup=%d min) — %s",
        decision.action,
        decision.symbol,
        decision.confidence,
        decision.next_wakeup_minutes,
        decision.reasoning,
    )

    # 8. ÉVALUATION PAR RISK_GUARD (VETO ABSOLU + FILTRES DYNAMIQUES DE LA PAIRE)
    symbol_min_notional = 0.0
    if decision.action in ("BUY", "SELL") and decision.symbol in (set(selected_symbols) | set(positions)):
        try:
            symbol_min_notional = client.get_symbol_filters(decision.symbol)["min_notional"]
        except Exception:
            return _record_cycle_failure(sm, state, "Binance : filtres de la paire indisponibles.")

    verdict = guard.evaluate(
        decision,
        state,
        trades,
        min_notional=symbol_min_notional,
        now_utc=now_utc,
        allowed_symbols=entry_symbols if decision.action == "BUY" else selected_symbols,
        market_snapshot=market_snapshot,
    )
    executed_action = "HOLD"

    if verdict.approved and decision.action == "BUY":
        active_intent = prepare_intent(
            decision.symbol,
            "BUY",
            verdict.adjusted_usdt_amount,
            {
                "position_template": {
                    "base": decision.symbol.split("/")[0],
                    "opened_at_utc": utc_now_iso(),
                    "stop_loss_pct": verdict.clamped_stop_loss_pct,
                    "take_profit_pct": verdict.clamped_take_profit_pct,
                },
                "trade_template": {
                    "stop_loss_pct": verdict.clamped_stop_loss_pct,
                    "take_profit_pct": verdict.clamped_take_profit_pct,
                    "confidence": decision.confidence,
                    "realized_pnl_usd": None,
                    "reasoning": decision.reasoning,
                },
            },
        )
        order = sm.execute_simulated_order(
            active_intent,
            lambda: client.place_market_buy(decision.symbol, verdict.adjusted_usdt_amount),
        )
        active_intent["status"] = "SUBMITTED"
        active_intent["exchange_order_id"] = order.get("id")
        sm.save_intent(active_intent)
        stop_price = order["price"] * (1.0 - verdict.clamped_stop_loss_pct)
        sl_order = client.place_stop_loss_order(decision.symbol, order["amount"], stop_price)

        positions[decision.symbol] = {
            "base": decision.symbol.split("/")[0],
            "opened_at_utc": utc_now_iso(),
            "quantity": order["amount"],
            "price_usd": order["price"],
            "value_usd": order["cost"],
            "entry_price": order["price"],
            "entry_fee_usd": order["fee_usd"],
            "entry_fee_remaining_usd": order["fee_usd"],
            "stop_loss_pct": verdict.clamped_stop_loss_pct,
            "take_profit_pct": verdict.clamped_take_profit_pct,
            "stop_loss_order_id": sl_order["id"] if sl_order else None,
        }
        trade_record = {
            "event_id": active_intent["event_id"] if active_intent else uuid.uuid4().hex,
            "trade_id": order.get("id"),
            "timestamp": utc_now_iso(),
            "symbol": decision.symbol,
            "action": "BUY",
            "price": order["price"],
            "quantity": order["amount"],
            "cost_usd": order["cost"],
            "fee_usd": order["fee_usd"],
            "stop_loss_pct": verdict.clamped_stop_loss_pct,
            "take_profit_pct": verdict.clamped_take_profit_pct,
            "confidence": decision.confidence,
            "realized_pnl_usd": None,
            "mode": cfg.trading_mode,
            "reasoning": decision.reasoning,
        }
        commit_fill(trade_record, -order["cost"] - order["fee_usd"])
        executed_action = "BUY"

    elif verdict.approved and decision.action == "SELL":
        pos = positions[decision.symbol]
        active_intent = prepare_intent(
            decision.symbol,
            "SELL",
            float(pos["quantity"]),
            {"trade_template": {"reasoning": decision.reasoning, "confidence": decision.confidence}},
        )
        order = sm.execute_simulated_order(
            active_intent,
            lambda: client.place_market_sell(decision.symbol, float(pos["quantity"])),
        )
        active_intent["status"] = "SUBMITTED"
        active_intent["exchange_order_id"] = order.get("id")
        sm.save_intent(active_intent)
        sales_to_review.append(commit_sale(decision.symbol, order, "SELL", decision.reasoning, decision.confidence))
        executed_action = "SELL"
    else:
        logger.info("Exécution : HOLD (%s)", verdict.reason)

    for sale in sales_to_review:
        try:
            intellect, refl_usage = ai_brain.reflect_on_trade(sale, intellect, intel_snapshot)
            total_token_usage = total_token_usage + refl_usage
        except Exception as exc:
            logger.warning("Analyse après vente indisponible (%s).", type(exc).__name__)

    # 9. MÉMOIRE ÉPISODIQUE & CORTEX INTELLECTUEL
    memory_decision = {
        "timestamp": utc_now_iso(),
        "proposed_action": decision.action,
        "executed_action": executed_action,
        "symbol": decision.symbol,
        "confidence": decision.confidence,
        "guard_reason": verdict.reason,
        "reasoning": decision.reasoning,
        "next_wakeup_minutes": decision.next_wakeup_minutes,
        "deep_research_triggered": deep_research_triggered,
    }
    memory["recent_decisions"] = (memory.get("recent_decisions", []) + [memory_decision])[-5:]
    if decision.lesson_learned:
        memory["lessons_learned"] = (memory.get("lessons_learned", []) + [decision.lesson_learned])[-20:]
    sm.save_memory(memory)

    intellect["last_intel_summary"] = {
        "collected_at_utc": intel_snapshot.get("collected_at_utc"),
        "deep_research_triggered": deep_research_triggered,
        "deep_research_reason": deep_reason,
        "web_briefing": web_briefing,
        "trader_positioning": intel_snapshot.get("trader_positioning", {}),
        "top_news": intel_snapshot.get("news_headlines", [])[:5],
        "news_checked_at_utc": intel_snapshot.get("news_checked_at_utc"),
        "news_collected_at_utc": intel_snapshot.get("news_collected_at_utc"),
        "yahoo_macro": intel_snapshot.get("yahoo_macro", {}),
    }
    sm.save_intellect(intellect)

    # 10. MÉTABOLISME (AVEC SURTAXE DEEP RESEARCH), KILL SWITCH POST-CYCLE & ÉVOLUTION
    prev_status = state.get("status", "ALIVE")
    state = survival.apply_metabolism(
        state=state,
        real_equity_usd=real_equity,
        usdt_free_usd=usdt_free,
        positions=positions,
        token_usage=total_token_usage,
        deep_research_triggered=deep_research_triggered,
    )
    if state.get("status") == "CRITICAL" and prev_status != "CRITICAL":
        try:
            from src.telegram_reporter import send_instant_alert

            send_instant_alert(cfg, "CRITICAL", state)
        except Exception:
            pass

    wakeup_min = max(cfg.min_wakeup_minutes, min(decision.next_wakeup_minutes, cfg.max_wakeup_minutes))
    state["next_wakeup_minutes"] = wakeup_min
    state["next_scheduled_wakeup_utc"] = (
        (now_utc + timedelta(minutes=wakeup_min)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    )

    is_dead, death_reason = survival.check_death_condition(state)
    if is_dead and death_reason:
        result = survival.execute_euthanasia(state, trades, memory, death_reason, client, ai_brain)
        return int(result["status"] == "LIQUIDATION_PENDING")

    state = survival.check_evolution_and_offspring(state, memory, trades)
    sm.save_state(state)
    logger.info(
        "Cycle #%d terminé | Status=%s | Équité=%.2f $ | Net=%.2f $ | DeepResearch=%s | Prochain réveil=%d min",
        state["lifespan_cycles"],
        state["status"],
        state["real_binance_equity_usd"],
        state["net_survival_balance_usd"],
        deep_research_triggered,
        wakeup_min,
    )
    return 0


def main() -> None:
    sys.exit(run_heartbeat())


if __name__ == "__main__":
    main()
