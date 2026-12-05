from datetime import datetime, timedelta, timezone
import json

from src.config import Config
from src.brain import TradeDecision
from src.market_data import TIMEFRAME_MS
from src.risk_guard import RiskGuard
from src.state_manager import StateManager


def decision(**kw):
    value = dict(action="BUY", symbol="BTC/USDT", position_size_pct=.3,
                 stop_loss_pct=.02, take_profit_pct=.06, confidence=.8,
                 reasoning="test", next_wakeup_minutes=15, lesson_learned="")
    value.update(kw)
    return TradeDecision(**value)


def snapshot():
    return {"assets": {"BTC/USDT": {"spread_pct": .01, "timeframes": {
        tf: {"trend_alignment": "BULLISH", "volume_vs_avg_pct": 10} for tf in TIMEFRAME_MS}}}}


def verdict(trades, now, state=None, action="BUY"):
    base = {"real_binance_equity_usd": 50, "usdt_free_usd": 50, "positions": {}}
    base.update(state or {})
    return RiskGuard(Config()).evaluate(decision(action=action), base, trades, 5, now_utc=now,
                                        market_snapshot=snapshot())


def loss(now, amount, age=1, trade_id=None):
    item = {"timestamp": (now - timedelta(hours=age)).isoformat(),
            "realized_pnl_usd": -amount, "action": "SELL", "symbol": "BTC/USDT"}
    if trade_id:
        item["trade_id"] = trade_id
    return item


def test_loss_windows_boundaries_and_deduplication():
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    assert verdict([loss(now, .749999)], now).approved
    assert not verdict([loss(now, .75, trade_id="x"), loss(now, .75, trade_id="x")], now).approved
    assert verdict([loss(now, .75, age=25)], now).approved
    assert not verdict([loss(now, 1.5, age=24 * 6)], now).approved


def test_drawdown_peak_is_durable_and_exact():
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    state = {"real_binance_equity_usd": 47.5, "usdt_free_usd": 47.5,
             "positions": {}, "historical_highest_equity_usd": 50}
    assert not verdict([], now, state).approved
    assert state["historical_highest_equity_usd"] == 50


def test_sell_allowed_while_entry_suspended():
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    state = {"positions": {"BTC/USDT": {"value_usd": 20}}, "real_binance_equity_usd": 48,
             "usdt_free_usd": 28, "historical_highest_equity_usd": 50}
    result = RiskGuard(Config()).evaluate(decision(action="SELL"), state,
        [loss(now, 1.0)], 5, now_utc=now)
    assert result.approved


def test_legacy_state_is_migrated_with_peak(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"real_binance_equity_usd": 49, "equity_history": [{"equity_usd": 50}]}))
    state = StateManager(tmp_path).load_state()
    assert state["historical_highest_equity_usd"] == 50
