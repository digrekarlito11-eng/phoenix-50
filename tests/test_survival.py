"""Tests du moteur de survie : mort à <= 6$, liquidation, autopsie, blocage post-mortem et évolution."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

from src.brain import TokenUsage
from src.config import Config
from src.main import run_heartbeat
from src.state_manager import StateManager
from src.survival_engine import SurvivalEngine


def _make_config(tmp_path: Path) -> Config:
    return Config(
        trading_mode="DRY_RUN",
        initial_capital_usd=50.0,
        death_threshold_usd=6.0,
        critical_threshold_usd=15.0,
        metabolism_cost_per_cycle_usd=0.02,
        github_token="fake-gh-token",
        github_repository="owner/phoenix-50",
        github_workflow_id="heartbeat.yml",
        data_dir=tmp_path,
    )


def test_death_at_or_below_6_usd_triggers_liquidation_obituary_and_workflow_disable(tmp_path: Path):
    cfg = _make_config(tmp_path)
    sm = StateManager(tmp_path, cfg.initial_capital_usd)
    survival = SurvivalEngine(cfg, sm)
    state = sm.load_state()

    # Simule une chute de l'équité à 5.80 USDT (<= 6.00 USDT)
    state = survival.apply_metabolism(
        state=state,
        real_equity_usd=5.80,
        usdt_free_usd=1.00,
        positions={"BTC/USDT": {"quantity": 0.0001, "value_usd": 4.80, "price_usd": 48000.0}},
        token_usage=TokenUsage(prompt_tokens=1500, candidates_tokens=300),
    )

    is_dead, reason = survival.check_death_condition(state, dynamic_min_notional=5.0)
    assert is_dead is True
    assert reason is not None
    assert "5.80" in reason

    mock_binance = MagicMock()
    mock_binance.place_market_sell.return_value = {"price": 48000.0, "amount": 0.0001, "cost": 4.8, "fee_usd": 0.0048}

    mock_brain = MagicMock()
    mock_brain.generate_obituary.return_value = ("# OBITUARY — PHOENIX-50\nAutopsie test.", TokenUsage(100, 50))

    with patch("src.survival_engine.requests.put") as mock_put:
        mock_put.return_value.status_code = 204
        final_state = survival.execute_euthanasia(
            state=state,
            trades=[],
            memory=sm.load_memory(),
            death_reason=reason,
            binance_client=mock_binance,
            brain=mock_brain,
        )

    assert final_state["status"] == "DEAD"
    assert final_state["death_timestamp"] is not None
    mock_binance.place_market_sell.assert_called_once_with("BTC/USDT", 0.0001)
    mock_binance.liquidate_all_positions.assert_not_called()
    mock_brain.generate_obituary.assert_called_once()
    mock_put.assert_called_once()
    assert "actions/workflows/heartbeat.yml/disable" in mock_put.call_args.args[0]
    assert (tmp_path / "OBITUARY.md").exists()
    assert "OBITUARY" in (tmp_path / "OBITUARY.md").read_text(encoding="utf-8")


def test_post_mortem_blocks_all_api_calls_and_exits_zero(tmp_path: Path):
    cfg = _make_config(tmp_path)
    sm = StateManager(tmp_path, cfg.initial_capital_usd)
    state = sm.load_state()
    state["status"] = "DEAD"
    state["death_timestamp"] = "2026-01-01T12:00:00Z"
    sm.save_state(state)

    mock_binance = MagicMock()
    mock_brain = MagicMock()

    exit_code = run_heartbeat(
        config=cfg,
        binance_client=mock_binance,
        brain=mock_brain,
        state_manager=sm,
        force_wakeup=True,
    )

    assert exit_code == 0
    mock_binance.verify_api_restrictions.assert_not_called()
    mock_binance.fetch_account_equity.assert_not_called()
    mock_brain.decide.assert_not_called()


def test_evolution_and_offspring_blueprint_at_100_usd(tmp_path: Path):
    cfg = _make_config(tmp_path)
    sm = StateManager(tmp_path, cfg.initial_capital_usd)
    survival = SurvivalEngine(cfg, sm)
    state = sm.load_state()
    memory = sm.load_memory()

    state = survival.apply_metabolism(
        state=state,
        real_equity_usd=102.50,
        usdt_free_usd=102.50,
        positions={},
        token_usage=TokenUsage(1000, 200),
    )
    state = survival.check_evolution_and_offspring(state, memory, trades=[])

    assert state["evolution_stage"] == 3
    assert state["evolution_label"] == "PHOENIX_APEX"
    assert state["offspring_generated"] is True
    assert (tmp_path / "OFFSPRING_BLUEPRINT.json").exists()
