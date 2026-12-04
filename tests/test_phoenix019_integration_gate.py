from unittest.mock import MagicMock, patch
from pathlib import Path
from src.config import Config
from src.main import run_heartbeat
from src.binance_client import BinanceGeoBlockedError

def test_binance_451_does_not_advance_heartbeat(tmp_path):
    cfg=Config(trading_mode="DRY_RUN",data_dir=tmp_path)
    sm=__import__('src.state_manager',fromlist=['StateManager']).StateManager(tmp_path,50)
    state=sm.load_state(); before=state.get("last_heartbeat_utc")
    with patch("src.main.scan_binance_spot_market",side_effect=BinanceGeoBlockedError("HTTP 451")):
        rc=run_heartbeat(cfg,MagicMock(),MagicMock(),sm,True)
    assert rc == 1 and sm.load_state().get("last_heartbeat_utc") == before

def test_telegram_failure_is_not_reported_as_acceptance():
    from src.telegram_reporter import _confirm_telegram_response
    response=MagicMock(ok=False,status_code=429)
    assert _confirm_telegram_response(response,"sendMessage") is False

def test_pr_reference_is_not_live():
    assert Config(trading_mode="DRY_RUN").is_live is False
