"""Tests PHOENIX-005 du registre durable d'ordres simulés."""

import json

import pytest

from src.state_manager import StateManager


def intent(event="event-1", client="client-1", amount=5.0):
    return {"event_id": event, "client_order_id": client, "mode": "DRY_RUN",
            "symbol": "BTC/USDT", "side": "BUY", "amount": amount}


def test_absent_and_empty_registry_are_compatible(tmp_path):
    manager = StateManager(tmp_path)
    assert manager.load_simulated_orders() == {"version": 1, "orders": {}}
    manager.save_simulated_orders({"version": 1, "orders": {}})
    assert manager.load_simulated_orders()["orders"] == {}


def test_malformed_registry_is_rejected(tmp_path):
    manager = StateManager(tmp_path)
    manager.simulated_orders_path.write_text("{bad")
    with pytest.raises(RuntimeError):
        manager.load_simulated_orders()
    manager.simulated_orders_path.write_text(json.dumps({"version": 2, "orders": {}}))
    with pytest.raises(RuntimeError):
        manager.load_simulated_orders()


def test_first_execution_is_durable_and_second_reuses_result(tmp_path):
    manager = StateManager(tmp_path)
    calls = []
    first = manager.execute_simulated_order(intent(), lambda: calls.append(1) or {"id": "o1", "fee_usd": .01})
    second = manager.execute_simulated_order(intent(), lambda: calls.append(2) or {"id": "o2"})
    assert first == second == {"id": "o1", "fee_usd": .01}
    assert calls == [1]


def test_same_client_id_with_different_fingerprint_is_rejected(tmp_path):
    manager = StateManager(tmp_path)
    manager.execute_simulated_order(intent(), lambda: {"id": "o1"})
    with pytest.raises(RuntimeError):
        manager.execute_simulated_order(intent(amount=6), lambda: {"id": "o2"})


def test_registry_survives_state_manager_restart(tmp_path):
    StateManager(tmp_path).execute_simulated_order(intent(), lambda: {"id": "o1"})
    restarted = StateManager(tmp_path)
    calls = []
    assert restarted.execute_simulated_order(intent(), lambda: calls.append(1) or {"id": "o2"})["id"] == "o1"
    assert calls == []


def test_distinct_client_ids_are_distinct_operations(tmp_path):
    manager = StateManager(tmp_path)
    manager.execute_simulated_order(intent(), lambda: {"id": "o1"})
    manager.execute_simulated_order(intent(event="event-2", client="client-2"), lambda: {"id": "o2"})
    assert len(manager.load_simulated_orders()["orders"]) == 2


def test_result_is_immutable_after_registry_write(tmp_path):
    manager = StateManager(tmp_path)
    result = manager.execute_simulated_order(intent(), lambda: {"id": "o1", "fee_usd": .01})
    result["fee_usd"] = 99
    assert manager.load_simulated_orders()["orders"]["client-1"]["result"]["fee_usd"] == .01


def test_registry_contains_no_secret(tmp_path):
    manager = StateManager(tmp_path)
    manager.execute_simulated_order(intent(), lambda: {"id": "o1"})
    text = manager.simulated_orders_path.read_text()
    assert "api_key" not in text.lower()
    assert "secret" not in text.lower()


def test_atomic_registry_write_failure_preserves_previous_result(tmp_path, monkeypatch):
    manager = StateManager(tmp_path)
    manager.execute_simulated_order(intent(), lambda: {"id": "o1"})
    original = manager._atomic_write_json
    monkeypatch.setattr(manager, "_atomic_write_json", lambda *args: (_ for _ in ()).throw(OSError("disk")))
    with pytest.raises(OSError):
        manager.execute_simulated_order(intent(event="event-2", client="client-2"), lambda: {"id": "o2"})
    monkeypatch.setattr(manager, "_atomic_write_json", original)
    assert manager.load_simulated_orders()["orders"]["client-1"]["result"]["id"] == "o1"
