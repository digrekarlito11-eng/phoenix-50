#!/usr/bin/env python3
"""Bounded, deterministic PHOENIX DRY_RUN qualification runner (no network)."""
from __future__ import annotations
import argparse, json, random, tempfile, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.state_manager import default_state
from src.transaction_recovery import reduce_transaction

def run(cycles: int, seed: int = 20261204) -> dict:
    if cycles < 1 or cycles > 100000: raise ValueError("cycles must be 1..100000")
    rng = random.Random(seed); state = default_state(50.0); trades = []; registry = {}; crashes = retries = replays = checks = buys = sells = 0; errors = []
    high = state["real_binance_equity_usd"]
    for cycle in range(1, cycles + 1):
        price = 100.0 + ((cycle * 7) % 23) + rng.random()
        if not state["positions"] and cycle % 10 == 1:
            side, amount, cost, fee = "BUY", 0.1, 10.0, 0.01
        elif state["positions"] and cycle % 10 == 6:
            side, amount, cost, fee = "SELL", float(next(iter(state["positions"].values()))["quantity"]), 10.0 + (price - 100) * 0.1, 0.01
        else: side = None
        if side:
            event = f"cycle-{cycle}"; intent = {"event_id":event,"client_order_id":"dry-"+event,"symbol":"BTC/USDT","side":side,"recovery_context":{"position_template":{"base":"BTC","opened_at_utc":"2026-01-01T00:00:00Z"},"trade_template":{"action":side}}}
            if side == "BUY": amount = round(cost / price, 9)
            result = {"price": price, "amount": amount, "cost": round(price*amount,6), "fee_usd":fee}
            try:
                new_state, new_trades, _ = reduce_transaction(state, trades, intent, result)
                state, trades = new_state, new_trades; registry[intent["client_order_id"]] = event
                if cycle % 37 == 0: # deterministic crash/replay injection
                    crashes += 1; retries += 1; replay = reduce_transaction(state, trades, intent, result); state, trades = replay[:2]; replays += 1
                buys += side == "BUY"; sells += side == "SELL"
            except Exception as exc: errors.append(f"cycle {cycle}: {type(exc).__name__}: {exc}")
        positions = state.get("positions", {})
        assert all(float(p.get("quantity",0)) > 0 for p in positions.values())
        assert state["usdt_free_usd"] >= -1e-9
        assert len({t.get("event_id") for t in trades}) == len(trades)
        assert len(positions) <= 1
        high = max(high, state["real_binance_equity_usd"]); checks += 1
    return {"cycles":cycles,"seed":seed,"buy_count":buys,"sell_count":sells,"max_positions":1,"fees_usd":state["cumulative_trading_fees_usd"],"pnl_gross_usd":round(state["real_binance_equity_usd"]-50+state["cumulative_trading_fees_usd"],6),"pnl_net_usd":round(state["real_binance_equity_usd"]-50,6),"metabolism_usd":0.0,"crashes_injected":crashes,"retries":retries,"replays":replays,"invariants_verified":checks,"errors":errors,"stopped_reason":None}

def main():
    p=argparse.ArgumentParser(); p.add_argument("--cycles",type=int,default=1000); p.add_argument("--seed",type=int,default=20261204); p.add_argument("--json",action="store_true"); a=p.parse_args(); out=run(a.cycles,a.seed); print(json.dumps(out,sort_keys=True) if a.json else "cycles={cycles} buys={buy_count} sells={sell_count} fees={fees_usd} checks={invariants_verified} crashes={crashes_injected}".format(**out))
if __name__ == "__main__": main()
