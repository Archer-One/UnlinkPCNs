#!/usr/bin/env python3
"""Path-pool exact-length LN routing-success experiment."""

from __future__ import annotations

import argparse
import csv
import math
import random
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean, median, stdev

from run_ln_routing_success import (
    SCHEMES,
    EdgeState,
    Topology,
    amount_parameters,
    capacity_plausible,
    directional_balance,
    load_topology,
    parse_bool,
    path_has_balance,
    prefix_has_balance,
    sample_amount,
    synthesize_balances,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Path-pool exact-length LN routing success")
    parser.add_argument("--ln-topology-path", default="data/ln/ln_snapshot.csv")
    parser.add_argument("--path-pool-size", type=int, default=10000)
    parser.add_argument("--accepted-payment-attempts", type=int, default=300)
    parser.add_argument("--intermediary-min", type=int, default=1)
    parser.add_argument("--intermediary-max", type=int, default=6)
    parser.add_argument("--k-paths", type=int, default=5)
    parser.add_argument("--split-mode", choices=["random", "skewed"], default="skewed")
    parser.add_argument("--amount-dist", choices=["uniform", "lognormal", "fixed"], default="uniform")
    parser.add_argument("--amount-min", type=float, default=None)
    parser.add_argument("--amount-max", type=float, default=None)
    parser.add_argument("--amount-fixed", type=float, default=None)
    parser.add_argument("--amount-min-ratio", type=float, default=0.005)
    parser.add_argument("--amount-max-ratio", type=float, default=0.02)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--seed-base", type=int, default=42)
    parser.add_argument("--no-balance-update", type=parse_bool, default=True)
    parser.add_argument("--multi-channel-policy", choices=["sum", "max"], default="sum")
    parser.add_argument("--default-capacity", type=float, default=None)
    parser.add_argument("--max-raw-samples-per-count", type=int, default=100000)
    parser.add_argument("--results-dir", default="results/csv")
    return parser.parse_args()


def random_exact_path(topology: Topology, rng: random.Random, hop_count: int) -> list[str] | None:
    path = [rng.choice(topology.nodes)]
    seen = {path[0]}
    for _ in range(hop_count):
        node = path[-1]
        neighbors = [nbr for nbr in topology.adjacency[node] if nbr not in seen]
        if not neighbors:
            return None
        total = sum(topology.adjacency[node][nbr] for nbr in neighbors)
        pick = rng.random() * total if total > 0 else 0.0
        acc = 0.0
        chosen = neighbors[-1]
        for nbr in neighbors:
            acc += topology.adjacency[node][nbr]
            if acc >= pick:
                chosen = nbr
                break
        path.append(chosen)
        seen.add(chosen)
    return path


def exact_path_between(
    topology: Topology,
    rng: random.Random,
    source: str,
    target: str,
    hop_count: int,
    distances: dict[str, int] | None = None,
) -> list[str] | None:
    if distances is None:
        distances = bounded_distances(topology, target, hop_count)
    if distances.get(source, hop_count + 1) > hop_count:
        return None
    path = [source]
    seen = {source}
    while len(path) - 1 < hop_count:
        node = path[-1]
        remaining = hop_count - (len(path) - 1)
        candidates = [
            nbr for nbr in topology.adjacency[node]
            if nbr not in seen
            and (nbr != target or remaining == 1)
            and distances.get(nbr, hop_count + 1) <= remaining - 1
        ]
        if not candidates:
            return None
        total = sum(topology.adjacency[node][nbr] for nbr in candidates)
        pick = rng.random() * total if total > 0 else 0.0
        acc = 0.0
        chosen = candidates[-1]
        for nbr in candidates:
            acc += topology.adjacency[node][nbr]
            if acc >= pick:
                chosen = nbr
                break
        path.append(chosen)
        seen.add(chosen)
    return path if path[-1] == target else None


def bounded_distances(topology: Topology, target: str, hop_count: int) -> dict[str, int]:
    distances = {target: 0}
    frontier = [target]
    for depth in range(hop_count):
        next_frontier = []
        for node in frontier:
            for nbr in topology.adjacency[node]:
                if nbr not in distances:
                    distances[nbr] = depth + 1
                    next_frontier.append(nbr)
        frontier = next_frontier
        if not frontier:
            break
    return distances


def generate_path_pool(
    topology: Topology,
    rng: random.Random,
    hop_count: int,
    pool_size: int,
    group_size: int,
) -> list[list[str]]:
    pool: list[list[str]] = []
    seen: set[tuple[str, ...]] = set()
    tries = 0
    max_tries = max(pool_size * 100, 1000)
    next_report = max(1, pool_size // 10)
    started = time.monotonic()
    print(f"  path pool: target={pool_size}, hop_count={hop_count}", flush=True)
    while len(pool) < pool_size and tries < max_tries:
        tries += 1
        anchor = random_exact_path(topology, rng, hop_count)
        if anchor is None:
            continue
        source, target = anchor[0], anchor[-1]
        distances = bounded_distances(topology, target, hop_count)
        endpoint_count = 0
        for candidate in [anchor]:
            key = tuple(candidate)
            if key not in seen:
                seen.add(key)
                pool.append(candidate)
                endpoint_count += 1
                if len(pool) == pool_size or len(pool) % next_report == 0:
                    print(f"  path pool progress: {len(pool)}/{pool_size} unique paths after {tries} endpoint tries", flush=True)
                if len(pool) >= pool_size:
                    break
        local_tries = 0
        while len(pool) < pool_size and local_tries < group_size * 20 and endpoint_count < group_size:
            local_tries += 1
            candidate = exact_path_between(topology, rng, source, target, hop_count, distances)
            if candidate is None:
                continue
            key = tuple(candidate)
            if key in seen:
                continue
            seen.add(key)
            pool.append(candidate)
            endpoint_count += 1
            if len(pool) == pool_size or len(pool) % next_report == 0:
                print(f"  path pool progress: {len(pool)}/{pool_size} unique paths after {tries} endpoint tries", flush=True)
    elapsed = time.monotonic() - started
    print(f"  path pool complete: {len(pool)}/{pool_size} unique paths, tries={tries}, runtime={elapsed:.2f}s", flush=True)
    if len(pool) < pool_size:
        raise RuntimeError(f"path pool generation stalled: {len(pool)}/{pool_size} for hop_count={hop_count}")
    return pool



def route_scheme(
    scheme: str,
    endpoint_pool: list[list[str]],
    hidden_candidates: list[list[str]],
    states: dict[tuple[str, str], EdgeState],
    amount: float,
    k_paths: int,
) -> tuple[bool, int]:
    if scheme == "FullVisibility":
        feasible = [path for path in endpoint_pool if path_has_balance(states, path, amount)]
        for path in sorted(feasible, key=lambda path: (-min_capacity_hint_for_states(states, path), tuple(path)))[:k_paths]:
            if path_has_balance(states, path, amount):
                return True, 0
        return False, 0
    if scheme == "HiddenVisibility":
        retries = 0
        for path in hidden_candidates:
            if not capacity_plausible(states, path, amount):
                continue
            if path_has_balance(states, path, amount):
                return True, retries
            retries += 1
        return False, retries
    if scheme == "ShadowPay":
        retries = 0
        prefix_feasible = [path for path in endpoint_pool if prefix_has_balance(states, path, amount)]
        for path in sorted(prefix_feasible, key=lambda path: (-min_capacity_hint_for_states(states, path), tuple(path)))[:k_paths]:
            if directional_balance(states, path[-2], path[-1]) + 1e-12 >= amount:
                return True, retries
            retries += 1
        return False, retries
    raise ValueError(f"unknown scheme: {scheme}")


def min_capacity_hint_for_states(states: dict[tuple[str, str], EdgeState], path: list[str]) -> float:
    return min(states[tuple(sorted((path[i], path[i + 1])))].capacity for i in range(len(path) - 1))


def candidate_paths_for_payment(
    topology: Topology,
    rng: random.Random,
    endpoint_paths: dict[tuple[str, str], list[list[str]]],
    endpoint_keys: list[tuple[str, str]],
    k_paths: int,
) -> list[list[str]]:
    source, target = rng.choice(endpoint_keys)
    paths = endpoint_paths[(source, target)]
    if len(paths) <= k_paths:
        selected = list(paths)
    else:
        selected = rng.sample(paths, k_paths)
    return sorted(selected, key=lambda path: (-min_capacity_hint(topology, path), tuple(path)))


def min_capacity_hint(topology: Topology, path: list[str]) -> float:
    return min(topology.adjacency[path[i]][path[i + 1]] for i in range(len(path) - 1))


def run_round(
    topology: Topology,
    args: argparse.Namespace,
    seed: int,
    round_no: int,
    intermediaries: int,
    pool: list[list[str]],
) -> list[dict]:
    rng = random.Random(seed + intermediaries * 1000003)
    states = synthesize_balances(topology, rng, args.split_mode)
    balance_update = not args.no_balance_update
    hop_count = intermediaries + 1
    endpoint_paths: dict[tuple[str, str], list[list[str]]] = defaultdict(list)
    for path in pool:
        endpoint_paths[(path[0], path[-1])].append(path)
    endpoint_keys = list(endpoint_paths)
    metrics = {scheme: {"successes": 0, "retries": []} for scheme in SCHEMES}
    accepted = 0
    raw_samples = 0
    discard_no_path_pool = 0
    discard_no_feasible_fullvisibility = 0
    started = time.monotonic()
    next_report = max(1, args.accepted_payment_attempts // 5)
    print(f"seed={seed} intermediary_count={intermediaries}: accepting {args.accepted_payment_attempts} payments", flush=True)
    while accepted < args.accepted_payment_attempts:
        raw_samples += 1
        if raw_samples > args.max_raw_samples_per_count:
            raise RuntimeError(
                f"too many raw samples for intermediary_count={intermediaries}, seed={seed}: "
                f"accepted={accepted}, discard_no_path_pool={discard_no_path_pool}, "
                f"discard_no_feasible_fullvisibility={discard_no_feasible_fullvisibility}"
            )
        if not endpoint_keys:
            discard_no_path_pool += 1
            continue
        source, target = rng.choice(endpoint_keys)
        endpoint_pool = endpoint_paths[(source, target)]
        hidden_candidates = sorted(endpoint_pool, key=lambda path: (-min_capacity_hint(topology, path), tuple(path)))[:args.k_paths]
        if not hidden_candidates:
            discard_no_path_pool += 1
            continue
        amount, _ = sample_amount(rng, args, topology.median_capacity)
        if not any(path_has_balance(states, path, amount) for path in endpoint_pool):
            discard_no_feasible_fullvisibility += 1
            continue
        accepted += 1
        for scheme in SCHEMES:
            success, retry = route_scheme(scheme, endpoint_pool, hidden_candidates, states, amount, args.k_paths)
            metrics[scheme]["retries"].append(retry)
            if success:
                metrics[scheme]["successes"] += 1
        if accepted % next_report == 0 or accepted == args.accepted_payment_attempts:
            print(
                f"seed={seed} intermediary_count={intermediaries}: "
                f"accepted={accepted}/{args.accepted_payment_attempts}, "
                f"discard_no_feasible_fullvisibility={discard_no_feasible_fullvisibility}, "
                f"discard_no_path_pool={discard_no_path_pool}",
                flush=True,
            )
        if balance_update:
            raise NotImplementedError("balance updates are intentionally disabled for this experiment")
    runtime = time.monotonic() - started
    print(f"seed={seed} intermediary_count={intermediaries}: runtime={runtime:.2f}s", flush=True)
    params = amount_parameters(args, topology.median_capacity)
    rows = []
    for scheme in SCHEMES:
        retries = metrics[scheme]["retries"]
        successes = metrics[scheme]["successes"]
        rows.append({
            "snapshot_name": topology.snapshot_name,
            "snapshot_timestamp": topology.snapshot_timestamp,
            "processed_nodes": topology.processed_nodes,
            "processed_channels": topology.processed_channels,
            "median_capacity": topology.median_capacity,
            "scheme": scheme,
            "intermediary_count": intermediaries,
            "hop_count": hop_count,
            "accepted_attempts": accepted,
            "successes": successes,
            "success_rate": successes / accepted if accepted else 0.0,
            "avg_retry": mean(retries) if retries else 0.0,
            "median_retry": median(retries) if retries else 0.0,
            "discard_no_feasible_fullvisibility": discard_no_feasible_fullvisibility,
            "discard_no_path_pool": discard_no_path_pool,
            "k_paths": args.k_paths,
            "path_pool_size": args.path_pool_size,
            "split_mode": args.split_mode,
            "amount_dist": args.amount_dist,
            "amount_min": params["amount_min"],
            "amount_max": params["amount_max"],
            "balance_update": str(balance_update).lower(),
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


def summary_rows(rows: list[dict]) -> list[dict]:
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        key = (
            row["scheme"], row["intermediary_count"], row["hop_count"], row["k_paths"],
            row["path_pool_size"], row["split_mode"], row["amount_dist"], row["amount_min"], row["amount_max"],
        )
        grouped[key].append(row)
    out = []
    for key, members in sorted(grouped.items(), key=lambda item: (item[0][0], int(item[0][1]))):
        values = lambda name: [float(row[name]) for row in members]
        def sd(name: str) -> float:
            vals = values(name)
            return float(stdev(vals)) if len(vals) > 1 else 0.0
        out.append({
            "scheme": key[0],
            "intermediary_count": key[1],
            "hop_count": key[2],
            "mean_success_rate": mean(values("success_rate")),
            "std_success_rate": sd("success_rate"),
            "mean_avg_retry": mean(values("avg_retry")),
            "std_avg_retry": sd("avg_retry"),
            "mean_discard_no_feasible_fullvisibility": mean(values("discard_no_feasible_fullvisibility")),
            "mean_discard_no_path_pool": mean(values("discard_no_path_pool")),
            "k_paths": key[3],
            "path_pool_size": key[4],
            "split_mode": key[5],
            "amount_dist": key[6],
            "amount_min": key[7],
            "amount_max": key[8],
        })
    return out


def validate(topology: Topology, args: argparse.Namespace, pools: dict[int, list[list[str]]], raw: list[dict]) -> list[str]:
    failures = []
    for intermediaries, pool in pools.items():
        hop_count = intermediaries + 1
        for path in pool:
            if len(path) - 1 != hop_count:
                failures.append(f"path with wrong hop count for intermediary_count={intermediaries}")
                break
            if len(path) != len(set(path)):
                failures.append(f"repeated node in path for intermediary_count={intermediaries}")
                break
            if any(path[i + 1] not in topology.adjacency[path[i]] for i in range(len(path) - 1)):
                failures.append(f"missing graph edge in path for intermediary_count={intermediaries}")
                break
    if args.default_capacity is not None:
        failures.append("default capacities were enabled")
    if any(float(row["avg_retry"]) > args.k_paths for row in raw if row["scheme"] == "HiddenVisibility"):
        failures.append("HiddenVisibility retry exceeds k_paths")
    schemes = {row["scheme"] for row in raw}
    if schemes != set(SCHEMES):
        failures.append(f"scheme coverage mismatch: {sorted(schemes)}")
    counts = {int(row["intermediary_count"]) for row in raw}
    expected = set(range(args.intermediary_min, args.intermediary_max + 1))
    if counts != expected:
        failures.append(f"intermediary coverage mismatch: {sorted(counts)}")
    full_rates = [float(row["success_rate"]) for row in raw if row["scheme"] == "FullVisibility"]
    if full_rates and min(full_rates) < 0.95:
        failures.append(f"FullVisibility minimum success below 0.95: {min(full_rates):.6f}")
    return failures


def print_report(topology: Topology, args: argparse.Namespace, raw: list[dict], summary: list[dict], failures: list[str]) -> None:
    print("Path-pool exact-length routing experiment complete")
    print(f"topology: {args.ln_topology_path}")
    print(f"processed nodes/channels: {topology.processed_nodes}/{topology.processed_channels}")
    print(f"median channel capacity: {topology.median_capacity:.6f}")
    print("directional balances: synthesized from real channel capacities")
    print(f"default capacities used: {args.default_capacity is not None}")
    print(f"path_pool_size: {args.path_pool_size}")
    print(f"accepted_payment_attempts: {args.accepted_payment_attempts}")
    print(f"k_paths: {args.k_paths}")
    print("success rate range by scheme:")
    for scheme in SCHEMES:
        rates = [float(row["success_rate"]) for row in raw if row["scheme"] == scheme]
        print(f"- {scheme}: {min(rates):.6f}..{max(rates):.6f}")
    hidden_retries = [float(row["avg_retry"]) for row in raw if row["scheme"] == "HiddenVisibility"]
    print(f"HiddenVisibility avg_retry range: {min(hidden_retries):.6f}..{max(hidden_retries):.6f}")
    print("summary rows:")
    for row in summary:
        print(row)
    print("validation:", "PASS" if not failures else "FAIL")
    for failure in failures:
        print(f"- {failure}")


def main() -> None:
    args = parse_args()
    args.amount_scale_min = args.amount_min_ratio
    args.amount_scale_max = args.amount_max_ratio
    if args.no_balance_update is not True:
        raise ValueError("This experiment supports only --no-balance-update true")
    topology = load_topology(Path(args.ln_topology_path), args.multi_channel_policy, args.default_capacity)
    pools: dict[int, list[list[str]]] = {}
    raw: list[dict] = []
    for intermediaries in range(args.intermediary_min, args.intermediary_max + 1):
        hop_count = intermediaries + 1
        k_started = time.monotonic()
        print(f"intermediary_count={intermediaries} hop_count={hop_count}", flush=True)
        pool_rng = random.Random(args.seed_base + intermediaries * 991)
        pools[intermediaries] = generate_path_pool(
            topology,
            pool_rng,
            hop_count,
            args.path_pool_size,
            max(args.k_paths * 4, args.k_paths),
        )
        for round_no in range(1, args.seeds + 1):
            seed = args.seed_base + round_no - 1
            raw.extend(run_round(topology, args, seed, round_no, intermediaries, pools[intermediaries]))
        print(f"intermediary_count={intermediaries}: total runtime={time.monotonic() - k_started:.2f}s", flush=True)
    summary = summary_rows(raw)
    results_dir = Path(args.results_dir)
    raw_path = results_dir / "ln_path_pool_exact_routing_success.csv"
    summary_path = results_dir / "ln_path_pool_exact_routing_success_summary.csv"
    raw_fields = [
        "snapshot_name", "snapshot_timestamp", "processed_nodes", "processed_channels", "median_capacity",
        "scheme", "intermediary_count", "hop_count", "accepted_attempts", "successes", "success_rate",
        "avg_retry", "median_retry", "discard_no_feasible_fullvisibility", "discard_no_path_pool",
        "k_paths", "path_pool_size", "split_mode", "amount_dist", "amount_min", "amount_max",
        "balance_update", "round", "seed",
    ]
    summary_fields = [
        "scheme", "intermediary_count", "hop_count", "mean_success_rate", "std_success_rate",
        "mean_avg_retry", "std_avg_retry", "mean_discard_no_feasible_fullvisibility",
        "mean_discard_no_path_pool", "k_paths", "path_pool_size", "split_mode",
        "amount_dist", "amount_min", "amount_max",
    ]
    write_csv(raw_path, raw, raw_fields)
    write_csv(summary_path, summary, summary_fields)
    failures = validate(topology, args, pools, raw)
    if not raw_path.exists() or not summary_path.exists():
        failures.append("one or more output CSV files are missing")
    print(f"raw CSV: {raw_path}")
    print(f"summary CSV: {summary_path}")
    print_report(topology, args, raw, summary, failures)


if __name__ == "__main__":
    main()
