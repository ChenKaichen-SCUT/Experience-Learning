"""Freeze validation-only first attempts and split actor inputs from grading references."""

import re
from collections import Counter
from difflib import SequenceMatcher

from common import LOCAL, ROOT, canonical, dump, read, sha
from fd1_data import decrypt
from fd1_sources import MODELS, PRIVATE, scan_ids, verified_splits
from fd3_sample import stratum
from fd5_sample import projected
from fd6_paths import FD, P, initialize, utc


def selection():
    val = set(verified_splits()["validation"])
    used = {
        r["qid"]
        for p in (
            PRIVATE / "chosen.json",
            LOCAL / "fd3/sample_private.json",
            LOCAL / "fd5/sample_private.json",
        )
        for r in read(p)
    }
    for st in ("fd2", "fd3", "fd4", "fd5"):
        used.update(
            read(p)["qid"] for p in (LOCAL / st / "scoring").glob("*.gold.json")
        )
    raw = read(PRIVATE / "scores_private.json")
    review = read(ROOT / "protocol/fd1/grade_review.json")
    cls = {
        q: stratum(
            [review.get(f"S{i:02}-{m}", [raw[q][m]["outcome"]])[0] for m in MODELS]
        )
        for i, q in enumerate(scan_ids(), 1)
    }
    for q, v in read(LOCAL / "fd3/screen.json").items():
        cls[q] = stratum([v.get(m, {}).get("outcome", "unknown") for m in MODELS])
    pool = val - used
    counts = Counter(cls.get(q, "unstratified") for q in pool)
    order = lambda q: sha(("FD6-v1|new|" + q).encode())
    chosen = []
    for i, slot in enumerate(
        (
            "both_incorrect",
            "both_incorrect",
            "mixed",
            "both_correct",
            "both_incorrect",
            "both_incorrect",
        ),
        1,
    ):
        opts = [q for q in pool if cls.get(q) == slot] or [
            q for q in pool if q not in cls
        ]
        q = min(opts, key=order)
        pool.remove(q)
        chosen.append(
            {
                "case": f"N{i:02d}",
                "qid": q,
                "requested": slot,
                "stratum": cls.get(q, "unstratified"),
                "order": sorted(
                    "OABCPH", key=lambda a: sha(f"FD6-v1|arm|{q}|{a}".encode())
                ),
            }
        )
    return chosen, used, dict(counts)


def freeze():
    initialize()
    path = P / "sample_manifest.redacted.json"
    if path.exists():
        return read(path)
    chosen, used, counts = selection()
    cache = {}
    for p in (
        PRIVATE / "projected_encrypted.json",
        LOCAL / "fd3/new_validation_encrypted.json",
        LOCAL / "fd3/fallback_encrypted.json",
    ):
        cache.update(read(p))
    needed = {c["qid"] for c in chosen} - set(cache)
    n = 0
    if needed:
        more, n = projected(needed)
        cache.update(more)
    old = [decrypt(cache[q]["query"]) for q in used if q in cache]
    for st in ("fd2", "fd3", "fd4", "fd5"):
        old.extend(
            read(p)["question"] for p in (LOCAL / st / "runs").glob("*.input.json")
        )

    def norm(q):
        return " ".join(re.findall(r"\w+", q.casefold()))

    out = []
    for row in chosen:
        q = row["qid"]
        c = row["case"]
        text = decrypt(cache[q]["query"])
        sim = max(
            SequenceMatcher(None, norm(o), norm(text), autojunk=False).ratio()
            for o in old
        )
        if sim >= 0.85:
            raise RuntimeError("Duplicate requires review before dispatch")
        old.append(text)
        dump(FD / "cases" / (c + ".input.json"), {"question": text})
        dump(
            FD / "scoring" / (c + ".gold.json"), {"target": decrypt(cache[q]["answer"])}
        )
        out.append(
            {k: v for k, v in row.items() if k != "qid"}
            | {
                "qid_sha256": sha(q.encode()),
                "question_sha256": sha(text.encode()),
                "max_similarity": round(sim, 5),
            }
        )
    dump(FD / "cases/selection.json", chosen)
    dump(
        path,
        {
            "cases": out,
            "excluded": len(used),
            "excluded_sha256": sha(canonical(sorted(used))),
            "eligible": counts,
            "validation_size": 100,
            "new_projection_bytes": n,
            "frozen_utc": utc(),
        },
    )
    return read(path)


if __name__ == "__main__":
    freeze()
