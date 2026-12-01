#!/usr/bin/env python3
"""Read-only, standard-library verification of the published local artifact."""
from collections import defaultdict
from pathlib import Path, PurePosixPath
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parent
SCOPE = (
    "Checks published-file consistency and reproduces calculations from the retained "
    "records. It is not independent authentication of network execution or Tor routing."
)
PROTOCOLS = ("unlink-bp++", "amhl-ecdsa-sequential-ack")
KS = (1, 3, 6, 10)
NS = (20, 40, 60)
REGENERATED = ("summary.json", "payments.json", "provenance.json", "measurement-statistics.tex")


class VerificationError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise VerificationError(message)


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def verify_manifest(root):
    """Validate only explicitly listed files; do not scan unrelated/generated files."""
    root = root.resolve()
    manifest = root / "MANIFEST.sha256"
    require(not manifest.is_symlink(), "Root manifest must not be a symbolic link.")
    lines = manifest.read_text(encoding="utf-8").splitlines()
    require(bool(lines), "Root manifest is empty.")
    entries = {}
    for number, line in enumerate(lines, 1):
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        require(match is not None, "Malformed root manifest line %d." % number)
        expected, name = match.groups()
        parts = name.split("/")
        require(
            not PurePosixPath(name).is_absolute()
            and not any(part in ("", ".", "..") for part in parts)
            and "\\" not in name and ":" not in name
            and not any(ord(char) < 32 or ord(char) == 127 for char in name),
            "Invalid relative manifest path at line %d: %r" % (number, name),
        )
        require(name != "MANIFEST.sha256", "Root manifest must not list itself.")
        require(name not in entries, "Duplicate root manifest path: " + name)
        path = root.joinpath(*parts)
        cursor = root
        for part in parts:
            cursor = cursor / part
            require(not cursor.is_symlink(), "Symbolic links are not allowed in manifest paths: " + name)
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(root)
        except (OSError, ValueError) as error:
            raise VerificationError("Manifest path is missing or escapes the artifact: " + name) from error
        require(resolved.is_file(), "Manifest entry is not a regular file: " + name)
        require(sha256(resolved) == expected, "SHA-256 mismatch: " + name)
        entries[name] = resolved
    return entries


def run_python(script, cwd):
    # Fresh isolated interpreter: Python optimization or import-path settings in
    # the caller's environment cannot disable the archived verifier's assertions.
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(script)], cwd=str(cwd),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True,
        timeout=120, check=False,
    )
    require(result.returncode == 0,
            "%s failed (exit %d): %s" % (
                script.name, result.returncode,
                (result.stderr.strip() or result.stdout.strip())[-3000:]))
    return result.stdout


def load_json(path):
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def run_json_verifier(script, cwd):
    output = run_python(script, cwd)
    try:
        result = json.loads(output)
    except (TypeError, ValueError) as error:
        raise VerificationError(script.name + " did not return one valid JSON result.") from error
    require(isinstance(result, dict) and result.get("passed") is True,
            script.name + " did not report success.")
    return result


def verify_figure_metrics(evaluation, summary):
    """Check the two timing and two communication series against actual trials."""
    groups = defaultdict(list)
    with (evaluation / "raw/tor.jsonl").open(encoding="utf-8") as stream:
        for text in stream:
            row = json.loads(text)
            if row.get("type") == "trial":
                groups[(row["experiment"], row["protocol"], row["k"], row.get("batch_n"))].append(row)
    expected_path = {(p, k) for p in PROTOCOLS for k in KS}
    expected_batch = {(p, 3, n) for p in PROTOCOLS for n in NS}
    require(len(summary["path"]) == 8 and len(summary["batch"]) == 6,
            "Expected eight path cells and six complete-batch cells.")
    require({(r["protocol"], r["k"]) for r in summary["path"]} == expected_path,
            "Path cells have missing, duplicate, or unexpected configurations.")
    require({(r["protocol"], r["k"], r["n"]) for r in summary["batch"]} == expected_batch,
            "Batch cells have missing, duplicate, or unexpected configurations.")
    for experiment in ("path", "batch"):
        for cell in summary[experiment]:
            n = cell.get("n")
            records = groups[(experiment, cell["protocol"], cell["k"], n)]
            expected_count = 100 if experiment == "path" else n
            require(len(records) == cell["sample_count"] == expected_count,
                    "Unexpected sample count in a figure cell.")
            require(sorted(r["index"] for r in records) == list(range(expected_count)),
                    "Figure cell contains missing or repeated sample indices.")
            require(all(r.get("success") is True for r in records),
                    "Figure cell contains an unsuccessful trial.")
            times = [r["elapsed_ms"] for r in records]
            require(all(isinstance(t, (int, float)) and not isinstance(t, bool)
                        and math.isfinite(t) and t > 0 for t in times),
                    "Invalid completion timer in a figure cell.")
            expected = {
                "mean_completion_ms": math.fsum(times) / expected_count,
                "total_completion_ms": math.fsum(times),
                "mean_bytes": math.fsum(r["bytes"] for r in records) / expected_count,
                "total_bytes": sum(r["bytes"] for r in records),
            }
            for key, value in expected.items():
                require(math.isclose(cell[key], value, rel_tol=1e-12, abs_tol=1e-8),
                        "Figure metric differs from recorded trials: " + key)
    return [
        {"figure": "efficiency-path-compact", "cells": 8,
         "metric": "mean_completion_ms", "display_unit": "seconds", "divisor": 1000},
        {"figure": "efficiency-batch-compact", "cells": 6,
         "metric": "total_completion_ms", "display_unit": "seconds", "divisor": 1000},
        {"figure": "communication-path-compact", "cells": 8,
         "metric": "mean_bytes", "display_unit": "kB", "divisor": 1000},
        {"figure": "communication-batch-compact", "cells": 6,
         "metric": "total_bytes", "display_unit": "MB", "divisor": 1000000},
    ]


def verify_regeneration(entries, evaluation):
    # Copy only verified manifest entries. Unlisted files, generated files and
    # external symlinks cannot enter the temporary calculation snapshot.
    with tempfile.TemporaryDirectory(prefix="unlinkpcn-artifact-verification-") as temporary:
        temporary_evaluation = Path(temporary) / "evaluation"
        for name, source in entries.items():
            if not name.startswith("evaluation/"):
                continue
            destination = Path(temporary).joinpath(*name.split("/"))
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(str(source), str(destination))
        require((temporary_evaluation / "summarize.py").is_file(),
                "evaluation/summarize.py is absent from the root manifest.")
        for name in REGENERATED:
            require("evaluation/" + name in entries,
                    "Generated result is absent from the root manifest: " + name)
            # Force actual creation of each output, rather than accepting a
            # copied result that a broken or changed summarizer left untouched.
            (temporary_evaluation / name).unlink()
        run_python(temporary_evaluation / "summarize.py", temporary_evaluation)
        for name in REGENERATED:
            generated = temporary_evaluation / name
            require(generated.is_file(), "Summarizer did not regenerate: " + name)
            require(generated.read_bytes() == (evaluation / name).read_bytes(),
                    "Regenerated result differs byte for byte: " + name)
    return list(REGENERATED)


def main():
    require(len(sys.argv) == 1, "This read-only verifier accepts no arguments.")
    entries = verify_manifest(ROOT)
    evaluation = ROOT / "evaluation"
    require("evaluation/verify_results.py" in entries,
            "evaluation/verify_results.py is absent from the root manifest.")
    nested = run_json_verifier(evaluation / "verify_results.py", evaluation)
    require("evaluation/gas/verify_gas.py" in entries,
            "Required evaluation/gas/verify_gas.py is absent from the root manifest.")
    gas = run_json_verifier(evaluation / "gas/verify_gas.py", evaluation / "gas")
    recovery_path = "evaluation/recovery_20261201/verify_recovery.py"
    require(recovery_path in entries, "Required composed-recovery verifier is absent from the root manifest.")
    recovery = run_json_verifier(ROOT / recovery_path, ROOT)
    summary = load_json(evaluation / "summary.json")
    provenance = load_json(evaluation / "provenance.json")
    figures = verify_figure_metrics(evaluation, summary)
    regenerated = verify_regeneration(entries, evaluation)
    raw_hash = sha256(evaluation / "raw/tor.jsonl")
    require(raw_hash == summary["raw_sha256"] == provenance["raw_sha256"],
            "Raw-log fingerprint differs between published records.")
    require(provenance["manifest_mismatched_source_files"] == [],
            "Historical source manifest has mismatches.")
    source_matches = provenance["manifest_matched_source_files"]
    require(len(source_matches) == nested["matched_historical_source_files"] == 9,
            "Unexpected historical source match count.")
    return {
        "passed": True,
        "verification_scope": SCOPE,
        "root_manifest_files_verified": len(entries),
        "evaluation_verification": nested,
        "gas_verification": gas,
        "composed_recovery_verification": recovery,
        "coverage": provenance["coverage"],
        "raw_sha256": raw_hash,
        "historical_source_matches": source_matches,
        "regenerated_outputs_identical": regenerated,
        "figure_metric_cells_verified": figures,
        "figure_file_check": "Published PDF, PNG and SVG bytes are checked by the manifests; rendering is not regenerated.",
        "execution": "Offline standard-library checks; published records are unchanged; calculation outputs are regenerated only in a temporary directory.",
    }


if __name__ == "__main__":
    try:
        print(json.dumps(main(), indent=2, ensure_ascii=False))
    except (VerificationError, OSError, ValueError, KeyError, TypeError,
            subprocess.SubprocessError) as error:
        print(json.dumps({"passed": False, "verification_scope": SCOPE,
                          "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
