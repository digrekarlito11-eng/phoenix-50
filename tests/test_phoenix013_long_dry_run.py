from scripts.long_dry_run import run

def test_bounded_runner_is_deterministic_and_invariant_safe():
    a=run(1000, 7); b=run(1000, 7)
    assert a == b and a["errors"] == [] and a["invariants_verified"] == 1000
    assert a["buy_count"] == a["sell_count"] and a["max_positions"] == 1

def test_campaign_sizes_complete_without_network():
    for n in (1000, 5000, 10000):
        out=run(n, 20261204)
        assert out["cycles"] == n and out["stopped_reason"] is None
        assert out["crashes_injected"] == out["replays"] == out["retries"]
