#!/usr/bin/env python3
"""Run implementation-overhead benchmarks for gas, communication, and computation CSVs."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
JAVA_DIR = ROOT / "java"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reproduce implementation-overhead CSVs")
    parser.add_argument("--mode", choices=["all", "gas", "communication", "computation"], default="all")
    parser.add_argument("--results-dir", default=str(ROOT / "results" / "csv"))
    parser.add_argument("--ganache-url", default="http://127.0.0.1:7545")
    parser.add_argument("--accounts-file", default=str(ROOT / "java" / "paper" / "users.txt"))
    parser.add_argument("--contract-bin", default=str(ROOT / "build" / "contracts" / "ShadowPayChannels.bin"))
    parser.add_argument("--payments", type=int, default=200)
    parser.add_argument("--offchain-rounds", type=int, default=5)
    parser.add_argument("--gas-rounds", type=int, default=3)
    parser.add_argument("--intermediary-fee", type=int, default=1)
    parser.add_argument("--warmup-payments", type=int, default=50)
    parser.add_argument("--min-intermediaries", type=int, default=1)
    parser.add_argument("--max-intermediaries", type=int, default=6)
    parser.add_argument(
        "--schemes",
        default="",
        help="Comma-separated scheme list to benchmark, e.g. UnlinkPCN. ShadowPay is accepted as an alias.",
    )
    parser.add_argument(
        "--java-library-path",
        default="",
        help="Directory containing libbn_jni.so/bn_jni.dll when not bundled in the Maven project.",
    )
    return parser.parse_args()


def require_file(path: Path, message: str) -> bool:
    if path.exists():
        return True
    print(f"ERROR: missing {message}: {path}", file=sys.stderr)
    return False


def run(cmd: list[str], cwd: Path = ROOT) -> int:
    print("running:", " ".join(cmd))
    return subprocess.run(cmd, cwd=cwd).returncode


def build_classpath() -> Path | None:
    rc = run([
        "mvn",
        "-q",
        "-DskipTests",
        "package",
        "dependency:build-classpath",
        "-Dmdep.outputFile=target/classpath.txt",
    ], cwd=JAVA_DIR)
    if rc != 0:
        return None
    return JAVA_DIR / "target" / "classpath.txt"


def main() -> int:
    args = parse_args()
    results_dir = Path(args.results_dir)
    print(f"mode: {args.mode}")
    print(f"results: {results_dir}")

    classpath_file = build_classpath()
    if classpath_file is None or not classpath_file.exists():
        print("ERROR: Maven build/classpath generation failed.", file=sys.stderr)
        return 2
    deps = classpath_file.read_text(encoding="utf-8").strip()
    classpath = f"{JAVA_DIR / 'target' / 'classes'}:{deps}" if deps else str(JAVA_DIR / "target" / "classes")

    java_cmd = [
        "java",
        f"-Dshadowpay.payments={args.payments}",
        f"-Dshadowpay.offchainRounds={args.offchain_rounds}",
        f"-Dshadowpay.gasRounds={args.gas_rounds}",
        f"-Dshadowpay.intermediaryFee={args.intermediary_fee}",
        f"-Dshadowpay.warmupPayments={args.warmup_payments}",
        f"-Dshadowpay.minIntermediaries={args.min_intermediaries}",
        f"-Dshadowpay.maxIntermediaries={args.max_intermediaries}",
        f"-Dshadowpay.ganacheUrl={args.ganache_url}",
        f"-Dshadowpay.accountsFile={args.accounts_file}",
    ]
    if args.schemes:
        java_cmd.append(f"-Dshadowpay.schemes={args.schemes}")
    if args.java_library_path:
        java_cmd.append(f"-Djava.library.path={args.java_library_path}")
    if args.mode in {"communication", "computation"}:
        java_cmd.append("-Dshadowpay.skipGas=true")
    if args.mode == "communication":
        java_cmd.append("-Dshadowpay.skipComputation=true")
    if args.mode == "computation":
        java_cmd.append("-Dshadowpay.skipCommunication=true")
    if args.mode == "gas":
        if not require_file(Path(args.contract_bin), "compiled Solidity bytecode"):
            print("Compile contracts/ShadowPayChannels.sol with solc 0.8.20 and pass --contract-bin.", file=sys.stderr)
            return 2
        if not require_file(Path(args.accounts_file), "Ganache accounts file"):
            print("Provide local test-chain accounts in the same ADDRESS / PRIVATE KEY text format used by the benchmark.", file=sys.stderr)
            return 2
        java_cmd.append("-Dshadowpay.skipOffchain=true")

    java_cmd.extend([
        "-cp",
        classpath,
        "shadowpay.ImplementationByIntermediariesBenchmark",
        str(results_dir),
    ])
    if args.mode in {"all", "gas"}:
        java_cmd.append(str(args.contract_bin))

    return run(java_cmd)


if __name__ == "__main__":
    raise SystemExit(main())
