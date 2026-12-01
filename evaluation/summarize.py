#!/usr/bin/env python3
"""Summarize original recorded live-Tor completion samples."""
from collections import Counter
from pathlib import Path
import hashlib
import json
import math
import statistics

HERE = Path(__file__).resolve().parent
PROTOCOLS = ("unlink-bp++", "amhl-ecdsa-sequential-ack")
LABELS = {PROTOCOLS[0]: "UnlinkPCN", PROTOCOLS[1]: "AMHL-ECDSA"}
KS = (1, 3, 6, 10)
NS = (20, 40, 60)
RAW_SHA256 = "231c67249dd1cb9a870c3d43a7d3c12e532f724b4a03c73059d6aa3a6c96b510"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_rows():
    raw = HERE / "raw" / "tor.jsonl"
    assert sha256(raw) == RAW_SHA256, "The archived log changed."
    return [(line, json.loads(text)) for line, text in enumerate(
        raw.read_text(encoding="utf-8").splitlines(), 1)]


def included(row):
    return row.get("type") == "trial" and (
        row["experiment"] == "path" and row["k"] in KS or
        row["experiment"] == "batch" and row["k"] == 3 and row["batch_n"] in NS)


def statistics_for(rows):
    times = [r["elapsed_ms"] for r in rows]
    sizes = [r["bytes"] for r in rows]
    ordered = sorted(times)
    return {
        "sample_count": len(rows),
        "mean_completion_ms": math.fsum(times) / len(times),
        "median_completion_ms": statistics.median(times),
        # Nearest-rank p95 selects an observed sample; no percentile interpolation.
        "p95_completion_ms": ordered[math.ceil(0.95 * len(times)) - 1],
        "min_completion_ms": min(times), "max_completion_ms": max(times),
        "total_completion_ms": math.fsum(times),
        "mean_bytes": math.fsum(sizes) / len(sizes), "total_bytes": sum(sizes),
    }


def build():
    numbered = read_rows()
    redaction = json.loads((HERE / "redaction.json").read_text())
    assert redaction["published_sha256"] == RAW_SHA256
    assert redaction["published_bytes"] == (HERE / "raw/tor.jsonl").stat().st_size
    rows = [r for _, r in numbered]
    trials = [r for r in rows if r["type"] == "trial"]
    assert len(trials) == 1095 and all(r["success"] is True for r in trials)
    path = []
    batch = []
    for k in KS:
        for protocol in PROTOCOLS:
            group = [r for r in trials if r["experiment"] == "path" and
                     r["k"] == k and r["protocol"] == protocol]
            assert sorted(r["index"] for r in group) == list(range(100))
            path.append({"protocol": protocol, "k": k, **statistics_for(group)})
    for n in NS:
        for protocol in PROTOCOLS:
            group = [r for r in trials if r["experiment"] == "batch" and
                     r["batch_n"] == n and r["protocol"] == protocol]
            assert all(r["k"] == 3 for r in group)
            assert sorted(r["index"] for r in group) == list(range(n))
            batch.append({"protocol": protocol, "k": 3, "n": n,
                          "batch_repetitions": 1, **statistics_for(group)})
    partial = [r for r in trials if not included(r)]
    assert len(partial) == 55
    assert all(r["protocol"] == PROTOCOLS[1] and r["experiment"] == "batch" and
               r["k"] == 3 and r["batch_n"] == 80 for r in partial)
    assert sorted(r["index"] for r in partial) == list(range(55))
    counts = dict(sorted(Counter(r["type"] for r in rows).items()))
    config = next(r for r in rows if r["type"] == "configuration")
    summary = {
        "dataset": "Recorded live-Tor serial-payment experiment, 2026-11-25",
        "metric": "elapsed_ms: full payment completion for both protocols",
        "batch_metric": "Sum of recorded elapsed_ms for all payments in a complete serial batch; not wall-clock makespan or concurrent throughput",
        "percentile_method": "nearest rank: sorted samples[ceil(0.95*n)-1]",
        "raw_sha256": RAW_SHA256, "raw_record_count": len(rows),
        "raw_record_types": counts, "raw_trial_count": len(trials),
        "included_sample_count": 1040, "path_sample_count": 800,
        "complete_batch_sample_count": 240, "archived_partial_sample_count": 55,
        "path": path, "batch": batch,
        "excluded_partial_batches": [{"protocol": PROTOCOLS[1], "k": 3,
            "planned_n": 80, "recorded_payments": 55,
            "reason": "Stopped before completion; retained in raw data and payments.json, excluded from all figures and aggregate comparisons."}],
        "unobserved_batch_sizes": [100, 120],
    }
    payments = []
    for line, row in numbered:
        if row["type"] != "trial":
            continue
        keep = included(row)
        payments.append({"raw_line": line, "experiment": row["experiment"],
            "protocol": row["protocol"], "k": row["k"],
            "batch_n": row.get("batch_n"), "index": row["index"],
            "elapsed_ms": row["elapsed_ms"], "bytes": row["bytes"],
            "frames": row["frames"], "time": row["time"],
            "included_in_figures": keep,
            "exclusion_reason": None if keep else "incomplete batch (55/80 AMHL-ECDSA payments)"})
    manifest = json.loads((HERE / "source-manifest.json").read_text())
    matches = []
    mismatches = []
    missing = []
    for name, expected in manifest.items():
        file = HERE / "source" / name
        if not file.is_file():
            missing.append(name)
        elif sha256(file) == expected:
            matches.append(name)
        else:
            mismatches.append(name)
    assert not mismatches and missing == ["native.node"]
    provenance = {
        "raw_file": "raw/tor.jsonl", "raw_sha256": RAW_SHA256,
        "raw_bytes": (HERE / "raw/tor.jsonl").stat().st_size,
        "raw_preservation": "The published log preserves every record. Only the local absolute path in the fatal error field on line 813 was replaced with /REDACTED_WORKSPACE/transport.cjs. All other bytes, including every payment record and the original stop record, were verified unchanged against the original log.",
        "raw_redaction_file": "redaction.json",
        "raw_redaction": redaction,
        "configuration": config, "record_counts": counts,
        "coverage": {"path_intermediaries": list(KS), "samples_per_path_cell": 100,
            "path_cells": 8, "path_samples": 800,
            "batch_intermediaries": 3, "complete_batch_sizes": list(NS),
            "batch_repetitions": 1, "complete_batch_samples": 240,
            "included_samples": 1040, "archived_partial_samples": 55},
        "metric_source": {"both_protocols": "trial.elapsed_ms",
            "communication": "trial.bytes (encoded protocol-message bytes, not Tor/TLS wire overhead)",
            "receiver_credit_ms": "Present only for AMHL-ECDSA; not used for the cross-protocol comparison.",
            "aggregation": "Path arithmetic means and complete-batch sums calculated directly from original observed timers and encoded message sizes."},
        "historical_source_manifest": "source-manifest.json",
        "historical_source_manifest_sha256": sha256(HERE / "source-manifest.json"),
        "manifest_matched_source_files": sorted(matches),
        "manifest_mismatched_source_files": mismatches,
        "manifest_files_not_bundled": missing,
        "unbundled_native_binary_sha256": manifest["native.node"],
        "unmanifested_support_files": sorted(str(p.relative_to(HERE / "source"))
            for p in (HERE / "source").rglob("*") if p.is_file() and
            str(p.relative_to(HERE / "source")) not in manifest),
        "source_scope": "The nine bundled files listed by the historical manifest match it byte for byte. Additional archived support files are retained but were not listed in that historical manifest. Current revised protocol code is not substituted for the historical snapshot.",
        "transport_evidence": "The log configuration declares live Tor for anonymous links and loopback TLS/TCP for ordinary links. The matching run-final.cjs selects Transport('tor'); the matching worker uses the Tor SOCKS path. Individual message records do not contain independent transport attestations.",
        "events": [{"raw_line": line, "type": row["type"], "time": row.get("time")}
                   for line, row in numbered if row["type"] in
                   ("fatal", "resume_configuration", "user_requested_stop")],
        "limitations": [
            "Serial payments on one host with pre-established streams; setup/key generation and cold Tor connection setup are outside the reported payment metric.",
            "Ordinary links are local TLS/TCP; this is not a geographically distributed PCN deployment or a representative production workload.",
            "One timeout was logged after 795 successful trials. The log retains the failure and a resumption with fresh fixtures; completion statistics describe recorded successful payments, not an independently estimated availability or failure rate.",
            "Only one complete batch per protocol and size is recorded for n=20,40,60. The partial AMHL n=80 batch is archived but excluded; no complete n=80,100,120 comparison is available.",
            "The original free-text stop record is preserved unchanged.",
            "The archived run-final.cjs matches the historical manifest; a separately authenticated source snapshot of the resumption driver is not included.",
            "The historical native binary is not redistributed; its manifest hash is retained. This analysis can be reproduced directly from the log without executing the historical benchmark.",
            "Timing-model checks in check_timing.py and timing-check-results.json are separate analytic checks, not additional measured samples.",
        ],
    }
    return summary, payments, provenance


def statistics_tex(summary):
    lines = ["% Generated from raw/tor.jsonl by summarize.py; all times in seconds.",
             "% p95 is the nearest-rank observed 95th-percentile completion time.",
             r"\begin{table}[t]", r"\centering", r"\small",
             r"\caption{Observed complete-payment times over live Tor (seconds; 100 samples per protocol and path length).}",
             r"\label{tab:tor-completion}",
             r"\begin{tabular}{@{}clrrrr@{}}", r"\toprule",
             r"$k$ & Protocol & $n$ & Mean & Median & p95 \\", r"\midrule"]
    for row in summary["path"]:
        lines.append(f"{row['k']} & {LABELS[row['protocol']]} & {row['sample_count']} & "
            f"{row['mean_completion_ms']/1000:.3f} & {row['median_completion_ms']/1000:.3f} & "
            f"{row['p95_completion_ms']/1000:.3f} " + r"\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table}"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    summary, payments, provenance = build()
    for name, data in (("summary.json", summary), ("payments.json", payments),
                       ("provenance.json", provenance)):
        (HERE / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    (HERE / "measurement-statistics.tex").write_text(statistics_tex(summary))
    print("Summarized 800 path + 240 complete-batch payments; archived 55 partial-batch payments.")
