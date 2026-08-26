#!/usr/bin/env python3
"""Real-topology LN routing-success experiment for ShadowPay visibility models."""

from __future__ import annotations

import argparse
import csv
import math
import random
import re
import time
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from statistics import mean, median, stdev


SCHEMES = ("FullVisibility", "HiddenVisibility", "ShadowPay")


@dataclass(frozen=True)
class EdgeState:
    capacity: float
    balance_uv: float
    balance_vu: float
    u: str
    v: str


@dataclass
class Topology:
    snapshot_name: str
    snapshot_timestamp: str
    detected_format: str
    raw_nodes: int
    raw_channels: int
    processed_nodes: int
    processed_channels: int
    average_degree: float
    median_degree: float
    max_degree: int
    degree_summary: dict[str, float]
    top_degree_nodes: list[tuple[str, int]]
    median_capacity: float
    adjacency: dict[str, dict[str, float]]
    nodes: list[str]
    combine_policy: str
    merged_parallel_channels: int
    dropped_missing_capacity: int


def parse_bool(value: str | bool) -> bool:
    if isinstance(value, bool):
        return value
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y"}:
        return True
    if normalized in {"0", "false", "no", "n"}:
        return False
    raise argparse.ArgumentTypeError(f"invalid boolean: {value}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LN routing success by intermediary count")
    parser.add_argument("--ln-topology-path", default="data/ln/ln_snapshot.gml")
    parser.add_argument("--payment-attempts", type=int, default=1000)
    parser.add_argument("--intermediary-min", type=int, default=1)
    parser.add_argument("--intermediary-max", type=int, default=10)
    parser.add_argument("--k-paths", type=int, default=5)
    parser.add_argument("--split-mode", choices=["balanced", "random", "skewed"], default="random")
    parser.add_argument("--amount-dist", choices=["uniform", "lognormal", "fixed"], default="uniform")
    parser.add_argument("--amount-min", type=float, default=None)
    parser.add_argument("--amount-max", type=float, default=None)
    parser.add_argument("--amount-fixed", type=float, default=None)
    parser.add_argument("--amount-scale-min", type=float, default=0.001)
    parser.add_argument("--amount-scale-max", type=float, default=0.01)
    parser.add_argument("--seeds", type=int, default=3)
    parser.add_argument("--seed-base", type=int, default=42)
    parser.add_argument("--exact-length", type=parse_bool, default=None)
    parser.add_argument("--path-mode", choices=["exact_length", "bounded_length"], default="bounded_length")
    parser.add_argument("--pair-sampling", choices=["random", "reachable"], default="random")
    parser.add_argument("--path-search-timeout-ms", type=float, default=250.0)
    parser.add_argument("--no-balance-update", type=parse_bool, default=True)
    parser.add_argument("--multi-channel-policy", choices=["sum", "max"], default="sum")
    parser.add_argument("--default-capacity", type=float, default=None)
    parser.add_argument("--results-dir", default="results/csv")
    args = parser.parse_args()
    if args.exact_length is not None:
        args.path_mode = "exact_length" if args.exact_length else "bounded_length"
    return args


def detect_columns(fieldnames: list[str]) -> tuple[str, str, str]:
    lower = {name.lower().strip(): name for name in fieldnames}
    options = [
        ("src", "dst", "capacity"),
        ("node1", "node2", "capacity"),
        ("source", "target", "capacity"),
        ("pubkey1", "pubkey2", "satoshis"),
    ]
    for a, b, c in options:
        if a in lower and b in lower and c in lower:
            return lower[a], lower[b], lower[c]
    raise ValueError(
        "Could not detect topology columns. Supported formats: "
        "src,dst,capacity; node1,node2,capacity; source,target,capacity; pubkey1,pubkey2,satoshis"
    )


def parse_capacity(value: str) -> float | None:
    if value is None:
        return None
    text = value.strip().replace(",", "")
    if not text:
        return None
    try:
        capacity = float(text)
    except ValueError:
        return None
    if not math.isfinite(capacity) or capacity <= 0:
        return None
    return capacity


CAPACITY_ATTRS = ("capacity", "satoshis", "value", "channel_capacity", "total_capacity")


def snapshot_timestamp(path: Path) -> str:
    match = re.search(r"(20\d{6})", path.name)
    if match:
        value = match.group(1)
        return f"{value[:4]}-{value[4:6]}-{value[6:8]}"
    return ""


def detected_format(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(".graphml"):
        return "graphml"
    if name.endswith(".gml") or name.endswith(".gml.geo"):
        return "gml"
    if name.endswith(".csv"):
        return "csv"
    raise ValueError(f"Unsupported topology format for {path}; expected .gml, .graphml, or .csv")


def add_edge(
    edge_caps: dict[tuple[str, str], float],
    seen_pairs: set[tuple[str, str]],
    src: str,
    dst: str,
    capacity: float | None,
    multi_channel_policy: str,
    default_capacity: float | None,
) -> tuple[bool, bool]:
    if not src or not dst or src == dst:
        return False, False
    if capacity is None:
        if default_capacity is None or default_capacity <= 0:
            return False, False
        capacity = default_capacity
    if capacity <= 0:
        return False, False
    u, v = sorted((str(src), str(dst)))
    key = (u, v)
    merged = key in seen_pairs
    seen_pairs.add(key)
    if multi_channel_policy == "sum":
        edge_caps[key] = edge_caps.get(key, 0.0) + capacity
    else:
        edge_caps[key] = max(edge_caps.get(key, 0.0), capacity)
    return True, merged


def load_csv_edges(path: Path, multi_channel_policy: str, default_capacity: float | None):
    edge_caps: dict[tuple[str, str], float] = {}
    seen_pairs: set[tuple[str, str]] = set()
    raw_nodes: set[str] = set()
    raw_channels = 0
    merged = 0
    dropped_missing_capacity = 0
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("Topology CSV has no header")
        src_col, dst_col, cap_col = detect_columns(reader.fieldnames)
        for row in reader:
            src = (row.get(src_col) or "").strip()
            dst = (row.get(dst_col) or "").strip()
            raw_channels += 1
            if src:
                raw_nodes.add(src)
            if dst:
                raw_nodes.add(dst)
            capacity = parse_capacity(row.get(cap_col) or "")
            if capacity is None:
                dropped_missing_capacity += 1
            kept, was_merged = add_edge(edge_caps, seen_pairs, src, dst, capacity, multi_channel_policy, default_capacity)
            if kept and was_merged:
                merged += 1
    return raw_nodes, raw_channels, edge_caps, merged, dropped_missing_capacity


def graphml_text(data) -> str:
    if data is None:
        return ""
    return str(data).strip()


def load_graphml_edges(path: Path, multi_channel_policy: str, default_capacity: float | None):
    tree = ET.parse(path)
    root = tree.getroot()
    ns = {"g": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
    key_names: dict[str, str] = {}
    key_path = ".//g:key" if ns else ".//key"
    for key in root.findall(key_path, ns):
        key_id = key.attrib.get("id", "")
        name = key.attrib.get("attr.name", key_id).lower()
        key_names[key_id] = name
    node_path = ".//g:node" if ns else ".//node"
    edge_path = ".//g:edge" if ns else ".//edge"
    data_path = "g:data" if ns else "data"
    raw_nodes = {node.attrib.get("id", "") for node in root.findall(node_path, ns) if node.attrib.get("id")}
    edge_caps: dict[tuple[str, str], float] = {}
    seen_pairs: set[tuple[str, str]] = set()
    raw_channels = 0
    merged = 0
    dropped_missing_capacity = 0
    for edge in root.findall(edge_path, ns):
        raw_channels += 1
        src = edge.attrib.get("source", "")
        dst = edge.attrib.get("target", "")
        attrs = {key_names.get(data.attrib.get("key", ""), data.attrib.get("key", "")).lower(): graphml_text(data.text)
                 for data in edge.findall(data_path, ns)}
        capacity = None
        for attr in CAPACITY_ATTRS:
            if attr in attrs:
                capacity = parse_capacity(attrs[attr])
                break
        if capacity is None:
            dropped_missing_capacity += 1
        kept, was_merged = add_edge(edge_caps, seen_pairs, src, dst, capacity, multi_channel_policy, default_capacity)
        if kept and was_merged:
            merged += 1
    return raw_nodes, raw_channels, edge_caps, merged, dropped_missing_capacity


def gml_tokens(text: str) -> list[str]:
    return re.findall(r'"(?:\\.|[^"])*"|\[|\]|[^\s\[\]]+', text)


def parse_gml_value(tokens: list[str], index: int):
    token = tokens[index]
    if token == "[":
        index += 1
        values = []
        while index < len(tokens) and tokens[index] != "]":
            key = tokens[index]
            value, index = parse_gml_value(tokens, index + 1)
            values.append((key, value))
        return values, index + 1
    if token.startswith('"') and token.endswith('"'):
        return token[1:-1].replace('\\"', '"'), index + 1
    try:
        if "." in token or "e" in token.lower():
            return float(token), index + 1
        return int(token), index + 1
    except ValueError:
        return token, index + 1


def gml_get(items, name: str):
    for key, value in items:
        if key == name:
            return value
    return None


def load_gml_edges(path: Path, multi_channel_policy: str, default_capacity: float | None):
    tokens = gml_tokens(path.read_text(encoding="utf-8", errors="replace"))
    parsed = []
    index = 0
    while index < len(tokens):
        key = tokens[index]
        value, index = parse_gml_value(tokens, index + 1)
        parsed.append((key, value))
    graph = gml_get(parsed, "graph") or parsed
    node_id_to_label: dict[str, str] = {}
    raw_nodes: set[str] = set()
    edge_caps: dict[tuple[str, str], float] = {}
    seen_pairs: set[tuple[str, str]] = set()
    raw_channels = 0
    merged = 0
    dropped_missing_capacity = 0
    for key, value in graph:
        if key == "node" and isinstance(value, list):
            node_id = gml_get(value, "id")
            label = gml_get(value, "label")
            node = str(label if label is not None else node_id)
            if node_id is not None:
                node_id_to_label[str(node_id)] = node
            if node:
                raw_nodes.add(node)
    for key, value in graph:
        if key == "edge" and isinstance(value, list):
            raw_channels += 1
            src_id = gml_get(value, "source")
            dst_id = gml_get(value, "target")
            src = node_id_to_label.get(str(src_id), str(src_id))
            dst = node_id_to_label.get(str(dst_id), str(dst_id))
            capacity = None
            for attr in CAPACITY_ATTRS:
                attr_value = gml_get(value, attr)
                if attr_value is not None:
                    capacity = parse_capacity(str(attr_value))
                    break
            if capacity is None:
                dropped_missing_capacity += 1
            kept, was_merged = add_edge(edge_caps, seen_pairs, src, dst, capacity, multi_channel_policy, default_capacity)
            if kept and was_merged:
                merged += 1
    return raw_nodes, raw_channels, edge_caps, merged, dropped_missing_capacity


def largest_component(adjacency: dict[str, dict[str, float]]) -> set[str]:
    seen: set[str] = set()
    best: set[str] = set()
    for start in adjacency:
        if start in seen:
            continue
        component = set()
        queue = deque([start])
        seen.add(start)
        while queue:
            node = queue.popleft()
            component.add(node)
            for nbr in adjacency[node]:
                if nbr not in seen:
                    seen.add(nbr)
                    queue.append(nbr)
        if len(component) > len(best):
            best = component
    return best


def load_topology(path: Path, multi_channel_policy: str, default_capacity: float | None) -> Topology:
    if not path.exists():
        raise FileNotFoundError(f"LN topology file not found: {path}")
    fmt = detected_format(path)
    if fmt == "csv":
        raw_nodes, raw_channels, edge_caps, merged, dropped_missing_capacity = load_csv_edges(path, multi_channel_policy, default_capacity)
    elif fmt == "graphml":
        raw_nodes, raw_channels, edge_caps, merged, dropped_missing_capacity = load_graphml_edges(path, multi_channel_policy, default_capacity)
    else:
        raw_nodes, raw_channels, edge_caps, merged, dropped_missing_capacity = load_gml_edges(path, multi_channel_policy, default_capacity)

    adjacency: dict[str, dict[str, float]] = defaultdict(dict)
    for (u, v), capacity in edge_caps.items():
        adjacency[u][v] = capacity
        adjacency[v][u] = capacity

    keep = largest_component(adjacency)
    processed: dict[str, dict[str, float]] = defaultdict(dict)
    capacities = []
    for (u, v), capacity in edge_caps.items():
        if u in keep and v in keep:
            processed[u][v] = capacity
            processed[v][u] = capacity
            capacities.append(capacity)

    nodes = sorted(keep)
    degrees = sorted((len(processed[n]) for n in nodes), reverse=True)
    degree_summary = {
        "min": float(min(degrees)) if degrees else 0.0,
        "median": float(median(degrees)) if degrees else 0.0,
        "mean": float(mean(degrees)) if degrees else 0.0,
        "max": float(max(degrees)) if degrees else 0.0,
    }
    top_degree_nodes = sorted(((node, len(processed[node])) for node in nodes), key=lambda x: (-x[1], x[0]))[:10]
    processed_channels = len(capacities)
    return Topology(
        snapshot_name=path.name,
        snapshot_timestamp=snapshot_timestamp(path),
        detected_format=fmt,
        raw_nodes=len(raw_nodes),
        raw_channels=raw_channels,
        processed_nodes=len(nodes),
        processed_channels=processed_channels,
        average_degree=(2.0 * processed_channels / len(nodes)) if nodes else 0.0,
        median_degree=float(median(degrees)) if degrees else 0.0,
        max_degree=int(max(degrees)) if degrees else 0,
        degree_summary=degree_summary,
        top_degree_nodes=top_degree_nodes,
        median_capacity=float(median(capacities)) if capacities else 0.0,
        adjacency={node: dict(processed[node]) for node in nodes},
        nodes=nodes,
        combine_policy=multi_channel_policy,
        merged_parallel_channels=merged,
        dropped_missing_capacity=dropped_missing_capacity,
    )


def synthesize_balances(topology: Topology, rng: random.Random, split_mode: str) -> dict[tuple[str, str], EdgeState]:
    states: dict[tuple[str, str], EdgeState] = {}
    for u in topology.nodes:
        for v, capacity in topology.adjacency[u].items():
            if u > v:
                continue
            if split_mode == "balanced":
                ratio = 0.5
            elif split_mode == "random":
                ratio = rng.uniform(0.1, 0.9)
            elif split_mode == "skewed":
                if rng.random() < 0.5:
                    ratio = rng.betavariate(0.5, 4.0)
                else:
                    ratio = 1.0 - rng.betavariate(0.5, 4.0)
                ratio = min(0.99, max(0.01, ratio))
            elif split_mode == "skewed_strong":
                if rng.random() < 0.5:
                    ratio = rng.betavariate(0.25, 6.0)
                else:
                    ratio = 1.0 - rng.betavariate(0.25, 6.0)
                ratio = min(0.995, max(0.005, ratio))
            else:
                raise ValueError(f"unknown split_mode: {split_mode}")
            states[(u, v)] = EdgeState(capacity, ratio * capacity, (1.0 - ratio) * capacity, u, v)
    return states


def edge_state(states: dict[tuple[str, str], EdgeState], u: str, v: str) -> EdgeState:
    return states[(u, v) if u < v else (v, u)]


def directional_balance(states: dict[tuple[str, str], EdgeState], u: str, v: str) -> float:
    state = edge_state(states, u, v)
    return state.balance_uv if state.u == u and state.v == v else state.balance_vu


def total_capacity(states: dict[tuple[str, str], EdgeState], u: str, v: str) -> float:
    return edge_state(states, u, v).capacity


def path_has_balance(states: dict[tuple[str, str], EdgeState], path: list[str], amount: float) -> bool:
    return all(directional_balance(states, path[i], path[i + 1]) + 1e-12 >= amount for i in range(len(path) - 1))


def prefix_has_balance(states: dict[tuple[str, str], EdgeState], path: list[str], amount: float) -> bool:
    if len(path) <= 2:
        return True
    return all(directional_balance(states, path[i], path[i + 1]) + 1e-12 >= amount for i in range(len(path) - 2))


def capacity_plausible(states: dict[tuple[str, str], EdgeState], path: list[str], amount: float) -> bool:
    return all(total_capacity(states, path[i], path[i + 1]) + 1e-12 >= amount for i in range(len(path) - 1))


def candidate_paths(
    adjacency: dict[str, dict[str, float]],
    source: str,
    target: str,
    hop_count: int,
    k_paths: int,
    path_mode: str,
    timeout_ms: float,
) -> tuple[list[list[str]], bool]:
    deadline = time.monotonic() + max(timeout_ms, 1.0) / 1000.0
    if path_mode == "bounded_length":
        return bounded_candidate_paths(adjacency, source, target, hop_count, k_paths, deadline)
    return exact_candidate_paths(adjacency, source, target, hop_count, k_paths, deadline)


def exact_candidate_paths(
    adjacency: dict[str, dict[str, float]],
    source: str,
    target: str,
    hop_count: int,
    k_paths: int,
    deadline: float,
) -> tuple[list[list[str]], bool]:
    paths: list[list[str]] = []
    queue = deque([[source]])
    while queue and len(paths) < k_paths:
        if time.monotonic() > deadline:
            return paths, True
        path = queue.popleft()
        hops = len(path) - 1
        node = path[-1]
        if node == target:
            if hops == hop_count:
                paths.append(path)
            continue
        if hops >= hop_count:
            continue
        for nbr in sorted(adjacency[node], key=lambda n: (-adjacency[node][n], n)):
            if nbr in path:
                continue
            queue.append(path + [nbr])
    return paths, False


def bounded_candidate_paths(
    adjacency: dict[str, dict[str, float]],
    source: str,
    target: str,
    hop_count: int,
    k_paths: int,
    deadline: float,
) -> tuple[list[list[str]], bool]:
    paths: list[list[str]] = []
    banned_edges: set[tuple[str, str]] = set()
    tried_bans: set[tuple[str, str]] = set()
    while len(paths) < k_paths:
        path, timed_out = bounded_shortest_path(adjacency, source, target, hop_count, banned_edges, deadline)
        if timed_out:
            return paths, True
        if not path:
            break
        if path not in paths:
            paths.append(path)
        candidate_bans = [
            tuple(sorted((path[i], path[i + 1])))
            for i in range(len(path) - 1)
            if tuple(sorted((path[i], path[i + 1]))) not in tried_bans
        ]
        if not candidate_bans:
            break
        edge_to_ban = max(candidate_bans, key=lambda e: adjacency[e[0]].get(e[1], adjacency[e[1]].get(e[0], 0.0)))
        tried_bans.add(edge_to_ban)
        banned_edges = {edge_to_ban}
    return paths, False


def bounded_shortest_path(
    adjacency: dict[str, dict[str, float]],
    source: str,
    target: str,
    hop_count: int,
    banned_edges: set[tuple[str, str]],
    deadline: float,
) -> tuple[list[str] | None, bool]:
    if source == target:
        return [source], False
    parents_f: dict[str, str | None] = {source: None}
    parents_b: dict[str, str | None] = {target: None}
    depths_f: dict[str, int] = {source: 0}
    depths_b: dict[str, int] = {target: 0}
    frontier_f: set[str] = {source}
    frontier_b: set[str] = {target}
    while frontier_f and frontier_b:
        if time.monotonic() > deadline:
            return None, True
        min_possible = min(depths_f[n] for n in frontier_f) + min(depths_b[n] for n in frontier_b)
        if min_possible >= hop_count:
            break
        expand_forward = len(frontier_f) <= len(frontier_b)
        current = frontier_f if expand_forward else frontier_b
        own_parents = parents_f if expand_forward else parents_b
        other_parents = parents_b if expand_forward else parents_f
        own_depths = depths_f if expand_forward else depths_b
        other_depths = depths_b if expand_forward else depths_f
        next_frontier: set[str] = set()
        for node in sorted(current):
            depth = own_depths[node]
            if depth >= hop_count:
                continue
            for nbr in sorted(adjacency[node], key=lambda n: (-adjacency[node][n], n)):
                if tuple(sorted((node, nbr))) in banned_edges or nbr in own_parents:
                    continue
                new_depth = depth + 1
                if new_depth > hop_count:
                    continue
                own_parents[nbr] = node
                own_depths[nbr] = new_depth
                if nbr in other_parents and new_depth + other_depths[nbr] <= hop_count:
                    return reconstruct_bidirectional_path(parents_f, parents_b, nbr), False
                next_frontier.add(nbr)
        if expand_forward:
            frontier_f = next_frontier
        else:
            frontier_b = next_frontier
    return None, False


def reconstruct_bidirectional_path(
    parents_f: dict[str, str | None],
    parents_b: dict[str, str | None],
    meet: str,
) -> list[str]:
    left = [meet]
    node = meet
    while parents_f[node] is not None:
        node = parents_f[node] or ""
        left.append(node)
    left.reverse()
    right = []
    node = meet
    while parents_b[node] is not None:
        node = parents_b[node] or ""
        right.append(node)
    return left + right


def sample_amount(rng: random.Random, args: argparse.Namespace, median_capacity: float) -> tuple[float, dict[str, float]]:
    amount_min = args.amount_min
    amount_max = args.amount_max
    if args.amount_dist == "fixed":
        fixed = args.amount_fixed if args.amount_fixed is not None else 0.005 * median_capacity
        return float(fixed), {"amount_fixed": float(fixed)}
    if amount_min is None:
        amount_min = args.amount_scale_min * median_capacity
    if amount_max is None:
        amount_max = args.amount_scale_max * median_capacity
    if amount_min <= 0 or amount_max < amount_min:
        raise ValueError("invalid amount range")
    if args.amount_dist == "uniform":
        return rng.uniform(amount_min, amount_max), {"amount_min": amount_min, "amount_max": amount_max}
    low = math.log(amount_min)
    high = math.log(amount_max)
    mu = (low + high) / 2.0
    sigma = max((high - low) / 4.0, 1e-9)
    return min(max(rng.lognormvariate(mu, sigma), amount_min), amount_max), {"amount_min": amount_min, "amount_max": amount_max}


def route_scheme(scheme: str, paths: list[list[str]], states: dict[tuple[str, str], EdgeState], amount: float) -> tuple[bool, int, int | None]:
    if scheme == "FullVisibility":
        for path in paths:
            if path_has_balance(states, path, amount):
                return True, 0, len(path) - 1
        return False, 0, None
    if scheme == "HiddenVisibility":
        retries = 0
        for path in paths:
            if not capacity_plausible(states, path, amount):
                continue
            if path_has_balance(states, path, amount):
                return True, retries, len(path) - 1
            retries += 1
        return False, retries, None
    if scheme == "ShadowPay":
        for path in paths:
            if prefix_has_balance(states, path, amount) and path_has_balance(states, path, amount):
                return True, 0, len(path) - 1
        return False, 0, None
    raise ValueError(f"unknown scheme: {scheme}")


def summarize(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    return float(mean(values)), float(median(values))


def run_round(topology: Topology, args: argparse.Namespace, seed: int, round_no: int) -> list[dict]:
    rng = random.Random(seed)
    states = synthesize_balances(topology, rng, args.split_mode)
    balance_update = not args.no_balance_update
    rows = []
    for intermediaries in range(args.intermediary_min, args.intermediary_max + 1):
        hop_count = intermediaries + 1
        metrics = {
            scheme: {
                "attempts": 0,
                "successes": 0,
                "failures_no_path": 0,
                "failures_insufficient_balance": 0,
                "path_search_timeout_count": 0,
                "retries": [],
                "actual_hops": [],
            }
            for scheme in SCHEMES
        }
        started = time.monotonic()
        for _ in range(args.payment_attempts):
            amount, _ = sample_amount(rng, args, topology.median_capacity)
            paths: list[list[str]] = []
            timed_out = False
            pair_tries = 1 if args.pair_sampling == "random" else 50
            for _pair_try in range(pair_tries):
                payer, payee = rng.sample(topology.nodes, 2)
                paths, timed_out = candidate_paths(
                    topology.adjacency,
                    payer,
                    payee,
                    hop_count,
                    args.k_paths,
                    args.path_mode,
                    args.path_search_timeout_ms,
                )
                if args.pair_sampling == "random" or paths or timed_out:
                    break
            for scheme in SCHEMES:
                item = metrics[scheme]
                item["attempts"] += 1
                if timed_out:
                    item["path_search_timeout_count"] += 1
                if not paths:
                    item["failures_no_path"] += 1
                    item["retries"].append(0)
                    continue
                success, retry, actual_hops = route_scheme(scheme, paths, states, amount)
                item["retries"].append(retry)
                if success:
                    item["successes"] += 1
                    item["actual_hops"].append(float(actual_hops or 0))
                    if balance_update:
                        raise NotImplementedError("balance updates are intentionally disabled for this experiment")
                else:
                    item["failures_insufficient_balance"] += 1
        for scheme in SCHEMES:
            item = metrics[scheme]
            avg_retry, median_retry = summarize([float(v) for v in item["retries"]])
            avg_hops, median_hops = summarize(item["actual_hops"])
            rows.append({
                "snapshot_name": topology.snapshot_name,
                "snapshot_timestamp": topology.snapshot_timestamp,
                "processed_nodes": topology.processed_nodes,
                "processed_channels": topology.processed_channels,
                "median_capacity": topology.median_capacity,
                "split_mode": args.split_mode,
                "amount_dist": args.amount_dist,
                "amount_min": amount_parameters(args, topology.median_capacity)["amount_min"],
                "amount_max": amount_parameters(args, topology.median_capacity)["amount_max"],
                "path_mode": args.path_mode,
                "pair_sampling": args.pair_sampling,
                "balance_update": str(balance_update).lower(),
                "scheme": scheme,
                "intermediary_count": intermediaries,
                "hop_count": hop_count,
                "attempts": item["attempts"],
                "successes": item["successes"],
                "success_rate": item["successes"] / item["attempts"] if item["attempts"] else 0.0,
                "failures_no_path": item["failures_no_path"],
                "failures_insufficient_balance": item["failures_insufficient_balance"],
                "avg_retry": avg_retry,
                "median_retry": median_retry,
                "avg_actual_hop_count": avg_hops,
                "median_actual_hop_count": median_hops,
                "path_search_timeout_count": item["path_search_timeout_count"],
                "runtime_seconds": time.monotonic() - started,
                "round": round_no,
                "seed": seed,
            })
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def summary_rows(rows: list[dict]) -> list[dict]:
    grouped: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        key = (
            row["snapshot_name"], row["snapshot_timestamp"], row["split_mode"], row["amount_dist"],
            row["path_mode"], row["pair_sampling"], row["balance_update"], row["scheme"],
            row["intermediary_count"], row["hop_count"],
        )
        grouped[key].append(row)
    out = []
    for key, members in sorted(grouped.items(), key=lambda kv: (kv[0][7], int(kv[0][8]))):
        vals = lambda name: [float(row[name]) for row in members]
        def sd(name: str) -> float:
            values = vals(name)
            return float(stdev(values)) if len(values) > 1 else 0.0
        out.append({
            "snapshot_name": key[0],
            "snapshot_timestamp": key[1],
            "split_mode": key[2],
            "amount_dist": key[3],
            "path_mode": key[4],
            "pair_sampling": key[5],
            "balance_update": key[6],
            "scheme": key[7],
            "intermediary_count": key[8],
            "hop_count": key[9],
            "mean_success_rate": mean(vals("success_rate")),
            "std_success_rate": sd("success_rate"),
            "mean_failures_no_path": mean(vals("failures_no_path")),
            "std_failures_no_path": sd("failures_no_path"),
            "mean_failures_insufficient_balance": mean(vals("failures_insufficient_balance")),
            "std_failures_insufficient_balance": sd("failures_insufficient_balance"),
            "mean_avg_retry": mean(vals("avg_retry")),
            "std_avg_retry": sd("avg_retry"),
            "mean_avg_actual_hop_count": mean(vals("avg_actual_hop_count")),
            "std_avg_actual_hop_count": sd("avg_actual_hop_count"),
            "mean_path_search_timeout_count": mean(vals("path_search_timeout_count")),
            "std_path_search_timeout_count": sd("path_search_timeout_count"),
            "mean_runtime_seconds": mean(vals("runtime_seconds")),
            "std_runtime_seconds": sd("runtime_seconds"),
        })
    return out


def validate(raw: list[dict], summary: list[dict], args: argparse.Namespace) -> list[str]:
    failures = []
    if any(int(row["hop_count"]) != int(row["intermediary_count"]) + 1 for row in raw):
        failures.append("hop_count != intermediary_count + 1")
    for row in raw:
        expected = int(row["successes"]) / int(row["attempts"]) if int(row["attempts"]) else 0.0
        if not math.isclose(float(row["success_rate"]), expected, rel_tol=1e-12, abs_tol=1e-12):
            failures.append("success_rate != successes / attempts")
            break
    if any(not row["scheme"] for row in raw):
        failures.append("missing scheme value")
    expected_counts = set(range(args.intermediary_min, args.intermediary_max + 1))
    for scheme in SCHEMES:
        found = {int(row["intermediary_count"]) for row in raw if row["scheme"] == scheme}
        if found != expected_counts:
            failures.append(f"{scheme} intermediary_count coverage mismatch: {sorted(found)}")
    return failures


def amount_parameters(args: argparse.Namespace, median_capacity: float) -> dict[str, float]:
    if args.amount_dist == "fixed":
        fixed = args.amount_fixed if args.amount_fixed is not None else 0.005 * median_capacity
        return {"amount_min": float(fixed), "amount_max": float(fixed)}
    amount_min = args.amount_min if args.amount_min is not None else args.amount_scale_min * median_capacity
    amount_max = args.amount_max if args.amount_max is not None else args.amount_scale_max * median_capacity
    return {"amount_min": float(amount_min), "amount_max": float(amount_max)}


def print_report(topology: Topology, args: argparse.Namespace, raw_path: Path, summary_path: Path, raw: list[dict], summary: list[dict]) -> None:
    _, amount_info = sample_amount(random.Random(args.seed_base), args, topology.median_capacity)
    print("LN routing-success experiment")
    print(f"input topology path: {args.ln_topology_path}")
    print(f"detected file format: {topology.detected_format}")
    print(f"snapshot timestamp: {topology.snapshot_timestamp or 'not detected'}")
    print(f"raw nodes/channels: {topology.raw_nodes}/{topology.raw_channels}")
    print(f"processed nodes/channels: {topology.processed_nodes}/{topology.processed_channels}")
    print(f"multi-channel policy: {topology.combine_policy}")
    print(f"merged parallel channels: {topology.merged_parallel_channels}")
    print(f"dropped missing/invalid capacity edges: {topology.dropped_missing_capacity}")
    print(f"average degree: {topology.average_degree:.4f}")
    print(f"median degree: {topology.median_degree:.4f}")
    print(f"max degree: {topology.max_degree}")
    print(f"top-10 highest-degree nodes: {topology.top_degree_nodes}")
    print(f"median channel capacity: {topology.median_capacity:.6f}")
    print("directional balances: synthesized from public channel capacities")
    print(f"split mode: {args.split_mode}")
    print(f"amount distribution: {args.amount_dist}, parameters: {amount_info}")
    print(f"path_mode: {args.path_mode}")
    print(f"pair_sampling: {args.pair_sampling}")
    print(f"path_search_timeout_ms: {args.path_search_timeout_ms}")
    print(f"balance_update: {not args.no_balance_update}")
    print(f"seeds: {args.seeds}")
    print(f"attempts per intermediary_count: {args.payment_attempts}")
    print(f"raw CSV: {raw_path}")
    print(f"summary CSV: {summary_path}")
    print("summary preview:")
    for row in summary[:6]:
        print(row)
    print("runtime per intermediary_count:")
    for intermediaries in range(args.intermediary_min, args.intermediary_max + 1):
        values = [float(row["runtime_seconds"]) for row in raw if int(row["intermediary_count"]) == intermediaries]
        if values:
            print(f"- {intermediaries}: {min(values):.3f}s..{max(values):.3f}s")
    print("success_rate ranges:")
    for scheme in SCHEMES:
        rates = [float(row["success_rate"]) for row in raw if row["scheme"] == scheme]
        print(f"- {scheme}: {min(rates):.6f}..{max(rates):.6f}")
    print("failures_no_path ranges:")
    for scheme in SCHEMES:
        values = [float(row["failures_no_path"]) for row in raw if row["scheme"] == scheme]
        print(f"- {scheme}: {min(values):.0f}..{max(values):.0f}")
    print("failures_insufficient_balance ranges:")
    for scheme in SCHEMES:
        values = [float(row["failures_insufficient_balance"]) for row in raw if row["scheme"] == scheme]
        print(f"- {scheme}: {min(values):.0f}..{max(values):.0f}")
    print("avg_retry ranges:")
    for scheme in SCHEMES:
        values = [float(row["avg_retry"]) for row in raw if row["scheme"] == scheme]
        print(f"- {scheme}: {min(values):.6f}..{max(values):.6f}")
    failures = validate(raw, summary, args)
    if not raw_path.exists() or not summary_path.exists():
        failures.append("one or more output CSV files are missing")
    print("validation:", "PASS" if not failures else "FAIL")
    for failure in failures:
        print(f"- {failure}")


def main() -> None:
    args = parse_args()
    if args.no_balance_update is not True:
        raise ValueError("This experiment currently supports only --no-balance-update true")
    topology = load_topology(Path(args.ln_topology_path), args.multi_channel_policy, args.default_capacity)
    raw = []
    for round_no in range(1, args.seeds + 1):
        raw.extend(run_round(topology, args, args.seed_base + round_no - 1, round_no))
    summary = summary_rows(raw)
    results_dir = Path(args.results_dir)
    raw_path = results_dir / "ln_routing_success_by_intermediaries.csv"
    summary_path = results_dir / "ln_routing_success_by_intermediaries_summary.csv"
    write_csv(raw_path, raw)
    write_csv(summary_path, summary)
    print_report(topology, args, raw_path, summary_path, raw, summary)


if __name__ == "__main__":
    main()
