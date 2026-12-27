import json
import pytest
from src.state_manager import StateManager


def test_checkpoint_requires_proof_and_is_replayed_idempotently(tmp_path):
    sm = StateManager(tmp_path, 50)
    state = sm.load_state()
    trade = {"event_id": "evt-1", "symbol": "BTC/USDT", "action": "BUY"}
    sm.save_trade_checkpoint(state, [trade], event_id="evt-1")
    assert not sm.pending_trade_path.exists()
    sm.recover_trade_checkpoint()
    assert sm.load_trades()[0]["event_id"] == "evt-1"


def test_checkpoint_rejects_missing_event_proof(tmp_path):
    sm = StateManager(tmp_path, 50)
    sm.pending_trade_path.write_text(json.dumps({"version": 1, "event_id": "missing", "state": sm.load_state(), "trades": []}))
    with pytest.raises(RuntimeError, match="event_id"):
        sm.recover_trade_checkpoint()


def test_execution_result_validation_rejects_inconsistent_cost(tmp_path):
    sm = StateManager(tmp_path, 50)
    intent = {"client_order_id": "c1", "event_id": "e1", "symbol": "BTC/USDT", "side": "BUY", "amount": 10}
    with pytest.raises(RuntimeError, match="cost"):
        sm.execute_simulated_order(intent, lambda: {"price": 100, "amount": 1, "cost": 99, "fee_usd": 0})


def test_execution_result_validation_rejects_bool(tmp_path):
    sm = StateManager(tmp_path, 50)
    intent = {"client_order_id": "c1", "event_id": "e1", "symbol": "BTC/USDT", "side": "BUY", "amount": 10}
    with pytest.raises(RuntimeError, match="price"):
        sm.execute_simulated_order(intent, lambda: {"price": True, "amount": 1, "cost": 1, "fee_usd": 0})
