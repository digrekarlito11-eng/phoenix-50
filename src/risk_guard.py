"""Garde-fous code-level INVIOLABLES (droit de veto absolu sur les décisions IA)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import ceil, floor, isfinite
from typing import Any, Dict, List, Optional

from src.brain import TradeDecision
from src.config import PAPER_FEE_RATE, Config
from src.market_data import TIMEFRAME_MS

MAX_ESTIMATED_LOSS_USD = 0.25
MIN_NET_REWARD_RISK = 2.0


@dataclass(frozen=True)
class GuardVerdict:
    approved: bool
    reason: str
    adjusted_usdt_amount: float = 0.0
    clamped_stop_loss_pct: float = 0.0
    clamped_take_profit_pct: float = 0.0


def _parse_iso_utc(ts: str) -> Optional[datetime]:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


class RiskGuard:
    """Applique les règles de risque hardcodées que l'IA ne peut jamais contourner."""

    def __init__(self, config: Config) -> None:
        self.config = config

    def evaluate(
        self,
        decision: TradeDecision,
        state: Dict[str, Any],
        trades: List[Dict[str, Any]],
        min_notional: float,
        now_utc: Optional[datetime] = None,
        allowed_symbols: Optional[List[str]] = None,
        *,
        market_snapshot: Optional[Dict[str, Any]] = None,
    ) -> GuardVerdict:
        now = now_utc or datetime.now(timezone.utc)

        if decision.action == "HOLD":
            return GuardVerdict(approved=True, reason="HOLD autorisé (préservation du capital).")

        # 1. Validation dynamique des candidats du cycle (ou positions ouvertes)
        open_positions = state.get("positions", {}) or {}
        valid_symbols = set(self.config.whitelist_symbols if allowed_symbols is None else allowed_symbols) | set(open_positions.keys())
        if decision.symbol not in valid_symbols:
            return GuardVerdict(
                approved=False,
                reason=f"VETO : symbole {decision.symbol} hors candidats du scanner et hors positions ouvertes.",
            )

        if decision.action == "BUY":
            if decision.symbol in open_positions:
                return GuardVerdict(approved=False, reason="VETO : position déjà ouverte sur cette paire.")
            if len(open_positions) >= self.config.max_open_positions:
                return GuardVerdict(
                    approved=False,
                    reason=(
                        f"VETO : nombre maximal de positions simultanées atteint "
                        f"({len(open_positions)}/{self.config.max_open_positions})."
                    ),
                )

            valid_trades = [t for t in trades if self._valid_historical_trade(t, now)]
            unique_closed = self._unique_closed_trades(valid_trades)
            if self._loss_sum(unique_closed, now - timedelta(hours=24), now) >= 0.75:
                return GuardVerdict(False, "VETO : suspension des achats, pertes réalisées sur 24 h >= 0,75 USD.")
            if self._loss_sum(unique_closed, now - timedelta(days=7), now) >= 1.50:
                return GuardVerdict(False, "VETO : suspension des achats, pertes réalisées sur 7 jours >= 1,50 USD.")
            try:
                equity = float(state.get("real_binance_equity_usd"))
                peak = float(state.get("historical_highest_equity_usd", equity))
            except (TypeError, ValueError):
                return GuardVerdict(False, "VETO : sommet ou portefeuille invalide.")
            if not isfinite(equity) or not isfinite(peak) or equity < 0 or peak <= 0:
                return GuardVerdict(False, "VETO : sommet ou portefeuille invalide.")
            peak = max(peak, equity)
            if equity <= peak * 0.95:
                return GuardVerdict(False, "VETO : suspension des achats, drawdown du portefeuille >= 5 %.")

            if market_snapshot is None:
                return GuardVerdict(approved=False, reason="VETO : données de marché indisponibles.")
            asset = market_snapshot.get("assets", {}).get(decision.symbol, {})
            timeframes = asset.get("timeframes", {})
            for timeframe in TIMEFRAME_MS:
                indicators = timeframes.get(timeframe)
                if not indicators or "error" in indicators:
                    return GuardVerdict(
                        approved=False,
                        reason=f"VETO : données de bougies {timeframe} indisponibles ou périmées.",
                    )
            spread = asset.get("spread_pct")
            if spread is None or not isfinite(spread) or spread < 0:
                return GuardVerdict(approved=False, reason="VETO : spread du carnet indisponible.")
            if spread > self.config.scanner_max_spread_pct * 100:
                return GuardVerdict(approved=False, reason="VETO : spread du carnet trop élevé.")

            # 3. Limite d’entrées sur 24 h, distincte des sorties
            cutoff_24h = now - timedelta(hours=24)
            recent_24h = [
                t for t in trades
                if t.get("action") == "BUY"
                and (dt := _parse_iso_utc(t.get("timestamp", ""))) is not None
                and cutoff_24h <= dt <= now
            ]
            if len(recent_24h) >= self.config.max_trades_per_24h:
                return GuardVerdict(
                    approved=False,
                    reason=(
                        f"VETO : limite anti-overtrading atteinte ({len(recent_24h)}/"
                        f"{self.config.max_trades_per_24h} achats sur 24h)."
                    ),
                )

            # 4. Cooldown de 2h après 2 pertes consécutives
            closed_with_pnl = [
                t for t in valid_trades if t.get("realized_pnl_usd") is not None
            ]
            if len(closed_with_pnl) >= self.config.consecutive_losses_cooldown_threshold:
                last_n = closed_with_pnl[-self.config.consecutive_losses_cooldown_threshold :]
                if all(float(t["realized_pnl_usd"]) < 0 for t in last_n):
                    last_loss_dt = _parse_iso_utc(last_n[-1].get("timestamp", ""))
                    if last_loss_dt is not None:
                        elapsed = now - last_loss_dt
                        cooldown = timedelta(hours=self.config.cooldown_hours_after_losses)
                        if elapsed < cooldown:
                            remaining_min = int((cooldown - elapsed).total_seconds() // 60) + 1
                            return GuardVerdict(
                                approved=False,
                                reason=(
                                    f"VETO : cooldown actif après {self.config.consecutive_losses_cooldown_threshold} "
                                    f"pertes consécutives ({remaining_min} min restantes)."
                                ),
                            )

            if decision.stop_loss_pct <= 0 or decision.take_profit_pct <= 0:
                return GuardVerdict(
                    approved=False,
                    reason="VETO : stop_loss_pct et take_profit_pct sont obligatoires sur tout BUY.",
                )

            clamped_sl = round(
                min(max(decision.stop_loss_pct, self.config.min_stop_loss_pct), self.config.max_stop_loss_pct), 4
            )
            clamped_tp = round(max(decision.take_profit_pct, self.config.min_take_profit_pct), 4)

            if not isfinite(decision.confidence) or decision.confidence < self.config.min_confidence:
                return GuardVerdict(approved=False, reason="VETO : confiance insuffisante.")

            # Coût estimé par unité de notionnel : spread et frais aller-retour.
            # Au stop, les frais de sortie sont budgétés sur le notionnel initial.
            round_trip_cost = 2 * PAPER_FEE_RATE + spread / 100
            estimated_loss_rate = clamped_sl + round_trip_cost
            net_reward_rate = clamped_tp - round_trip_cost - PAPER_FEE_RATE * clamped_tp
            if net_reward_rate < MIN_NET_REWARD_RISK * estimated_loss_rate:
                return GuardVerdict(approved=False, reason="VETO : ratio gain/risque net inférieur à 2:1.")

            total_equity = float(state.get("real_binance_equity_usd", 0.0))
            usdt_free = float(state.get("usdt_free_usd", 0.0))
            if not (isfinite(total_equity) and isfinite(usdt_free)):
                return GuardVerdict(approved=False, reason="VETO : solde invalide.")
            max_allowed_usd = total_equity * self.config.max_position_size_pct

            requested_pct = min(decision.position_size_pct, self.config.max_position_size_pct)
            cash_for_order = (usdt_free - 0.000001) / (1 + PAPER_FEE_RATE)
            risk_order_limit = MAX_ESTIMATED_LOSS_USD / estimated_loss_rate
            max_order = min(max_allowed_usd, cash_for_order, risk_order_limit)
            if requested_pct <= 0 or not isfinite(min_notional) or min_notional <= 0:
                return GuardVerdict(approved=False, reason="VETO : taille ou minimum Binance invalide.")
            # Marge de 5 % au-dessus du minimum, arrondie au centime supérieur.
            min_viable = ceil(min_notional * 1.05 * 100) / 100
            if min_viable > risk_order_limit:
                return GuardVerdict(
                    approved=False,
                    reason="VETO : minimum Binance incompatible avec le risque estimé de 0,25 USD.",
                )
            if min_viable > max_order:
                return GuardVerdict(
                    approved=False,
                    reason="VETO : minimum Binance incompatible avec l’exposition ou le cash disponible.",
                )
            target_usd = min(max(usdt_free * requested_pct, min_viable), max_order)
            adjusted_amount = max(min_viable, floor(target_usd * 10000) / 10000)

            return GuardVerdict(
                approved=True,
                reason=(
                    "BUY approuvé par RiskGuard."
                ),
                adjusted_usdt_amount=adjusted_amount,
                clamped_stop_loss_pct=clamped_sl,
                clamped_take_profit_pct=clamped_tp,
            )

        # 6. Règles spécifiques SELL
        if decision.action == "SELL":
            positions = state.get("positions", {})
            pos = positions.get(decision.symbol)
            if not pos or float(pos.get("value_usd", 0.0)) < min_notional:
                return GuardVerdict(
                    approved=False,
                    reason=f"VETO : aucune position vendable >= MIN_NOTIONAL sur {decision.symbol}.",
                )
            return GuardVerdict(approved=True, reason="SELL approuvé par RiskGuard.")

        return GuardVerdict(approved=False, reason=f"VETO : action inconnue {decision.action}.")

    @staticmethod
    def _unique_closed_trades(trades: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        seen = set()
        result = []
        for trade in trades:
            if trade.get("realized_pnl_usd") is None:
                continue
            key = trade.get("event_id") or trade.get("trade_id")
            if key is None or str(key).strip() == "":
                result.append(trade)
                continue
            key = str(key)
            if key in seen:
                continue
            seen.add(key)
            result.append(trade)
        return result

    @staticmethod
    def _valid_historical_trade(trade: Dict[str, Any], now: datetime) -> bool:
        stamp = _parse_iso_utc(trade.get("timestamp", ""))
        raw = trade.get("timestamp", "")
        if stamp is None or not isinstance(raw, str) or "T" not in raw:
            return False
        # Aware timestamps retain an explicit UTC offset or Z.
        if raw.endswith("Z") is False and "+" not in raw and "-" not in raw[10:]:
            return False
        return stamp <= now

    @staticmethod
    def _loss_sum(trades: List[Dict[str, Any]], start: datetime, end: datetime) -> float:
        total = 0.0
        for trade in trades:
            stamp = _parse_iso_utc(trade.get("timestamp", ""))
            if stamp is None or not start <= stamp <= end:
                continue
            try:
                pnl = float(trade["realized_pnl_usd"])
            except (KeyError, TypeError, ValueError):
                continue
            if isfinite(pnl) and pnl < 0:
                total += -pnl
        return round(total, 8)

    def check_emergency_stop_losses(
        self,
        state: Dict[str, Any],
    ) -> List[Dict[str, Any]]:
        """Vérifie à chaque cycle si une position ouverte dépasse son stop-loss (max absolu -4%)."""
        triggered: List[Dict[str, Any]] = []
        positions = state.get("positions", {})
        for symbol, pos in positions.items():
            entry_price = float(pos.get("entry_price") or 0.0)
            current_price = float(pos.get("price_usd") or 0.0)
            if entry_price <= 0 or current_price <= 0:
                continue
            sl_pct = min(float(pos.get("stop_loss_pct") or self.config.max_stop_loss_pct), self.config.max_stop_loss_pct)
            drawdown = (current_price - entry_price) / entry_price
            if drawdown <= -sl_pct:
                triggered.append(
                    {
                        "symbol": symbol,
                        "quantity": float(pos["quantity"]),
                        "entry_price": entry_price,
                        "current_price": current_price,
                        "drawdown_pct": round(drawdown * 100.0, 2),
                        "stop_loss_pct": round(sl_pct * 100.0, 2),
                    }
                )
        return triggered
