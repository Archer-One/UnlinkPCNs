#!/usr/bin/env python3
"""Read-only receipt, gas, source and payout checks; no EVM or network needed."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SETTLED = "0x2a20f8d2d0f487a3016d77037b3c5768216a3dc76401d33abf5dc381af7171cb"
FINALIZED = "0xdc254c2f4c0256f1dbcdc461e17730da5bb7b777632b4f0cf574121de971c67b"
CASH = "0x23bb3fe308cfc2a4283f6d357369495e71e41a2e6cd482491a25d1c827fb40ae"
PRIMARY = {"user-close-recovery", "relay-close-recovery", "user-close-timeout", "relay-close-timeout"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    raw = HERE / "gas.jsonl"
    records = [json.loads(line) for line in raw.read_text().splitlines()]
    summary = json.loads((HERE / "summary.json").read_text())
    validation = json.loads((HERE / "validation.json").read_text())
    require(records[0]["type"] == "configuration" and records[-1]["type"] == "complete",
            "Incomplete execution log")
    config = records[0]
    require(Counter(r["type"] for r in records)["configuration"] == 1, "Repeated configuration")
    require(all(r["type"] in {"configuration", "transaction", "assertion", "complete"} for r in records),
            "Unexpected or failed log record")
    require(summary["raw_sha256"] == validation["raw_sha256"] == digest(raw), "Raw log hash differs")
    require(config["source_sha256"] == summary["source_sha256"] == validation["source_sha256"],
            "Source inventories differ")
    for name, expected in config["source_sha256"].items():
        require(name.startswith("benchmark/") and ".." not in Path(name).parts, "Invalid source path")
        require(digest(ROOT / name) == expected, "Changed execution source: " + name)
    require(config["environment"] == summary["environment"] == validation["environment"],
            "Environment records differ")
    bounds = config["time_bounds_ms"]
    require(bounds["response"] > bounds["lifetime"] + bounds["synchronization"] + 2 * bounds["inclusion"],
            "Response window does not cover the original recovery horizon")
    require(summary["unit"] == "gas" and summary["deployment_excluded"] is True
            and summary["samples_per_scenario"] == 1, "Invalid gas interpretation")
    table = subprocess.run([sys.executable, "-I", "-B", str(HERE / "render_table.py")],
                           capture_output=True, text=True, check=True).stdout
    require(table == (HERE / "gas-table.tex").read_text(), "Paper gas table differs from receipt aggregates")
    require(validation["passed"] is True and records[-1]["passed"] is True, "Execution did not pass")
    require(0 < validation["runtime_code_bytes"] <= 24576, "Runtime exceeds the EVM code-size limit")
    require(re.fullmatch(r"[0-9a-f]{64}", validation["runtime_bytecode_sha256"]) is not None,
            "Invalid deployed-code fingerprint")
    assertions = [r for r in records if r["type"] == "assertion"]
    require(all(r["passed"] is True for r in assertions), "Failed assertion")
    require([{k: v for k, v in r.items() if k != "type"} for r in assertions] == validation["assertions"],
            "Assertion inventory differs")
    require(records[-1]["assertions"] == len(assertions), "Assertion count differs")
    scenarios = {s["id"]: s for s in validation["scenarios"]}
    aggregates = {s["id"]: s for s in summary["scenarios"]}
    require(len(scenarios) == len(validation["scenarios"]) == records[-1]["scenarios"],
            "Scenario coverage differs")
    require(set(scenarios) == set(aggregates), "Gas and validation scenarios differ")
    require({k for k, s in scenarios.items() if s["category"] == "primary"} == PRIMARY,
            "Missing primary close/recovery/timeout scenario")
    transactions = [r for r in records if r["type"] == "transaction"]
    require(len({r["transaction_hash"] for r in transactions}) == len(transactions), "Repeated transaction")
    last_block = -1
    events = defaultdict(list)
    for row in transactions:
        receipt = row["receipt"]
        require(re.fullmatch(r"0x[0-9a-fA-F]{64}", row["transaction_hash"]) is not None,
                "Invalid transaction hash")
        require(row["status"] == row["expected_status"] == int(receipt["status"], 16), "Receipt status differs")
        require(row["status"] in (0, 1) and row["gas_used"] > 0, "Invalid receipt quantity")
        require(row["gas_used"] == int(receipt["gasUsed"], 16), "Gas differs from receipt")
        require(int(row["effective_gas_price_wei"]) == int(receipt["effectiveGasPrice"], 16),
                "Gas price differs from receipt")
        require(receipt["transactionHash"] == row["transaction_hash"], "Receipt transaction differs")
        require(row["block_number"] == int(receipt["blockNumber"], 16) > last_block,
                "Invalid transaction ordering")
        last_block = row["block_number"]
        require(row["scenario"] in scenarios or row["purpose"] == "deployment", "Unknown receipt scenario")
        require(row["status"] == 1 or receipt["logs"] == [], "Reverted transaction contains events")
        for event in receipt["logs"]:
            require(event["address"].lower() == validation["contract_address"].lower(), "Unexpected event source")
            require(event["transactionHash"] == row["transaction_hash"] and
                    int(event["blockNumber"], 16) == row["block_number"], "Event receipt differs")
            events[row["scenario"]].append((row, event))
    deployments = [t for t in transactions if t["purpose"] == "deployment"]
    require(len(deployments) == 1 and deployments[0]["status"] == 1, "Expected one successful deployment")
    require(summary["deployment_gas"] == deployments[0]["gas_used"], "Deployment gas differs")
    for name, scenario in scenarios.items():
        rows = [t for t in transactions if t["scenario"] == name]
        measured = [t for t in rows if t["purpose"] == "measurement" and t["status"] == 1]
        stages = defaultdict(int)
        for row in measured:
            stages[row["stage"]] += row["gas_used"]
        reported = aggregates[name]
        require(reported["stage_gas"] == dict(stages), name + ": phase gas differs")
        for field, expected in {
            "samples": 1,
            "category": scenario["category"],
            "measurement_transactions": len(measured),
            "total_successful_measurement_gas": sum(t["gas_used"] for t in measured),
            "validation_success_gas": sum(t["gas_used"] for t in rows if t["purpose"] == "validation" and t["status"] == 1),
            "reverted_gas": sum(t["gas_used"] for t in rows if t["status"] == 0),
            "reverted_transactions": sum(t["status"] == 0 for t in rows),
        }.items():
            require(reported[field] == expected, name + ": aggregate differs: " + field)
        require(scenario["passed_assertions"] == sum(r["scenario"] == name for r in assertions),
                name + ": assertion count differs")
        total = 0
        actor_funding, actor_payout = defaultdict(int), defaultdict(int)
        for channel in scenario["channels"]:
            matches = [(r, e) for r, e in events[name] if e["topics"][0] == SETTLED
                       and e["topics"][1].lower() == channel["channel_id"].lower()]
            require(len(matches) == 1, name + ": missing or repeated payout event")
            row, event = matches[0]
            data = event["data"][2:]
            require(len(data) == 128, "Malformed payout event")
            left, right = int(data[:64], 16), int(data[64:], 16)
            require((left, right) == (channel["user_payout_wei"], channel["relay_payout_wei"]),
                    name + ": payout differs from emitted event")
            require(left + right == channel["funded_wei"], name + ": collateral not conserved")
            require(row["block_timestamp"] * 1000 > channel["response_deadline_ms"], "Premature payout")
            require(channel["drain_at_ms"] == channel["close_at_ms"] + bounds["lifetime"] +
                    bounds["synchronization"] + bounds["inclusion"], "Drain deadline differs")
            require(channel["response_deadline_ms"] == channel["close_at_ms"] + bounds["response"],
                    "Response deadline differs")
            total += left + right
            user, relay = channel["user"].lower(), channel["relay"].lower()
            # The documented fixtures fund each blinded recipient with 85/170
            # and every other channel with 127/128, before any transfers.
            user_funding = 85 if channel["channel"] == "payee" else 127
            actor_funding[user] += user_funding
            actor_funding[relay] += 255 - user_funding
            actor_payout[user] += left
            actor_payout[relay] += right
        require(total == scenario["funded_wei"] == scenario["paid_wei"] and
                scenario["remaining_contract_escrow_wei"] == 0, name + ": total escrow differs")
        accounting = scenario["actor_accounting"]
        require(len({a["address"].lower() for a in accounting}) == len(accounting), "Repeated actor")
        require(set(actor_funding) <= {a["address"].lower() for a in accounting}, "Missing funded actor")
        for actor in accounting:
            address = actor["address"].lower()
            require(actor["funded_wei"] == actor_funding[address] and
                    actor["payout_wei"] == actor_payout[address] and
                    actor["net_wei"] == actor_payout[address] - actor_funding[address],
                    name + ": per-actor accounting differs")
        require(sum(a["net_wei"] for a in accounting) == 0, name + ": actor net amounts do not balance")
        finalized = [e for _, e in events[name] if e["topics"][0] == FINALIZED
                     and e["topics"][1].lower() == scenario["payment_id"].lower()]
        accepted = [e for _, e in events[name] if e["topics"][0] == CASH
                    and e["topics"][1].lower() == scenario["payment_id"].lower()]
        require(len(finalized) == int(scenario["final_payment"]["finalized"]), "Finalization event count differs")
        require(len(accepted) == int(scenario["final_payment"]["cashed"]), "Cash event count differs")
        if name in PRIMARY:
            require(scenario["relays"] == 3 and len(scenario["channels"]) == 4 and total == 1020,
                    name + ": primary topology differs")
            require(scenario["native_range_proof_bytes"] == 1162, "Native BP++ evidence size differs")
            payer = next(ch for ch in scenario["channels"] if ch["channel"] == "payer")
            payee = next(ch for ch in scenario["channels"] if ch["channel"] == "payee")
            success = name.endswith("recovery")
            require((payer["user_payout_wei"], payee["user_payout_wei"], payer["selected_version"])
                    == ((124, 88, 1) if success else (127, 85, 0)), name + ": primary state transition differs")
    return {"passed": True, "scenarios": len(scenarios), "primary_scenarios": len(PRIMARY),
            "assertions": len(assertions), "transactions": len(transactions),
            "source_files_checked": len(config["source_sha256"]),
            "gas_and_payout_events_recomputed": True,
            "scope": "Checks archived local-EVM receipt consistency and calculations; does not independently authenticate execution or establish anonymity or Tor transport."}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
