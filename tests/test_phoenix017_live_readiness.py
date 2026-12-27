from unittest.mock import MagicMock
import pytest
from src.config import Config
from src.binance_client import BinanceSpotClient
from src.main import run_heartbeat

def test_unknown_and_live_modes_are_explicitly_controlled(tmp_path):
    with pytest.raises(ValueError): Config(trading_mode="MAYBE", data_dir=tmp_path)
    client=MagicMock(); brain=MagicMock()
    assert run_heartbeat(Config(trading_mode="LIVE", data_dir=tmp_path), client, brain, None, True)==1
    client.place_market_buy.assert_not_called()

def test_dry_run_order_path_cannot_send_live_order():
    cfg=Config(trading_mode="DRY_RUN")
    client=BinanceSpotClient(cfg)
    assert client.place_market_buy("BTC/USDT", 5)["simulated"] is True
    assert client.place_market_sell("BTC/USDT", .05)["simulated"] is True

def test_withdrawal_permission_is_hard_failure_in_live():
    exchange=MagicMock(); exchange.sapi_get_account_apirestrictions.return_value={"enableWithdrawals":True}
    cfg=Config(trading_mode="LIVE", binance_api_key="key", binance_api_secret="secret")
    with pytest.raises(RuntimeError, match="retrait"):
        BinanceSpotClient(cfg, exchange=exchange).verify_api_restrictions()

def test_canary_mock_intercepts_order_and_stays_dry_run(tmp_path):
    cfg=Config(trading_mode="DRY_RUN", data_dir=tmp_path)
    client=BinanceSpotClient(cfg)
    result=client.place_market_buy("BTC/USDT", 10)
    assert result["simulated"] and cfg.is_live is False
