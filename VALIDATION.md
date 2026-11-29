# Package validation — November 29, 2026

## Passed

- Installed pinned Node dependencies with `npm ci` (356 packages).
- Built the bundled Rust source with Rust 1.85.0 and the locked dependency graph; loaded the resulting N-API module successfully.
- Ran `npm test`: u64 range-proof boundary checks, transcript/context binding checks, malformed-proof rejection, and three local UnlinkPCN payments passed.
- Ran the 12-intermediary direct-TCP smoke test for both schemes. Measured application volumes matched the archived values: 42,183 bytes for UnlinkPCN and 25,993 bytes for AMHL-ECDSA.
- Bootstrapped fresh Tor client/server instances and ran a **live Tor** two-intermediary smoke test. UnlinkPCN sent 3 anonymous messages via Tor and 9 public messages via TCP; AMHL-ECDSA sent 6 anonymous messages via Tor and 18 public messages via TCP. All message routing assertions passed. Observed complete-payment times were approximately 2.316 s and 3.537 s, respectively. These single trials verify operation, not a new benchmark average or a comparison claim. Tor connectivity used an existing local upstream SOCKS proxy on this machine; that machine-specific proxy is not embedded in the distributed configuration generator.
- Ran both local Ethereum gas harnesses through their ten single-channel lifecycles successfully.
- Recomputed all 2,040 selected historical payment records and matched the archived path/batch statistics, normal-path maxima, calibration values, and timing-check counts.
- Recreated all four historical Matplotlib plots.
- Recomputed historical mean gas: UnlinkPCN 305,517.6 / 623,425.7 / 928,943.3; AMHL-ECDSA 168,664.6 / 154,261.0 / 322,925.6 (Open / Close / Total).
- Confirmed that the new live-Tor summarizer rejects archived TCP inputs rather than presenting them as Tor observations.
- Checked syntax of the modified drivers, transport and Python setup/analysis helpers.

## Not performed in this packaging task

- A complete new 1,200-payment path sweep and 840-payment batch sweep over live Tor.
- A new 200-delivery-per-category calibration campaign.
- A complete new live-data figure pipeline: the required full new live dataset has not been collected. No live summaries or plots are populated from historical estimates.
- Linux/Windows validation, independent security audit, or end-to-end implementation of all revised initiation/closure model rules.

## Packaging changes

The package combines the audited protocol sources with the actual 12-intermediary fixture limits and 14-endpoint workers used for the even-path study. It restores the Solidity source filename expected by the UnlinkPCN gas harness and includes the range-proof license/README required by the Rust build. Portable build, certificate, Tor configuration and smoke-test helpers were added. The new experiment drivers default to real Tor routing and record transport tags. Historical estimation remains isolated under `historical/`.

The source archive excludes `.git`, dependencies, build caches, native binaries, generated certificates, onion identities, runtime configuration/logs and new validation-run data. Local build/runtime files may remain in the working directory for reuse. Existing repository history is preserved; this task did not commit or publish any changes.
