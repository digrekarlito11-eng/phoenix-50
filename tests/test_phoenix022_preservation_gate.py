from scripts.check_preservation import CRITICAL, verify, verify_worktree

def test_current_tree_preserves_all_critical_controls():
    assert verify("HEAD") == []

def test_critical_inventory_is_explicit_and_nonempty():
    assert "src/transaction_recovery.py" in CRITICAL
    assert "scripts/long_dry_run.py" in CRITICAL
    assert "tests/test_phoenix021_preservation.py" in CRITICAL

def test_worktree_gate_preserves_critical_files():
    assert verify_worktree() == []
