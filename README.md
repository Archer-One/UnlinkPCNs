# UnlinkPCN: prototype and experiment package

This package contains the UnlinkPCN prototype, an AMHL-ECDSA (Fig. 5) baseline, local Ethereum gas experiments, Rust native cryptographic operations, and Matplotlib plotting scripts.

**New payment experiments use real Tor delivery by default.** Messages marked anonymous by the protocol go through Tor SOCKS to v3 onion services; public messages use direct TLS/TCP. Payment timers include actual computation and message delivery. The drivers do not substitute calibrated Tor delays, and a Tor failure does not fall back to TCP.

Historical measurements and their calibration-based analysis are retained separately under `historical/`. They reproduce the current manuscript's figures and are not presented as new live Tor measurements.

## Directory layout

| Path | Purpose |
| --- | --- |
| `benchmark/` | Executable payment protocols, transport workers, drivers and Solidity contracts |
| `benchmark/native/` | Rust N-API code and experimental BN254 range-proof adaptation |
| `analysis/` | Analysis and plotting of **new directly measured** Tor/TCP payments |
| `historical/` | Archived TCP traces, gas receipts, Tor calibration and historical reproduction scripts |
| `historical/figures/` | Four plots reproduced from the archived data |
| `VALIDATION.md` | Checks actually performed for this release |
| `MANIFEST.sha256` | Integrity hashes of distributed source/data files |

Generated private TLS keys, Tor onion identities, dependencies and platform-specific binaries are excluded from the source archive. Build the library and generate local identities on the machine used for experiments.

## Requirements

- Node.js 22 or later (validated with 24.14.0).
- Rust 1.85.0 through rustup; a platform compiler/linker.
- Python 3.10 or later; OpenSSL on PATH.
- Tor installed separately and able to connect to the Tor network.
- Matplotlib for plots; `requirements.txt` pins the version used here.

The historical hardware was an Apple M1 Pro with 10 CPU cores and 32 GiB RAM, running macOS. The native build helper supports macOS and Linux, but this package has only been checked on macOS. Windows needs adaptation.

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

The output is `tor.jsonl`, with configuration, warm-up and trial records, and `status.json` with progress. Each message records both the protocol's `anonymous` flag and its actual `transport` (`tor` or `tcp`). The main-mode rule is `anonymous => tor`, otherwise `tcp`. No historical calibration enters the measured timers.

All payments are serial, use pre-established streams, and exclude two warm-ups per fixture. Fixture/key generation and connection establishment are outside the payment timer. Timetable waiting is disabled. This is a single-host logical-node experiment whose anonymous messages actually traverse Tor, not a distributed multi-host deployment.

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

The summarizer requires complete trial counts, rejects duplicate trial indices or fatal records, and checks the per-message routing tags. It reports the measured timers directly and never loads a calibration file. For a separately collected TCP diagnostic, pass `--mode tcp` and the corresponding input paths.

Outputs go to `analysis/regenerated/`: `summary.json`, `payments.json`, and four separate PDF/PNG/SVG figures. Each plot has four borders and ticks only on the bottom/left. The AMHL legend uses [23], the citation number in the current manuscript. No live result summary is prefilled with historical estimates.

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

Open includes both funding and activation. Close includes the close request, settlement claim and payout. Total excludes deployment. Historical means are:

| Scheme | Open | Close | Total |
| --- | ---: | ---: | ---: |
| UnlinkPCN | 305517.6 | 623425.7 | 928943.3 |
| AMHL-ECDSA | 168664.6 | 154261.0 | 322925.6 |

These harnesses measure the implemented settlement interfaces, not identical dispute semantics or a complete route. They do not measure the manuscript's newly specified initiation/close-admission checks.

## 6. Reproduce the historical manuscript figures

This workflow requires neither Node.js nor Tor:

```sh
python historical/recompute_receipt.py
python historical/summarize_auxiliary.py
python historical/check_timing.py
python historical/verify_results.py
python historical/draw.py
```

The scripts use 1,200 selected path records and 840 batch records, leaving archived inputs unchanged. The batch source also contains an older path sweep, which is filtered out. Output goes to `historical/regenerated/`.

Historical efficiency figures are estimates: TCP receipt time minus the measured anonymous TCP deliveries plus independent Tor mean deliveries. Calibration has 200 observations per transport/category. Sizes 1,190, 1,400 and 1,820 bytes use interpolation; 2,240 bytes uses extrapolation from 1,610 and 2,030 bytes. Derived rows are explicitly marked with zero measured samples. These estimates do not measure Tor tail latency.

Expected historical UnlinkPCN means range from 1.831948 to 2.242964 seconds, versus 3.225749 to 14.029867 seconds for AMHL-ECDSA. Across 1,020 UnlinkPCN trials, the TCP maximum is 615.609042 ms and the maximum mean-calibrated Tor estimate is 2278.649870 ms. New live results must not be expected to equal these values.

The optional `npm run calibrate -- ../results/calibration` command measures message delivery over TCP and Tor when Tor is running. It is retained for historical methodology studies; its output is not used by the new payment-analysis pipeline.

## 7. Scope of the revised timing protocol

The package executes the measured normal payment path. `schedule.cjs` and `timetable.cjs` retain historical phase scheduling, but the supplied drivers disable scheduling. Do not use those historical constants as the revised initiation-only protocol configuration.

Private per-round recipient consent, uniform rejection of unauthorized/out-of-window requests, authoritative channel-status watermarks, origin-fixed recovery deadlines, and mandatory completion/expiry before the next round are specified in the revised manuscript. They have **not all been integrated and tested as a deployed protocol** in this prototype. Using real Tor does not close that separate implementation gap.

`historical/check_timing.py` runs finite synthetic arithmetic/event checks of those model rules. It is not a cryptographic proof, exhaustive model checker, production validation, or a measured bound on network/ledger delay. A deployment's initiation interval must satisfy the recovery horizon (`E > W`), not merely exceed a sample maximum.

## Provenance and licenses

Archived measurements date from November 25–26, 2026; receipt-time analysis reflects the November 29 revision. This package adds portable build/setup helpers and defaults new experiments to direct Tor measurements.

The experimental range-proof port derives from Distributed Lab's `bp-pp`, commit `aadc96c656778180d114a7ee4e35620ff002affa`. Its MIT license and upstream README are preserved alongside that source. Dependency licenses apply to the respective dependencies. No new blanket license is assigned to the original research code.

## Troubleshooting

- Cargo cannot read lockfile version 4: install Rust 1.85.0 with rustup.
- An unavailable Cargo mirror is configured globally: use a writable, separately configured `CARGO_HOME` with a working registry.
- npm cache permission errors: use `npm ci --cache ../.npm-cache --no-audit --no-fund`.
- Native load errors: rebuild for the current platform instead of copying a binary from another machine.
- TLS certificate errors: regenerate the local 30-day certificates.
- Port conflicts: stop the previous benchmark before starting another.
- Tor bootstrap/onion errors: check connectivity, bootstrap logs and service publication. Failed Tor runs remain failures; the code does not replace their time with an estimate.
