# Composed native-payment / local-EVM recovery experiment

This archive records seven executions of `benchmark/check-recovery-settlement.cjs` on December 1, 2026. They passed 171 explicit assertions and produced 290 actual transaction receipts. Each scenario runs once. This is a separate local-EVM experiment; it adds no Tor measurements.

- `gas.jsonl`: configuration, source hashes, actual RPC transaction receipts, assertions and completion record. SHA-256: `194d984708f6eed94128225c887773caaf719234ebb9d0fb4ad7aa84df3affd3`.
- `summary.json`: gas summed by scenario and stage; deployment, validation-only success and rejected transactions are separate.
- `validation.json`: source and actual deployed-code hashes, seven scenario outcomes, original cutoffs, selected versions, per-channel payouts and per-actor accounting.
- `gas-table.tex`: four primary executions reported in paper Table 3.
- `render_table.py`: prints that table from `summary.json` without changing the archive.
- `verify_recovery.py`: Python-standard-library consistency checks for receipts, source hashes, gas, table and payout events. It is also called by the repository's `verify_artifact.py`.

The four primary executions combine either close initiator with recovery or no-release expiry, along a three-relay route with four funded channels. Additional executions cover late joint-final evidence, a real funded receipt followed by spending from the same blind balance, and upstream recovery after a downstream claim expires. See the root `VALIDATION.md` for quantities and exclusions.

To check the archive, run `python3 verify_artifact.py` from the repository root. To execute a fresh experiment after installing locked dependencies and building the native module, run `npm run test:recovery -- ../results/recovery-check` from `benchmark/`, using a new directory. The driver does not overwrite existing logs.

Registration publishes the target channel and route obligations. The adapter uses controlled Ganache block times and local delivery; it is not an anonymous deployment and does not establish real inclusion or network-delay bounds. BP++ range checks remain off-chain. The cross-source edge-obligation reuse guard has static review only; it is not a separately executed negative case. Published receipts and hashes support consistency and reproduction, not independent attestation.
