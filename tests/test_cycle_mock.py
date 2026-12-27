"""Test d'intégration complet d'un cycle heartbeat de bout en bout sans argent réel."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from src.brain import TokenUsage, TradeDecision
from src.config import Config
from src.main import run_heartbeat
from src.market_data import TIMEFRAME_MS
from src.state_manager import StateManager


def _fake_ohlcv(timeframe: str, n: int = 80, start_price: float = 100.0):
    duration = TIMEFRAME_MS[timeframe]
    current_open = int(datetime.now(timezone.utc).timestamp() * 1000) // duration * duration
    rows = []
    price = start_price
    for i in range(n):
        price += 0.5
        rows.append([current_open - (n - i) * duration, price - 0.3, price + 0.6, price - 0.5, price, 1000.0 + i * 10])
    return rows


def test_full_heartbeat_cycle_mock_dry_run(tmp_path: Path):
    cfg = Config(
        trading_mode="DRY_RUN",
        initial_capital_usd=50.0,
        death_threshold_usd=6.0,
        metabolism_cost_per_cycle_usd=0.02,
        data_dir=tmp_path,
    )
    sm = StateManager(tmp_path, cfg.initial_capital_usd)

    mock_binance = MagicMock()
    mock_binance.verify_api_restrictions.return_value = {"enableWithdrawals": False}
    mock_binance.fetch_account_equity.return_value = (50.0, 50.0, {})
    mock_binance.get_global_min_notional.return_value = 5.0
    mock_binance.get_symbol_filters.return_value = {"min_notional": 5.0, "step_size": 0.00001, "min_qty": 0.00001, "tick_size": 0.01}
    mock_binance.load_markets.return_value = {
        "BTC/USDT": {"active": True, "spot": True, "base": "BTC", "quote": "USDT"},
    }
    mock_binance.fetch_all_tickers.return_value = {
        "BTC/USDT": {"last": 60000.0, "bid": 59995.0, "ask": 60005.0, "quoteVolume": 500_000_000.0, "percentage": 4.5, "high": 61000.0, "low": 58000.0},
    }
    mock_binance.fetch_ohlcv.side_effect = lambda symbol, timeframe="15m", limit=100: _fake_ohlcv(timeframe)
    mock_binance.fetch_order_book_spread_pct.return_value = 0.02
    mock_binance.place_market_buy.return_value = {
        "id": "DRY_RUN_BUY",
        "symbol": "BTC/USDT",
        "side": "buy",
        "price": 60000.0,
        "amount": 0.00015,
        "cost": 9.0,
        "fee_usd": 0.009,
        "simulated": True,
    }
    mock_binance.place_stop_loss_order.return_value = {
        "id": "DRY_RUN_SL",
        "symbol": "BTC/USDT",
        "stop_price": 58500.0,
        "limit_price": 58207.5,
        "amount": 0.00015,
        "simulated": True,
    }

    mock_brain = MagicMock()
    mock_brain.run_web_research.return_value = (
        "Briefing web mock : tendance crypto positive.",
        TokenUsage(prompt_tokens=300, candidates_tokens=80),
    )
    mock_brain.decide.return_value = (
        TradeDecision(
            action="BUY",
            symbol="BTC/USDT",
            position_size_pct=0.30,
            stop_loss_pct=0.025,
            take_profit_pct=0.06,
            confidence=0.82,
            reasoning="Tendance haussière alignée sur 15m/1h/4h avec volume en hausse.",
            next_wakeup_minutes=30,
            lesson_learned="Les cassures avec volume offrent un bon ratio risque/rendement.",
        ),
        TokenUsage(prompt_tokens=2000, candidates_tokens=250),
    )

    fake_intel = {
        "collected_at_utc": "2026-06-01T12:00:00Z",
        "trader_positioning": {"BTC/USDT": {"funding_rate": 0.0001, "top_trader_long_short_ratio": 1.2}},
        "news_headlines": [{"source": "CoinDesk", "title": "BTC momentum builds"}],
    }

    with (
        patch("src.market_data.fetch_fear_and_greed", return_value={"value": 58, "classification": "Greed"}),
        patch("src.main.collect_intel_snapshot", return_value=fake_intel),
    ):
        exit_code = run_heartbeat(
            config=cfg,
            binance_client=mock_binance,
            brain=mock_brain,
            state_manager=sm,
            force_wakeup=True,
        )

    assert exit_code == 0
    state = sm.load_state()
    trades = sm.load_trades()
    memory = sm.load_memory()

    assert state["status"] == "ALIVE"
    assert state["lifespan_cycles"] == 1
    assert state["next_wakeup_minutes"] == 30
    assert state["cumulative_api_and_metabolism_cost_usd"] > 0.02
    assert "BTC/USDT" in state["positions"]
    assert len(trades) == 1
    assert trades[0]["action"] == "BUY"
    assert len(memory["recent_decisions"]) == 1
    assert memory["recent_decisions"][0]["executed_action"] == "BUY"
    mock_binance.place_stop_loss_order.assert_called_once()
    assert mock_binance.place_market_buy.call_args.args[1] == pytest.approx(9.1911)

    mock_binance.fetch_ticker_price.return_value = 61000.0
    mock_binance.place_market_sell.return_value = {
        "price": 61000.0, "amount": 0.00015, "cost": 9.15, "fee_usd": 0.00915,
    }
    mock_brain.decide.return_value[0].action = "SELL"
    mock_brain.reflect_on_trade.return_value = ({}, TokenUsage(0, 0))
    with (
        patch("src.market_data.fetch_fear_and_greed", return_value={"value": 58}),
        patch("src.main.collect_intel_snapshot", return_value=fake_intel),
    ):
        assert run_heartbeat(cfg, mock_binance, mock_brain, StateManager(tmp_path, 50), True) == 0

    assert sm.load_state()["positions"] == {}
    assert abs(sm.load_state()["usdt_free_usd"] - 50.13185) < 0.00001
    assert abs(sm.load_trades()[-1]["realized_pnl_usd"] - 0.13185) < 0.0001
    mock_binance.fetch_account_equity.assert_not_called()


@pytest.mark.parametrize(
    ("price", "hours_held", "expected_action"),
    [
        (97.0, 1, "SELL_EMERGENCY_SL"),
        (107.0, 1, "SELL_TAKE_PROFIT"),
        (101.0, 24, None),
        (101.0, 72 - 1 / 3600, None),
        (101.0, 72, "SELL_TIME_LIMIT"),
        (101.0, 73, "SELL_TIME_LIMIT"),
    ],
)
def test_protective_exit_is_committed_before_gemini_failure(tmp_path, price, hours_held, expected_action):
    cfg = Config(trading_mode="DRY_RUN", data_dir=tmp_path)
    sm = StateManager(tmp_path, 50)
    state = sm.load_state()
    now = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)
    state.update(
        trading_mode="DRY_RUN",
        usdt_free_usd=39.99,
        last_heartbeat_utc="2026-01-01T00:00:00Z",
        positions={"BTC/USDT": {
            "entry_price": 100, "price_usd": 100, "value_usd": 10, "quantity": 0.1,
            "stop_loss_pct": 0.025, "take_profit_pct": 0.05, "entry_fee_usd": 0.01,
            "opened_at_utc": (now - timedelta(hours=hours_held)).isoformat(),
        }},
    )
    sm.save_state(state)
    client = MagicMock()
    client.fetch_ticker_price.return_value = price
    client.place_market_sell.return_value = {"price": price, "amount": 0.1, "cost": price / 10, "fee_usd": 0.01}
    ai = MagicMock()
    ai.decide.side_effect = RuntimeError("un détail d’erreur potentiellement sensible")
    with (
        patch("src.main.datetime", wraps=datetime) as heartbeat_clock,
        patch("src.main.scan_binance_spot_market", return_value={
            "selected_symbols": ["BTC/USDT"], "scanned_at_utc": None, "stats": {}, "candidates": [],
        }),
        patch("src.main.collect_intel_snapshot", return_value={}),
        patch("src.main.collect_market_snapshot", return_value={}),
        patch("src.telegram_reporter.send_instant_alert", return_value=False),
    ):
        heartbeat_clock.now.return_value = now
        assert run_heartbeat(cfg, client, ai, sm, force_wakeup=True) == 1

    saved = sm.load_state()
    if expected_action:
        assert saved["positions"] == {}
        assert saved["usdt_free_usd"] == pytest.approx(39.98 + price / 10)
        assert saved["cumulative_trading_fees_usd"] == pytest.approx(0.01)
        client.place_market_sell.assert_called_once()
    else:
        assert saved["positions"]["BTC/USDT"]["quantity"] == pytest.approx(0.1)
        assert saved["usdt_free_usd"] == pytest.approx(39.99)
        client.place_market_sell.assert_not_called()
    assert saved["last_heartbeat_utc"] == state["last_heartbeat_utc"]
    assert saved["last_error"] == "Gemini : décision indisponible (RuntimeError)."
    assert [trade["action"] for trade in sm.load_trades()] == ([expected_action] if expected_action else [])
    assert not sm.pending_trade_path.exists()


def test_trade_checkpoint_recovers_interrupted_state_write_without_duplicate(tmp_path):
    sm = StateManager(tmp_path, 50)
    original = sm.load_state()
    updated = {**original, "usdt_free_usd": 39.99, "positions": {"BTC/USDT": {"quantity": 0.0002}}}
    trades = [{"symbol": "BTC/USDT", "action": "BUY", "cost_usd": 10, "fee_usd": 0.01}]
    with patch.object(sm, "save_state", side_effect=OSError("interruption")):
        with pytest.raises(OSError, match="interruption"):
            sm.save_trade_checkpoint(updated, trades)

    restarted = StateManager(tmp_path, 50)
    assert restarted.pending_trade_path.exists()
    assert restarted.load_state() == original
    restarted.recover_trade_checkpoint()
    restarted.recover_trade_checkpoint()
    assert restarted.load_state() == updated
    assert restarted.load_trades() == trades
    assert not restarted.pending_trade_path.exists()


def test_live_heartbeat_still_refuses_before_calls():
    client = MagicMock()
    brain = MagicMock()
    state_manager = MagicMock()
    assert run_heartbeat(Config(trading_mode="LIVE"), client, brain, state_manager, True) == 1
    assert not client.mock_calls
    assert not brain.mock_calls
    assert not state_manager.mock_calls
