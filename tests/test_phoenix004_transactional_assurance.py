"""Tests adverses indépendants PHOENIX-004. Aucun appel réseau ou ordre n'est effectué."""

import copy
import json
import multiprocessing
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.brain import TradeDecision
from src.config import Config
from src.market_data import TIMEFRAME_MS
from src.risk_guard import RiskGuard
from src.state_manager import StateManager


NOW = datetime(2026, 1, 8, 12, tzinfo=timezone.utc)


def _decision(confidence=.8, action="BUY"):
    return TradeDecision(action=action, symbol="BTC/USDT", position_size_pct=.3,
                         stop_loss_pct=.02, take_profit_pct=.06, confidence=confidence,
                         reasoning="qualification", next_wakeup_minutes=15, lesson_learned="")


def _snapshot():
    return {"assets": {"BTC/USDT": {"spread_pct": .01, "timeframes": {
        tf: {"trend_alignment": "BULLISH", "volume_vs_avg_pct": 10} for tf in TIMEFRAME_MS}}}}


def _state(**extra):
    state = {"real_binance_equity_usd": 50.0, "usdt_free_usd": 50.0, "positions": {},
             "historical_highest_equity_usd": 50.0}
    state.update(extra)
    return state


def _hold(path, ready, release):
    with StateManager(Path(path)).heartbeat_lock():
        ready.set()
        release.wait(5)


def test_risk_guard_is_deeply_pure_for_approved_and_refused_paths():
    guard = RiskGuard(Config())
    for decision, state, trades, snapshot in [
        (_decision(), _state(), [], _snapshot()),
        (_decision(confidence=.1), _state(), [], _snapshot()),
        (_decision(), _state(real_binance_equity_usd=47.5), [], _snapshot()),
        (_decision(), _state(), [], None),
    ]:
        before = copy.deepcopy((decision, state, trades, snapshot, guard.config))
        try:
            guard.evaluate(decision, state, trades, 5, NOW, market_snapshot=snapshot)
        except Exception:
            pass
        assert (decision, state, trades, snapshot, guard.config) == before


def test_valid_offsets_and_exact_now_are_accepted():
    guard = RiskGuard(Config())
    trades = [{"timestamp": "2026-01-08T12:00:00+00:00", "realized_pnl_usd": -.7499}]
    assert guard.evaluate(_decision(), _state(), trades, 5, NOW, market_snapshot=_snapshot()).approved
    trades[0]["timestamp"] = "2026-01-08T13:00:00+01:00"
    assert guard.evaluate(_decision(), _state(), trades, 5, NOW, market_snapshot=_snapshot()).approved


@pytest.mark.parametrize("timestamp", [None, "", "2026-01-08T12:00:00", "invalid"])
def test_invalid_or_naive_timestamps_are_ignored(timestamp):
    trade = {"timestamp": timestamp, "realized_pnl_usd": -2.0}
    assert RiskGuard(Config()).evaluate(
        _decision(), _state(), [trade], 5, NOW, market_snapshot=_snapshot()
    ).approved


def test_ten_processes_have_one_lock_owner(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    ready = [ctx.Event() for _ in range(10)]
    release = ctx.Event()
    processes = [ctx.Process(target=_hold, args=(str(tmp_path), ready[i], release)) for i in range(10)]
    processes[0].start()
    assert ready[0].wait(5)
    for process in processes[1:]:
        process.start()
    time.sleep(2)
    owners = sum(event.is_set() for event in ready)
    release.set()
    for process in processes:
        process.join(5)
    assert owners == 1


def test_malformed_lock_is_never_stolen(tmp_path):
    manager = StateManager(tmp_path)
    manager.lock_path.write_text("")
    with pytest.raises(RuntimeError):
        with manager.heartbeat_lock():
            pass
    assert manager.lock_path.read_text() == ""


def test_submitted_intent_is_explicitly_reconcilable(tmp_path):
    manager = StateManager(tmp_path)
    manager.save_intent({"event_id": "e1", "client_order_id": "c1", "status": "SUBMITTED"})
    with pytest.raises(RuntimeError):
        manager.recover_intent()


def test_client_order_id_has_durable_simulated_registry(tmp_path):
    manager = StateManager(tmp_path)
    assert hasattr(manager, "simulated_orders_path")


def test_expired_lock_recovery_cannot_delete_a_new_owner(tmp_path, monkeypatch):
    manager = StateManager(tmp_path)
    manager.lock_path.write_text(json.dumps({"owner": "old", "expires_at_utc": 0}))
    original_unlink = Path.unlink
    replaced = {"done": False}

    def race(path, *args, **kwargs):
        if path == manager.lock_path and not replaced["done"]:
            replaced["done"] = True
            path.write_text(json.dumps({"owner": "new", "expires_at_utc": time.time() + 100}))
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", race)
    with manager.heartbeat_lock():
        assert json.loads(manager.lock_path.read_text())["owner"] == "new"
