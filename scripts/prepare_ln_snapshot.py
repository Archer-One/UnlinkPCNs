#!/usr/bin/env python3
"""Prepare the Lightning Network topology CSV used by the routing experiments."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC_SCRIPT = ROOT / "src" / "prepare_ln_snapshot.py"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Normalize the LN JSON snapshot to data/ln/ln_snapshot.csv")
    parser.add_argument(
        "--input",
        default=str(ROOT / "data" / "ln" / "lngraph_2021_11_25__15_02.json.zst"),
        help="Path to lngraph_2021_11_25__15_02.json.zst or decompressed JSON",
    )
    parser.add_argument(
        "--output",
        default=str(ROOT / "data" / "ln" / "ln_snapshot.csv"),
        help="Output CSV path with columns src,dst,capacity",
    )
    parser.add_argument("--multi-channel-policy", choices=["sum", "max"], default="sum")
    parser.add_argument("--default-capacity", type=float, default=None)
    parser.add_argument("--smoke-test", action="store_true", help="Run a short routing smoke test after conversion")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)
    print(f"input snapshot: {input_path}")
    print(f"output topology: {output_path}")
    if not input_path.exists():
        print(f"ERROR: missing input snapshot: {input_path}", file=sys.stderr)
        return 2
    cmd = [
        sys.executable,
        str(SRC_SCRIPT),
        "--input",
        str(input_path),
        "--output",
        str(output_path),
        "--multi-channel-policy",
        args.multi_channel_policy,
    ]
    if args.default_capacity is not None:
        cmd.extend(["--default-capacity", str(args.default_capacity)])
    if not args.smoke_test:
        cmd.append("--no-smoke-test")
    return subprocess.run(cmd, cwd=ROOT).returncode


if __name__ == "__main__":
    raise SystemExit(main())
