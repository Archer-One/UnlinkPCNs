#!/usr/bin/env python3
"""K4 full-range exact-length LN routing validation on the real LN topology."""

from __future__ import annotations

import argparse
import csv
import random
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, stdev

from run_ln_path_pool_exact_routing_success import bounded_distances, exact_path_between, random_exact_path
from run_ln_routing_success import (
    SCHEMES,
    EdgeState,
    Topology,
    amount_parameters,
    directional_balance,
    load_topology,
    parse_bool,
    path_has_balance,
    prefix_has_balance,
    sample_amount,
    synthesize_balances,
)


CONFIG_ID = "K4"
AMOUNT_MIN_RATIO = 0.05
AMOUNT_MAX_RATIO = 0.15
MAX_HIDDEN_ATTEMPTS = 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="K4 exact-length LN routing full-range validation")
    parser.add_argument("--ln-topology-path", default="data/ln/ln_snapshot.csv")
    parser.add_argument("--included-payment-attempts", type=int, default=300)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--seed-base", type=int, default=42)
    parser.add_argument("--intermediary-min", type=int, default=1)
    parser.add_argument("--intermediary-max", type=int, default=6)
    parser.add_argument("--k-paths", type=int, default=5)
    parser.add_argument("--split-mode", choices=["skewed"], default="skewed")
    parser.add_argument("--amount-dist", choices=["uniform"], default="uniform")
    parser.add_argument("--no-balance-update", type=parse_bool, default=True)
    parser.add_argument("--multi-channel-policy", choices=["sum", "max"], default="sum")
    parser.add_argument("--default-capacity", type=float, default=None)
    parser.add_argument("--candidate-local-tries", type=int, default=200)
    parser.add_argument("--max-raw-samples-per-count", type=int, default=250000)
    parser.add_argument("--raw-path", default="results/csv/ln_exact_routing_k4_fullrange.csv")
    parser.add_argument("--summary-path", default="results/csv/ln_exact_routing_k4_fullrange_summary.csv")
    parser.add_argument("--report-path", default="results/ln_exact_routing_k4_fullrange_report.md")
    return parser.parse_args()


def min_capacity_hint(topology: Topology, path: list[str]) -> float:
    return min(topology.adjacency[path[i]][path[i + 1]] for i in range(len(path) - 1))


def candidate_path_pool(
    topology: Topology,
    rng: random.Random,
    hop_count: int,
    k_paths: int,
    local_tries: int,
) -> list[list[str]]:
    anchor = random_exact_path(topology, rng, hop_count)
    if anchor is None:
        return []
    source, target = anchor[0], anchor[-1]
    distances = bounded_distances(topology, target, hop_count)
    paths = [anchor]
    seen = {tuple(anchor)}
    tries = 0
    while len(paths) < k_paths and tries < local_tries:
        tries += 1
        candidate = exact_path_between(topology, rng, source, target, hop_count, distances)
        if candidate is None:
            continue
        key = tuple(candidate)
        if key in seen:
            continue
        seen.add(key)
        paths.append(candidate)
    return sorted(paths, key=lambda path: (-min_capacity_hint(topology, path), tuple(path)))[:k_paths]


def route_scheme(
    scheme: str,
    paths: list[list[str]],
    states: dict[tuple[str, str], EdgeState],
    amount: float,
) -> tuple[bool, int]:
    if scheme == "FullVisibility":
        return any(path_has_balance(states, path, amount) for path in paths), 0
    if scheme == "HiddenVisibility":
        retries = 0
        for path in paths[:MAX_HIDDEN_ATTEMPTS]:
            if path_has_balance(states, path, amount):
                return True, retries
            retries += 1
        return False, retries
    if scheme == "ShadowPay":
        retries = 0
        for path in paths:
            if not prefix_has_balance(states, path, amount):
                continue
            final_ok = directional_balance(states, path[-2], path[-1]) + 1e-12 >= amount
            if final_ok:
                return True, retries
            retries += 1
        return False, retries
    raise ValueError(f"unknown scheme: {scheme}")


def amount_args(base: argparse.Namespace) -> argparse.Namespace:
    return argparse.Namespace(
        amount_dist=base.amount_dist,
        amount_min=None,
        amount_max=None,
        amount_fixed=None,
        amount_scale_min=AMOUNT_MIN_RATIO,
        amount_scale_max=AMOUNT_MAX_RATIO,
    )


def run_seed_count(
    topology: Topology,
    args: argparse.Namespace,
    seed: int,
    round_no: int,
    intermediaries: int,
) -> list[dict]:
    rng = random.Random(seed + intermediaries * 1_000_003)
    states = synthesize_balances(topology, rng, args.split_mode)
    amount_namespace = amount_args(args)
    params = amount_parameters(amount_namespace, topology.median_capacity)
    hop_count = intermediaries + 1
    metrics = {scheme: {"successes": 0, "retries": []} for scheme in SCHEMES}
    included = 0
    raw_samples = 0
    discard_no_exact_path = 0
    discard_no_feasible_fullvisibility = 0
    next_report = max(1, args.included_payment_attempts // 3)
    started = time.monotonic()
    print(
        f"round={round_no} seed={seed} intermediary_count={intermediaries} hop_count={hop_count}: "
        f"target_included={args.included_payment_attempts}",
        flush=True,
    )
    while included < args.included_payment_attempts:
        raw_samples += 1
        if raw_samples > args.max_raw_samples_per_count:
            raise RuntimeError(
                f"too many raw samples for intermediary_count={intermediaries}, seed={seed}: "
                f"included={included}, no_exact_path={discard_no_exact_path}, "
                f"no_feasible_fullvisibility={discard_no_feasible_fullvisibility}"
            )
        paths = candidate_path_pool(topology, rng, hop_count, args.k_paths, args.candidate_local_tries)
        if not paths:
            discard_no_exact_path += 1
            continue
        amount, _ = sample_amount(rng, amount_namespace, topology.median_capacity)
        if not any(path_has_balance(states, path, amount) for path in paths):
            discard_no_feasible_fullvisibility += 1
            continue
        included += 1
        for scheme in SCHEMES:
            success, retry = route_scheme(scheme, paths, states, amount)
            metrics[scheme]["retries"].append(retry)
            if success:
                metrics[scheme]["successes"] += 1
        if included % next_report == 0 or included == args.included_payment_attempts:
            print(
                f"round={round_no} seed={seed} intermediary_count={intermediaries}: "
                f"included={included}/{args.included_payment_attempts}, "
                f"discard_no_exact_path={discard_no_exact_path}, "
                f"discard_no_feasible_fullvisibility={discard_no_feasible_fullvisibility}",
                flush=True,
            )
    runtime = time.monotonic() - started
    print(f"round={round_no} seed={seed} intermediary_count={intermediaries}: runtime={runtime:.2f}s", flush=True)
    rows = []
    for scheme in SCHEMES:
        retries = metrics[scheme]["retries"]
        successes = metrics[scheme]["successes"]
        rows.append({
            "config_id": CONFIG_ID,
            "snapshot_name": topology.snapshot_name,
            "snapshot_timestamp": topology.snapshot_timestamp,
            "processed_nodes": topology.processed_nodes,
            "processed_channels": topology.processed_channels,
            "median_capacity": topology.median_capacity,
            "split_mode": args.split_mode,
            "amount_dist": args.amount_dist,
            "amount_min_ratio": AMOUNT_MIN_RATIO,
            "amount_max_ratio": AMOUNT_MAX_RATIO,
            "amount_min": params["amount_min"],
            "amount_max": params["amount_max"],
            "max_hidden_attempts": MAX_HIDDEN_ATTEMPTS,
            "scheme": scheme,
            "intermediary_count": intermediaries,
            "hop_count": hop_count,
            "included_payment_attempts": included,
            "successes": successes,
            "success_rate": successes / included if included else 0.0,
            "avg_retry": mean(retries) if retries else 0.0,
            "median_retry": median(retries) if retries else 0.0,
            "discard_no_exact_path": discard_no_exact_path,
            "discard_no_feasible_fullvisibility": discard_no_feasible_fullvisibility,
            "k_paths": args.k_paths,
            "balance_update": str(not args.no_balance_update).lower(),
            "round": round_no,
            "seed": seed,
            "runtime_seconds": runtime,
        })
    return rows


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows([{field: row[field] for field in fields} for row in rows])


def summary_rows(raw: list[dict], seeds: int) -> list[dict]:
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for row in raw:
        grouped[(
            row["config_id"],
            row["split_mode"],
            row["amount_dist"],
            row["amount_min_ratio"],
            row["amount_max_ratio"],
            row["max_hidden_attempts"],
            row["scheme"],
            row["intermediary_count"],
            row["hop_count"],
            row["k_paths"],
            row["included_payment_attempts"],
        )].append(row)
    out = []
    for key, members in sorted(grouped.items(), key=lambda item: (int(item[0][7]), item[0][6])):
        values = lambda name: [float(row[name]) for row in members]
        def sd(name: str) -> float:
            vals = values(name)
            return float(stdev(vals)) if len(vals) > 1 else 0.0
        unique_runtime: dict[tuple[int, int], float] = {}
        for row in members:
            unique_runtime[(int(row["round"]), int(row["seed"]))] = float(row["runtime_seconds"])
        out.append({
            "config_id": key[0],
            "split_mode": key[1],
            "amount_dist": key[2],
            "amount_min_ratio": key[3],
            "amount_max_ratio": key[4],
            "max_hidden_attempts": key[5],
            "scheme": key[6],
            "intermediary_count": key[7],
            "hop_count": key[8],
            "mean_success_rate": mean(values("success_rate")),
            "std_success_rate": sd("success_rate"),
            "mean_avg_retry": mean(values("avg_retry")),
            "std_avg_retry": sd("avg_retry"),
            "mean_discard_no_exact_path": mean(values("discard_no_exact_path")),
            "mean_discard_no_feasible_fullvisibility": mean(values("discard_no_feasible_fullvisibility")),
            "mean_runtime_seconds": mean(unique_runtime.values()),
            "total_runtime_seconds": sum(unique_runtime.values()),
            "k_paths": key[9],
            "included_payment_attempts": key[10],
            "seeds": seeds,
        })
    return out


def rate(summary: list[dict], scheme: str, intermediaries: int, column: str = "mean_success_rate") -> float:
    for row in summary:
        if row["scheme"] == scheme and int(row["intermediary_count"]) == intermediaries:
            return float(row[column])
    raise KeyError((scheme, intermediaries, column))


def scheme_range(summary: list[dict], scheme: str, column: str = "mean_success_rate") -> tuple[float, float]:
    values = [float(row[column]) for row in summary if row["scheme"] == scheme]
    return min(values), max(values)


def hidden_decrease_label(summary: list[dict]) -> str:
    hidden = [rate(summary, "HiddenVisibility", i) for i in sorted({int(row["intermediary_count"]) for row in summary})]
    monotone = all(hidden[i] <= hidden[i - 1] + 1e-12 for i in range(1, len(hidden)))
    net_drop = hidden[0] - hidden[-1]
    direction = "monotone non-increasing" if monotone else "not monotone"
    return f"{direction}; net change from intermediary_count 1 to 6 is {net_drop:.6f}"


def write_report(path: Path, topology: Topology, args: argparse.Namespace, raw: list[dict], summary: list[dict]) -> None:
    counts = sorted({int(row["intermediary_count"]) for row in summary})
    unique_runtimes: dict[tuple[int, int], float] = {}
    for row in raw:
        unique_runtimes[(int(row["round"]), int(row["intermediary_count"]), int(row["seed"]))] = float(row["runtime_seconds"])
    total_runtime = sum(unique_runtimes.values())
    lines = [
        "# LN Exact Routing K4 Full-Range Report",
        "",
        "This is a real-LN external-validity validation, not the main large-scale controlled experiment.",
        "",
        f"topology={args.ln_topology_path}",
        f"processed_nodes={topology.processed_nodes}, processed_channels={topology.processed_channels}",
        f"intermediary_count={args.intermediary_min}..{args.intermediary_max}",
        f"included_payment_attempts={args.included_payment_attempts}, seeds={args.seeds}",
        f"split_mode={args.split_mode}, amount_min_ratio={AMOUNT_MIN_RATIO}, amount_max_ratio={AMOUNT_MAX_RATIO}",
        f"max_hidden_attempts={MAX_HIDDEN_ATTEMPTS}, k_paths={args.k_paths}, no_balance_update={str(args.no_balance_update).lower()}",
        f"default_capacity_enabled={args.default_capacity is not None}",
        f"total_runtime_seconds={total_runtime:.2f}",
        "",
        "## Success Rate Ranges",
    ]
    for scheme in SCHEMES:
        lo, hi = scheme_range(summary, scheme)
        lines.append(f"- {scheme}: {lo:.6f}..{hi:.6f}")
    lines.extend([
        "",
        "## Trend Check",
        f"- HiddenVisibility decrease: {hidden_decrease_label(summary)}",
    ])
    full_shadow_gaps = [rate(summary, "FullVisibility", i) - rate(summary, "ShadowPay", i) for i in counts]
    shadow_hidden_gaps = [rate(summary, "ShadowPay", i) - rate(summary, "HiddenVisibility", i) for i in counts]
    lines.extend([
        f"- FullVisibility - ShadowPay gap range: {min(full_shadow_gaps):.6f}..{max(full_shadow_gaps):.6f}",
        f"- ShadowPay - HiddenVisibility gap range: {min(shadow_hidden_gaps):.6f}..{max(shadow_hidden_gaps):.6f}",
        f"- ShadowPay remains close to FullVisibility: {max(abs(v) for v in full_shadow_gaps) <= 0.05}",
        "",
        "## By Intermediary Count",
    ])
    for intermediaries in counts:
        discard_exact = rate(summary, "FullVisibility", intermediaries, "mean_discard_no_exact_path")
        discard_feasible = rate(summary, "FullVisibility", intermediaries, "mean_discard_no_feasible_fullvisibility")
        runtime = rate(summary, "FullVisibility", intermediaries, "total_runtime_seconds")
        lines.extend([
            f"### intermediary_count={intermediaries}",
            f"- FullVisibility mean_success_rate: {rate(summary, 'FullVisibility', intermediaries):.6f}",
            f"- ShadowPay mean_success_rate: {rate(summary, 'ShadowPay', intermediaries):.6f}",
            f"- HiddenVisibility mean_success_rate: {rate(summary, 'HiddenVisibility', intermediaries):.6f}",
            f"- ShadowPay - HiddenVisibility gap: {rate(summary, 'ShadowPay', intermediaries) - rate(summary, 'HiddenVisibility', intermediaries):.6f}",
            f"- FullVisibility - ShadowPay gap: {rate(summary, 'FullVisibility', intermediaries) - rate(summary, 'ShadowPay', intermediaries):.6f}",
            f"- HiddenVisibility mean_avg_retry: {rate(summary, 'HiddenVisibility', intermediaries, 'mean_avg_retry'):.6f}",
            f"- mean_discard_no_exact_path: {discard_exact:.3f}",
            f"- mean_discard_no_feasible_fullvisibility: {discard_feasible:.3f}",
            f"- runtime_seconds: {runtime:.2f}",
            "",
        ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    args = parse_args()
    if args.included_payment_attempts != 300:
        raise ValueError("This K4 validation is fixed to included_payment_attempts=300")
    if args.seeds != 3:
        raise ValueError("This K4 validation is fixed to seeds=3")
    if args.no_balance_update is not True:
        raise ValueError("This K4 validation supports only --no-balance-update true")
    if args.default_capacity is not None:
        raise ValueError("Do not use default capacities for this validation")
    topology = load_topology(Path(args.ln_topology_path), args.multi_channel_policy, args.default_capacity)
    raw: list[dict] = []
    total_started = time.monotonic()
    for round_no in range(1, args.seeds + 1):
        seed = args.seed_base + round_no - 1
        for intermediaries in range(args.intermediary_min, args.intermediary_max + 1):
            raw.extend(run_seed_count(topology, args, seed, round_no, intermediaries))
    summary = summary_rows(raw, args.seeds)
    raw_fields = [
        "config_id", "snapshot_name", "snapshot_timestamp", "processed_nodes", "processed_channels",
        "median_capacity", "split_mode", "amount_dist", "amount_min_ratio", "amount_max_ratio",
        "amount_min", "amount_max", "max_hidden_attempts", "scheme", "intermediary_count",
        "hop_count", "included_payment_attempts", "successes", "success_rate", "avg_retry",
        "median_retry", "discard_no_exact_path", "discard_no_feasible_fullvisibility", "k_paths",
        "balance_update", "round", "seed", "runtime_seconds",
    ]
    summary_fields = [
        "config_id", "split_mode", "amount_dist", "amount_min_ratio", "amount_max_ratio",
        "max_hidden_attempts", "scheme", "intermediary_count", "hop_count", "mean_success_rate",
        "std_success_rate", "mean_avg_retry", "std_avg_retry", "mean_discard_no_exact_path",
        "mean_discard_no_feasible_fullvisibility", "mean_runtime_seconds", "total_runtime_seconds",
        "k_paths", "included_payment_attempts", "seeds",
    ]
    raw_path = Path(args.raw_path)
    summary_path = Path(args.summary_path)
    report_path = Path(args.report_path)
    write_csv(raw_path, raw, raw_fields)
    write_csv(summary_path, summary, summary_fields)
    write_report(report_path, topology, args, raw, summary)
    elapsed = time.monotonic() - total_started
    print(f"raw CSV: {raw_path}")
    print(f"summary CSV: {summary_path}")
    print(f"report: {report_path}")
    print(f"wall_runtime_seconds={elapsed:.2f}")
    for scheme in SCHEMES:
        lo, hi = scheme_range(summary, scheme)
        print(f"{scheme} success range: {lo:.6f}..{hi:.6f}")
    print(f"HiddenVisibility decrease: {hidden_decrease_label(summary)}")


if __name__ == "__main__":
    main()
