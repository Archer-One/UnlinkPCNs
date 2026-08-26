#!/usr/bin/env python3
"""Prepare a local Lightning Network topology snapshot for routing experiments."""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import subprocess
import sys
from collections import defaultdict, deque
from pathlib import Path
from statistics import median

from run_ln_routing_success import (
    CAPACITY_ATTRS,
    detect_columns,
    detected_format,
    gml_get,
    gml_tokens,
    graphml_text,
    parse_capacity,
    parse_gml_value,
)

import xml.etree.ElementTree as ET


GRAPH_EXTENSIONS = {".csv", ".gml", ".graphml", ".json", ".zst"}
CANONICAL_NAMES = (
    "data/ln/lngraph_2021_11_25__15_02.json.zst",
    "data/ln/lngraph_2021_11_25__15_02.json",
    "data/ln/ln_snapshot.gml",
    "data/ln/ln_snapshot.graphml",
    "data/ln/ln_snapshot.csv",
)
SEARCH_DIRS = (
    "data/ln",
    "snapshots",
    "data",
    "data/processed",
    "ln-data-preparation/snapshots",
    "ln-data-preparation/data",
    "ln-data-preparation/data/processed",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Normalize an LN topology snapshot to data/ln/ln_snapshot.csv")
    parser.add_argument("--input", default=None, help="Optional explicit GML, GraphML, or CSV snapshot path")
    parser.add_argument("--output", default="data/ln/ln_snapshot.csv")
    parser.add_argument("--default-capacity", type=float, default=None)
    parser.add_argument("--multi-channel-policy", choices=["sum", "max"], default="sum")
    parser.add_argument("--no-smoke-test", action="store_true")
    return parser.parse_args()


def candidate_files(explicit: str | None) -> list[Path]:
    if explicit:
        return [Path(explicit)]
    candidates = []
    for name in CANONICAL_NAMES:
        path = Path(name)
        if path.exists():
            candidates.append(path)
    for directory in SEARCH_DIRS:
        root = Path(directory)
        if not root.exists():
            continue
        for path in root.rglob("*"):
            if path.is_file() and path.suffix.lower() in GRAPH_EXTENSIONS and path not in candidates:
                candidates.append(path)
    return sorted(candidates, key=lambda p: (0 if p.as_posix() in CANONICAL_NAMES else 1, p.as_posix()))


def add_raw_edge(
    edges: dict[tuple[str, str], float],
    seen_pairs: set[tuple[str, str]],
    src: str,
    dst: str,
    capacity: float | None,
    default_capacity: float | None,
    policy: str,
    stats: dict[str, int],
) -> None:
    if not src or not dst:
        stats["removed_missing_endpoint"] += 1
        return
    if src == dst:
        stats["removed_self_loops"] += 1
        return
    if capacity is None or capacity <= 0 or not math.isfinite(capacity):
        if default_capacity is None or default_capacity <= 0:
            stats["removed_missing_capacity"] += 1
            return
        capacity = default_capacity
    u, v = sorted((str(src), str(dst)))
    key = (u, v)
    if key in seen_pairs:
        stats["merged_parallel_channels"] += 1
    seen_pairs.add(key)
    if policy == "sum":
        edges[key] = edges.get(key, 0.0) + capacity
    else:
        edges[key] = max(edges.get(key, 0.0), capacity)


def read_csv_edges(path: Path, args: argparse.Namespace):
    raw_nodes: set[str] = set()
    edges: dict[tuple[str, str], float] = {}
    seen_pairs: set[tuple[str, str]] = set()
    stats = defaultdict(int)
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError(f"{path} has no CSV header")
        src_col, dst_col, cap_col = detect_columns(reader.fieldnames)
        for row in reader:
            stats["raw_edges"] += 1
            src = (row.get(src_col) or "").strip()
            dst = (row.get(dst_col) or "").strip()
            if src:
                raw_nodes.add(src)
            if dst:
                raw_nodes.add(dst)
            add_raw_edge(
                edges,
                seen_pairs,
                src,
                dst,
                parse_capacity(row.get(cap_col) or ""),
                args.default_capacity,
                args.multi_channel_policy,
                stats,
            )
    return raw_nodes, edges, stats


def read_text_snapshot(path: Path) -> str:
    if path.name.endswith(".zst"):
        try:
            import zstandard as zstd
        except ImportError:
            zstd = None
        if zstd is not None:
            with path.open("rb") as handle:
                with zstd.ZstdDecompressor().stream_reader(handle) as reader:
                    return io.TextIOWrapper(reader, encoding="utf-8").read()
        try:
            completed = subprocess.run(
                ["zstd", "-dc", str(path)],
                check=True,
                stdout=subprocess.PIPE,
            )
        except (FileNotFoundError, subprocess.CalledProcessError) as exc:
            raise RuntimeError(
                "Reading .zst snapshots requires either the Python package "
                "'zstandard' or the 'zstd' command-line tool"
            ) from exc
        return completed.stdout.decode("utf-8")
    return path.read_text(encoding="utf-8")


def read_json_edges(path: Path, args: argparse.Namespace):
    data = json.loads(read_text_snapshot(path))
    if not isinstance(data, dict) or "edges" not in data:
        raise ValueError(f"{path} is not the expected LN graph JSON with an 'edges' array")
    raw_nodes = {
        str(node.get("pub_key"))
        for node in data.get("nodes", [])
        if isinstance(node, dict) and node.get("pub_key")
    }
    edges: dict[tuple[str, str], float] = {}
    seen_pairs: set[tuple[str, str]] = set()
    stats = defaultdict(int)
    for edge in data["edges"]:
        if not isinstance(edge, dict):
            continue
        stats["raw_edges"] += 1
        src = str(edge.get("node1_pub") or edge.get("source") or edge.get("src") or "")
        dst = str(edge.get("node2_pub") or edge.get("target") or edge.get("dst") or "")
        if src:
            raw_nodes.add(src)
        if dst:
            raw_nodes.add(dst)
        add_raw_edge(
            edges,
            seen_pairs,
            src,
            dst,
            parse_capacity(str(edge.get("capacity") or "")),
            args.default_capacity,
            args.multi_channel_policy,
            stats,
        )
    return raw_nodes, edges, stats


def read_graphml_edges(path: Path, args: argparse.Namespace):
    tree = ET.parse(path)
    root = tree.getroot()
    ns = {"g": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
    key_names: dict[str, str] = {}
    key_path = ".//g:key" if ns else ".//key"
    for key in root.findall(key_path, ns):
        key_id = key.attrib.get("id", "")
        key_names[key_id] = key.attrib.get("attr.name", key_id).lower()
    node_path = ".//g:node" if ns else ".//node"
    edge_path = ".//g:edge" if ns else ".//edge"
    data_path = "g:data" if ns else "data"
    raw_nodes = {node.attrib.get("id", "") for node in root.findall(node_path, ns) if node.attrib.get("id")}
    edges: dict[tuple[str, str], float] = {}
    seen_pairs: set[tuple[str, str]] = set()
    stats = defaultdict(int)
    for edge in root.findall(edge_path, ns):
        stats["raw_edges"] += 1
        attrs = {
            key_names.get(data.attrib.get("key", ""), data.attrib.get("key", "")).lower(): graphml_text(data.text)
            for data in edge.findall(data_path, ns)
        }
        capacity = None
        for attr in CAPACITY_ATTRS:
            if attr in attrs:
                capacity = parse_capacity(attrs[attr])
                break
        add_raw_edge(
            edges,
            seen_pairs,
            edge.attrib.get("source", ""),
            edge.attrib.get("target", ""),
            capacity,
            args.default_capacity,
            args.multi_channel_policy,
            stats,
        )
    return raw_nodes, edges, stats


def read_gml_edges(path: Path, args: argparse.Namespace):
    tokens = gml_tokens(path.read_text(encoding="utf-8", errors="replace"))
    parsed = []
    index = 0
    while index < len(tokens):
        key = tokens[index]
        value, index = parse_gml_value(tokens, index + 1)
        parsed.append((key, value))
    graph = gml_get(parsed, "graph") or parsed
    id_to_label: dict[str, str] = {}
    raw_nodes: set[str] = set()
    edges: dict[tuple[str, str], float] = {}
    seen_pairs: set[tuple[str, str]] = set()
    stats = defaultdict(int)
    for key, value in graph:
        if key == "node" and isinstance(value, list):
            node_id = gml_get(value, "id")
            label = gml_get(value, "label")
            node = str(label if label is not None else node_id)
            if node_id is not None:
                id_to_label[str(node_id)] = node
            if node:
                raw_nodes.add(node)
    for key, value in graph:
        if key == "edge" and isinstance(value, list):
            stats["raw_edges"] += 1
            src_id = gml_get(value, "source")
            dst_id = gml_get(value, "target")
            capacity = None
            for attr in CAPACITY_ATTRS:
                attr_value = gml_get(value, attr)
                if attr_value is not None:
                    capacity = parse_capacity(str(attr_value))
                    break
            add_raw_edge(
                edges,
                seen_pairs,
                id_to_label.get(str(src_id), str(src_id)),
                id_to_label.get(str(dst_id), str(dst_id)),
                capacity,
                args.default_capacity,
                args.multi_channel_policy,
                stats,
            )
    return raw_nodes, edges, stats


def read_edges(path: Path, args: argparse.Namespace):
    if path.name.endswith(".json") or path.name.endswith(".json.zst"):
        return "json", *read_json_edges(path, args)
    fmt = detected_format(path)
    if fmt == "csv":
        return fmt, *read_csv_edges(path, args)
    if fmt == "graphml":
        return fmt, *read_graphml_edges(path, args)
    return fmt, *read_gml_edges(path, args)


def largest_component(edges: dict[tuple[str, str], float]) -> tuple[set[str], dict[str, set[str]]]:
    adjacency: dict[str, set[str]] = defaultdict(set)
    for u, v in edges:
        adjacency[u].add(v)
        adjacency[v].add(u)
    seen = set()
    best = set()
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
    return best, adjacency


def write_processed_csv(path: Path, edges: dict[tuple[str, str], float], keep: set[str]) -> list[float]:
    path.parent.mkdir(parents=True, exist_ok=True)
    capacities = []
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["src", "dst", "capacity"])
        writer.writeheader()
        for (u, v), capacity in sorted(edges.items()):
            if u in keep and v in keep:
                writer.writerow({"src": u, "dst": v, "capacity": capacity})
                capacities.append(capacity)
    return capacities


def degree_stats(edges: dict[tuple[str, str], float], keep: set[str]):
    degrees = defaultdict(int)
    for u, v in edges:
        if u in keep and v in keep:
            degrees[u] += 1
            degrees[v] += 1
    values = list(degrees.values())
    top10 = sorted(degrees.items(), key=lambda item: (-item[1], item[0]))[:10]
    edge_count = sum(1 for u, v in edges if u in keep and v in keep)
    return {
        "processed_nodes": len(keep),
        "processed_edges": edge_count,
        "average_degree": (2.0 * edge_count / len(keep)) if keep else 0.0,
        "median_degree": float(median(values)) if values else 0.0,
        "max_degree": max(values) if values else 0,
        "top10": top10,
    }


def print_download_instructions() -> None:
    print("No usable local Lightning Network topology snapshot was found.")
    print()
    print("Place a processed snapshot under one of these paths:")
    print("- data/ln/ln_snapshot.gml")
    print("- data/ln/ln_snapshot.graphml")
    print("- data/ln/ln_snapshot.csv")
    print()
    print("Recommended source:")
    print("- https://github.com/Ellariel/ln-data-preparation")
    print("  This repository contains the pipeline for geolocated Lightning Network topology snapshots")
    print("  and is based on lnresearch/topology. Clone it or copy its processed graph snapshots into")
    print("  data/ln/, snapshots/, data/, or data/processed/ in this repository, then rerun:")
    print("  python3 prepare_ln_snapshot.py")
    print()
    print("The lnresearch/topology datasets are raw .gsp.bz2 Lightning gossip streams.")
    print("Those files require parsing raw Lightning gossip messages before they become a graph.")
    print("This script does not fabricate or synthesize topology data from missing inputs.")


def run_smoke_test(output: Path) -> int:
    cmd = [
        sys.executable,
        "run_ln_routing_success.py",
        "--ln-topology-path", str(output),
        "--payment-attempts", "100",
        "--intermediary-min", "1",
        "--intermediary-max", "3",
        "--k-paths", "5",
        "--split-mode", "random",
        "--amount-dist", "uniform",
        "--seeds", "1",
        "--exact-length", "true",
        "--no-balance-update", "true",
    ]
    print()
    print("Running smoke test:")
    print(" ".join(cmd))
    completed = subprocess.run(cmd, cwd=Path.cwd(), check=False)
    return completed.returncode


def main() -> int:
    args = parse_args()
    candidates = candidate_files(args.input)
    print("Local snapshot candidates:")
    for candidate in candidates:
        print(f"- {candidate}")
    if not candidates:
        print_download_instructions()
        return 1

    last_error: Exception | None = None
    for candidate in candidates:
        try:
            fmt, raw_nodes, edges, stats = read_edges(candidate, args)
            if not edges:
                raise ValueError("no valid positive-capacity non-self-loop edges after initial filtering")
            keep, _ = largest_component(edges)
            if not keep:
                raise ValueError("no connected component found")
            output = Path(args.output)
            capacities = write_processed_csv(output, edges, keep)
            dstat = degree_stats(edges, keep)
            print()
            print("LN snapshot preparation report")
            print(f"input file used: {candidate}")
            print(f"input format: {fmt}")
            print(f"output file generated: {output}")
            print(f"raw node count: {len(raw_nodes)}")
            print(f"raw edge/channel count: {stats['raw_edges']}")
            print(f"processed node count: {dstat['processed_nodes']}")
            print(f"processed edge/channel count: {dstat['processed_edges']}")
            print(f"removed self-loops: {stats['removed_self_loops']}")
            print(f"removed zero/missing-capacity edges: {stats['removed_missing_capacity']}")
            print(f"removed missing-endpoint edges: {stats['removed_missing_endpoint']}")
            print(f"merged parallel channels: {stats['merged_parallel_channels']}")
            print(f"multi-channel policy: {args.multi_channel_policy}")
            print(f"default capacity: {args.default_capacity if args.default_capacity is not None else 'not used'}")
            print(f"average degree: {dstat['average_degree']:.6f}")
            print(f"median degree: {dstat['median_degree']:.6f}")
            print(f"maximum degree: {dstat['max_degree']}")
            print(f"median capacity: {float(median(capacities)) if capacities else 0.0:.6f}")
            print(f"top-10 highest-degree nodes: {dstat['top10']}")
            if not args.no_smoke_test:
                return run_smoke_test(output)
            return 0
        except Exception as exc:
            last_error = exc
            print(f"Skipping {candidate}: {exc}")

    print()
    print("No candidate snapshot could be normalized.")
    if last_error:
        print(f"Last error: {last_error}")
    print_download_instructions()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
