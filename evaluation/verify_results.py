#!/usr/bin/env python3
"""Verify raw coverage, published aggregates, source hashes and artifact checksums."""
from collections import Counter
from pathlib import Path
import argparse
import hashlib
import json
import math
import statistics

HERE = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--refresh-manifest", action="store_true",
                    help="refresh artifact checksums after an intentional regeneration")
args = parser.parse_args()
raw = HERE / "raw/tor.jsonl"
digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
assert digest(raw) == "231c67249dd1cb9a870c3d43a7d3c12e532f724b4a03c73059d6aa3a6c96b510"
rows = [json.loads(s) for s in raw.read_text().splitlines()]
redaction = json.loads((HERE / "redaction.json").read_text())
assert redaction["original_sha256"] == "55296f0564e64f0c08f81623c35b064d7fa7fa78be8826638f949fd99cc9b9f4"
assert redaction["published_sha256"] == digest(raw)
assert redaction["original_bytes"] == 3431923
assert redaction["published_bytes"] == raw.stat().st_size == 3431877
assert redaction["edits"] == [{"line_1based": 813, "record_type": "fatal", "json_field": "error",
    "placeholder": "/REDACTED_WORKSPACE/transport.cjs", "changed_content": "local absolute filesystem path only"}]
assert rows[812]["type"] == "fatal"
assert rows[812]["error"].count("/REDACTED_WORKSPACE/transport.cjs") == 1
assert redaction["validation_against_original"] == {
    "other_lines_byte_identical": True, "line_813_other_bytes_identical": True,
    "successful_trial_records_byte_identical": 1095, "payment_values_and_times_unchanged": True,
    "failure_reason_and_timestamp_unchanged": True, "historical_stop_record_unchanged": True}
assert len(rows) == 1137
assert Counter(r["type"] for r in rows) == {
    "trial": 1095, "warmup": 32, "batch": 6, "configuration": 1,
    "fatal": 1, "resume_configuration": 1, "user_requested_stop": 1}
summary = json.loads((HERE / "summary.json").read_text())
payments = json.loads((HERE / "payments.json").read_text())
provenance = json.loads((HERE / "provenance.json").read_text())
assert provenance["raw_sha256"] == digest(raw) == summary["raw_sha256"]
assert provenance["raw_redaction_file"] == "redaction.json" and provenance["raw_redaction"] == redaction
assert len(payments) == 1095 and sum(p["included_in_figures"] for p in payments) == 1040
groups = {}
for p in payments:
    r = rows[p["raw_line"] - 1]
    assert r["type"] == "trial" and r["success"] is True
    for field in ["protocol", "experiment", "k", "index", "elapsed_ms", "bytes", "frames", "time"]:
        assert p[field] == r[field], field
    assert p["batch_n"] == r.get("batch_n")
    assert math.isfinite(r["elapsed_ms"]) and r["elapsed_ms"] > 0
    assert r["bytes"] == sum(m["bytes"] for m in r["messages"])
    assert r["frames"] == len(r["messages"])
    key = (r["experiment"], r["protocol"], r["k"], r.get("batch_n"))
    groups.setdefault(key, []).append(r)
    expected_inclusion = r["experiment"] == "path" or r.get("batch_n") in [20, 40, 60]
    assert p["included_in_figures"] == expected_inclusion
assert len(groups) == 15
assert {r["k"] for r in summary["path"]} == {1, 3, 6, 10}
assert {r["n"] for r in summary["batch"]} == {20, 40, 60}
assert len(summary["path"]) == 8 and len(summary["batch"]) == 6
checked = 0
for experiment in ["path", "batch"]:
    for cell in summary[experiment]:
        n = cell.get("n")
        group = groups[(experiment, cell["protocol"], cell["k"], n)]
        expected_count = 100 if experiment == "path" else n
        assert sorted(r["index"] for r in group) == list(range(expected_count))
        assert cell["sample_count"] == expected_count
        times = [r["elapsed_ms"] for r in group]
        values = {
            "mean_completion_ms": math.fsum(times) / len(times),
            "median_completion_ms": statistics.median(times),
            "p95_completion_ms": sorted(times)[math.ceil(.95 * len(times)) - 1],
            "min_completion_ms": min(times), "max_completion_ms": max(times),
            "total_completion_ms": math.fsum(times),
            "mean_bytes": math.fsum(r["bytes"] for r in group) / len(group),
            "total_bytes": sum(r["bytes"] for r in group),
        }
        for field, expected in values.items():
            assert math.isclose(cell[field], expected, rel_tol=1e-12, abs_tol=1e-8), field
        checked += len(group)
        if experiment == "batch":
            logged = [r for r in rows if r["type"] == "batch" and
                      r["protocol"] == cell["protocol"] and r["n"] == n]
            assert len(logged) == 1 and cell["batch_repetitions"] == 1
            assert math.isclose(cell["total_completion_ms"], logged[0]["total_payment_ms"], rel_tol=1e-12)
            assert cell["total_bytes"] == logged[0]["total_bytes"]
assert checked == 1040
partial = groups[("batch", "amhl-ecdsa-sequential-ack", 3, 80)]
assert len(partial) == 55 and sorted(r["index"] for r in partial) == list(range(55))
assert len([p for p in payments if not p["included_in_figures"]]) == 55
source_manifest = json.loads((HERE / "source-manifest.json").read_text())
assert provenance["historical_source_manifest_sha256"] == digest(HERE / "source-manifest.json")
for name, expected in source_manifest.items():
    if name == "native.node":
        assert provenance["unbundled_native_binary_sha256"] == expected
    else:
        assert digest(HERE / "source" / name) == expected, name
for name in ["efficiency-path", "efficiency-batch", "communication-path", "communication-batch"]:
    for ext in ["pdf", "png", "svg"]:
        assert (HERE / "figures" / (name + "-compact." + ext)).stat().st_size > 500
files = sorted(p for p in HERE.rglob("*") if p.is_file() and
               p.name not in ["MANIFEST.sha256", ".DS_Store"] and "__pycache__" not in p.parts)
expected_manifest = "".join(digest(p) + "  " + p.relative_to(HERE).as_posix() + "\n" for p in files)
manifest = HERE / "MANIFEST.sha256"
if args.refresh_manifest:
    manifest.write_text(expected_manifest)
assert manifest.read_text() == expected_manifest, "Artifact manifest differs; intentionally regenerate with --refresh-manifest."
print(json.dumps({"passed": True, "raw_records": len(rows), "raw_trials": len(payments),
                  "included_path_payments": 800, "included_batch_payments": 240,
                  "archived_partial_payments": 55, "matched_historical_source_files": 9,
                  "redacted_records": 1, "payment_records_redacted": 0,
                  "artifact_files_verified": len(files)}))
