"""Plot the published paired game-level intervals without rerunning any model."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator
from expel_paths import OUT, read


def plot():
    data = read(OUT / "metrics_summary.json")
    assert data["complete"]
    labels = {
        "full_minus_base": "Full ExpeL vs baseline  (E3 − E0)",
        "retrieve_minus_base": "Retrieval alone  (E1 − E0)",
        "insights_minus_base": "Rules alone  (E2 − E0)",
        "rules_with_retrieval": "Rules added to retrieval  (E3 − E1)",
        "retrieval_with_rules": "Retrieval added to rules  (E3 − E2)",
        "interaction": "Rules × retrieval interaction",
    }
    fig, ax = plt.subplots(figsize=(8.6, 3.2), layout="constrained")
    ax.axvline(0, color="#657681", linestyle="--", linewidth=1, zorder=0)
    for i, key in enumerate(labels):
        estimate = data["contrasts"][key]
        low, high = estimate["paired_bootstrap_95_pp"]
        color = "#175c63" if i == 0 else "#385879"
        ax.plot([low, high], [i, i], color=color, lw=2.2, solid_capstyle="round")
        ax.plot(estimate["pp"], i, "o", color=color, ms=7 if i == 0 else 5.5)
    ax.set_yticks(range(len(labels)), labels.values())
    ax.invert_yaxis()
    ax.margins(x=0.10, y=0.15)
    ax.xaxis.set_major_locator(MaxNLocator(nbins=8, integer=True))
    ax.grid(axis="x", color="#dce2e5", linewidth=0.7)
    ax.set_axisbelow(True)
    ax.spines[["right", "top", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0, pad=9)
    ax.set_xlabel("Difference in success rate (percentage points)")
    fig.savefig(OUT / "paired_contrasts.png", dpi=180, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    plot()
