"""Tests indépendants de reprise comptable PHOENIX-008."""

import copy
import json

import pytest

from src.state_manager import StateManager
from src.transaction_recovery import reduce_transaction


def intent(side="BUY", event="e1", client="c1"):
    return {
        "event_id": event, "client_order_id": client, "fingerprint": "f" * 64,
        "symbol": "BTC/USDT", "side": side, "mode": "DRY_RUN", "amount": 10,
        "recovery_context": {
            "state_before": {
                "usdt_free_usd": 50.0, "real_binance_equity_usd": 50.0,
                "cumulative_trading_fees_usd": 0.0, "positions": {},
            },
            "trades_before": [], "position_template": {"base": "BTC"},
            "trade_template": {},
        },
    }


def result():
    return {"price": 100.0, "amount": .1, "cost": 10.0, "fee_usd": .01}


def test_buy_reducer_is_pure_and_idempotent():
    operation = intent()
    state = copy.deepcopy(operation["recovery_context"]["state_before"])
    trades = []
    state_after, trades_after, _ = reduce_transaction(state, trades, operation, result())
    assert state == operation["recovery_context"]["state_before"]
    assert trades == []
    assert state_after["usdt_free_usd"] == 39.99
    assert state_after["positions"]["BTC/USDT"]["quantity"] == .1
    again, again_trades, _ = reduce_transaction(state, trades, operation, result())
    assert again == state_after
    assert again_trades == trades_after


def test_sell_reducer_applies_fee_and_realized_pnl_once():
    operation = intent("SELL")
    before = operation["recovery_context"]["state_before"]
    before["positions"] = {"BTC/USDT": {"quantity": .1, "entry_price": 100, "entry_fee_usd": .01,
                                         "value_usd": 10}}
    after, trades, _ = reduce_transaction(before, [], operation, result())
    assert after["usdt_free_usd"] == 59.99
    assert after["positions"] == {}
    assert trades[0]["realized_pnl_usd"] == -.02


def test_incompatible_result_is_rejected_without_mutation():
    operation = intent()
    state = copy.deepcopy(operation["recovery_context"]["state_before"])
    with pytest.raises(ValueError):
        reduce_transaction(state, [], operation, {"price": 100, "amount": .1, "cost": 10, "fee_usd": -1})
    assert state["usdt_free_usd"] == 50


def test_prepared_intent_with_executed_registry_recovers_without_executor(tmp_path):
    manager = StateManager(tmp_path)
    operation = intent()
    operation["recovery_context"]["state_before"] = operation["recovery_context"]["state_before"]
    operation["recovery_context"]["trades_before"] = []
    operation["fingerprint"] = manager._order_fingerprint(operation)
    manager.save_intent({**operation, "status": "PREPARED"})
    manager.save_simulated_orders({"version": 1, "orders": {
        "c1": {
            "client_order_id": "c1", "event_id": "e1", "fingerprint": operation["fingerprint"],
            "symbol": "BTC/USDT", "side": "BUY", "requested_amount": 10,
            "created_at_utc": "2026-01-08T12:00:00Z", "status": "EXECUTED", "result": result(),
        }
    }})
    manager.recover_intent()
    assert manager.load_intent() is None
    assert manager.load_trades()[0]["event_id"] == "e1"
    assert manager.load_state()["usdt_free_usd"] == 39.99


def test_old_incomplete_intent_stops_safely(tmp_path):
    manager = StateManager(tmp_path)
    manager.save_intent({"status": "PREPARED", "event_id": "old"})
    with pytest.raises(RuntimeError):
        manager.recover_intent()
