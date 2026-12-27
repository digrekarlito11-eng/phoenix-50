"""Tests du module V4 Telegram Reporter (graphique headless PNG, HTML safe, sendPhoto/sendMessage, anti-spam post-mortem)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.config import Config
from src.daily_report import run_daily_report
from src.state_manager import StateManager
from src.telegram_reporter import (
    build_daily_report,
    generate_equity_chart,
    send_daily_dashboard,
)


def _sample_state():
    return {
        "status": "ALIVE",
        "initial_capital_usd": 50.0,
        "real_binance_equity_usd": 53.4,
        "net_survival_balance_usd": 53.1,
        "pnl_pct": 6.8,
        "lifespan_cycles": 12,
        "cumulative_api_and_metabolism_cost_usd": 0.30,
        "positions": {
            "BTC/USDT": {
                "quantity": 0.0003,
                "entry_price": 60000.0,
                "price_usd": 62000.0,
                "stop_loss_pct": 0.03,
            }
        },
        "scanner_summary": {
            "stats": {"total_markets": 1400, "active_usdt_spot": 410, "liquid_filtered": 95, "selected_count": 6},
            "candidates": [{"symbol": "BTC/USDT"}, {"symbol": "SOL/USDT"}],
        },
        "equity_history": [
            {"timestamp": "2026-06-01T10:00:00Z", "cycle": 1, "equity_usd": 50.0, "net_survival_balance_usd": 49.98},
            {"timestamp": "2026-06-01T14:00:00Z", "cycle": 12, "equity_usd": 53.4, "net_survival_balance_usd": 53.1},
        ],
    }


def test_generate_equity_chart_headless_png(tmp_path: Path):
    cfg = Config(data_dir=tmp_path)
    out = generate_equity_chart(_sample_state(), cfg)

    assert out.exists()
    raw = out.read_bytes()
    assert raw[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(raw) > 5_000


def test_build_daily_report_escapes_html_special_chars(tmp_path: Path):
    cfg = Config(data_dir=tmp_path)
    now = datetime(2026, 6, 1, 16, 0, tzinfo=timezone.utc)
    memory = {
        "recent_decisions": [
            {
                "timestamp": "2026-06-01T15:00:00Z",
                "executed_action": "HOLD",
                "guard_reason": "HOLD autorisé",
                "reasoning": "RSI < 40 & prix > EMA50 <script>alert(1)</script>",
                "deep_research_triggered": True,
            }
        ]
    }
    intellect = {"survival_axioms": ["Si BTC < 50k & volume > 10M, rester prudent."]}

    chunks = build_daily_report(_sample_state(), [], memory, intellect, cfg, now_utc=now)
    full = "\n".join(chunks)

    assert "<script>" not in full
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in full
    assert "RSI &lt; 40 &amp; prix &gt; EMA50" in full
    assert "Si BTC &lt; 50k &amp; volume &gt; 10M" in full


def test_send_daily_dashboard_calls_send_photo_and_send_message(tmp_path: Path):
    cfg = Config(
        telegram_bot_token="123456:FAKE_TOKEN",
        telegram_chat_id="999999",
        data_dir=tmp_path,
    )
    mock_resp = MagicMock(ok=True, status_code=200)
    mock_resp.json.return_value = {"ok": True, "result": {"message_id": 42}}

    with patch("src.telegram_reporter.requests.post", return_value=mock_resp) as mock_post:
        ok = send_daily_dashboard(cfg, _sample_state(), [], {"recent_decisions": []}, {"survival_axioms": []})

    assert ok is True
    urls = [c.args[0] for c in mock_post.call_args_list]
    assert any(u.endswith("/sendPhoto") for u in urls)
    assert any(u.endswith("/sendMessage") for u in urls)


def test_daily_report_post_mortem_anti_spam(tmp_path: Path):
    cfg = Config(
        telegram_bot_token="123456:FAKE_TOKEN",
        telegram_chat_id="999999",
        data_dir=tmp_path,
    )
    sm = StateManager(tmp_path, 50.0)
    state = sm.load_state()
    state["status"] = "DEAD"
    state["death_reason"] = "Équité <= 6.00 $"
    state["death_report_sent"] = False
    sm.save_state(state)
    sm.write_obituary("# OBITUARY — PHOENIX-50\nAutopsie finale.")

    mock_resp = MagicMock(ok=True, status_code=200)
    mock_resp.json.return_value = {"ok": True, "result": {"message_id": 42}}
    with patch("src.telegram_reporter.requests.post", return_value=mock_resp) as mock_post:
        # 1er appel : envoie le bilan final + alerte DEAD et marque death_report_sent = True
        assert run_daily_report(config=cfg, state_manager=sm) == 0
        first_call_count = mock_post.call_count
        assert first_call_count >= 2
        assert sm.load_state()["death_report_sent"] is True

        # 2ème appel (le lendemain) : 0 appel Telegram (anti-spam)
        assert run_daily_report(config=cfg, state_manager=sm) == 0
        assert mock_post.call_count == first_call_count


def test_daily_report_propagates_failed_delivery(tmp_path: Path):
    cfg = Config(data_dir=tmp_path)
    sm = StateManager(tmp_path, cfg.initial_capital_usd)
    with patch("src.daily_report.send_daily_dashboard", return_value=False):
        assert run_daily_report(config=cfg, state_manager=sm) == 1
        state = sm.load_state()
        state["status"] = "DEAD"
        sm.save_state(state)
        assert run_daily_report(config=cfg, state_manager=sm) == 1
        assert not sm.load_state().get("death_report_sent")


def test_report_shows_net_result_and_peak_to_trough_drawdown():
    state = _sample_state()
    state["net_survival_balance_usd"] = 52
    state["equity_history"] = [
        {"timestamp": "2026-06-01T12:00:00Z", "net_survival_balance_usd": 50},
        {"timestamp": "2026-06-01T13:00:00Z", "net_survival_balance_usd": 55},
        {"timestamp": "2026-06-01T14:00:00Z", "net_survival_balance_usd": 49.5},
    ]

    report = "\n".join(build_daily_report(
        state, [], {}, {}, Config(), now_utc=datetime(2026, 6, 1, 16, tzinfo=timezone.utc)
    ))
    assert "Résultat net après frais et métabolisme : <b>+2.00 $" in report
    assert "Baisse maximale du solde net (historique disponible) : <b>10.00 %" in report
