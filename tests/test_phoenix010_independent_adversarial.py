import json
import multiprocessing
from pathlib import Path
import pytest
from src.config import Config
from src.main import run_heartbeat
from src.state_manager import StateManager, default_state
from src.transaction_recovery import reduce_transaction

def _worker(path, q):
    sm = StateManager(path)
    intent = {"event_id":"mp-e","client_order_id":"mp-c","symbol":"BTC/USDT","side":"BUY","amount":1}
    try:
        sm.execute_simulated_order(intent, lambda: {"price":1,"amount":1,"cost":1,"fee_usd":0})
        q.put("ok")
    except Exception as exc: q.put(type(exc).__name__)

def test_multiprocess_registry_has_one_durable_result(tmp_path):
    q=multiprocessing.Queue(); ps=[multiprocessing.Process(target=_worker,args=(tmp_path,q)) for _ in range(2)]
    [p.start() for p in ps]; [p.join(10) for p in ps]
    outcomes = [q.get() for _ in ps]
    assert outcomes.count("ok") >= 1
    assert all(item in ("ok", "RuntimeError") for item in outcomes)
    assert len(StateManager(tmp_path).load_simulated_orders()["orders"]) == 1

def test_checkpoint_corruption_is_retained(tmp_path):
    sm=StateManager(tmp_path); sm.pending_trade_path.write_text('{"version":1,"event_id":"x","state":{},"trades":[],"snapshot_sha256":"bad"}')
    with pytest.raises(RuntimeError): sm.recover_trade_checkpoint()
    assert sm.pending_trade_path.exists()

def test_live_refused_before_client_or_state_access(tmp_path):
    cfg=Config(trading_mode="LIVE", data_dir=tmp_path)
    class Bomb:
        def __getattr__(self, name): raise AssertionError(name)
    assert run_heartbeat(cfg, Bomb(), Bomb(), None, True) == 1
    assert not (tmp_path/"state.json").exists()

def test_legacy_and_future_transactions_are_safe(tmp_path):
    sm=StateManager(tmp_path); sm.save_trades([{"symbol":"BTC/USDT","action":"BUY"}]); assert sm.load_trades()[0].get("event_id") is None
    state=default_state(100); state["positions"]={"BTC/USDT":{"quantity":1,"entry_price":100,"entry_fee_usd":1}}
    future={"event_id":"future","client_order_id":"c","symbol":"BTC/USDT","side":"SELL","recovery_context":{}}
    out=reduce_transaction(state,[],future,{"price":110,"amount":1,"cost":110,"fee_usd":1})
    assert out[0]["positions"] == {}

def test_direct_registry_calls_are_locked_and_replay_safe(tmp_path):
    sm=StateManager(tmp_path); intent={"event_id":"e","client_order_id":"c","symbol":"BTC/USDT","side":"BUY","amount":1}
    sm.execute_simulated_order(intent,lambda:{"price":1,"amount":1,"cost":1,"fee_usd":0})
    assert sm.execute_simulated_order(intent,lambda: (_ for _ in ()).throw(AssertionError("recalled")))["cost"] == 1
