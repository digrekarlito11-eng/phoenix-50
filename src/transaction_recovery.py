"""Unique, pure accounting reducer for DRY_RUN transactions."""
from __future__ import annotations
import copy
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Tuple

def _dec(v: Any, name: str, positive=False) -> Decimal:
    if isinstance(v, bool) or v is None: raise ValueError(f"{name} invalide")
    try: d = Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError) as e: raise ValueError(f"{name} non numérique") from e
    if not d.is_finite() or (positive and d <= 0): raise ValueError(f"{name} invalide")
    return d

def _money(v: Decimal) -> float: return float(v.quantize(Decimal("0.000001")))

def reduce_transaction(state_before: Dict[str, Any], trades_before: List[Dict[str, Any]], intent: Dict[str, Any], execution_result: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]]:
    state, trades, result = copy.deepcopy(state_before), copy.deepcopy(trades_before), copy.deepcopy(execution_result)
    side, symbol, event_id = intent.get("side"), intent.get("symbol"), intent.get("event_id")
    if side not in ("BUY", "SELL") or not isinstance(symbol, str) or not symbol or not isinstance(event_id, str) or not event_id: raise ValueError("Contexte transactionnel incohérent.")
    if any(k not in result for k in ("price", "amount", "cost", "fee_usd")): raise ValueError("Résultat d'exécution incomplet.")
    price, qty, cost = (_dec(result[k], k, True) for k in ("price", "amount", "cost")); fee = _dec(result["fee_usd"], "fee_usd")
    if fee < 0 or abs(cost-price*qty) > max(Decimal("0.000001"), cost*Decimal("0.000001")): raise ValueError("Résultat d'exécution incohérent.")
    for k in ("symbol", "side", "event_id", "client_order_id", "fingerprint"):
        if k in result and str(result[k]).upper() != str(intent.get(k)).upper(): raise ValueError(f"Résultat {k} incohérent.")
    existing = next((t for t in trades if t.get("event_id") == event_id), None)
    if existing:
        if existing.get("fingerprint") not in (None, intent.get("fingerprint")): raise ValueError("event_id déjà utilisé avec un contenu différent.")
        return state, trades, {"event_id": event_id, "client_order_id": intent.get("client_order_id")}
    positions = copy.deepcopy(state.get("positions", {})); usdt = _dec(state.get("usdt_free_usd", 0), "solde")
    context = copy.deepcopy(intent.get("recovery_context") or {}); template = copy.deepcopy(context.get("trade_template") or {})
    template.update(event_id=event_id, client_order_id=intent.get("client_order_id"), symbol=symbol, price=_money(price), quantity=_money(qty), cost_usd=_money(cost), fee_usd=_money(fee), mode="DRY_RUN")
    template.setdefault("action", side)
    if side == "BUY":
        if symbol in positions: raise ValueError("Position déjà présente.")
        if usdt < cost+fee: raise ValueError("Solde USDT insuffisant.")
        pos = copy.deepcopy(context.get("position_template") or {}); pos.update(quantity=_money(qty), price_usd=_money(price), value_usd=_money(cost), entry_price=_money(price), entry_fee_usd=_money(fee), entry_fee_remaining_usd=_money(fee)); positions[symbol] = pos; usdt -= cost+fee; template.setdefault("realized_pnl_usd", None)
    else:
        pos = positions.get(symbol)
        if not pos: raise ValueError("Position de vente absente.")
        old_qty = _dec(pos.get("quantity"), "position", True)
        if qty > old_qty: raise ValueError("Quantité excessive.")
        old_fee = _dec(pos.get("entry_fee_remaining_usd", pos.get("entry_fee_usd", 0)), "frais entrée"); fee_in = old_fee if qty == old_qty else old_fee*qty/old_qty; remain = old_qty-qty; entry = _dec(pos.get("entry_price", price), "prix entrée", True)
        template["realized_pnl_usd"] = _money(cost-entry*qty-fee_in-fee)
        if remain == 0: del positions[symbol]
        else: pos.update(quantity=_money(remain), value_usd=_money(remain*price), entry_fee_remaining_usd=_money(old_fee-fee_in), entry_fee_usd=_money(old_fee-fee_in)); positions[symbol] = pos
        usdt += cost-fee
    state["positions"] = positions; state["usdt_free_usd"] = _money(usdt); state["cumulative_trading_fees_usd"] = _money(_dec(state.get("cumulative_trading_fees_usd", 0), "frais")+fee); state["real_binance_equity_usd"] = _money(usdt+sum(_dec(p.get("value_usd", 0), "valeur") for p in positions.values())); state["net_survival_balance_usd"] = _money(_dec(state["real_binance_equity_usd"], "équité")-_dec(state.get("cumulative_api_and_metabolism_cost_usd", 0), "coûts")); trades.append(template)
    return state, trades, {"event_id": event_id, "client_order_id": intent.get("client_order_id")}
