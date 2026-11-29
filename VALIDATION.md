# Validation — November 29, 2026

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

This source release does not bundle complete raw Tor records for the 1,200-payment path sweep or the 840-payment batch sweep. The completed checks listed above establish live-Tor operation of the executable package, but do not supply those full benchmark datasets. The plotting pipeline requires both complete datasets. This inventory describes the records included with this release; it is not a claim about experiments stored elsewhere. Platform validation was performed on macOS only.

The revised initiation/closure rules are exercised separately through the local component checks described below. They are not all integrated into the measured Tor path and a deployed ledger. The finite timing checks in `analysis/check_timing.py` remain separate checks of model inequalities and gate examples; they are not a production validation or security proof.

## Core component validation

From `benchmark/`, run `npm run test:lifecycle` and `npm run test:settlement` after building the native module. Results are saved under `validation/`, with the checked source hashes and explicit exclusions. These outputs do not replace the paper's latency or gas measurements.

The lifecycle check passes nine scenario groups using native cryptographic payments with local message delivery, a deterministic clock, a local channel-status monitor and a local ledger adapter. It exercises admission before private-state access, binding to the actual payment endpoints, status-watermark gating, unresolved operations across initiation rounds, independent-channel progress, closing and recovery using signed evidence. Seven native payments complete, one rolls back, and two late-Cash cases preserve the finalized payer debit without crediting the payee. In a four-relay run, three direct release deliveries are suppressed and recovered through signed local-ledger evidence; the payer lock is also exercised after withholding the final signature. The adapter does not implement the full close response/drain/payout windows, validate real ledger inclusion/notification bounds or test the full combination of these rules with Tor and EVM settlement. Authenticated identities and pre-agreed private consent are supplied by the harness.

The versioned-settlement check runs two local EVM scenarios, one for each close initiator, and passes 60 checks. One blinded balance moves from 85 to 97 at version zero, then to 80 at final debit version 3, and finally to 89 at that version. The EVM pays 89 to the user and 166 to the relay from total funding 255. Checks include stale/unfinalized versions, missing authorization, invalid signatures/openings/transitions, and duplicate finalization, claims and payout.

This settlement harness is deliberately limited to cooperative debit finalization before close, with no pending payments. It verifies actual BN254 state signatures and commitment differences on EVM, and actual BP++ range proofs off-chain before authorization. Credits are locally constructed authenticated updates; multi-hop funding, release/Cash adjudication and concurrent close with pending payments are not implemented here. It inherits the old six-slot close gating and does not validate the revised arbitrary-time closing rule. Its checks are distinct from the lifecycle adapter. The original `ReceivingChannel.sol` gas harness remains receiving-only with final version zero.

Generated credentials, onion identities, runtime configurations, dependencies, native binaries and build caches are excluded from the source archive. The code is published through the [anonymous reviewer repository](https://anonymous.4open.science/r/UnlinkPCNs-9FAF/README.md).
