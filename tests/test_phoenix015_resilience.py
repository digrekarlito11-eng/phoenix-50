from unittest.mock import MagicMock, patch
from src.telegram_reporter import _confirm_telegram_response
from src.config import Config
from src.main import run_heartbeat

def test_telegram_acceptance_requires_api_ok_and_message_id():
    bad = MagicMock(ok=True); bad.json.return_value={"ok":True,"result":{}}
    assert _confirm_telegram_response(bad,"sendMessage") is False
    good = MagicMock(ok=True); good.json.return_value={"ok":True,"result":{"message_id":7}}
    assert _confirm_telegram_response(good,"sendMessage") is True
    rejected = MagicMock(ok=False,status_code=429)
    assert _confirm_telegram_response(rejected,"sendMessage") is False

def test_live_refusal_precedes_network_and_state(tmp_path):
    cfg=Config(trading_mode="LIVE",data_dir=tmp_path)
    bomb=MagicMock(side_effect=AssertionError("network"))
    assert run_heartbeat(cfg,bomb,bomb,None,True)==1
    assert not (tmp_path/"state.json").exists()

def test_resilience_errors_are_classifiable_without_network():
    for status in (400,429,503,407,451):
        response=MagicMock(ok=False,status_code=status)
        assert _confirm_telegram_response(response,"test") is False
