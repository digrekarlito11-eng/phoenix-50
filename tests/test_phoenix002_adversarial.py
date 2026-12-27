"""Tests indépendants PHOENIX-002. Ils ciblent les invariants financiers sans modifier le produit."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from src.brain import TradeDecision
from src.config import Config
from src.market_data import TIMEFRAME_MS
from src.risk_guard import RiskGuard
from src.state_manager import StateManager


NOW = datetime(2026, 1, 8, 12, tzinfo=timezone.utc)


def _decision(action="BUY", confidence=.8):
    return TradeDecision(action=action, symbol="BTC/USDT", position_size_pct=.3,
                         stop_loss_pct=.02, take_profit_pct=.06, confidence=confidence,
                         reasoning="audit", next_wakeup_minutes=15, lesson_learned="")


def _snapshot(spread=.01):
    return {"assets": {"BTC/USDT": {"spread_pct": spread, "timeframes": {
        tf: {"trend_alignment": "BULLISH", "volume_vs_avg_pct": 10} for tf in TIMEFRAME_MS}}}}


def _state(**extra):
    state = {"real_binance_equity_usd": 50.0, "usdt_free_usd": 50.0, "positions": {},
             "historical_highest_equity_usd": 50.0}
    state.update(extra)
    return state


def _loss(age_hours=1, amount=.75, **extra):
    item = {"timestamp": (NOW - timedelta(hours=age_hours)).isoformat(),
            "action": "SELL", "symbol": "BTC/USDT", "realized_pnl_usd": -amount}
    item.update(extra)
    return item


def test_exact_financial_boundaries_are_inclusive():
    guard = RiskGuard(Config())
    almost = guard.evaluate(_decision(), _state(), [_loss(amount=.7499)], 5, NOW, market_snapshot=_snapshot())
    exact = guard.evaluate(_decision(), _state(), [_loss(amount=.75)], 5, NOW, market_snapshot=_snapshot())
    assert almost.approved
    assert not exact.approved


def test_old_loss_is_excluded_and_future_loss_is_excluded():
    guard = RiskGuard(Config())
    trades = [_loss(age_hours=24.000001), _loss(age_hours=-1)]
    assert guard.evaluate(_decision(), _state(), trades, 5, NOW, market_snapshot=_snapshot()).approved


def test_sell_remains_allowed_during_entry_suspension():
    state = _state(real_binance_equity_usd=49, usdt_free_usd=29,
                   positions={"BTC/USDT": {"value_usd": 20}})
    result = RiskGuard(Config()).evaluate(_decision("SELL"), state, [_loss()], 5, NOW)
    assert result.approved


def test_drawdown_boundary_is_inclusive_and_peak_does_not_decrease():
    guard = RiskGuard(Config())
    state = _state(real_binance_equity_usd=47.5)
    result = guard.evaluate(_decision(), state, [], 5, NOW, market_snapshot=_snapshot())
    assert not result.approved
    assert state["historical_highest_equity_usd"] == 50


def test_confidence_below_normal_threshold_is_always_rejected():
    result = RiskGuard(Config()).evaluate(
        _decision(confidence=.60), _state(), [], 5, NOW, market_snapshot=_snapshot()
    )
    assert not result.approved


def test_distinct_identical_legacy_closures_are_both_counted():
    # Deux exécutions sans identifiant peuvent être identiques et doivent rester distinctes.
    first = _loss(amount=.40)
    second = dict(first)
    unique = RiskGuard._unique_closed_trades([first, second])
    assert len(unique) == 2


def test_invalid_legacy_peak_is_rejected_safely(tmp_path):
    (tmp_path / "state.json").write_text(json.dumps({
        "real_binance_equity_usd": 50, "historical_highest_equity_usd": "NaN"
    }))
    state = StateManager(tmp_path).load_state()
    assert isinstance(state, dict)


def test_evaluation_does_not_mutate_caller_state():
    state = _state(real_binance_equity_usd=51, historical_highest_equity_usd=50)
    before = dict(state)
    RiskGuard(Config()).evaluate(_decision(), state, [], 5, NOW, market_snapshot=_snapshot())
    assert state == before


@pytest.mark.parametrize("bad_spread", [float("nan"), float("inf"), -0.01])
def test_non_finite_or_negative_spread_is_rejected(bad_spread):
    result = RiskGuard(Config()).evaluate(
        _decision(), _state(), [], 5, NOW, market_snapshot=_snapshot(bad_spread)
    )
    assert not result.approved
