"""Render game-paired and visible-query-clustered intervals from the saved metrics."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from study import OUT, PRIMARY_CONTRASTS, read


def plot():
    m = read(OUT / "metrics_summary.json")
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.8), sharey=True, sharex=True)
    fig.subplots_adjust(left=0.17, right=0.98, bottom=0.27, top=0.83, wspace=0.12)
    for ax, co, name in zip(
        axes,
        ("diagnostic", "independent"),
        ("Previously examined games", "Independent valid_seen games"),
    ):
        metrics = m["cohorts"][co]
        ax.axvline(0, ls="--", lw=0.9, c="#788995")
        for i, (a, b) in enumerate(PRIMARY_CONTRASTS):
            c = metrics["contrasts"][a + " minus " + b]
            for offset, key, color in (
                (-0.1, "paired_game_95_pp", "#185e67"),
                (0.1, "paired_cluster_95_pp", "#a45b31"),
            ):
                lo, hi = c[key]
                ax.plot(
                    [lo, hi], [i + offset] * 2, c=color, lw=2.3, solid_capstyle="round"
                )
                ax.plot(c["pp"], i + offset, "o", color=color, ms=4.5)
        ax.set_title(name + "\n" + str(metrics["games"]) + " games", size=11)
        ax.grid(axis="x", color="#dfe5e9", lw=0.65)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(axis="y", length=0, pad=8)
    axes[0].set_yticks(range(4), [a + " − " + b for a, b in PRIMARY_CONTRASTS])
    axes[0].invert_yaxis()
    fig.supxlabel("Difference in success rate (percentage points)", y=0.12, fontsize=10)
    fig.legend(
        handles=[
            Line2D(
                [0],
                [0],
                color="#185e67",
                marker="o",
                ms=4,
                label="Paired game 95% interval",
            ),
            Line2D(
                [0],
                [0],
                color="#a45b31",
                marker="o",
                ms=4,
                label="Visible-text cluster 95% interval",
            ),
        ],
        loc="lower center",
        ncol=2,
        bbox_to_anchor=(0.5, 0.01),
        frameon=False,
        fontsize=8,
    )
    fig.savefig(OUT / "transfer_intervals.png", dpi=180, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    plot()
