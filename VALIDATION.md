# Validation — updated December 1, 2026

## Offline reviewer check

From the repository root, run `python3 verify_artifact.py`. It requires only the Python 3 standard library and checks the distributed file hashes together with the archived evaluation's raw-log integrity, coverage, statistics, historical source fingerprints, separate historical local-EVM gas records, and the new composed recovery/settlement receipt archive. It does not build code, contact Tor, regenerate figures or rewrite manifests. The [README result map](README.md#paper-to-artifact-map) links Figures 2(a/b), 3(a/b) and Tables 2–4 to the raw records, summary fields and rendered outputs.

The published [raw log](evaluation/raw/tor.jsonl) retains every historical record. Its only privacy redaction replaces the machine-specific absolute path in line 813's `fatal.error` with `/REDACTED_WORKSPACE/transport.cjs`. The [redaction record](evaluation/redaction.json) provides the original and published SHA-256 fingerprints. All trial values, timestamps, failure reasons, configuration, warmups, resumption events, complete-batch summaries and the original stop record remain unchanged.

[Provenance](evaluation/provenance.json) records the log fingerprint and source inventory; the [historical manifest](evaluation/source-manifest.json) binds the retained driver and transport files. The driver selects Tor, and the matching worker uses SOCKS connections to onion hostnames for anonymous messages. These author-supplied records support the stated transport configuration but are not an independent network witness or packet-level attestation. The older messages lack explicit transport tags; a separately authenticated resumption-driver snapshot is unavailable. Fresh smoke tests establish current code behavior and cannot independently attest to the historical run.

Initial review should leave both distributed manifests unchanged. Optional figure regeneration is documented in the [README](README.md#archived-tor-experiments) using a temporary copy. The archived figures were regenerated with Matplotlib 3.7.1; `requirements.txt` pins 3.10.8 for the current package, so rendered-file hashes may differ across environments while the underlying measurement checks still pass.

Table 2 is reconstructed from separate [local-EVM gas records and summary](evaluation/gas/summary.json), checked by [verify_gas.py](evaluation/gas/verify_gas.py). The UnlinkPCN gas contract remains receiving-only with final version zero. These gas records do not validate Tor transport, versioned bidirectional settlement or the full revised dispute interface.

## Completed checks

- Installed the locked Node dependencies and built the Rust N-API module using Rust 1.85.0.
- Passed the u64 proof boundary, context binding, malformed-proof and local payment checks in `npm test`.
- Completed a direct-TCP smoke test for both protocols with 12 intermediaries.
- Completed a live Tor smoke test with two intermediaries. UnlinkPCN delivered 3 anonymous messages over Tor and 9 public messages over TCP. AMHL-ECDSA delivered 6 anonymous messages over Tor and 18 public messages over TCP. Per-message routing assertions passed.
- The single-trial completion times were approximately 2.316 s for UnlinkPCN and 3.537 s for AMHL-ECDSA. These are functional checks, not benchmark means or comparative performance claims.
- Completed ten single-channel lifecycles using each local Ethereum gas harness.
- Checked syntax of the experiment drivers and analysis/setup helpers.

The Tor validation used fresh client/server instances and an existing local upstream SOCKS proxy. Machine-specific proxy settings are not included in the configuration generator.

## Scope

This release includes the paper's archived Tor subset in `evaluation/`. It contains 1,095 successful trials: 800 path trials covering 1, 3, 6 and 10 intermediaries with 100 trials per scheme/configuration; 240 trials in complete sequential batches of size 20, 40 and 60 for both schemes; and 55 trials from an unfinished AMHL-ECDSA batch of size 80. The timeout/fatal, resume and stop events are retained, subject only to the documented path redaction in the fatal error. The unfinished size-80 batch is excluded from the comparative figures, and there are no archived trials for batch sizes 100 or 120. The archive uses the sequential-ack AMHL-ECDSA baseline. Its corresponding source and configuration provide the Tor provenance; these older message records do not contain the explicit per-message `transport` field emitted by the current drivers.

The archived comparison uses the full recorded `elapsed_ms` completion timer for both schemes. Receipt-specific fields remain unchanged in the raw records. Batch points sum complete-payment intervals from one complete sequential batch per scheme/size; they are not concurrent throughput or batch makespan. The archive's scripts reproduce the reported subset without filling absent configurations or treating the interrupted batch as complete. This reanalysis does not add new Tor measurements.

The larger grid configured by the current drivers remains a separate future run: 1,200 path payments at 2, 4, 6, 8, 10 and 12 intermediaries, plus 840 payments in batches of size 20 through 120. Complete raw records for that full grid are not bundled. `analysis/summarize_live.py` requires those complete new-run datasets and their current routing tags; the scripts in `evaluation/` handle the archived subset. Platform validation was performed on macOS only.

The new local EVM experiment composes native payments, pending closure, recovery and payout. The earlier component checks remain available below. These mechanisms are not all integrated into the measured Tor path and a deployed ledger. The finite timing checks in `analysis/check_timing.py` remain separate checks of model inequalities and gate examples; they are not a production validation or security proof.

## Composed pending-payment recovery and settlement

The December 1 run of `npm run test:recovery -- ../evaluation/recovery_20261201` passes **seven scenarios and 171 explicit assertions**, recording **290 actual Ganache transaction receipts**. A fresh rerun should use `../results/recovery-check` or another unused directory; the driver refuses to overwrite the archive. The [raw log](evaluation/recovery_20261201/gas.jsonl), [gas summary](evaluation/recovery_20261201/summary.json) and [validation report](evaluation/recovery_20261201/validation.json) contain the source hashes, environment, status, timing, and final accounting. `python3 verify_artifact.py` checks their consistency and recomputes gas and payout totals without running EVM.

| Scenario | Successful measured operation gas | Result |
| --- | ---: | --- |
| User closes during pending payment; recovery | 13,677,518 | Four escrows paid; source 124/v1, recipient 88/v0 |
| Relay closes during pending payment; recovery | 13,686,063 | Same financial outcome |
| User closes; no release and expiry | 7,780,838 | Source 127/v0 and recipient 85/v0 retained |
| Relay closes; no release and expiry | 7,789,606 | Same financial outcome |
| Late jointly signed final | 14,371,209 | Final accepted within close response; older version claim superseded; expired preparation rejects Cash |
| Funded receipt, then spending and close | 20,486,034 | Same balance 127→130/v0→127/v1; five escrows paid |
| Downstream expiry with upstream recovery | 11,840,303 | Valid timely incoming claim remains enforceable; honest first relay loses no collateral |

Each is a **single execution**, not a mean. Primary scenarios fund four channels with 1,020 wei of local test collateral; the receipt-then-spend scenario adds a fifth channel, for 1,275 wei. All collateral is paid exactly once. Per-actor funding, payouts and net transfer are checked, including zero net loss for honest relays. Source and target channels are closed before terminal credit issuance in the main payment. The native payment code obtains reverse-release evidence from EVM storage, completes payer synchronization and Cash, and supplies the final claim openings. The no-release cases preserve the old balance and consume only the allocated attempt label.

Solidity 0.8.30, Ganache 7.9.2, Shanghai, viaIR, optimizer 200 and Node 24.22.3 were used. The actual deployed runtime is 22,111 bytes, below the ordinary EVM size limit; no unlimited-size setting is used. Its hash is `bf585f18a807e7f18dd4e6398b91447919e9bf27cbd5ec5bdf3bbb171c79f7b0`. Deployment consumes 5,066,127 gas and is excluded from all scenario totals. Successful validation-only transactions and deliberate reverts are also separately reported. The raw log SHA-256 is `194d984708f6eed94128225c887773caaf719234ebb9d0fb4ad7aa84df3affd3`.

The EVM validates the original native locks, signature suffixes, joint final evidence, BN254 balance signatures/transitions and closing openings. BP++ range proofs remain checked off-chain by the native signing code. Negative transactions cover the original payment/edge/final/Cash/claim/payout replays, wrong signatures, wrong terminal increment, stale versions, incorrect openings, unauthorized claims, post-close initiation and premature payout. The global cross-source edge-obligation reuse guard was statically inspected; this particular reuse case has not been separately executed.

This is a serial registration and adjudication adapter that publicly binds the receiving channel and route obligations. It uses controlled local chain time and delivery; it does **not** implement anonymous on-chain registration, integrate recovery with Tor, measure deployment latency or anonymity sets, or establish consensus/inclusion bounds. The successful local executions do not replace the proofs or establish coverage of every possible history. Historical Tor and receiving-only gas observations remain unchanged.

## Earlier component validation

From `benchmark/`, run `npm run test:lifecycle` and `npm run test:settlement` after building the native module. Results are saved under `validation/`, with the checked source hashes and explicit exclusions. These outputs do not replace the paper's latency or gas measurements.

The lifecycle check passes nine scenario groups using native cryptographic payments with local message delivery, a deterministic clock, a local channel-status monitor and a local ledger adapter. It exercises admission before private-state access, binding to the actual payment endpoints, status-watermark gating, unresolved operations across initiation rounds, independent-channel progress, closing and recovery using signed evidence. Seven native payments complete, one rolls back, and two late-Cash cases preserve the finalized payer debit without crediting the payee. In a four-relay run, three direct release deliveries are suppressed and recovered through signed local-ledger evidence; the payer lock is also exercised after withholding the final signature. The adapter does not implement the full close response/drain/payout windows, validate real ledger inclusion/notification bounds or test the full combination of these rules with Tor and EVM settlement. Authenticated identities and pre-agreed private consent are supplied by the harness.

The versioned-settlement check runs two local EVM scenarios, one for each close initiator, and passes 60 checks. One blinded balance moves from 85 to 97 at version zero, then to 80 at final debit version 3, and finally to 89 at that version. The EVM pays 89 to the user and 166 to the relay from total funding 255. Checks include stale/unfinalized versions, missing authorization, invalid signatures/openings/transitions, and duplicate finalization, claims and payout.

This settlement harness is deliberately limited to cooperative debit finalization before close, with no pending payments. It verifies actual BN254 state signatures and commitment differences on EVM, and actual BP++ range proofs off-chain before authorization. Credits are locally constructed authenticated updates; multi-hop funding, release/Cash adjudication and concurrent close with pending payments are not implemented here. It inherits the old six-slot close gating and does not validate the revised arbitrary-time closing rule. Its checks are distinct from the lifecycle adapter. The original `ReceivingChannel.sol` gas harness remains receiving-only with final version zero.

Generated credentials, onion identities, runtime configurations, dependencies, native binaries and build caches are excluded from the source archive. The code is published through the [anonymous reviewer repository](https://anonymous.4open.science/r/UnlinkPCNs-9FAF/README.md).
