#!/usr/bin/env python3
"""Run the static real-LN routing experiments used by the paper."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reproduce static routing-success CSVs")
    parser.add_argument("--mode", choices=["all", "full-shadow", "hidden"], default="all")
    parser.add_argument("--ln-topology-path", default=str(ROOT / "data" / "ln" / "ln_snapshot.csv"))
    parser.add_argument("--results-dir", default=str(ROOT / "results" / "csv"))
    return parser.parse_args()


def run(cmd: list[str]) -> int:
    print("running:", " ".join(cmd))
    return subprocess.run(cmd, cwd=ROOT).returncode


def main() -> int:
    args = parse_args()
    topology = Path(args.ln_topology_path)
    results_dir = Path(args.results_dir)
    print(f"topology: {topology}")
    print(f"results: {results_dir}")
    if not topology.exists():
        print(f"ERROR: missing topology CSV: {topology}", file=sys.stderr)
        print("Run scripts/prepare_ln_snapshot.py first.", file=sys.stderr)
        return 2

    commands: list[list[str]] = []
    if args.mode in {"all", "full-shadow"}:
        commands.append([
            sys.executable,
            str(ROOT / "src" / "run_ln_exact_k4_fullrange.py"),
            "--ln-topology-path",
            str(topology),
            "--included-payment-attempts",
            "300",
            "--seeds",
            "3",
            "--intermediary-min",
            "1",
            "--intermediary-max",
            "6",
            "--raw-path",
            str(results_dir / "ln_exact_routing_k4_fullrange.csv"),
            "--summary-path",
            str(results_dir / "ln_exact_routing_k4_fullrange_summary.csv"),
            "--report-path",
            str(ROOT / "docs" / "ln_exact_routing_k4_fullrange_report.md"),
        ])
    if args.mode in {"all", "hidden"}:
        commands.append([
            sys.executable,
            str(ROOT / "src" / "run_ln_hidden_visibility_minfee_small_test.py"),
            "--ln-topology-path",
            str(topology),
            "--config-ids",
            "final_hidden_minfee",
            "--included-payment-attempts",
            "300",
            "--seeds",
            "3",
            "--one-intermediary-local-baseline",
            "true",
            "--raw-csv-path",
            str(results_dir / "ln_hidden_visibility_final.csv"),
            "--summary-csv-path",
            str(results_dir / "ln_hidden_visibility_final_summary.csv"),
            "--report-path",
            str(ROOT / "docs" / "ln_hidden_visibility_final_report.md"),
        ])

    for cmd in commands:
        rc = run(cmd)
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
