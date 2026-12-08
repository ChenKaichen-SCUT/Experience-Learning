"""Render the complete measured position matrix, including distinct unchanged outcomes and ineligible cells."""

from common2 import OUT, lines, rows_csv


def draw():
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from matplotlib.colors import BoundaryNorm, ListedColormap
    from matplotlib.patches import Patch

    m = rows_csv(OUT / "transfer_matrix.csv")
    source = sorted({r["source_trajectory_id"] for r in m})
    targets = [
        r["target_task_id"] for r in lines(OUT / "experience_target_catalog.jsonl")
    ]
    matrix = {
        (r["source_trajectory_id"], r["target_task_id"], int(r["example_position"])): r[
            "outcome_pair"
        ]
        for r in m
    }
    colors = ["#eeeeea", "#ac402c", "#b1b9c1", "#586a7c", "#007f74"]
    names = ["Ineligible", "Loss", "Both failed", "Both won", "Gain"]
    mapping = {"loss": 1, "both_fail": 2, "both_win": 3, "gain": 4}
    cmap = ListedColormap(colors)
    fig, axes = plt.subplots(2, 2, figsize=(16, 9.4), sharey=True)
    fig.subplots_adjust(
        top=0.89, bottom=0.12, left=0.08, right=0.99, wspace=0.045, hspace=0.25
    )
    for j in (1, 2):
        for ci, cohort in enumerate(("U", "V")):
            ids = [t for t in targets if t.startswith(cohort)]
            values = np.array(
                [[mapping.get(matrix.get((h, t, j)), 0) for t in ids] for h in source]
            )
            ax = axes[j - 1, ci]
            ax.imshow(
                values,
                aspect="auto",
                interpolation="nearest",
                cmap=cmap,
                norm=BoundaryNorm(np.arange(-0.5, 5), 5),
            )
            ax.set_yticks(range(len(source)), source, fontsize=6.8)
            ticks = [0, *range(19, len(ids), 20), len(ids) - 1]
            ax.set_xticks(
                list(dict.fromkeys(ticks)),
                [ids[k] for k in dict.fromkeys(ticks)],
                fontsize=8,
            )
            ax.tick_params(length=0, pad=3)
            ax.set_title(
                f"{'valid_unseen' if cohort == 'U' else 'valid_seen'}   |   {len(ids)} targets   |   position {j}",
                fontsize=11,
            )
            for spine in ax.spines.values():
                spine.set_visible(False)
    fig.suptitle(
        "Observed change from the same target’s ordered static control",
        fontsize=16,
        y=0.97,
    )
    fig.legend(
        [Patch(facecolor=color) for color in colors],
        names,
        loc="lower center",
        ncol=5,
        frameon=False,
        bbox_to_anchor=(0.5, 0.035),
    )
    fig.savefig(OUT / "transfer_matrix.png", dpi=160, metadata={"Software": "ExpeL-2"})
    plt.close(fig)


if __name__ == "__main__":
    import sys
    from pathlib import Path

    if len(sys.argv) > 1:
        OUT = Path(sys.argv[1])
    draw()
