#!/usr/bin/env python3
"""Verify the archived local-EVM gas observations underlying the paper table.

Standard library only. Reads existing files and never runs or changes a chain.
"""
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
import hashlib
import json
import re

HERE = Path(__file__).resolve().parent
EXPECTED = {
    "UnlinkPCN": {
        "file": "raw/gas.jsonl",
        "sha256": "98f42bc17f6ec08f49a482cb83b6f6d72360af2a376a433051b1f2ed6ef0f83d",
        "claim": "user_claim", "grouping": ["batch"],
        "deployment": 1096361,
        "means": ("305517.6", "623425.7", "928943.3"),
    },
    "AMHL-ECDSA": {
        "file": "raw/amhl-ecdsa-gas.jsonl",
        "sha256": "fb1eb6c75e634e874b096fd0456c2c67b505460dc629d9e58838f22d22e107b9",
        "claim": "submit_final_signature", "grouping": ["batch", "edge"],
        "deployment": 629322,
        "means": ("168664.6", "154261.0", "322925.6"),
    },
}
OPEN = ["user_fund", "relay_fund_activate"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify():
    summary = json.loads((HERE / "summary.json").read_text(), parse_float=Decimal)
    require(summary["table_label"] == "tab:gas", "Unexpected paper table label")
    require(summary["units"] == "gas", "Unexpected units")
    require(summary["deployment_included"] is False, "Deployment must be excluded")
    require(summary["samples_per_scheme"] == 10, "Expected ten lifecycles per scheme")
    require(set(summary["schemes"]) == set(EXPECTED), "Unexpected schemes")
    results = {}
    for scheme, spec in EXPECTED.items():
        file = HERE / spec["file"]
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        require(digest == spec["sha256"], scheme + ": original log hash differs")
        rows = [json.loads(line) for line in file.read_text().splitlines()]
        require(len(rows) == 51, scheme + ": expected 51 records")
        require(rows[0]["op"] == "deployment", scheme + ": missing initial deployment")
        require(rows[0]["gas"] == spec["deployment"], scheme + ": deployment gas differs")
        require(rows[0]["compiler"] == "0.8.30+commit.73712a01.Emscripten.clang",
                scheme + ": unexpected compiler")
        close = ["close_request", spec["claim"], "payout"]
        operations = OPEN + close
        require(Counter(r["op"] for r in rows) ==
                {"deployment": 1, **{op: 10 for op in operations}},
                scheme + ": unexpected operation counts")
        groups = defaultdict(list)
        transaction_hashes = set()
        for row in rows[1:]:
            require(type(row["gas"]) is int and row["gas"] > 0,
                    scheme + ": invalid gas observation")
            require(re.fullmatch(r"0x[0-9a-fA-F]{64}", row["tx_hash"]) is not None,
                    scheme + ": malformed transaction hash")
            require(row["tx_hash"] not in transaction_hashes, scheme + ": duplicate transaction")
            transaction_hashes.add(row["tx_hash"])
            groups[tuple(row[k] for k in spec["grouping"])].append(row)
        expected_groups = ({(i,) for i in range(10)} if scheme == "UnlinkPCN" else
                           {(i, edge) for i in range(5) for edge in range(2)})
        require(set(groups) == expected_groups, scheme + ": unexpected lifecycle coverage")
        values = {"open": [], "close": [], "total": []}
        for key, group in sorted(groups.items()):
            require(Counter(r["op"] for r in group) == {op: 1 for op in operations},
                    scheme + ": incomplete lifecycle " + str(key))
            by_op = {r["op"]: r["gas"] for r in group}
            opened, closed = sum(by_op[op] for op in OPEN), sum(by_op[op] for op in close)
            values["open"].append(opened)
            values["close"].append(closed)
            values["total"].append(opened + closed)
        reported = summary["schemes"][scheme]
        for field, expected in {
            "raw_file": spec["file"], "raw_sha256": digest,
            "raw_records": 51, "lifecycle_count": 10,
            "group_by": spec["grouping"], "open_operations": OPEN,
            "close_operations": close, "deployment_gas_excluded": spec["deployment"],
            "operation_sums": {op: sum(r["gas"] for r in rows[1:] if r["op"] == op)
                               for op in operations},
        }.items():
            require(reported[field] == expected, scheme + ": summary mismatch: " + field)
        means = {}
        for metric, paper_mean in zip(("open", "close", "total"), spec["means"]):
            observations = values[metric]
            mean = Decimal(sum(observations)) / Decimal(len(observations))
            require(mean == Decimal(paper_mean), scheme + ": paper mean differs: " + metric)
            expected = {"sum": sum(observations), "mean": mean,
                        "min": min(observations), "max": max(observations)}
            require(reported[metric] == expected, scheme + ": summary differs: " + metric)
            means[metric] = str(mean)
        results[scheme] = means
    return {"passed": True, "table_label": "tab:gas", "units": "gas",
            "raw_records": 102, "lifecycles_per_scheme": 10,
            "deployment_excluded": True, "verified_means": results}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
