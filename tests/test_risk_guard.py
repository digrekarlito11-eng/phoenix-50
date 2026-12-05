"""Tests des garde-fous : refus de retrait API, HTTP 451, veto confiance faible, sizing 40% et anti-overtrading."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from src.binance_client import (
    BinanceGeoBlockedError,
    BinanceSpotClient,
    SecurityWithdrawalEnabledError,
)
from src.brain import TradeDecision
from src.config import Config
from src.market_data import TIMEFRAME_MS
from src.risk_guard import RiskGuard


def _decision(**overrides) -> TradeDecision:
    base = {
        "action": "BUY",
        "symbol": "BTC/USDT",
        "position_size_pct": 0.30,
        "stop_loss_pct": 0.025,
        "take_profit_pct": 0.06,
        "confidence": 0.80,
        "reasoning": "Signal haussier propre.",
        "next_wakeup_minutes": 30,
        "lesson_learned": "Respecter la tendance 4h.",
    }
    base.update(overrides)
    return TradeDecision(**base)


def test_refuses_startup_if_withdrawals_enabled():
    cfg = Config(trading_mode="LIVE", binance_api_key="k", binance_api_secret="s")
    mock_exchange = MagicMock()
    mock_exchange.sapi_get_account_apirestrictions.return_value = {
        "enableWithdrawals": True,
        "enableSpotAndMarginTrading": True,
    }
    client = BinanceSpotClient(cfg, exchange=mock_exchange)

    with pytest.raises(SecurityWithdrawalEnabledError):
        client.verify_api_restrictions()


def test_detects_http_451_geo_block():
    cfg = Config(trading_mode="LIVE", binance_api_key="k", binance_api_secret="s")
    mock_exchange = MagicMock()
    mock_exchange.fetch_balance.side_effect = RuntimeError(
        "binance 451 Service unavailable from a restricted location"
    )
    client = BinanceSpotClient(cfg, exchange=mock_exchange)

    with pytest.raises(BinanceGeoBlockedError):
        client.fetch_account_equity()


def test_veto_on_low_confidence():
    guard = RiskGuard(Config())
    state = {"real_binance_equity_usd": 50.0, "usdt_free_usd": 50.0, "positions": {}}
    verdict = guard.evaluate(_decision(confidence=0.55), state, trades=[], min_notional=5.0, market_snapshot=_bullish_snapshot(0))

    assert verdict.approved is False
    assert "confiance" in verdict.reason.lower()


def test_sizing_capped_by_estimated_loss_and_stop_clamped_to_4_percent():
    guard = RiskGuard(Config())
    state = {"real_binance_equity_usd": 50.0, "usdt_free_usd": 50.0, "positions": {}}
    # Le stop est ramené à 4 % et la taille est limitée par 0,25 USD de risque.
    verdict = guard.evaluate(
        _decision(position_size_pct=0.90, stop_loss_pct=0.08, take_profit_pct=0.09),
        state,
        trades=[],
        min_notional=5.0,
        market_snapshot=_bullish_snapshot(0),
    )

    assert verdict.approved is True
    assert verdict.adjusted_usdt_amount == 5.9523
    assert verdict.adjusted_usdt_amount * (verdict.clamped_stop_loss_pct + 0.002) <= 0.25
    assert verdict.clamped_stop_loss_pct == 0.04


def test_anti_overtrading_max_3_entries_per_24h():
    guard = RiskGuard(Config())
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    trades = [
        {"timestamp": (now - timedelta(hours=1)).isoformat(), "action": "BUY"},
        {"timestamp": (now - timedelta(hours=3)).isoformat(), "action": "BUY"},
        {"timestamp": (now - timedelta(hours=5)).isoformat(), "action": "BUY"},
    ]
    state = {"real_binance_equity_usd": 50.0, "usdt_free_usd": 50.0, "positions": {}}
    verdict = guard.evaluate(_decision(), state, trades=trades, min_notional=5.0, now_utc=now, market_snapshot=_bullish_snapshot(0))

    assert verdict.approved is False
    assert "anti-overtrading" in verdict.reason.lower()


def test_cooldown_after_two_consecutive_losses():
    guard = RiskGuard(Config())
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    trades = [
        {"timestamp": (now - timedelta(hours=3)).isoformat(), "realized_pnl_usd": -1.2},
        {"timestamp": (now - timedelta(minutes=45)).isoformat(), "realized_pnl_usd": -0.8},
    ]
    state = {"real_binance_equity_usd": 48.0, "usdt_free_usd": 48.0, "positions": {}}
    verdict = guard.evaluate(_decision(), state, trades=trades, min_notional=5.0, now_utc=now, market_snapshot=_bullish_snapshot(0))

    assert verdict.approved is False
    assert "cooldown" in verdict.reason.lower() or "suspension" in verdict.reason.lower()


def test_emergency_stop_loss_triggers_at_minus_4_percent():
    guard = RiskGuard(Config())
    state = {
        "positions": {
            "ETH/USDT": {
                "quantity": 0.01,
                "entry_price": 3000.0,
                "price_usd": 2850.0,  # -5% <= -4%
                "stop_loss_pct": 0.04,
            }
        }
    }
    triggered = guard.check_emergency_stop_losses(state)
    assert len(triggered) == 1
    assert triggered[0]["symbol"] == "ETH/USDT"


def test_veto_buy_on_already_held_pair():
    guard = RiskGuard(Config())
    state = {"real_binance_equity_usd": 50, "usdt_free_usd": 30, "positions": {"BTC/USDT": {"value_usd": 20}}}

    verdict = guard.evaluate(_decision(), state, trades=[], min_notional=5)
    assert not verdict.approved
    assert "position déjà ouverte" in verdict.reason


def test_sell_allowed_during_cooldown_and_after_daily_trade_limit():
    guard = RiskGuard(Config())
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    trades = [
        {"timestamp": (now - timedelta(hours=3)).isoformat(), "realized_pnl_usd": None},
        {"timestamp": (now - timedelta(hours=2)).isoformat(), "realized_pnl_usd": -1},
        {"timestamp": (now - timedelta(hours=1)).isoformat(), "realized_pnl_usd": -1},
    ]
    state = {"positions": {"BTC/USDT": {"value_usd": 20}}}

    verdict = guard.evaluate(_decision(action="SELL"), state, trades, min_notional=5, now_utc=now)
    assert verdict.approved


@pytest.mark.parametrize(
    ("bad_candles", "spread", "reason"),
    [(True, 0.02, "1h"), (False, None, "indisponible"), (False, 0.31, "trop élevé")],
)
def test_buy_requires_current_indicators_and_valid_spread(bad_candles, spread, reason):
    guard = RiskGuard(Config(scanner_max_spread_pct=0.003))
    state = {"real_binance_equity_usd": 50, "usdt_free_usd": 50, "positions": {}}
    timeframes = {timeframe: {"price": 100} for timeframe in TIMEFRAME_MS}
    if bad_candles:
        timeframes["1h"] = {"error": "périmée"}
    snapshot = {"assets": {"BTC/USDT": {"timeframes": timeframes, "spread_pct": spread}}}

    verdict = guard.evaluate(_decision(), state, trades=[], min_notional=5, market_snapshot=snapshot)
    assert not verdict.approved
    assert reason in verdict.reason


def test_empty_carnet_does_not_report_zero_spread():
    exchange = MagicMock()
    exchange.fetch_order_book.return_value = {"bids": [], "asks": [[100.05, 1]]}
    client = BinanceSpotClient(Config(), exchange=exchange)

    assert client.fetch_order_book_spread_pct("BTC/USDT") is None


@pytest.mark.parametrize(
    ("trend", "goal", "approved"),
    [("BULLISH", 0.06, False), ("MIXED", 0.06, False), ("BULLISH", 0.03, False)],
)
def test_confidence_threshold_applies_in_simulation(trend, goal, approved):
    cfg = Config(trading_mode="DRY_RUN")
    state = {"real_binance_equity_usd": 50, "usdt_free_usd": 50, "positions": {}}
    timeframes = {tf: {"trend_alignment": trend, "volume_vs_avg_pct": 10} for tf in TIMEFRAME_MS}
    snapshot = {"assets": {"BTC/USDT": {"timeframes": timeframes, "spread_pct": 0.03}}}
    decision = _decision(confidence=0.61, take_profit_pct=goal)
    assert RiskGuard(cfg).evaluate(decision, state, [], 5.0, market_snapshot=snapshot).approved is approved


def test_sales_do_not_consume_entry_quota():
    now = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)
    orders = [{"action": "SELL", "timestamp": now.isoformat()}] * 3
    state = {"real_binance_equity_usd": 50, "usdt_free_usd": 50, "positions": {}}
    assert RiskGuard(Config()).evaluate(_decision(), state, orders, 5.0, now_utc=now, market_snapshot=_bullish_snapshot(0)).approved


def test_rejects_minimum_buy_when_fees_make_cash_insufficient():
    state = {"real_binance_equity_usd": 50, "usdt_free_usd": 5.25, "positions": {}}
    verdict = RiskGuard(Config()).evaluate(_decision(), state, [], 5.0, market_snapshot=_bullish_snapshot(0))
    assert not verdict.approved
    assert "cash" in verdict.reason


@pytest.mark.parametrize("confidence", [0.61, 0.95])
def test_ratio_veto_on_both_confidence_paths_even_when_gross_ratio_is_two(confidence):
    verdict = RiskGuard(Config()).evaluate(
        _decision(confidence=confidence, take_profit_pct=0.05),
        {"real_binance_equity_usd": 50, "usdt_free_usd": 50, "positions": {}},
        [],
        5,
        market_snapshot=_bullish_snapshot(0.03),
    )
    assert not verdict.approved
    assert "confiance" in verdict.reason or "2:1" in verdict.reason


def _bullish_snapshot(spread_pct):
    return {"assets": {"BTC/USDT": {
        "timeframes": {tf: {"trend_alignment": "BULLISH", "volume_vs_avg_pct": 10} for tf in TIMEFRAME_MS},
        "spread_pct": spread_pct,
    }}}


@pytest.mark.parametrize("minimum, approved", [(5.0, True), (6.0, False)])
def test_exchange_minimum_cannot_override_risk_budget(minimum, approved):
    verdict = RiskGuard(Config()).evaluate(
        _decision(position_size_pct=0.01, stop_loss_pct=0.04, take_profit_pct=0.10),
        {"real_binance_equity_usd": 50, "usdt_free_usd": 50, "positions": {}},
        [],
        minimum,
        market_snapshot=_bullish_snapshot(0.1),
    )
    assert verdict.approved is approved
    if approved:
        assert verdict.adjusted_usdt_amount == 5.25
        assert verdict.adjusted_usdt_amount * (0.04 + 0.002 + 0.001) <= 0.25
    else:
        assert "0,25 USD" in verdict.reason


def test_spread_counts_toward_risk_limited_size():
    verdict = RiskGuard(Config()).evaluate(
        _decision(),
        {"real_binance_equity_usd": 50, "usdt_free_usd": 50, "positions": {}},
        [],
        5,
        market_snapshot=_bullish_snapshot(0.10),
    )
    assert verdict.approved
    assert verdict.adjusted_usdt_amount == 8.9285
    assert verdict.adjusted_usdt_amount * (0.025 + 0.002 + 0.001) <= 0.25


def test_missing_market_snapshot_cannot_assume_zero_spread():
    verdict = RiskGuard(Config()).evaluate(
        _decision(confidence=0.99),
        {"real_binance_equity_usd": 50, "usdt_free_usd": 50, "positions": {}},
        [],
        5,
    )
    assert not verdict.approved
    assert "données de marché" in verdict.reason
