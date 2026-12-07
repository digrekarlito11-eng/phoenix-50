import json
import pytest
from src.state_manager import StateManager, default_state
from src.transaction_recovery import reduce_transaction

def _intent(e, side, symbol="BTC/USDT"):
    return {"event_id":e,"client_order_id":"client-"+e,"symbol":symbol,"side":side,"recovery_context":{"trade_template":{}}}

def _fill(amount=1, price=100, fee=.1):
    return {"price":price,"amount":amount,"cost":price*amount,"fee_usd":fee}

def test_liquidation_reducer_full_and_partial_is_idempotent():
    s=default_state(1000); s["positions"]={"BTC/USDT":{"quantity":2,"entry_price":100,"price_usd":100,"value_usd":200,"entry_fee_usd":1,"entry_fee_remaining_usd":1}}
    i=_intent("liq-1","SELL"); i["recovery_context"]["trade_template"]={"action":"SELL_LIQUIDATION"}
    s1,t1,_=reduce_transaction(s,[],i,_fill(amount=1,fee=.2)); assert s1["positions"]["BTC/USDT"]["quantity"] == 1
    s2,t2,_=reduce_transaction(s1,t1,{**_intent("liq-2","SELL"),"recovery_context":i["recovery_context"]},_fill(amount=1,fee=.2)); assert s2["positions"] == {}
    again=reduce_transaction(s2,t2,{**_intent("liq-2","SELL"),"recovery_context":i["recovery_context"]},_fill(amount=1,fee=.2)); assert again[:2] == (s2,t2)

@pytest.mark.parametrize("amount", [5,5.0,"5","5.000"])
def test_decimal_amount_normalization(amount):
    sm=StateManager(__import__('pathlib').Path('/tmp') / ('phoenix011-'+str(amount).replace('.','_')))
    assert sm.normalize_amount(amount) == "5"

@pytest.mark.parametrize("bad", [float('nan'), float('inf'), True, -1])
def test_invalid_amounts_rejected(bad):
    with pytest.raises(RuntimeError): StateManager.normalize_amount(bad)

def test_checkpoint_corruption_keeps_recovery_evidence(tmp_path):
    sm=StateManager(tmp_path); sm.pending_trade_path.write_text(json.dumps({"version":1,"event_id":"e","state":{},"trades":[],"snapshot_sha256":"x"}))
    with pytest.raises(RuntimeError): sm.recover_trade_checkpoint()
    assert sm.pending_trade_path.exists()

def test_incomplete_prepared_intent_stops_safely(tmp_path):
    sm=StateManager(tmp_path); sm.save_intent({"status":"PREPARED"})
    with pytest.raises(RuntimeError): sm.recover_intent()
    assert sm.intent_path.exists()
