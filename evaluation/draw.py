#!/usr/bin/env python3
"""Plot actual observed configurations from summary.json."""
from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

HERE = Path(__file__).resolve().parent
DATA = json.loads((HERE / "summary.json").read_text())
OUT = HERE / "figures"
OUT.mkdir(exist_ok=True)
plt.rcParams.update({
    "font.family": "STIXGeneral", "font.size": 6.5, "axes.labelsize": 6.5,
    "xtick.labelsize": 6, "ytick.labelsize": 6, "axes.linewidth": .7,
    "pdf.fonttype": 42, "svg.fonttype": "none", "svg.hashsalt": "unlink-live-tor-20261125",
    "axes.spines.top": True, "axes.spines.right": True,
    "axes.spines.left": True, "axes.spines.bottom": True,
})
PLOTS = [
    ("efficiency-path-compact", "path", "k", [1, 3, 6, 10],
     "mean_completion_ms", 1000, "Intermediaries", "Mean completion time (s)"),
    ("efficiency-batch-compact", "batch", "n", [20, 40, 60],
     "total_completion_ms", 1000, "Payments", "Cumulative completion time (s)"),
    ("communication-path-compact", "path", "k", [1, 3, 6, 10],
     "mean_bytes", 1000, "Intermediaries", "Per-payment data (kB)"),
    ("communication-batch-compact", "batch", "n", [20, 40, 60],
     "total_bytes", 1e6, "Payments", "Total data (MB)"),
]
for filename, group, key, xs, metric, scale, xlabel, ylabel in PLOTS:
    fig, ax = plt.subplots(figsize=(1.68, 1.45))
    fig.subplots_adjust(left=.25, right=.97, bottom=.24, top=.97)
    for protocol, label, color, marker, linestyle in [
        ("unlink-bp++", "UnlinkPCN", "#1F77B4", "o", "-"),
        ("amhl-ecdsa-sequential-ack", "AMHL-ECDSA", "#D97732", "s", "--"),
    ]:
        ys = [next(row[metric] / scale for row in DATA[group]
                   if row["protocol"] == protocol and row[key] == x) for x in xs]
        ax.plot(xs, ys, label=label, color=color, marker=marker, linestyle=linestyle,
                linewidth=.85, markersize=2.5, markerfacecolor="white", markeredgewidth=.65)
    ax.set(xlabel=xlabel, ylabel=ylabel, xticks=xs)
    ax.set_ylim(0, max(max(line.get_ydata()) for line in ax.lines) * 1.25)
    ax.margins(x=.055, y=.13)
    if filename == "efficiency-batch-compact":
        ax.yaxis.label.set_size(5.8)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=4))
    ax.grid(color="#D9DDE2", linestyle=":", linewidth=.55)
    ax.set_axisbelow(True)
    ax.tick_params(direction="in", top=False, right=False, length=2, width=.5)
    ax.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#D5D5D5",
              framealpha=.95, fontsize=5.4, handlelength=1.3, borderpad=.3)
    for ext in ["pdf", "png", "svg"]:
        metadata = {"CreationDate": None, "ModDate": None} if ext == "pdf" else (
            {"Date": None} if ext == "svg" else {})
        fig.savefig(OUT / (filename + "." + ext), dpi=400, metadata=metadata)
    plt.close(fig)
print("Wrote four figures in PDF, PNG and SVG formats from 1,040 observed payments.")
