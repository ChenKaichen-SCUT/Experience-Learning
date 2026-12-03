"""Render count-only figures; use a bundled font for a portable graphic."""

import matplotlib

matplotlib.use("Agg")
from collections import Counter

import matplotlib.pyplot as plt
from common import MODELS, REPORT


def render(configs, pairs):
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.axisbelow": True,
        }
    )
    fig, axes = plt.subplots(
        1, 3, figsize=(10, 3.7), sharex=True, sharey=True, layout="constrained"
    )
    families = ["SR", "PC", "EG", "CH", "IP", "EM"]
    for ax, m, title in zip(
        axes, MODELS, ("DeepSeek-V4-Flash", "GPT-OSS-120B", "Qwen3.6-35B")
    ):
        counts = Counter(configs[m, "finder"].values())
        bars = ax.barh(
            families, [counts[k] for k in families], color=["#14686a"] + ["#81a7b1"] * 5
        )
        ax.bar_label(bars, padding=3, fontsize=9)
        ax.set(xlim=(0, 265), title=f"{title}  |  {sum(counts.values())} failed")
        ax.grid(axis="x", color="#dedede", linewidth=0.6)
    axes[0].invert_yaxis()
    fig.supxlabel(
        "Number of judged-incorrect questions in a 630-question evaluation", fontsize=10
    )
    fig.suptitle("Remaining FINDER failures by primary family", fontsize=15)
    fig.savefig(REPORT / "finder_failures.png", dpi=150, metadata={"Software": "FD0"})
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(8.4, 3.0), layout="constrained")
    labels = [
        ("fixed", "Wrong to right", "#167563"),
        ("regressed", "Right to wrong", "#ae5348"),
        ("both_wrong", "Both wrong", "#486179"),
        ("both_correct", "Both right", "#c4d3d4"),
    ]
    selected = [
        r for r in pairs if r["model"] == "deepseek" and r["pair_status"] == "verified"
    ]
    for i, row in enumerate(selected):
        left = 0
        for field, title, color in labels:
            n = row[field]
            ax.barh(
                i,
                n,
                left=left,
                color=color,
                label=title if i == 0 else None,
                height=0.54,
            )
            ax.text(
                left + n / 2,
                i,
                str(n),
                ha="center",
                va="center",
                color="#16202a" if field == "both_correct" else "white",
                fontsize=9,
            )
            left += n
    ax.set(
        yticks=range(len(selected)),
        yticklabels=[
            r["baseline"].replace("vanilla", "Vanilla").replace("hiexp", "HiExp")
            + " → FINDER"
            for r in selected
        ],
        xlim=(0, 630),
        xlabel="Paired questions",
        title="DeepSeek  |  How the same questions were judged",
    )
    ax.invert_yaxis()
    ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.33), frameon=False)
    fig.savefig(REPORT / "deepseek_pairs.png", dpi=150, metadata={"Software": "FD0"})
    plt.close(fig)
