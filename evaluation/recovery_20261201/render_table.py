#!/usr/bin/env python3
"""Print the paper's local-EVM gas table from summary.json without modifying files."""
from pathlib import Path
import json


def render(summary):
    scenarios = {s["id"]: s for s in summary["scenarios"]}
    lines = [r"\begin{table}[!htbp]", r"\centering\footnotesize",
             r"\setlength{\tabcolsep}{1pt}", r"\renewcommand{\arraystretch}{1.12}",
             r"\caption{Gas for composed pending-payment closure: one execution per scenario, three relays and four funded channels. Deployment and validation-only transactions are excluded.}",
             r"\label{tab:recovery-gas}",
             r"\begin{tabular*}{\columnwidth}{@{\extracolsep{\fill}}lrrrr@{}}",
             r"\toprule", r"Close/branch & Register$^a$ & Resolve$^b$ & Settle$^c$ & Total \\",
             r"\midrule"]
    for name, label in [("user-close-recovery", "User/recover"),
                        ("relay-close-recovery", "Relay/recover"),
                        ("user-close-timeout", "User/expire"),
                        ("relay-close-timeout", "Relay/expire")]:
        row = scenarios[name]
        stages = row["stage_gas"]
        register = stages["funding"] + stages["registration"]
        settle = stages["close"] + stages["claim"] + stages["payout"]
        resolve = sum(stages.values()) - register - settle
        total = row["total_successful_measurement_gas"]
        if register + resolve + settle != total:
            raise ValueError("Gas categories do not sum to scenario total")
        lines.append(label + " & " + " & ".join(f"{n:,}" for n in (register, resolve, settle, total)) + r" \\")
    lines += [r"\bottomrule", r"\end{tabular*}",
              r"\par\vspace{2pt}\raggedright $^a$Funding, activation and signed-lock registration. $^b$Recovery, synchronization and Cash, or expiry. $^c$Close requests, balance claims and payouts.",
              r"\end{table}"]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(render(json.loads((Path(__file__).resolve().parent / "summary.json").read_text())), end="")
