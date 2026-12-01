# Recorded Tor evaluation

This directory reproduces the figures from the existing live-Tor log collected on November 25, 2026. The figures aggregate the original observed `elapsed_ms` values for **full payment completion for both protocols**.

The separate [gas archive](gas/summary.json) contains the local-EVM logs for Table 2. Run `python3 gas/verify_gas.py` to check its ten channel lifecycles per scheme. These settlement measurements are independent of the Tor payment timings. The repository-level `python3 verify_artifact.py` checks both archives and their file hashes.

## Coverage

| Experiment | Observed configurations | Included successful payments |
| --- | --- | ---: |
| Path | 1, 3, 6, 10 intermediaries; 100 observations per protocol and configuration | 800 |
| Complete serial batch | 3 intermediaries; 20, 40, 60 payments; one batch per protocol and size | 240 |
| Partial batch, archived only | AMHL-ECDSA; 3 intermediaries; 55 completed payments from an intended batch of 80 | 55 excluded |

`raw/tor.jsonl` is the 3,431,877-byte published log (SHA-256 `231c67249dd1cb9a870c3d43a7d3c12e532f724b4a03c73059d6aa3a6c96b510`). One local absolute filesystem path in the fatal record's `error` field on line 813 is replaced with `/REDACTED_WORKSPACE/transport.cjs`. `redaction.json` records the original and published fingerprints and byte counts; the original log had 3,431,923 bytes. Comparison against the original confirmed that every other byte is unchanged, including all 1,095 payment records, the failure reason and timestamp, and the original free-text stop record.

All 1,137 records are retained: 1,095 successful trials, 32 warmups, six complete-batch summary records, and one each of configuration, fatal error, resumption configuration, and user-requested stop.

The partial batch is excluded in its entirety from figures and comparative aggregates. No complete comparison exists at 80, 100, or 120 payments. The recorded timeout occurred after 795 successful trials; the remaining path samples were recorded after resumption with fresh fixtures. Completion statistics describe successful recorded payments, and do not estimate a failure rate for all attempted payments.

## Metric and execution scope

- Path latency is the arithmetic mean of each configuration's 100 original `elapsed_ms` values, converted from milliseconds to seconds.
- Batch latency is the sum of the recorded `elapsed_ms` values for all payments in that complete serial batch. It excludes driver logging and postcondition-check overhead between payments. It is not wall-clock makespan or concurrent-payment throughput.
- The median and nearest-rank empirical p95 are descriptive statistics of the recorded completion times. The p95 is the observed value at one-based rank `ceil(0.95*n)`; percentile interpolation is not used.
- Communication uses original `bytes` values: path means and complete-batch sums. Units are decimal kB (1,000 bytes) and MB (1,000,000 bytes). These are encoded protocol-message bytes, excluding Tor/TLS wire overhead.
- The configuration records serial payments, pre-established streams, ordinary links over loopback TLS/TCP, anonymous links over live Tor, and exclusion of setup/key generation. Cold Tor stream establishment and geographically distributed ordinary links are outside this measurement.
- AMHL-ECDSA also records `receiver_credit_ms`; UnlinkPCN does not provide an equivalent receiver-credit field in this log. That asymmetric field is not used in these figures. The comparison concerns complete implemented cooperative payments, including AMHL's final upstream propagation.

The log configuration and the matching archived driver/transport source support the stated transport mode. Individual message records are not independent transport attestations. These experiments do not measure a real-workload anonymity-set size or production deployment reliability.

## Reproduce

Use Python 3 with Matplotlib available. All scripts resolve files relative to their own directory and can be invoked from any working directory:

```sh
python3 summarize.py
python3 draw.py
python3 verify_results.py --refresh-manifest
python3 verify_results.py
```

`summarize.py` writes `summary.json`, `payments.json`, `provenance.json`, and `measurement-statistics.tex`. `payments.json` indexes every successful trial by its original one-based log line, retaining all 55 excluded partial-batch payments with an explicit inclusion flag. `draw.py` writes four figures in `figures/`, each as PDF, PNG and SVG. The PDF figures retain the paper's 1.68-by-1.45-inch size and two-series style.

`verify_results.py` checks the published-log hash, redaction metadata and record counts, exact sample-index coverage, per-message byte and frame totals, reported statistics, the original complete-batch summaries, historical source fingerprints, figure presence, and every file listed in `MANIFEST.sha256`. Refresh the artifact manifest only after intentionally regenerating or editing the artifact. Matplotlib/font versions can affect rendered-file checksums without changing the verified measurements.

## Historical source and limitations

`source-manifest.json` is the unchanged historical source fingerprint file. All nine listed nonbinary files match the archived files in `source/` byte for byte. The `native.node` binary is not redistributed; its historical SHA-256 is retained in the manifest and provenance. Additional archived support files are included for context but were not individually listed in the historical manifest. `provenance.json` identifies those files explicitly. The source snapshot is historical; current revised protocol code has not been substituted for it. The unmanifested receiving-channel contract is stored as `ReceivingChannel.sol`, matching its archived driver import; its content is unchanged. The bundled Bulletproofs++ dependency includes its MIT license and upstream README.

The fingerprint-matched `run-final.cjs` selects `Transport('tor')`, and the matched transport worker connects through the Tor SOCKS path. The log preserves a resumption event, but a separately authenticated resumption-driver snapshot is not included. Reproducing the reported aggregates and figures requires only the retained raw log and the Python scripts, not the native binary, Tor credentials, or re-execution of the historical benchmark.

The historical source is evidence for the measured implementation, not a claim that every mechanism added in later protocol revisions was present in that run. `check_timing.py` and `timing-check-results.json` are retained as independent timing-model checks; they are not additional measured samples and do not enter the plots.
