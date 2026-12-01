"""Tests du module V2 Cortex de Survie Intellectuelle (intel_gatherer, Deep Research, auto-critique)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from src.brain import (
    PhoenixBrain,
    SourceTrustScoresUpdate,
    TokenUsage,
    TradeReflection,
    should_trigger_deep_research,
)
from src.config import Config
from src.intel_gatherer import collect_intel_snapshot
from src.state_manager import StateManager
from src.survival_engine import SurvivalEngine


def _mock_requests_get(url, **kwargs):
    resp = MagicMock()
    resp.ok = True
    if "premiumIndex" in url:
        resp.json.return_value = {"lastFundingRate": "0.00015"}
    elif "openInterestHist" in url:
        resp.json.return_value = [
            {"sumOpenInterest": "1000.0"},
            {"sumOpenInterest": "1050.0"},
        ]
    elif "openInterest" in url:
        resp.json.return_value = {"openInterest": "1050.0"}
    elif "topLongShortPositionRatio" in url:
        resp.json.return_value = [
            {"longShortRatio": "1.45", "longAccount": "0.592", "shortAccount": "0.408"}
        ]
    elif "cointelegraph" in url or "coindesk" in url:
        resp.content = (
            b"<rss><channel>"
            b"<item><title>Bitcoin ETF inflows surge</title><pubDate>Mon, 01 Jun 2026</pubDate></item>"
            b"</channel></rss>"
        )
    elif "binance.com" in url:
        resp.json.return_value = {
            "data": {"catalogs": [{"articles": [{"title": "Binance Spot Update"}]}]}
        }
    else:
        resp.ok = False
    return resp


def test_intel_gatherer_collects_futures_positioning_and_news():
    cfg = Config(whitelist_symbols=("BTC/USDT", "ETH/USDT"))
    with patch("src.intel_gatherer.requests.get", side_effect=_mock_requests_get):
        snap = collect_intel_snapshot(cfg)

    btc = snap["trader_positioning"]["BTC/USDT"]
    assert btc["funding_rate"] == 0.00015
    assert btc["open_interest"] == 1050.0
    assert btc["open_interest_change_pct"] == 5.0
    assert btc["top_trader_long_short_ratio"] == 1.45
    assert {item["title"] for item in snap["news_headlines"]} == {
        "Binance Spot Update", "Bitcoin ETF inflows surge",
    }


def test_intel_snapshot_reuses_cached_news_and_optional_macro():
    now = datetime.now(timezone.utc).isoformat()
    previous = {
        "news_checked_at_utc": now,
        "news_collected_at_utc": now,
        "top_news": [{"title": "BTC update"}],
        "yahoo_macro": {"^VIX": {"close": 20.0}},
    }
    with (
        patch("src.intel_gatherer.fetch_trader_positioning", return_value={}),
        patch("src.intel_gatherer.fetch_crypto_news") as news,
        patch("src.intel_gatherer.fetch_yahoo_macro") as macro,
    ):
        result = collect_intel_snapshot(Config(trading_mode="DRY_RUN", yahoo_macro_enabled=True), previous_intel=previous)
        news.assert_not_called()
        macro.assert_not_called()
    assert result["news_headlines"] == previous["top_news"]
    assert result["yahoo_macro"] == previous["yahoo_macro"]


def test_should_trigger_deep_research_two_speed_attention():
    now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)
    calm_market = {
        "assets": {
            "BTC/USDT": {
                "timeframes": {
                    "15m": {"rsi_14": 50.0, "pct_change_last_candle": 0.2},
                    "1h": {"rsi_14": 52.0, "pct_change_last_candle": 0.3},
                }
            }
        }
    }
    calm_intel = {"trader_positioning": {"BTC/USDT": {"funding_rate": 0.0001}}}
    recent_intellect = {"last_deep_research_utc": (now - timedelta(hours=1)).isoformat()}

    # 1. Marché calme + veille récente -> PAS de Deep Research
    triggered, _ = should_trigger_deep_research(
        calm_market, calm_intel, state={"positions": {}}, intellect=recent_intellect, now_utc=now
    )
    assert triggered is False

    # 2. RSI extrême (< 40) -> Deep Research ACTIVÉ
    volatile_market = {
        "assets": {
            "BTC/USDT": {"timeframes": {"15m": {"rsi_14": 28.5, "pct_change_last_candle": -0.5}}}
        }
    }
    triggered, reason = should_trigger_deep_research(
        volatile_market, calm_intel, state={"positions": {}}, intellect=recent_intellect, now_utc=now
    )
    assert triggered is True
    assert "RSI" in reason

    # 3. Plus de 4h depuis la dernière veille -> Deep Research ACTIVÉ
    old_intellect = {"last_deep_research_utc": (now - timedelta(hours=5)).isoformat()}
    triggered, _ = should_trigger_deep_research(
        calm_market, calm_intel, state={"positions": {}}, intellect=old_intellect, now_utc=now
    )
    assert triggered is True


def test_web_research_uses_google_search_grounding_and_surcharge(tmp_path: Path):
    cfg = Config(
        metabolism_cost_per_cycle_usd=0.02,
        deep_research_metabolism_surcharge_usd=0.03,
        data_dir=tmp_path,
    )
    mock_genai = MagicMock()
    mock_genai.models.generate_content.return_value = SimpleNamespace(
        text="Briefing web : afflux ETF BTC positifs, Fed stable.",
        usage_metadata=SimpleNamespace(prompt_token_count=500, candidates_token_count=120),
    )
    brain = PhoenixBrain(cfg, client=mock_genai)
    briefing, usage = brain.run_web_research({"fear_and_greed": {"value": 55}}, {"news_headlines": []})

    assert "ETF BTC" in briefing
    assert usage.prompt_tokens == 500
    call_cfg = mock_genai.models.generate_content.call_args.kwargs["config"]
    assert call_cfg.tools is not None

    sm = StateManager(tmp_path, 50.0)
    survival = SurvivalEngine(cfg, sm)
    state = survival.apply_metabolism(
        sm.load_state(), 50.0, 50.0, {}, usage, deep_research_triggered=True
    )
    assert state["last_cycle_deep_research"] is True
    assert state["deep_research_count"] == 1
    assert state["cumulative_api_and_metabolism_cost_usd"] >= 0.05


def test_reflect_on_trade_updates_axioms_and_trust_scores(tmp_path: Path):
    cfg = Config(data_dir=tmp_path)
    sm = StateManager(tmp_path, 50.0)
    intellect = sm.load_intellect()

    mock_genai = MagicMock()
    mock_genai.models.generate_content.return_value = SimpleNamespace(
        parsed=TradeReflection(
            critique="Bonne sortie sur résistance 4h, les signaux techniques étaient fiables.",
            updated_survival_axioms=[
                "Préserver le capital prime toujours.",
                "Prendre des profits partiels près des résistances 4h.",
            ],
            updated_source_trust_scores=SourceTrustScoresUpdate(
                technical=0.72,
                news_web=0.55,
                trader_positioning=0.62,
                fear_and_greed=0.48,
            ),
        ),
        usage_metadata=SimpleNamespace(prompt_token_count=400, candidates_token_count=100),
    )

    brain = PhoenixBrain(cfg, client=mock_genai)
    updated, usage = brain.reflect_on_trade(
        {"symbol": "BTC/USDT", "action": "SELL", "realized_pnl_usd": 1.85},
        intellect,
        intel_snapshot={},
    )
    sm.save_intellect(updated)
    reloaded = sm.load_intellect()

    assert usage.total_tokens == 500
    assert len(reloaded["survival_axioms"]) == 2
    assert reloaded["source_trust_scores"]["technical"] == 0.72
    assert len(reloaded["self_reflection_log"]) == 1
