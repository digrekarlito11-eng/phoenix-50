"""Assurance indépendante PHOENIX-006 sans réseau ni secret."""

import copy
import json
import multiprocessing
import time
from pathlib import Path

import pytest

from src.config import Config
from src.main import run_heartbeat
from src.state_manager import StateManager


def _intent(event="e1", client="c1", amount=5):
    return {"event_id": event, "client_order_id": client, "mode": "DRY_RUN",
            "symbol": "BTC/USDT", "side": "BUY", "amount": amount}


def _concurrent_registry_worker(path, barrier, calls):
    manager = StateManager(Path(path))
    barrier.wait()
    manager.execute_simulated_order(_intent(), lambda: calls.append(1) or {"id": "o1"})


def _lock_holder(path, ready_event, release_event):
    with StateManager(Path(path)).heartbeat_lock():
        ready_event.set()
        release_event.wait(5)


def test_twenty_processes_have_one_kernel_lock_owner(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    ready = ctx.Event()
    release = ctx.Event()

    first = ctx.Process(target=_lock_holder, args=(str(tmp_path), ready, release))
    first.start()
    assert ready.wait(5)
    contenders = []
    for _ in range(19):
        process = ctx.Process(target=_lock_holder, args=(str(tmp_path), ctx.Event(), release))
        process.start()
        contenders.append(process)
    time.sleep(1)
    assert first.is_alive()
    release.set()
    first.join(5)
    for process in contenders:
        process.join(5)
    assert not StateManager(tmp_path).lock_path.is_symlink()


def test_lock_metadata_does_not_control_kernel_ownership(tmp_path):
    manager = StateManager(tmp_path)
    manager.lock_path.write_text(json.dumps({"owner": "dead", "acquired_at_utc": "1970-01-01T00:00:00Z"}))
    with manager.heartbeat_lock() as metadata:
        assert metadata["owner"]
        assert json.loads(manager.lock_path.read_text())["owner"] == metadata["owner"]


def test_lock_file_is_stable_and_never_unlinked(tmp_path, monkeypatch):
    manager = StateManager(tmp_path)
    before = manager.lock_path
    monkeypatch.setattr(Path, "unlink", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("unlink interdit")
    ))
    with manager.heartbeat_lock():
        pass
    assert manager.lock_path == before
    assert manager.lock_path.exists()


def test_direct_registry_concurrency_is_serialized_or_rejected(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(2)
    calls = ctx.Manager().list()
    processes = [ctx.Process(target=_concurrent_registry_worker,
                             args=(str(tmp_path), barrier, calls)) for _ in range(2)]
    for process in processes:
        process.start()
    for process in processes:
        process.join(10)
    assert len(calls) <= 1


@pytest.mark.parametrize("bad", [
    {"version": 1, "orders": {"c": {}}},
    {"version": 1, "orders": {"c": {"client_order_id": "c", "status": "EXECUTED"}}},
    {"version": 1, "orders": {"c": {"client_order_id": "c", "fingerprint": "x",
                                      "status": "UNKNOWN", "result": {}}}},
])
def test_incomplete_registry_entries_are_rejected(tmp_path, bad):
    manager = StateManager(tmp_path)
    manager.simulated_orders_path.write_text(json.dumps(bad))
    with pytest.raises(RuntimeError):
        manager.load_simulated_orders()


def test_nonfinite_and_negative_order_entries_are_rejected(tmp_path):
    manager = StateManager(tmp_path)
    manager.simulated_orders_path.write_text(json.dumps({
        "version": 1, "orders": {"c": {
            "client_order_id": "c", "event_id": "e", "fingerprint": "f",
            "symbol": "BTC/USDT", "side": "BUY", "requested_amount": -1,
            "result": {"amount": float("nan")}, "created_at_utc": "x", "status": "EXECUTED"
        }}
    }))
    with pytest.raises(RuntimeError):
        manager.load_simulated_orders()


def test_prepared_with_executed_result_is_recovered_without_executor(tmp_path):
    manager = StateManager(tmp_path)
    intent = _intent()
    fingerprint = manager._order_fingerprint(intent)
    manager.save_simulated_orders({"version": 1, "orders": {
        "c1": {"client_order_id": "c1", "event_id": "e1", "fingerprint": fingerprint,
               "symbol": "BTC/USDT", "side": "BUY", "requested_amount": 5,
               "result": {"id": "o1"}, "created_at_utc": "2026-01-08T12:00:00Z", "status": "EXECUTED"}
    }})
    manager.save_intent({**intent, "status": "PREPARED"})
    result = manager.execute_simulated_order(intent, lambda: (_ for _ in ()).throw(
        AssertionError("second executor")
    ))
    assert result["id"] == "o1"


def test_submitted_without_snapshot_is_not_silently_replayed(tmp_path):
    manager = StateManager(tmp_path)
    intent = _intent()
    manager.save_intent({**intent, "status": "SUBMITTED"})
    with pytest.raises(RuntimeError):
        manager.recover_intent()


@pytest.mark.parametrize("amount_a, amount_b", [(5, 5.0), ("5", 5)])
def test_equivalent_numeric_amounts_have_same_fingerprint(amount_a, amount_b):
    first = _intent(amount=amount_a)
    second = _intent(amount=amount_b)
    assert StateManager._order_fingerprint(first) == StateManager._order_fingerprint(second)


def test_live_rejects_before_lock_or_registry(tmp_path):
    class Forbidden:
        def heartbeat_lock(self):
            raise AssertionError("lock ouvert en LIVE")

    assert run_heartbeat(Config(trading_mode="LIVE", data_dir=tmp_path),
                         state_manager=Forbidden()) == 1
