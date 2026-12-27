# PHOENIX-009B — Unified accounting recovery

Source: `c2895882ad6a1718f728b5913f4d326d7a163577`.

`src/transaction_recovery.py` is the pure Decimal-based accounting reducer. It is copy-in/copy-out, validates identity and monetary consistency, allocates `entry_fee_remaining_usd` proportionally, consumes the exact remainder on the final sell, and is idempotent by `event_id`. Recovery and normal checkpoint paths use this reducer.

Checkpoints now contain version, event id, immutable snapshot and SHA-256 canonical hash. State and trades are reread and compared before cleanup; failures retain recovery evidence.

Validation tolerances: absolute or relative `1e-6` USD for `cost ≈ price × amount`; monetary output is quantized to six decimals. LIVE remains blocked before external access.

Verification: historical suite plus PHOENIX-009B tests: 138 passed, 0 failed, 0 skipped. Merge: do not merge yet. Long simulation: not authorized. LIVE: NO-GO.
