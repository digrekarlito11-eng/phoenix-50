"""Réduction pure d'une exécution DRY_RUN vers un état comptable."""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Tuple


def reduce_transaction(
    state_before: Dict[str, Any],
    trades_before: List[Dict[str, Any]],
    intent: Dict[str, Any],
    execution_result: Dict[str, Any],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]:
    """Construit state_after et trades_after sans modifier aucun argument."""
    state = copy.deepcopy(state_before)
    trades = copy.deepcopy(trades_before)
    result = copy.deepcopy(execution_result)
    context = copy.deepcopy(intent.get("recovery_context") or {})
    side = intent.get("side")
    symbol = intent.get("symbol")
    event_id = intent.get("event_id")
    client_order_id = intent.get("client_order_id")
    if side not in ("BUY", "SELL") or not isinstance(symbol, str) or not symbol:
        raise ValueError("Contexte transactionnel incohérent.")
    required = ("price", "amount", "cost", "fee_usd")
    if any(key not in result for key in required):
        raise ValueError("Résultat d'exécution incomplet.")
    try:
        price = float(result["price"])
        quantity = float(result["amount"])
        cost = float(result["cost"])
        fee = float(result["fee_usd"])
    except (TypeError, ValueError) as exc:
        raise ValueError("Résultat d'exécution non numérique.") from exc
    if not all(math.isfinite(value) for value in (price, quantity, cost, fee)):
        raise ValueError("Résultat d'exécution non fini.")
    if price <= 0 or quantity <= 0 or cost < 0 or fee < 0:
        raise ValueError("Résultat d'exécution incohérent.")
    if any(trade.get("event_id") == event_id for trade in trades):
        return state, trades, {"event_id": event_id, "client_order_id": client_order_id}
    usdt = float(state.get("usdt_free_usd", 0.0))
    positions = copy.deepcopy(state.get("positions", {}))
    template = copy.deepcopy(context.get("trade_template") or {})
    template.update({
        "event_id": event_id,
        "client_order_id": client_order_id,
        "symbol": symbol,
        "action": side,
        "price": price,
        "quantity": quantity,
        "cost_usd": cost,
        "fee_usd": fee,
        "mode": "DRY_RUN",
    })
    if side == "BUY":
        if symbol in positions:
            raise ValueError("Position déjà présente dans le contexte de reprise.")
        position = copy.deepcopy(context.get("position_template") or {})
        position.update({
            "quantity": quantity,
            "price_usd": price,
            "value_usd": cost,
            "entry_price": price,
            "entry_fee_usd": fee,
        })
        positions[symbol] = position
        usdt -= cost + fee
        template.setdefault("realized_pnl_usd", None)
    else:
        position = positions.get(symbol)
        if not position or quantity > float(position.get("quantity", 0.0)) + 1e-12:
            raise ValueError("Position de vente absente ou quantité excessive.")
        entry_price = float(position.get("entry_price") or price)
        entry_fee = float(position.get("entry_fee_usd", 0.0))
        remaining = round(float(position["quantity"]) - quantity, 12)
        if remaining <= 0:
            del positions[symbol]
        else:
            position["quantity"] = remaining
            position["value_usd"] = remaining * price
            positions[symbol] = position
        usdt += cost - fee
        template["realized_pnl_usd"] = round(
            cost - entry_price * quantity - fee - entry_fee * quantity / (quantity + max(remaining, 0.0)), 6
        )
    state["positions"] = positions
    state["usdt_free_usd"] = round(usdt, 6)
    state["cumulative_trading_fees_usd"] = round(
        float(state.get("cumulative_trading_fees_usd", 0.0)) + fee, 6
    )
    state["real_binance_equity_usd"] = round(
        usdt + sum(float(position.get("value_usd", 0.0)) for position in positions.values()), 6
    )
    state["net_survival_balance_usd"] = round(
        state["real_binance_equity_usd"] - float(state.get("cumulative_api_and_metabolism_cost_usd", 0.0)), 6
    )
    trades.append(template)
    return state, trades, {"event_id": event_id, "client_order_id": client_order_id}
