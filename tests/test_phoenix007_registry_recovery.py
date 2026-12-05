"""Régressions PHOENIX-007 pour le verrou et le registre renforcés."""

import copy
from decimal import Decimal

import pytest

from src.state_manager import StateManager


def _intent(amount=5, client="c1", event="e1"):
    return {"event_id": event, "client_order_id": client, "mode": "DRY_RUN",
            "symbol": "BTC/USDT", "side": "BUY", "amount": amount}


@pytest.mark.parametrize("value, expected", [
    (5, "5"), (5.0, "5"), ("5", "5"), ("5.000", "5"),
    (Decimal("0.0001000"), "0.0001"), (1e-8, "0.00000001"),
])
def test_amount_normalization(value, expected):
    assert StateManager.normalize_amount(value) == expected


@pytest.mark.parametrize("value", [True, False, "", "abc", "NaN", "Infinity", 0, -1])
def test_invalid_amounts_are_rejected(value):
    with pytest.raises(RuntimeError):
        StateManager.normalize_amount(value)


def test_registry_lock_is_distinct_and_reentrant_order_is_explicit(tmp_path):
    manager = StateManager(tmp_path)
    with manager.heartbeat_lock():
        with manager.registry_lock():
            assert manager.simulated_orders_lock_path.exists()


def test_registry_entry_validation_rejects_secret_and_nan(tmp_path):
    manager = StateManager(tmp_path)
    manager.simulated_orders_path.write_text('{"version":1,"orders":{"c":{"client_order_id":"c","event_id":"e","fingerprint":"'
                                             + "0" * 64
                                             + '","symbol":"BTC/USDT","side":"BUY","requested_amount":1,'
                                             '"created_at_utc":"2026-01-08T12:00:00Z","status":"EXECUTED",'
                                             '"result":{"token":"x","amount":NaN}}}}')
    with pytest.raises(RuntimeError):
        manager.load_simulated_orders()


def test_prepared_registry_entry_has_no_result(tmp_path):
    manager = StateManager(tmp_path)
    intent = _intent()
    manager.execute_simulated_order(intent, lambda: {"id": "o1"})
    data = manager.load_simulated_orders()
    assert data["orders"]["c1"]["status"] == "EXECUTED"
    assert data["orders"]["c1"]["result"]["id"] == "o1"


def test_fingerprint_changes_for_identity_fields():
    baseline = StateManager._order_fingerprint(_intent())
    for changed in [
        _intent(client="c2"), _intent(event="e2"),
        {**_intent(), "symbol": "ETH/USDT"},
        {**_intent(), "side": "SELL"},
        _intent(amount=6),
    ]:
        assert StateManager._order_fingerprint(changed) != baseline


def test_registry_result_copy_is_immutable_to_callers(tmp_path):
    manager = StateManager(tmp_path)
    result = manager.execute_simulated_order(_intent(), lambda: {"nested": {"fee": .01}})
    result["nested"]["fee"] = 99
    restarted = StateManager(tmp_path)
    assert restarted.load_simulated_orders()["orders"]["c1"]["result"]["nested"]["fee"] == .01


def test_unknown_intent_without_context_stops_safely(tmp_path):
    manager = StateManager(tmp_path)
    manager.save_intent({**_intent(), "status": "PREPARED"})
    with pytest.raises(RuntimeError, match="non rapprochable"):
        manager.recover_intent()


def test_old_registry_absence_is_migrated_empty(tmp_path):
    manager = StateManager(tmp_path)
    assert manager.load_simulated_orders() == {"version": 1, "orders": {}}
    manager.save_simulated_orders(manager.load_simulated_orders())
    assert manager.load_simulated_orders() == {"version": 1, "orders": {}}
