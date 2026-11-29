# UnlinkPCN: prototype and experiment package

This package contains the UnlinkPCN prototype, an AMHL-ECDSA (Fig. 5) baseline, local Ethereum gas experiments, Rust native cryptographic operations, and Matplotlib plotting scripts.

**Payment experiments use Tor for anonymous communication by default.** Messages marked anonymous by the protocol go through Tor SOCKS to v3 onion services; public messages use direct TLS/TCP. Payment timers include actual computation and message delivery. Tor delivery failures are reported as errors.

## Anonymous reviewer access

The published anonymous code artifact is available at [UnlinkPCNs-9FAF](https://anonymous.4open.science/r/UnlinkPCNs-9FAF/README.md).

The benchmark's Tor mode measures computation and actual network delivery during each payment. `analysis/summarize_live.py` aggregates the recorded timers; it does not estimate Tor latency by adding a calibration term to TCP timings. Direct-TCP diagnostics are a separate optional mode. This source release provides the drivers and analysis workflow; the full path/batch raw datasets are not bundled in the repository. See `VALIDATION.md` for the measurements retained with this release.

## Directory layout

| Path | Purpose |
| --- | --- |
| `benchmark/` | Executable payment protocols, transport workers, drivers and Solidity contracts |
| `benchmark/native/` | Rust N-API code and experimental BN254 range-proof adaptation |
| `analysis/` | Analysis and plotting of **new directly measured** Tor/TCP payments |
| `VALIDATION.md` | Checks actually performed for this release |
| `MANIFEST.sha256` | Integrity hashes of distributed source/data files |

Generated private TLS keys, Tor onion identities, dependencies and platform-specific binaries are excluded from the source archive. Build the library and generate local identities on the machine used for experiments.

## Requirements

- Node.js 22 or later (validated with 24.14.0).
- Rust 1.85.0 through rustup; a platform compiler/linker.
- Python 3.10 or later; OpenSSL on PATH.
- Tor installed separately and able to connect to the Tor network.
- Matplotlib for plots; `requirements.txt` pins the version used here.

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

The smoke driver runs one payment per scheme (two intermediaries by default). Full drivers use:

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

## 4. Analyze and plot new live results

From the package root, with the Python environment active:

```sh
python analysis/summarize_live.py --path results/path/tor.jsonl --batch results/batch/tor.jsonl
python analysis/draw.py
```

The summarizer requires complete trial counts, rejects duplicate trial indices or fatal records, and checks the per-message routing tags. It reports the measured timers directly. For a separately collected TCP diagnostic, pass `--mode tcp` and the corresponding input paths.

Outputs go to `analysis/regenerated/`: `summary.json`, `payments.json`, and four separate PDF/PNG/SVG figures. Each plot has four borders and ticks only on the bottom/left. The AMHL legend uses [23], the citation number in the current manuscript.

### Metric definitions

- **Receipt latency:** initiation to verified recipient credit. UnlinkPCN uses `elapsed_ms`; AMHL uses `receiver_credit_ms`, excluding later upstream release work.
- **Complete-payment latency:** the full `elapsed_ms` timer, including the implemented normal-path completion work. Maximum values can guide initiation-interval selection with margin, but do not bound failures or on-chain recovery.
- **Batch latency:** sum of per-payment receipt intervals, not pipeline throughput or batch wall-clock makespan.
- **Communication:** complete-protocol application bytes including forwarding and post-receipt messages. Transport framing is excluded; kB/MB are decimal units.

## 5. Ethereum gas experiments

From `benchmark/`:

```sh
npm run gas:unlink -- ../results/gas-unlink
npm run gas:amhl -- ../results/gas-amhl
```

These use an in-process local Ganache chain and local test accounts; no external wallet is needed. The EVM configuration is Shanghai, optimizer runs 200, `viaIR` enabled. Each scheme has ten single-channel lifecycle samples.

Open includes both funding and activation. Close includes the close request, settlement claim and payout. Total excludes deployment.

These harnesses measure the implemented settlement interfaces, not identical dispute semantics or a complete route. They do not measure the manuscript's newly specified initiation/close-admission checks.

In particular, `ReceivingChannel.sol` is a receiving-only channel: it has no debits and its final version is zero. Its gas figures do not measure versioned bidirectional updates, multi-hop recovery, or the revised dispute interface. The separate component checks below do not replace these benchmark values.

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
