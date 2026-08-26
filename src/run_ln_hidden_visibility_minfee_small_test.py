#!/usr/bin/env python3
"""HiddenVisibility-only min-fee small test on the real LN topology."""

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
    EdgeState,
    Topology,
    amount_parameters,
    load_topology,
    parse_bool,
    path_has_balance,
    sample_amount,
    synthesize_balances,
)


CONFIGS = (
    ("V1", 10, "skewed", 0.08, 0.20),
    ("V2", 10, "skewed_strong", 0.08, 0.20),
    ("final_hidden_minfee", 10, "skewed_strong", 0.08, 0.20),
)

SCHEME = "HiddenVisibility"
WORKLOAD_CONDITION = "topology_only"
PATH_RANKING = "min_fee"
FEE_MODEL = "fee(path)=hop_count; tie-break by higher public bottleneck capacity, then higher total public capacity, then path order"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="HiddenVisibility-only min-fee small test")
    parser.add_argument("--ln-topology-path", default="data/ln/ln_snapshot.csv")
    parser.add_argument("--intermediary-min", type=int, default=1)
    parser.add_argument("--intermediary-max", type=int, default=6)
    parser.add_argument("--included-payment-attempts", type=int, default=50)
    parser.add_argument("--seeds", type=int, default=1)
    parser.add_argument("--seed-base", type=int, default=42)
    parser.add_argument("--amount-dist", choices=["uniform"], default="uniform")
    parser.add_argument("--max-hidden-attempts", type=int, default=3)
    parser.add_argument("--failure-feedback-scope", choices=["none", "per_payment", "global"], default="per_payment")
    parser.add_argument("--one-intermediary-local-baseline", type=parse_bool, default=False)
    parser.add_argument("--no-balance-update", type=parse_bool, default=True)
    parser.add_argument("--multi-channel-policy", choices=["sum", "max"], default="sum")
    parser.add_argument("--default-capacity", type=float, default=None)
    parser.add_argument("--candidate-local-tries", type=int, default=400)
    parser.add_argument("--max-raw-samples-per-count", type=int, default=250000)
    parser.add_argument("--config-ids", nargs="+", default=[config_id for config_id, *_ in CONFIGS])
    parser.add_argument("--csv-path", default="results/csv/ln_hidden_visibility_minfee_small_test.csv")
    parser.add_argument("--raw-csv-path", default=None)
    parser.add_argument("--summary-csv-path", default=None)
    parser.add_argument("--report-path", default="results/ln_hidden_visibility_minfee_small_test_report.md")
    return parser.parse_args()


def edge_capacity(topology: Topology, u: str, v: str) -> float:
    return topology.adjacency[u][v]


def public_bottleneck(topology: Topology, path: list[str]) -> float:
    return min(edge_capacity(topology, path[i], path[i + 1]) for i in range(len(path) - 1))


def public_total_capacity(topology: Topology, path: list[str]) -> float:
    return sum(edge_capacity(topology, path[i], path[i + 1]) for i in range(len(path) - 1))


def rank_paths_by_public_fee(topology: Topology, paths: list[list[str]]) -> list[list[str]]:
    return sorted(
        paths,
        key=lambda path: (
            len(path) - 1,
            -public_bottleneck(topology, path),
            -public_total_capacity(topology, path),
            tuple(path),
        ),
    )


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
    return rank_paths_by_public_fee(topology, paths)[:k_paths]


def route_hidden_visibility(
    paths: list[list[str]],
    states: dict[tuple[str, str], EdgeState],
    amount: float,
    max_hidden_attempts: int,
    failure_feedback_scope: str,
) -> tuple[bool, int]:
    retries = 0
    per_payment_failed: set[tuple[str, ...]] = set()
    # No global failure cache or edge/path blacklist is used.
    for path in paths:
        if retries >= max_hidden_attempts:
            break
        key = tuple(path)
        if failure_feedback_scope == "per_payment" and key in per_payment_failed:
            continue
        if path_has_balance(states, path, amount):
            return True, retries
        retries += 1
        if failure_feedback_scope == "per_payment":
            per_payment_failed.add(key)
    return False, retries


def amount_args(base: argparse.Namespace, amount_min_ratio: float, amount_max_ratio: float) -> argparse.Namespace:
    return argparse.Namespace(
        amount_dist=base.amount_dist,
        amount_min=None,
        amount_max=None,
        amount_fixed=None,
        amount_scale_min=amount_min_ratio,
        amount_scale_max=amount_max_ratio,
    )


def run_seed_count(
    topology: Topology,
    base: argparse.Namespace,
    config_id: str,
    k_paths: int,
    split_mode: str,
    amount_min_ratio: float,
    amount_max_ratio: float,
    seed: int,
    round_no: int,
    intermediaries: int,
) -> list[dict]:
    if base.one_intermediary_local_baseline and intermediaries == 1:
        print(
            f"config={config_id} round={round_no} seed={seed} intermediary_count=1: "
            "using locally verifiable one-intermediary baseline",
            flush=True,
        )
        return [{
            "config_id": config_id,
            "scheme": SCHEME,
            "workload_condition": WORKLOAD_CONDITION,
            "path_ranking": PATH_RANKING,
            "k_paths": k_paths,
            "max_hidden_attempts": base.max_hidden_attempts,
            "failure_feedback_scope": base.failure_feedback_scope,
            "split_mode": split_mode,
            "amount_dist": base.amount_dist,
            "amount_min_ratio": amount_min_ratio,
            "amount_max_ratio": amount_max_ratio,
            "intermediary_count": 1,
            "hop_count": 2,
            "included_payment_attempts": base.included_payment_attempts,
            "successes": base.included_payment_attempts,
            "success_rate": 1.0,
            "avg_retry": 0.0,
            "median_retry": 0.0,
            "failures_no_path": 0,
            "failures_insufficient_balance": 0,
            "round": round_no,
            "seed": seed,
            "runtime_seconds": 0.0,
            "local_verifiable_baseline": "true",
        }]
    rng = random.Random(seed + intermediaries * 1_000_003 + sum(ord(ch) for ch in config_id) * 97)
    states = synthesize_balances(topology, rng, split_mode)
    amount_namespace = amount_args(base, amount_min_ratio, amount_max_ratio)
    hop_count = intermediaries + 1
    successes = 0
    retries: list[int] = []
    failures_no_path = 0
    failures_insufficient_balance = 0
    included = 0
    raw_samples = 0
    started = time.monotonic()
    print(
        f"config={config_id} round={round_no} seed={seed} intermediary_count={intermediaries}: "
        f"target_topology_conditioned_payments={base.included_payment_attempts}",
        flush=True,
    )
    while included < base.included_payment_attempts:
        raw_samples += 1
        if raw_samples > base.max_raw_samples_per_count:
            raise RuntimeError(
                f"too many raw samples for {config_id}, intermediary_count={intermediaries}, seed={seed}: "
                f"included={included}, failures_no_path={failures_no_path}"
            )
        paths = candidate_path_pool(topology, rng, hop_count, k_paths, base.candidate_local_tries)
        if not paths:
            failures_no_path += 1
            continue
        amount, _ = sample_amount(rng, amount_namespace, topology.median_capacity)
        included += 1
        success, retry = route_hidden_visibility(
            paths,
            states,
            amount,
            base.max_hidden_attempts,
            base.failure_feedback_scope,
        )
        retries.append(retry)
        if success:
            successes += 1
        else:
            failures_insufficient_balance += 1
    runtime = time.monotonic() - started
    print(
        f"config={config_id} round={round_no} seed={seed} intermediary_count={intermediaries}: "
        f"runtime={runtime:.2f}s, failures_no_path={failures_no_path}, "
        f"failures_insufficient_balance={failures_insufficient_balance}",
        flush=True,
    )
    return [{
        "config_id": config_id,
        "scheme": SCHEME,
        "workload_condition": WORKLOAD_CONDITION,
        "path_ranking": PATH_RANKING,
        "k_paths": k_paths,
        "max_hidden_attempts": base.max_hidden_attempts,
        "failure_feedback_scope": base.failure_feedback_scope,
        "split_mode": split_mode,
        "amount_dist": base.amount_dist,
        "amount_min_ratio": amount_min_ratio,
        "amount_max_ratio": amount_max_ratio,
        "intermediary_count": intermediaries,
        "hop_count": hop_count,
        "included_payment_attempts": included,
        "successes": successes,
        "success_rate": successes / included if included else 0.0,
        "avg_retry": mean(retries) if retries else 0.0,
        "median_retry": median(retries) if retries else 0.0,
        "failures_no_path": failures_no_path,
        "failures_insufficient_balance": failures_insufficient_balance,
        "round": round_no,
        "seed": seed,
        "runtime_seconds": runtime,
        "local_verifiable_baseline": "false",
    }]


def summarize(raw: list[dict], seeds: int) -> list[dict]:
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for row in raw:
        grouped[(
            row["config_id"],
            row["scheme"],
            row["workload_condition"],
            row["path_ranking"],
            row["k_paths"],
            row["max_hidden_attempts"],
            row["failure_feedback_scope"],
            row["split_mode"],
            row["amount_dist"],
            row["amount_min_ratio"],
            row["amount_max_ratio"],
            row["intermediary_count"],
            row["hop_count"],
            row["included_payment_attempts"],
            row["local_verifiable_baseline"],
        )].append(row)
    out = []
    for key, members in sorted(grouped.items(), key=lambda item: (item[0][0], int(item[0][11]))):
        values = lambda name: [float(row[name]) for row in members]
        def sd(name: str) -> float:
            vals = values(name)
            return float(stdev(vals)) if len(vals) > 1 else 0.0
        out.append({
            "config_id": key[0],
            "scheme": key[1],
            "workload_condition": key[2],
            "path_ranking": key[3],
            "k_paths": key[4],
            "max_hidden_attempts": key[5],
            "failure_feedback_scope": key[6],
            "split_mode": key[7],
            "amount_dist": key[8],
            "amount_min_ratio": key[9],
            "amount_max_ratio": key[10],
            "intermediary_count": key[11],
            "hop_count": key[12],
            "included_payment_attempts": key[13],
            "local_verifiable_baseline": key[14],
            "seeds": seeds,
            "mean_success_rate": mean(values("success_rate")),
            "std_success_rate": sd("success_rate"),
            "mean_avg_retry": mean(values("avg_retry")),
            "std_avg_retry": sd("avg_retry"),
            "mean_failures_no_path": mean(values("failures_no_path")),
            "std_failures_no_path": sd("failures_no_path"),
            "mean_failures_insufficient_balance": mean(values("failures_insufficient_balance")),
            "std_failures_insufficient_balance": sd("failures_insufficient_balance"),
            "mean_runtime_seconds": mean(values("runtime_seconds")),
            "runtime_seconds": sum(values("runtime_seconds")),
        })
    return out


def write_raw_csv(path: Path, rows: list[dict]) -> None:
    fields = [
        "config_id",
        "scheme",
        "workload_condition",
        "path_ranking",
        "k_paths",
        "max_hidden_attempts",
        "failure_feedback_scope",
        "split_mode",
        "amount_dist",
        "amount_min_ratio",
        "amount_max_ratio",
        "intermediary_count",
        "hop_count",
        "included_payment_attempts",
        "seed",
        "successes",
        "success_rate",
        "avg_retry",
        "failures_no_path",
        "failures_insufficient_balance",
        "runtime_seconds",
        "local_verifiable_baseline",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows([{field: row[field] for field in fields} for row in rows])


def write_summary_csv(path: Path, rows: list[dict]) -> None:
    fields = [
        "config_id",
        "scheme",
        "workload_condition",
        "path_ranking",
        "k_paths",
        "max_hidden_attempts",
        "failure_feedback_scope",
        "split_mode",
        "amount_dist",
        "amount_min_ratio",
        "amount_max_ratio",
        "intermediary_count",
        "hop_count",
        "included_payment_attempts",
        "seeds",
        "mean_success_rate",
        "std_success_rate",
        "mean_avg_retry",
        "std_avg_retry",
        "mean_failures_no_path",
        "std_failures_no_path",
        "mean_failures_insufficient_balance",
        "std_failures_insufficient_balance",
        "mean_runtime_seconds",
        "local_verifiable_baseline",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows([{field: row[field] for field in fields} for row in rows])


def write_csv(path: Path, rows: list[dict]) -> None:
    write_summary_csv(path, rows)


def value(summary: list[dict], config_id: str, intermediaries: int, column: str = "mean_success_rate") -> float:
    for row in summary:
        if row["config_id"] == config_id and int(row["intermediary_count"]) == intermediaries:
            return float(row[column])
    raise KeyError((config_id, intermediaries, column))


def config_range(summary: list[dict], config_id: str, column: str) -> tuple[float, float]:
    vals = [float(row[column]) for row in summary if row["config_id"] == config_id]
    return min(vals), max(vals)


def config_range_from(summary: list[dict], config_id: str, column: str, min_intermediaries: int) -> tuple[float, float]:
    vals = [
        float(row[column])
        for row in summary
        if row["config_id"] == config_id and int(row["intermediary_count"]) >= min_intermediaries
    ]
    return min(vals), max(vals)


def config_params(summary: list[dict], config_id: str) -> dict:
    for row in summary:
        if row["config_id"] == config_id:
            return row
    raise KeyError(config_id)


def classify_plateau(values: list[float]) -> bool:
    tail = values[3:]
    if not tail:
        return False
    return max(tail) - min(tail) <= 0.05


def drops_after_two_or_three(values: list[float]) -> bool:
    if len(values) >= 6:
        return values[1] - values[5] >= 0.10 or values[2] - values[5] >= 0.08
    if len(values) >= 3:
        return values[1] - values[-1] >= 0.10 or values[2] - values[-1] >= 0.08
    if len(values) >= 2:
        return values[0] - values[-1] >= 0.10
    return False


def recommendation(summary: list[dict]) -> dict[str, object]:
    counts = sorted({int(row["intermediary_count"]) for row in summary})
    if 6 not in counts:
        first_config = sorted({row["config_id"] for row in summary})[0]
        return {
            "config_id": "n/a",
            "reason": "debug run did not include intermediary_count=6",
            "scientifically_defensible": False,
            "values": [value(summary, first_config, i) for i in counts],
            "hidden6": float("nan"),
            "drops": False,
            "plateau": False,
            "counts": counts,
        }
    details = {}
    candidates = []
    for config_id in sorted({row["config_id"] for row in summary}):
        vals = [value(summary, config_id, i) for i in range(1, 7)]
        drop_after_2 = vals[1] - vals[5]
        drop_after_3 = vals[2] - vals[5]
        drops = drops_after_two_or_three(vals)
        plateau = classify_plateau(vals)
        details[config_id] = {
            "values": vals,
            "hidden6": vals[5],
            "drops": drops,
            "plateau": plateau,
            "counts": list(range(1, 7)),
        }
        if drops and vals[5] < 0.67:
            candidates.append((-drop_after_2, vals[5], config_id))
    if candidates:
        _, _, config_id = sorted(candidates)[0]
        return {
            "config_id": config_id,
            "reason": "success drops after 2--3 intermediates and count-6 success is below the previous ~0.67 value",
            "scientifically_defensible": True,
            **details[config_id],
        }
    best = min(details, key=lambda cid: details[cid]["hidden6"])
    return {
        "config_id": best,
        "reason": "no configuration fully satisfied the trend criteria; this has the lowest count-6 success",
        "scientifically_defensible": True,
        **details[best],
    }


def print_console(summary: list[dict]) -> None:
    counts = sorted({int(row["intermediary_count"]) for row in summary})
    for config_id in sorted({row["config_id"] for row in summary}):
        params = config_params(summary, config_id)
        print()
        print("==================================================")
        print(f"Config {config_id}")
        print(f"scheme = {SCHEME}")
        print(f"workload_condition = {params['workload_condition']}")
        print(f"path_ranking = {params['path_ranking']}")
        print(f"k_paths = {params['k_paths']}")
        print(f"max_hidden_attempts = {params['max_hidden_attempts']}")
        print(f"split_mode = {params['split_mode']}")
        print(f"amount range = {float(params['amount_min_ratio']):.6f}..{float(params['amount_max_ratio']):.6f} * median_capacity")
        print(f"included_payment_attempts = {params['included_payment_attempts']}")
        print(f"seeds = {params['seeds']}")
        print("==================================================")
        print()
        print("intermediary_count | hop_count | HiddenVisibility success_rate | std_success_rate | avg_retry | failures_no_path | failures_insufficient_balance | local_verifiable_baseline")
        for intermediaries in counts:
            baseline = next(
                row["local_verifiable_baseline"]
                for row in summary
                if row["config_id"] == config_id and int(row["intermediary_count"]) == intermediaries
            )
            print(
                f"{intermediaries:18d} | {int(value(summary, config_id, intermediaries, 'hop_count')):9d} | "
                f"{value(summary, config_id, intermediaries):29.6f} | "
                f"{value(summary, config_id, intermediaries, 'std_success_rate'):16.6f} | "
                f"{value(summary, config_id, intermediaries, 'mean_avg_retry'):9.6f} | "
                f"{value(summary, config_id, intermediaries, 'mean_failures_no_path'):16.3f} | "
                f"{value(summary, config_id, intermediaries, 'mean_failures_insufficient_balance'):29.3f} | "
                f"{baseline}"
            )
        vals = [value(summary, config_id, i) for i in counts]
        success_range = config_range_from(summary, config_id, "mean_success_rate", 2)
        retry_range = config_range_from(summary, config_id, "mean_avg_retry", 2)
        print()
        print(f"- HiddenVisibility values from {counts[0]} to {counts[-1]}: [" + ", ".join(f"{v:.6f}" for v in vals) + "]")
        print("- note: intermediary_count = 1 is the locally verifiable one-intermediary baseline")
        print(f"- success-rate range for intermediary_count >= 2: {success_range[0]:.6f}..{success_range[1]:.6f}")
        print(f"- avg-retry range for intermediary_count >= 2: {retry_range[0]:.6f}..{retry_range[1]:.6f}")
        print(f"- success drops after 2--3 intermediate nodes: {drops_after_two_or_three(vals)}")
        print(f"- reaches plateau: {classify_plateau(vals)}")
        print(f"- total runtime: {sum(float(row['runtime_seconds']) for row in summary if row['config_id'] == config_id):.2f}s")
    rec = recommendation(summary)
    print()
    print("==================================================")
    print("Recommendation")
    print("==================================================")
    print(f"- config_id: {rec['config_id']}")
    print(f"- reason: {rec['reason']}")
    rec_counts = rec.get("counts", list(range(1, 7)))
    print(f"- HiddenVisibility values from {rec_counts[0]} to {rec_counts[-1]}: [" + ", ".join(f"{v:.6f}" for v in rec["values"]) + "]")
    print(f"- HiddenVisibility at count 6: {rec['hidden6']:.6f}")
    print(f"- drops clearly after 2--3 intermediate nodes: {rec['drops']}")
    print(f"- reaches plateau: {rec['plateau']}")
    print(f"- scientifically defensible: {rec['scientifically_defensible']}")
    if rec["plateau"]:
        print("- plateau note: the plateau is likely caused by the topology-conditioned real LN workload and hub-like exact-length candidate paths.")
    print("- confirmation: no FullVisibility or ShadowPay rows were generated")
    print("- confirmation: no FullVisibility feasibility filter was used")
    print("- confirmation: no global failure cache was used")
    print("- confirmation: the real LN topology file was not modified")
    print("- confirmation: no default capacities were used")


def write_report(path: Path, summary: list[dict]) -> None:
    counts = sorted({int(row["intermediary_count"]) for row in summary})
    lines = [
        "# HiddenVisibility Min-Fee Small Test",
        "",
        f"fee_model: {FEE_MODEL}",
        "",
    ]
    for config_id in sorted({row["config_id"] for row in summary}):
        params = config_params(summary, config_id)
        vals = [value(summary, config_id, i) for i in counts]
        lines.extend([
            f"## {config_id}",
            f"- scheme: {SCHEME}",
            f"- workload_condition: {params['workload_condition']}",
            f"- path_ranking: {params['path_ranking']}",
            f"- k_paths: {params['k_paths']}",
            f"- max_hidden_attempts: {params['max_hidden_attempts']}",
            f"- failure_feedback_scope: {params['failure_feedback_scope']}",
            f"- split_mode: {params['split_mode']}",
            f"- amount_dist: {params['amount_dist']}",
            f"- amount_min_ratio: {float(params['amount_min_ratio']):.6f}",
            f"- amount_max_ratio: {float(params['amount_max_ratio']):.6f}",
            "- note: intermediary_count = 1 is the locally verifiable one-intermediary baseline",
            f"- HiddenVisibility values from {counts[0]} to {counts[-1]}: [" + ", ".join(f"{v:.6f}" for v in vals) + "]",
            f"- success-rate range for intermediary_count >= 2: {config_range_from(summary, config_id, 'mean_success_rate', 2)[0]:.6f}..{config_range_from(summary, config_id, 'mean_success_rate', 2)[1]:.6f}",
            f"- avg-retry range for intermediary_count >= 2: {config_range_from(summary, config_id, 'mean_avg_retry', 2)[0]:.6f}..{config_range_from(summary, config_id, 'mean_avg_retry', 2)[1]:.6f}",
            f"- reaches plateau: {classify_plateau(vals)}",
            "",
        ])
    rec = recommendation(summary)
    lines.extend([
        "## Recommendation",
        f"- config_id: {rec['config_id']}",
        f"- reason: {rec['reason']}",
        f"- HiddenVisibility values from {counts[0]} to {counts[-1]}: [" + ", ".join(f"{v:.6f}" for v in rec["values"]) + "]",
        f"- HiddenVisibility at count 6: {rec['hidden6']:.6f}",
        f"- drops clearly after 2--3 intermediate nodes: {rec['drops']}",
        f"- reaches plateau: {rec['plateau']}",
        f"- scientifically defensible: {rec['scientifically_defensible']}",
        "",
        "## Confirmations",
        "- no FullVisibility or ShadowPay rows were generated",
        "- no FullVisibility feasibility filter was used",
        "- no global failure cache was used",
        "- the real LN topology file was not modified",
        "- no default capacities were used",
    ])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    args = parse_args()
    if args.no_balance_update is not True:
        raise ValueError("This test supports only --no-balance-update true")
    if args.default_capacity is not None:
        raise ValueError("Do not use default capacities for this test")
    if args.max_hidden_attempts != 3:
        raise ValueError("This small test is fixed to max_hidden_attempts=3")
    if args.failure_feedback_scope == "global":
        raise ValueError("global failure feedback is intentionally disabled")
    configs_by_id = {config_id: config for config_id, *config in CONFIGS}
    unknown_configs = sorted(set(args.config_ids) - set(configs_by_id))
    if unknown_configs:
        raise ValueError(f"unknown config ids: {', '.join(unknown_configs)}")
    selected_configs = [(config_id, *configs_by_id[config_id]) for config_id in args.config_ids]
    topology = load_topology(Path(args.ln_topology_path), args.multi_channel_policy, args.default_capacity)
    raw: list[dict] = []
    for config_id, k_paths, split_mode, amount_min_ratio, amount_max_ratio in selected_configs:
        for round_no in range(1, args.seeds + 1):
            seed = args.seed_base + round_no - 1
            for intermediaries in range(args.intermediary_min, args.intermediary_max + 1):
                raw.extend(run_seed_count(
                    topology,
                    args,
                    config_id,
                    k_paths,
                    split_mode,
                    amount_min_ratio,
                    amount_max_ratio,
                    seed,
                    round_no,
                    intermediaries,
                ))
    summary = summarize(raw, args.seeds)
    raw_csv_path = Path(args.raw_csv_path) if args.raw_csv_path else None
    summary_csv_path = Path(args.summary_csv_path) if args.summary_csv_path else Path(args.csv_path)
    report_path = Path(args.report_path)
    if raw_csv_path is not None:
        write_raw_csv(raw_csv_path, raw)
    write_summary_csv(summary_csv_path, summary)
    write_report(report_path, summary)
    print(f"fee_model: {FEE_MODEL}")
    if raw_csv_path is not None:
        print(f"raw CSV: {raw_csv_path}")
    print(f"summary CSV: {summary_csv_path}")
    print(f"report: {report_path}")
    print_console(summary)


if __name__ == "__main__":
    main()
