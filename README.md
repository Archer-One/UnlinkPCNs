# UnlinkPCN: prototype and experiment package

This package contains the UnlinkPCN prototype, an AMHL-ECDSA (Fig. 5) baseline, local Ethereum gas experiments, Rust native cryptographic operations, and Matplotlib plotting scripts.

**Payment experiments use Tor for anonymous communication by default.** Messages marked anonymous by the protocol go through Tor SOCKS to v3 onion services; public messages use direct TLS/TCP. Payment timers include actual computation and message delivery. Tor delivery failures are reported as errors.

## Anonymous reviewer access

The published anonymous code artifact is available at [UnlinkPCNs-9FAF](https://anonymous.4open.science/r/UnlinkPCNs-9FAF/README.md).

The benchmark's Tor mode measures computation and actual network delivery during each payment. The analysis scripts aggregate the recorded timers. Direct-TCP diagnostics are a separate optional mode. The paper's archived Tor records, reconstruction scripts and summaries are included in `evaluation/`; the drivers also support new runs on a different, larger configuration grid. See `VALIDATION.md` for the retained measurements and their coverage.

## Reviewer quick start

Download the repository, enter its root directory, and run the offline check:

```sh
python3 verify_artifact.py
```

This uses only the Python 3 standard library; Node.js, Rust, Tor and Matplotlib are unnecessary for verification. It checks the distributed file hashes, archived Tor records and statistics, historical source fingerprints, the separate historical local-EVM gas records, and the seven composed recovery/settlement executions without changing the archive. The Tor log has 1,137 records, including 1,095 successful trials; 1,040 trials enter the paper's comparison and 55 partial-batch trials are excluded. See [validation scope](VALIDATION.md) for the checks and their limits. Building and running new experiments is optional and described below.

### Paper-to-artifact map

Figures 2 and 3 and Table 4 derive from the recorded [raw Tor log](evaluation/raw/tor.jsonl). [Trial records](evaluation/payments.json) map each successful payment to its original log line and identify inclusion or exclusion. The [summarizer](evaluation/summarize.py) produces the linked statistics; the [plotter](evaluation/draw.py) produces the [figure files](evaluation/figures/). Table 2 uses the historical local-EVM gas logs. Table 3 separately reports the composed recovery/settlement executions in `evaluation/recovery_20261201/`.

| Paper result | Recorded quantity and aggregation | Archived output |
| --- | --- | --- |
| Figure 2(a): path communication | `bytes`, mean per configuration; [summary](evaluation/summary.json) `path[].mean_bytes`, divided by 1,000 | [communication-path-compact.pdf](evaluation/figures/communication-path-compact.pdf) |
| Figure 2(b): batch communication | `bytes`, sum for each complete batch; [summary](evaluation/summary.json) `batch[].total_bytes`, divided by 1,000,000 | [communication-batch-compact.pdf](evaluation/figures/communication-batch-compact.pdf) |
| Figure 3(a): path completion time | `elapsed_ms` for both schemes, mean per configuration; [summary](evaluation/summary.json) `path[].mean_completion_ms`, divided by 1,000 | [efficiency-path-compact.pdf](evaluation/figures/efficiency-path-compact.pdf) |
| Figure 3(b): cumulative completion time | `elapsed_ms` for both schemes, sum for each complete batch; [summary](evaluation/summary.json) `batch[].total_completion_ms`, divided by 1,000 | [efficiency-batch-compact.pdf](evaluation/figures/efficiency-batch-compact.pdf) |
| Table 2: channel lifecycle gas | Mean gas over ten channel lifecycles per scheme; [UnlinkPCN raw records](evaluation/gas/raw/gas.jsonl) and [AMHL-ECDSA raw records](evaluation/gas/raw/amhl-ecdsa-gas.jsonl) | [gas summary](evaluation/gas/summary.json), checked by [verify_gas.py](evaluation/gas/verify_gas.py) |
| Table 3: composed recovery/settlement gas | One local EVM execution per close initiator and recovery/expiry branch, three relays and four channels; [receipts](evaluation/recovery_20261201/gas.jsonl) | [gas summary](evaluation/recovery_20261201/summary.json), [paper table](evaluation/recovery_20261201/gas-table.tex), [verifier](evaluation/recovery_20261201/verify_recovery.py) |
| Table 4: completion-time distribution | Path means, medians and nearest-rank empirical p95; [summary](evaluation/summary.json) `path[]`, converted to seconds | [measurement-statistics.tex](evaluation/measurement-statistics.tex) |

Table 2 retains the original receiving-only, version-zero measurements. The new adjudication experiment uses native cryptographic payments and actual local-EVM transactions to test pending-payment closure and recovery. Its registration adapter publishes the target channel and route obligations, so it evaluates financial state transitions and gas rather than anonymity. Neither gas experiment provides evidence of Tor transport.

### Transport evidence and limits

The published log has one privacy redaction: the machine-specific absolute path in line 813's `fatal.error` is replaced with `/REDACTED_WORKSPACE/transport.cjs`. The [redaction record](evaluation/redaction.json) lists the original and published SHA-256 fingerprints. All trial values, timestamps, failure reasons and historical events are retained, including the original stop record.

[Provenance](evaluation/provenance.json) records the original configuration, raw-log fingerprint and preserved timeout, resumption and stop events. The [historical source manifest](evaluation/source-manifest.json) matches the archived driver and transport files: [run-final.cjs](evaluation/source/run-final.cjs) selects `Transport('tor')`, [transport.cjs](evaluation/source/transport.cjs) forwards anonymous messages to the worker, and [network-worker.cjs](evaluation/source/network-worker.cjs) connects to onion hostnames through Tor SOCKS. Public links use loopback TLS/TCP. The [archive notes](evaluation/README.md) describe the retained source snapshot and the unbundled native binary's historical hash.

These source and configuration records support the stated transport mode. The log and hashes are author-supplied provenance, not an independent network witness: the older message records lack explicit transport tags and packet-level attestations. No separately authenticated resumption-driver snapshot is included. A new successful Tor run demonstrates the current executable path; it cannot independently establish the transport of historical packets.

## Directory layout

| Path | Purpose |
| --- | --- |
| `benchmark/` | Executable payment protocols, transport workers, drivers and Solidity contracts |
| `benchmark/native/` | Rust N-API code and experimental BN254 range-proof adaptation |
| `analysis/` | Analysis and plotting of **new directly measured** Tor/TCP payments |
| `evaluation/` | Archived Tor records and reproduction scripts for the paper's reported configurations |
| `VALIDATION.md` | Checks actually performed for this release |
| `MANIFEST.sha256` | Integrity hashes of distributed source/data files |

Generated private TLS keys, Tor onion identities, dependencies and platform-specific binaries are excluded from the source archive. Build the library and generate local identities on the machine used for experiments.

## Requirements for builds and new runs

- Node.js 22 or later (validated with 24.14.0; the composed EVM run used 24.22.3).
- Rust 1.85.0 through rustup; a platform compiler/linker.
- Python 3.10 or later; OpenSSL on PATH.
- Tor installed separately and able to connect to the Tor network.
- Matplotlib for plot regeneration; `requirements.txt` pins 3.10.8 for the current package. The archived figures were regenerated with Matplotlib 3.7.1; renderer and font versions can affect figure-file hashes.

The tested hardware is an Apple M1 Pro with 10 CPU cores and 32 GiB RAM, running macOS. The native build helper supports macOS and Linux, but this package has only been checked on macOS. Windows needs adaptation.

The Node lockfile pins Solidity 0.8.30, Ganache 7.9.2, ethers 6.15.0 and @noble/curves 1.9.7. Rust uses arkworks BN254 for Ethereum BN128/alt_bn128 group arithmetic and pairings, k256 for secp256k1, and num-bigint for modular arithmetic.

## 1. Build

From the package root:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cd benchmark
rustup toolchain install 1.85.0 --profile minimal
npm ci --no-audit --no-fund
npm run build:native
npm run prepare:certs
npm test
```

The build creates `benchmark/native.node`. The certificate helper creates 14 local TLS identities with 30-day certificates. To renew them, stop the benchmarks, remove `certs/`, and rerun the helper.

The payer range check uses two separate 64-bit proofs from an experimental BN254 adaptation of a Bulletproofs++ construction. This is a research implementation, not the original authors' optimized artifact or an independently audited cryptographic library. Details and upstream notices are in `benchmark/native/bp-pp-bn254/README.md`.

## 2. Start Tor

From `benchmark/`:

```sh
python3 prepare-tor.py
```

Start these in two separate terminals, both with `benchmark/` as the working directory:

```sh
tor -f server.torrc
```

```sh
tor -f client.torrc
```

Wait for both processes to report full bootstrap and for `tor-server/hs0/hostname` through `tor-server/hs13/hostname` to exist. Newly published onion services may need additional time before they can be reached.

- Client SOCKS endpoint: `127.0.0.1:19050`.
- Public actor endpoints: loopback ports 23150–23163.
- Onion backend endpoints: loopback ports 23250–23263; onion service port 80.
- Configs are generated with paths local to this package. Regenerate them after moving the directory.
- No machine-specific upstream proxy is embedded. Configure Tor connectivity as needed in your environment.
- Never share `certs/` private keys or `tor-server/` identity material. Stop only the Tor processes you started when finished.

Public channels use authenticated TLS/TCP. Anonymous requests traverse onion services; anonymous acknowledgements may return on the established onion connection. The worker throws on failed onion/SOCKS delivery rather than sending the message directly.

## 3. Run measured payments

From `benchmark/`, with Tor running:

```sh
npm run smoke
npm run smoke -- 12
npm run benchmark:path -- ../results/path
npm run benchmark:batch -- ../results/batch
```

The smoke driver runs one payment per scheme (two intermediaries by default). The following grid is for **new full runs**, and differs from the archived paper experiments described below:

| Experiment | Configuration | Measured payments |
| --- | --- | ---: |
| Path length | 2, 4, 6, 8, 10, 12 intermediaries; 100 per scheme/configuration | 1,200 |
| Batch size | 3 intermediaries; 20, 40, 60, 80, 100, 120 per scheme | 840 |

Use fresh output directories. Drivers refuse to overwrite the measurement file. Run one driver at a time because they bind the same local ports. New full runs can take substantial time, particularly over Tor.

The output is `tor.jsonl`, with configuration, warm-up and trial records, and `status.json` with progress. Each message records both the protocol's `anonymous` flag and its actual `transport` (`tor` or `tcp`). The main-mode rule is `anonymous => tor`, otherwise `tcp`.

Payments use pre-established streams and exclude two warm-ups per fixture. Fixture/key generation and connection establishment are outside the payment timer. Timetable waiting is disabled. This is a single-host logical-node experiment whose anonymous messages actually traverse Tor, not a distributed multi-host deployment.

For an explicitly requested direct-TCP diagnostic baseline only:

```sh
npm run smoke -- 2 tcp
npm run benchmark:path -- ../results/tcp-path tcp
npm run benchmark:batch -- ../results/tcp-batch tcp
```

This writes `tcp.jsonl`; it is never relabeled as Tor data. The default remains `tor`.

## 4. Archived paper results and new-run analysis

### Archived Tor experiments

`evaluation/` contains 1,095 successful trial records from the archived Tor run: 800 path trials, 240 trials in complete batches, and 55 trials from an unfinished AMHL-ECDSA batch of size 80. The archive retains the timeout/fatal, resume and stop records. The reported comparison uses only complete configurations:

| Experiment | Archived coverage used in the paper | Successful payments |
| --- | --- | ---: |
| Path length | 1, 3, 6, 10 intermediaries; 100 per scheme/configuration | 800 |
| Batch size | 3 intermediaries; 20, 40, 60 payments per scheme | 240 |

The 55 completed trials from the unfinished AMHL-ECDSA size-80 batch remain available for inspection and are excluded from the batch comparison. Sizes 100 and 120 have no archived trials. The archive uses the sequential-ack AMHL-ECDSA baseline and retains its original receipt-specific fields. Both schemes' latency curves use the full `elapsed_ms` completion timer. Each batch point sums the recorded completion intervals from one complete sequential batch; it is not concurrent throughput or batch makespan.

For optional regeneration, first verify the distributed package, then work on a temporary copy. Python 3 with Matplotlib is required for drawing:

```sh
python3 verify_artifact.py
review_dir="$(mktemp -d)"
cp -R evaluation "$review_dir/evaluation"
python3 "$review_dir/evaluation/summarize.py"
python3 "$review_dir/evaluation/draw.py"
python3 "$review_dir/evaluation/verify_results.py" --refresh-manifest
python3 "$review_dir/evaluation/verify_results.py"
```

The initial command verifies the supplied hashes without rewriting them. The later refresh applies only to the regenerated temporary copy; Matplotlib and font versions can change rendered-file checksums. Measurement checks run in both modes, and the distributed archive remains intact.

### New full-grid runs

From the package root, with the Python environment active:

```sh
python analysis/summarize_live.py --path results/path/tor.jsonl --batch results/batch/tor.jsonl
python analysis/draw.py
```

This summarizer requires the new-run grid of 2, 4, 6, 8, 10, 12 intermediaries and batch sizes 20 through 120 in steps of 20. It requires complete trial counts, rejects duplicate trial indices or fatal records, and checks the per-message routing tags. It reports the recorded completion timers directly. The archived subset uses its own reconstruction workflow because its grid and retained interruption records differ. For a separately collected TCP diagnostic, pass `--mode tcp` and the corresponding input paths.

Outputs go to `analysis/regenerated/`: `summary.json`, `payments.json`, and four separate PDF/PNG/SVG figures. Each plot has four borders and ticks only on the bottom/left. The legends identify the schemes by name.

### Metric definitions

- **Payment completion time (primary metric):** the full recorded `elapsed_ms` timer for both schemes, including the implemented normal-path completion work. Maximum values can guide initiation-interval selection with margin, but do not bound failures or on-chain recovery.
- **Receipt-specific timing (ancillary):** AMHL's original `receiver_credit_ms` values are retained for inspection and are not used as the latency metric in the comparative figures.
- **Batch completion time:** sum of per-payment completion intervals, not pipeline throughput or batch wall-clock makespan.
- **Communication:** complete-protocol application bytes including forwarding and post-receipt messages. Transport framing is excluded; kB/MB are decimal units.

## 5. Ethereum gas experiments

From `benchmark/`:

```sh
npm run gas:unlink -- ../results/gas-unlink
npm run gas:amhl -- ../results/gas-amhl
```

These use an in-process local Ganache chain and local test accounts; no external wallet is needed. The EVM configuration is Shanghai, optimizer runs 200, `viaIR` enabled. Each scheme has ten single-channel lifecycle samples.

Open includes both funding and activation. Close includes the close request, settlement claim and payout. Total excludes deployment.

These historical harnesses measure the implemented settlement interfaces, not identical dispute semantics or a complete route. The separate composed experiment below exercises pending-payment close and recovery.

In particular, `ReceivingChannel.sol` is a receiving-only channel: it has no debits and its final version is zero. Its gas figures do not measure versioned bidirectional updates, multi-hop recovery, or the revised dispute interface. The separate component checks below do not replace these benchmark values.


### Composed pending-payment recovery and settlement

After building the native module, run from `benchmark/` with a fresh output directory:

```sh
npm run test:recovery -- ../results/recovery-check
```

`gas:recovery` is an alias for the same execution. The driver refuses to overwrite an existing transaction log. The archived run is in [evaluation/recovery_20261201/](evaluation/recovery_20261201/); its [summary](evaluation/recovery_20261201/summary.json), [receipts](evaluation/recovery_20261201/gas.jsonl) and [validation report](evaluation/recovery_20261201/validation.json) are checked offline by [verify_recovery.py](evaluation/recovery_20261201/verify_recovery.py).

[RecoverySettlementHarness.sol](benchmark/RecoverySettlementHarness.sol) verifies the native payer locks, public-edge locks, reverse-release signature suffixes, jointly signed final states, BN254 balance signatures and settlement openings on EVM. Its channels hold actual local test funds. Either endpoint can initiate closure while a payment remains pending; original claim cutoffs and the first close time remain fixed. Recovery, expiry, debit-version selection and payout are exercised within the same local execution. BP++ range proofs are checked by the native signing path off-chain.

The archived run passes seven scenarios and 171 explicit assertions, with 290 actual transaction receipts. Four primary cases cover user/relay close with recovery or timeout. Three additional cases cover late jointly signed final evidence and replacement of an older-version claim, a genuinely funded receipt followed by spending from the same blind balance, and upstream recovery after a downstream claim expires. The global cross-source edge-obligation reuse guard has been statically inspected but is not separately exercised by this run.

This is a serial, registered-payment adjudication adapter. Registration additionally authorizes and publishes the target channel and route obligations; it does not implement anonymous on-chain registration. The driver controls Ganache time and local message delivery. It does not measure Tor recovery latency, consensus finality, real ledger-inclusion bounds, workload anonymity or production readiness. The historical Tor records and receiving-only gas results are unchanged. Gas is reported separately for successful operations, rejected transactions and deployment; scenario totals are individual executions, not statistical means.

## 6. Scope of the revised timing protocol

The package executes the measured normal payment path. `schedule.cjs` and `timetable.cjs` provide optional phase scheduling, but the supplied drivers disable scheduling. Do not use those constants as the revised initiation-only protocol configuration.

The separate `lifecycle.cjs` adapter implements private per-round recipient consent, rejection before private-state access, status-watermark gating, origin-fixed recovery deadlines, and channel-local suspension across rounds around the native payment implementation. Its clock, status monitor and ledger are deterministic local adapters. These mechanisms have **not all been integrated and tested as a deployed protocol** with Tor and a live ledger. The measured drivers continue to exercise the existing normal path.

`analysis/check_timing.py` runs finite synthetic arithmetic/event checks of those model rules. It is not a cryptographic proof, exhaustive model checker, production validation, or a measured bound on network/ledger delay. The initiation interval need not exceed the recovery horizon. A channel with unresolved work cannot authorize conflicting new payments; a disputed channel proceeds to closure. Other eligible channels continue, while all original claim and close deadlines remain in force.

### Core component checks

After building the native module, run from `benchmark/`:

```sh
npm test
npm run test:lifecycle
npm run test:settlement
```

The latter two commands write `validation/lifecycle.json` and `validation/versioned-settlement.json` at the package root. The reports list assertions, source hashes and limitations; they contain no private keys or runtime identities. These are functional checks, not additional Tor or gas benchmarks.

- **Lifecycle and recovery:** `check-lifecycle.cjs` drives the actual native payment code with local message delivery and deterministic clock/ledger adapters. It checks admission gates, stale status, pending operations across rounds, independent channels, closing and original deadlines, and recovery using actual signed multi-hop release evidence. Authenticated identities and pre-agreed private consent are supplied by the harness. It does not implement anonymous consent negotiation, ledger consensus or the full close response/drain/payout windows, prove real delay bounds, or measure anonymity-set sizes.
- **Versioned settlement:** `VersionedSettlementHarness.sol` and `check-versioned-settlement.cjs` exercise a blinded balance through receipt, debit and further receipt, followed by either participant initiating close. The EVM verifies BN254 signatures, the nonzero final debit version and commitment opening. Debits require both participants' authorizations; BP++ range proofs are checked off-chain before signing. The harness assumes no pending payments at close, constructs credits locally, and retains the old six-slot close gating. It does not implement multi-hop release/Cash adjudication or the revised arbitrary-time closing rule. The original gas contract and its measurements are unchanged.

## Provenance and licenses

This package contains portable build/setup helpers, payment experiment drivers and analysis scripts for measured communication over Tor and TCP.

The experimental range-proof port derives from Distributed Lab's `bp-pp`, commit `aadc96c656778180d114a7ee4e35620ff002affa`. Its MIT license and upstream README are preserved alongside that source. Dependency licenses apply to the respective dependencies. No new blanket license is assigned to the original research code.

## Troubleshooting

- Cargo cannot read lockfile version 4: install Rust 1.85.0 with rustup.
- An unavailable Cargo mirror is configured globally: use a writable, separately configured `CARGO_HOME` with a working registry.
- npm cache permission errors: use `npm ci --cache ../.npm-cache --no-audit --no-fund`.
- Native load errors: rebuild for the current platform instead of copying a binary from another machine.
- TLS certificate errors: regenerate the local 30-day certificates.
- Port conflicts: stop the previous benchmark before starting another.
- Tor bootstrap/onion errors: check connectivity, bootstrap logs and service publication. Failed Tor runs are reported as errors.
