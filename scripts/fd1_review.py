"""Resolve blind prefix locators and preserve source events without sending model reasoning."""

from common import canonical, dump, read, sha
from fd1_sources import MODELS, PLAN, PRIVATE, scan_ids


def blind_key():
    runs = [read(p) for p in (PRIVATE / "timelines").glob("*.json")]
    runs.sort(key=lambda r: sha(("blind-FD1|" + r["qid"] + "|" + r["model"]).encode()))
    return {f"B{i:02}": f"{r['case']}-{r['model']}" for i, r in enumerate(runs, 1)}


def load_trace(stem):
    return read(PRIVATE / "timelines" / (stem + ".json"))


def prefix(r, n):
    if not 0 <= n <= len(r["calls"]):
        raise ValueError("Prefix exceeds timeline")
    return {
        "question": r["question"],
        "history": [
            {"tool": c["name"], "arguments": c["arguments_raw"], "response": c["visible"]}
            for c in r["calls"][:n]
        ],
    }


def freeze_early():
    key = blind_key()
    notes = read(PLAN / "first_pass.json")["after_first_search"]
    if set(key) != set(notes):
        raise ValueError("Missing first-pass notes")
    chosen = read(PRIVATE / "chosen.json")
    dump(
        PLAN / "selection.lock.json",
        {
            "scan_hash": sha(canonical(scan_ids())),
            "chosen_order_hash": sha(canonical([r["qid"] for r in chosen])),
            "strata_screened": read(PRIVATE / "strata.json"),
            "selected": [
                {
                    "case": r["case"],
                    "stratum": r["stratum"],
                    "record_sha256": {m: r["scores"][m]["line_sha256"] for m in MODELS},
                }
                for r in chosen
            ],
            "early_prefixes": {
                k: {"run": v, "after_search": 1, "sha256": sha(canonical(prefix(load_trace(v), 1)))}
                for k, v in key.items()
            },
        },
    )


if __name__ == "__main__":
    freeze_early()
