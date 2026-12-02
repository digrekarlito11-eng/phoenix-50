"""Régressions transactionnelles PHOENIX-003, indépendantes du moteur de stratégie."""

import json
import multiprocessing
import time
from pathlib import Path

import pytest

from src.config import Config
from src.main import run_heartbeat
from src.state_manager import StateManager


def _hold_lock(path: str, ready, release):
    manager = StateManager(Path(path))
    with manager.heartbeat_lock(ttl_seconds=30):
        ready.set()
        release.wait(5)


def test_two_processes_only_one_owns_the_financial_lock(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    ready_a, ready_b, release = ctx.Event(), ctx.Event(), ctx.Event()
    a = ctx.Process(target=_hold_lock, args=(str(tmp_path), ready_a, release))
    b = ctx.Process(target=_hold_lock, args=(str(tmp_path), ready_b, release))
    a.start()
    assert ready_a.wait(5)
    b.start()
    assert not ready_b.wait(3)
    b.join(5)
    release.set()
    a.join(5)
    b.join(5)
    assert a.exitcode == 0
    assert b.exitcode == 1


def test_expired_lock_is_recoverable_and_valid_lock_cannot_be_stolen(tmp_path):
    manager = StateManager(tmp_path)
    manager.lock_path.write_text(json.dumps({"owner": "old", "expires_at_utc": 0}))
    with manager.heartbeat_lock():
        assert manager.lock_path.exists()
        with pytest.raises(RuntimeError):
            with manager.heartbeat_lock():
                pass
    assert not manager.lock_path.exists()


def test_lock_releases_after_exception(tmp_path):
    manager = StateManager(tmp_path)
    with pytest.raises(ValueError):
        with manager.heartbeat_lock():
            raise ValueError("simulated crash")
    with manager.heartbeat_lock():
        pass


def test_owner_cannot_remove_another_owner_lock(tmp_path):
    manager = StateManager(tmp_path)
    with manager.heartbeat_lock():
        manager.lock_path.write_text(json.dumps({"owner": "other", "expires_at_utc": time.time() + 100}))
    assert manager.lock_path.exists()
    manager.lock_path.unlink()


def test_intent_recovery_applies_snapshot_once(tmp_path):
    manager = StateManager(tmp_path)
    state = {"real_binance_equity_usd": 49}
    trades = [{"event_id": "evt-1", "action": "BUY", "fee_usd": .01}]
    manager.save_intent({"event_id": "evt-1", "status": "CONFIRMED",
                         "snapshot": {"state": state, "trades": trades}})
    manager.recover_intent()
    assert manager.load_state()["real_binance_equity_usd"] == 49
    assert manager.load_trades() == trades
    assert manager.load_intent() is None
    manager.recover_intent()
    assert manager.load_trades() == trades


def test_unreconcilable_prepared_intent_blocks_safely(tmp_path):
    manager = StateManager(tmp_path)
    manager.save_intent({"event_id": "evt-2", "status": "PREPARED"})
    with pytest.raises(RuntimeError):
        manager.recover_intent()


def test_live_is_rejected_before_state_manager_creation(tmp_path):
    class ExplodingStateManager:
        def heartbeat_lock(self):
            raise AssertionError("lock must not be acquired in LIVE")

    assert run_heartbeat(Config(trading_mode="LIVE", data_dir=tmp_path),
                         state_manager=ExplodingStateManager()) == 1
