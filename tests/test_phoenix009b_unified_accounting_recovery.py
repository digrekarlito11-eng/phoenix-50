from decimal import Decimal
import pytest
from src.transaction_recovery import reduce_transaction
from src.state_manager import default_state

def intent(side="BUY", symbol="BTC/USDT"):
    return {"event_id":"evt-1","client_order_id":"client-1","symbol":symbol,"side":side,"recovery_context":{"position_template":{"entry_price":100.0},"trade_template":{}}}

def result(price=100, amount=1, fee=.1):
    return {"price":price,"amount":amount,"cost":price*amount,"fee_usd":fee}

def test_partial_sales_consume_exact_entry_fee():
    s=default_state(1000); i=intent(); s1,t1,_=reduce_transaction(s,[],i,result(fee=1)); total=Decimal("0")
    for n,q in enumerate((.25,.25,.5),2):
        j={**intent("SELL"),"event_id":f"e{n}","recovery_context":{"trade_template":{}}}
        s1,t1,_=reduce_transaction(s1,t1,j,result(amount=q,fee=.1)); total += Decimal(str(t1[-1]["realized_pnl_usd"]))
    assert s1["positions"] == {}
    assert abs(total - Decimal(str(sum(t["realized_pnl_usd"] for t in t1[1:])))) < Decimal("0.000001")

def test_reducer_rejects_opaque_and_insufficient_buy():
    with pytest.raises(ValueError): reduce_transaction(default_state(1), [], intent(), {"id":"opaque"})
    with pytest.raises(ValueError): reduce_transaction(default_state(1), [], intent(), result(price=100, amount=1, fee=0))

def test_reducer_is_idempotent_without_mutating_inputs():
    s=default_state(1000); before=dict(s); i=intent(); out=reduce_transaction(s,[],i,result()); again=reduce_transaction(*out[:2],i,result())
    assert s == before and again[:2] == out[:2]
