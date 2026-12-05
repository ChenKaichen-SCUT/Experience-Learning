"""Question-only deterministic admission. Only the custodian opens the withheld validation packets."""

import re
from difflib import SequenceMatcher

from fd1_data import decrypt
from fd1_sources import PRIVATE, scan_ids, verified_splits
from fd5_sample import projected
from fd9_common import (
    FD,
    LOCAL,
    ROOT,
    P,
    digest,
    lock,
    manifest,
    read,
    require_seal,
    setup,
    sha,
    time_lock,
    verified_asset,
)


def normalize(q):
    return " ".join(re.findall(r"\w+", q.casefold()))


def history():
    prior = read(ROOT / "protocol/fd8/new_queue.json")
    hashes = set(prior["exclusions"]) | {x["qid_sha256"] for x in prior["cases"]}
    ids = set(scan_ids()) | set(read(LOCAL / "fd3/screen.json"))
    raw = []
    for p in (
        PRIVATE / "chosen.json",
        LOCAL / "fd3/sample_private.json",
        LOCAL / "fd5/sample_private.json",
        LOCAL / "fd6/cases/selection.json",
        LOCAL / "fd7/cases/selection.json",
    ):
        ids.update(str(row["qid"]) for row in read(p))
    for home in [*(LOCAL / f"fd{s}" for s in range(1, 8)), LOCAL / "parallel_runs/fd8"]:
        for p in (home / "scoring").glob("*.gold.json"):
            rec = read(p)
            if rec.get("qid") is not None:
                ids.add(str(rec["qid"]))
        for folder in ("runs", "cases", "timelines"):
            raw.extend(
                read(p)["question"] for p in (home / folder).glob("*.input.json")
            )
    hashes.update(sha(q.encode()) for q in ids)
    cache = {}
    for f in [
        PRIVATE / "projected_encrypted.json",
        LOCAL / "fd3/new_validation_encrypted.json",
        LOCAL / "fd3/fallback_encrypted.json",
        LOCAL / "fd7/reviewer/val_projection.json",
        *(LOCAL / "parallel_runs/fd8/reviewer").glob("projection-*.json"),
    ]:
        if f.exists():
            cache.update(read(f))
    raw.extend(
        decrypt(rec["query"]) for q, rec in cache.items() if sha(q.encode()) in hashes
    )
    return hashes, ids, sorted({normalize(q) for q in raw}), cache


def select():
    setup()
    if (P / "sample_manifest.redacted.json").exists():
        return manifest()
    splits = verified_splits()
    old, _ids, known, cache = history()
    seen = list(known)
    chosen = {}
    rows = []
    skips = []
    fetched = []
    for split, prefix, n in [("learn", "S", 30), ("validation", "V", 24)]:
        order = sorted(
            (q for q in splits[split] if sha(q.encode()) not in old),
            key=lambda q: (sha(("FD9-v1|" + split + "|" + q).encode()), q),
        )
        i = 0
        while order and i < n:
            batch = order[: n - i]
            del order[: len(batch)]
            missing = set(batch) - cache.keys()
            if missing:
                path = (
                    FD
                    / "custodian"
                    / ("encrypted-" + digest(sorted(missing))[:20] + ".json")
                )
                if not path.exists():
                    val, size = projected(missing)
                    lock(path, {"rows": val, "bytes": size})
                val = read(path)
                cache.update(val["rows"])
                fetched.append(
                    {
                        "sha256": digest(val["rows"]),
                        "bytes": val["bytes"],
                        "items": len(val["rows"]),
                    }
                )
            for q in batch:
                text = decrypt(cache[q]["query"])
                t = normalize(text)
                score = max(
                    (SequenceMatcher(None, x, t, autojunk=False).ratio() for x in seen),
                    default=0.0,
                )
                if not t or score >= 0.85:
                    skips.append(
                        {
                            "qid_sha256": sha(q.encode()),
                            "split": split,
                            "reason": "near_duplicate_or_empty",
                            "similarity": score,
                        }
                    )
                    continue
                i += 1
                c = f"{prefix}{i:02d}"
                seen.append(t)
                chosen[c] = {
                    "qid": q,
                    "query": cache[q]["query"],
                    "answer": cache[q]["answer"],
                }
                arms = ["N", "K", "F", "L"]
                j = (i - 1) % 4
                rows.append(
                    {
                        "case": c,
                        "split": split,
                        "cohort": "validation"
                        if prefix == "V"
                        else "source-core"
                        if i <= 24
                        else "source-reserve",
                        "qid_sha256": sha(q.encode()),
                        "question_sha256": sha(text.encode()),
                        "order": arms[j:] + arms[:j]
                        if prefix == "V"
                        else ["r1", "r2", "r3"],
                        "max_previous_similarity": round(score, 6),
                    }
                )
                if prefix == "S":
                    lock(FD / "cases" / (c + ".input.json"), {"question": text})
    assert len([r for r in rows if r["split"] == "learn"]) == 30
    lock(FD / "custodian/selected.enc.json", chosen)
    lock(
        P / "exposure_audit.json",
        {
            "official_split_fingerprints": read(ROOT / "reports/fd0/inventory.json")[
                "split_fingerprints"
            ],
            "prior_excluded_validation_ids": sum(
                sha(q.encode()) in old for q in splits["validation"]
            ),
            "prior_identified_learn_ids": sum(
                sha(q.encode()) in old for q in splits["learn"]
            ),
            "excluded_sha256": sorted(old),
            "available_prior_texts": len(known),
            "id_only_legacy_reserves": 5,
            "dedup": "Normalized exact and SequenceMatcher with autojunk=False >= 0.85, across prior available questions, selected learn and validation questions.",
            "skipped": skips,
            "new_encrypted_projections": fetched,
            "test_items_opened": 0,
            "selected_while_outcome_blind": True,
        },
    )
    return time_lock(
        P / "sample_manifest.redacted.json",
        {
            "cases": rows,
            "source_salt": "FD9-v1|learn|",
            "validation_salt": "FD9-v1|validation|",
            "source_core": 24,
            "source_reserve": 6,
            "validation_planned": sum(r["split"] == "validation" for r in rows),
            "withheld_validation_questions": 100
            - sum(sha(q.encode()) in old for q in splits["validation"])
            - sum(r["split"] == "validation" for r in rows)
            - sum(r["split"] == "validation" for r in skips),
        },
    )


def release_inputs(phase, *, answers):
    if phase == "validation":
        verified_asset()
    if answers:
        require_seal(phase)
    data = read(FD / "custodian/selected.enc.json")
    for r in manifest()["cases"]:
        if r["cohort"] != phase:
            continue
        c = r["case"]
        if answers:
            lock(
                FD / "scoring" / (c + ".gold.json"),
                {"target": decrypt(data[c]["answer"])},
            )
        else:
            lock(
                FD / "cases" / (c + ".input.json"),
                {"question": decrypt(data[c]["query"])},
            )


if __name__ == "__main__":
    result = select()
    print(
        "Frozen source and validation slots",
        len(result["cases"]),
        result["validation_planned"],
    )
