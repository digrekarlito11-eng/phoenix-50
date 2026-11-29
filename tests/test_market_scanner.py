"""Tests du Scanner Universel Binance V3 (1 200 paires simulées -> Top 6 en < 1 seconde)."""

from __future__ import annotations

import time
from unittest.mock import MagicMock

from src.brain import TradeDecision
from src.config import Config
from src.market_scanner import scan_binance_spot_market
from src.risk_guard import RiskGuard


def _build_1200_pair_market():
    markets = {}
    tickers = {}

    # 1. 400 paires non-USDT (BTC, ETH, EUR...)
    for i in range(400):
        sym = f"ALT{i}/BTC"
        markets[sym] = {"active": True, "spot": True, "base": f"ALT{i}", "quote": "BTC"}
        tickers[sym] = {"last": 0.001, "bid": 0.00099, "ask": 0.00101, "quoteVolume": 50_000_000, "percentage": 5.0, "high": 0.0011, "low": 0.0009}

    # 2. 8 paires de stablecoins à exclure
    for base in ("USDC", "FDUSD", "TUSD", "USDP", "DAI", "EUR", "AEUR", "USDE"):
        sym = f"{base}/USDT"
        markets[sym] = {"active": True, "spot": True, "base": base, "quote": "USDT"}
        tickers[sym] = {"last": 1.0, "bid": 0.9999, "ask": 1.0001, "quoteVolume": 500_000_000, "percentage": 0.01, "high": 1.001, "low": 0.999}

    # 3. 500 paires USDT illiquides (< 10M USDT)
    for i in range(500):
        sym = f"ILLIQ{i}/USDT"
        markets[sym] = {"active": True, "spot": True, "base": f"ILLIQ{i}", "quote": "USDT"}
        tickers[sym] = {"last": 1.0, "bid": 0.999, "ask": 1.001, "quoteVolume": 2_000_000, "percentage": 8.0, "high": 1.1, "low": 0.9}

    # 4. 150 paires USDT avec spread excessif (> 0.3%)
    for i in range(150):
        sym = f"SPREAD{i}/USDT"
        markets[sym] = {"active": True, "spot": True, "base": f"SPREAD{i}", "quote": "USDT"}
        tickers[sym] = {"last": 10.0, "bid": 10.0, "ask": 10.08, "quoteVolume": 30_000_000, "percentage": 6.0, "high": 10.5, "low": 9.5}

    # 5. 100 paires USDT en pump extrême épuisé (> 35%)
    for i in range(100):
        sym = f"PUMP{i}/USDT"
        markets[sym] = {"active": True, "spot": True, "base": f"PUMP{i}", "quote": "USDT"}
        tickers[sym] = {"last": 5.0, "bid": 4.999, "ask": 5.001, "quoteVolume": 80_000_000, "percentage": 48.0, "high": 5.2, "low": 3.4}

    # 6. 42 vraies opportunités liquides et saines
    for i in range(42):
        sym = f"GOOD{i}/USDT"
        markets[sym] = {"active": True, "spot": True, "base": f"GOOD{i}", "quote": "USDT"}
        tickers[sym] = {
            "last": 100.0 + i,
            "bid": 100.0 + i,
            "ask": (100.0 + i) * 1.0005,
            "quoteVolume": 20_000_000 + i * 10_000_000,
            "percentage": 4.0 + (i % 12),
            "high": (100.0 + i) * 1.05,
            "low": (100.0 + i) * 0.92,
        }

    assert len(markets) == 1200
    return markets, tickers


def test_scanner_filters_1200_pairs_to_top_6_under_1_second():
    markets, tickers = _build_1200_pair_market()
    mock_client = MagicMock()
    mock_client.load_markets.return_value = markets
    mock_client.fetch_all_tickers.return_value = tickers

    cfg = Config()
    t0 = time.perf_counter()
    result = scan_binance_spot_market(mock_client, cfg, open_position_symbols=["HELD/USDT"])
    elapsed = time.perf_counter() - t0

    assert elapsed < 1.0
    assert result["stats"]["total_markets"] == 1200
    assert result["stats"]["liquid_filtered"] == 42
    # Top 6 + 1 position ouverte ("HELD/USDT") = 7
    assert result["stats"]["selected_count"] == 7
    assert "HELD/USDT" in result["selected_symbols"]
    for sym in result["selected_symbols"]:
        if sym != "HELD/USDT":
            assert sym.startswith("GOOD")


def test_risk_guard_enforces_max_2_open_positions_and_dynamic_candidates():
    guard = RiskGuard(Config(max_open_positions=2))
    decision = TradeDecision(
        action="BUY",
        symbol="ARB/USDT",
        position_size_pct=0.30,
        stop_loss_pct=0.025,
        take_profit_pct=0.06,
        confidence=0.80,
        reasoning="Opportunité détectée par le scanner.",
        next_wakeup_minutes=30,
        lesson_learned="Respecter la limite de 2 positions.",
    )

    # 1. Refus si hors candidats du cycle
    v1 = guard.evaluate(
        decision,
        state={"real_binance_equity_usd": 50.0, "usdt_free_usd": 50.0, "positions": {}},
        trades=[],
        min_notional=5.0,
        allowed_symbols=["BTC/USDT", "SOL/USDT"],
    )
    assert v1.approved is False
    assert "hors candidats" in v1.reason.lower()

    # 2. Refus si déjà 2 positions ouvertes
    v2 = guard.evaluate(
        decision,
        state={
            "real_binance_equity_usd": 50.0,
            "usdt_free_usd": 20.0,
            "positions": {
                "BTC/USDT": {"quantity": 0.0002, "value_usd": 15.0},
                "SOL/USDT": {"quantity": 0.1, "value_usd": 15.0},
            },
        },
        trades=[],
        min_notional=5.0,
        allowed_symbols=["ARB/USDT", "BTC/USDT"],
    )
    assert v2.approved is False
    assert "simultanées" in v2.reason.lower()
