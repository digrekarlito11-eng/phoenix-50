#!/usr/bin/env python3
"""Fail-closed preservation gate for PHOENIX controls."""
from __future__ import annotations
import argparse, subprocess
from pathlib import Path

CRITICAL = [
    "src/transaction_recovery.py", "src/state_manager.py", "src/risk_guard.py",
    "scripts/long_dry_run.py", ".github/workflows/heartbeat.yml",
    "tests/test_phoenix021_preservation.py", "docs/PHOENIX_021_PRESERVED_MERGE_LIVE_QUALIFICATION.md",
]

def tree(ref: str) -> set[str]:
    out=subprocess.check_output(["git","ls-tree","-r","--name-only",ref],text=True)
    return set(out.splitlines())

def verify(ref: str = "HEAD") -> list[str]:
    files=tree(ref); missing=[p for p in CRITICAL if p not in files]
    if "src/transaction_recovery.py" in files:
        text=subprocess.check_output(["git","show",f"{ref}:src/transaction_recovery.py"],text=True)
        if "def reduce_transaction" not in text: missing.append("reduce_transaction")
    if "src/config.py" in files:
        text=subprocess.check_output(["git","show",f"{ref}:src/config.py"],text=True)
        if "DRY_RUN" not in text or "is_live" not in text: missing.append("LIVE/DRY_RUN barriers")
    return missing

def main() -> int:
    p=argparse.ArgumentParser(); p.add_argument("--ref",default="HEAD"); args=p.parse_args(); missing=verify(args.ref)
    if missing: print("PRESERVATION FAILURE: " + ", ".join(missing)); return 1
    print(f"PRESERVATION OK: {args.ref} ({len(CRITICAL)} critical paths)"); return 0
if __name__ == "__main__": raise SystemExit(main())
