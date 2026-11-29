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

The complete 1,200-payment path sweep and 840-payment batch sweep over Tor have not been run for this package. The plotting pipeline requires those full datasets. Platform validation was performed on macOS only.

The revised initiation/closure rules are not all integrated into the executable protocol. The finite timing checks in `analysis/check_timing.py` validate model inequalities and gate examples; they are not a production validation or security proof.

Generated credentials, onion identities, runtime configurations, dependencies, native binaries and build caches are excluded from the source archive. The repository history has not been committed or published by this task.
