from pathlib import Path
import subprocess

ROOT=Path(__file__).parents[1]

def test_phoenix_controls_are_present_and_not_silently_dropped():
    required=["src/transaction_recovery.py","src/state_manager.py","src/risk_guard.py","scripts/long_dry_run.py",".github/workflows/heartbeat.yml"]
    for rel in required: assert (ROOT/rel).exists(), rel
    reducer=(ROOT/"src/transaction_recovery.py").read_text()
    assert "def reduce_transaction" in reducer
    state=(ROOT/"src/state_manager.py").read_text()
    assert "pending_trade_path" in state and "registry_lock" in state and "heartbeat_lock" in state
    risk=(ROOT/"src/risk_guard.py").read_text()
    assert "MAX_ESTIMATED_LOSS_USD" in risk and "historical_highest_equity_usd" in risk
    assert "TRADING_MODE" in (ROOT/"src/config.py").read_text()

def test_main_reconciliation_is_known_to_delete_phi_controls_without_recording_merge():
    result=subprocess.run(["git","diff","--name-status","HEAD..origin/main"],cwd=ROOT,text=True,capture_output=True,check=True)
    deleted=result.stdout.splitlines()
    assert any("src/transaction_recovery.py" in line and line.startswith("D") for line in deleted)
    assert any("scripts/long_dry_run.py" in line and line.startswith("D") for line in deleted)
