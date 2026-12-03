"""Rebuild the deterministic validation-only sample using previously graded external finals."""

import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher

import pyarrow.parquet as pq
from common import BCP_REV, LOCAL, ROOT, canonical, dump, read, sha
from download_public import BCP_REPO, ProjectedFile, fetch
from fd1_data import decrypt
from fd1_sources import MODELS, PRIVATE, scan_ids, verified_splits
from fd3_sample import stratum
from fd5_paths import FD, P, iso

SLOTS = (
    "both_incorrect",
    "both_correct",
    "mixed",
    "both_incorrect",
    "both_correct",
    "mixed",
)


def order(q):
    return sha(("FD5-v1|sample|" + q).encode()), q


def selection():
    val = set(verified_splits()["validation"])
    assert len(val) == 100
    excluded = {
        r["qid"]
        for p in (PRIVATE / "chosen.json", LOCAL / "fd3/sample_private.json")
        for r in read(p)
    }
    for p in (LOCAL / "fd2/scoring").glob("V*.gold.json"):
        assert read(p)["qid"] in excluded
    raw = read(PRIVATE / "scores_private.json")
    review = read(ROOT / "protocol/fd1/grade_review.json")
    classified = {}
    for i, q in enumerate(scan_ids(), 1):
        classified[q] = stratum(
            [review.get(f"S{i:02}-{m}", [raw[q][m]["outcome"]])[0] for m in MODELS]
        )
    for q, v in read(LOCAL / "fd3/screen.json").items():
        classified[q] = stratum(
            [v.get(m, {}).get("outcome", "unknown") for m in MODELS]
        )
    pool = val - excluded
    out = []
    for i, slot in enumerate(SLOTS, 1):
        options = (
            [q for q in pool if classified.get(q) == slot]
            or [q for q in pool if q not in classified]
            or list(pool)
        )
        if not options:
            break
        q = min(options, key=order)
        pool.remove(q)
        out.append(
            {
                "case": f"F{i:02}",
                "qid": q,
                "stratum": classified.get(q, "unstratified"),
                "requested": slot,
                "external_final_only_seen": q in classified,
            }
        )
    return (
        excluded,
        out,
        dict(Counter(classified.get(q, "unstratified") for q in val - excluded)),
    )


def projected(wanted):
    """Request pinned ID/meta ranges first, then only encrypted question/answer chunks of matching shards."""
    old = {s["path"]: s["ranges"] for s in read(PRIVATE / "projection_receipts.json")}

    def shard(s):
        size = s["file_bytes"]
        path = s["path"]
        seen = {}

        def take(r):
            a, n = r["offset"], r["bytes"]
            url = f"https://huggingface.co/datasets/{BCP_REPO}/resolve/{BCP_REV}/{path}?fd1range={a}-{a + n - 1}"
            value = fetch(url, n, region=(a, a + n, size))
            if sha(value) != r["sha256"]:
                raise ValueError("Changed official column range")
            seen[a] = value

        for r in s["ranges"]:
            take(r)

        def parquet():
            return pq.ParquetFile(ProjectedFile(size, [(0, b"PAR1"), *seen.items()]))

        pf = parquet()
        ids = pf.read(columns=["query_id"]).column(0).to_pylist()
        pos = [n for n, q in enumerate(ids) if q in wanted]
        if not pos:
            return {}, sum(map(len, seen.values()))
        allowed = {r["offset"]: r for r in old[path]}
        for g in range(pf.metadata.num_row_groups):
            group = pf.metadata.row_group(g)
            for j in range(group.num_columns):
                col = group.column(j)
                if col.path_in_schema in ("query", "answer"):
                    a = (
                        col.dictionary_page_offset
                        if col.has_dictionary_page
                        else col.data_page_offset
                    )
                    take(allowed[a])
        result = (
            parquet()
            .read(columns=["query_id", "query", "answer"])
            .take(pos)
            .to_pylist()
        )
        return {r["query_id"]: r for r in result}, sum(map(len, seen.values()))

    merged = {}
    total = 0
    with ThreadPoolExecutor(6) as pool:
        for part, size in pool.map(shard, read(LOCAL / "id_receipts.json")):
            merged.update(part)
            total += size
    if set(merged) != set(wanted):
        raise ValueError("Incomplete selection")
    return merged, total


def freeze():
    dest = P / "sample_manifest.redacted.json"
    if dest.exists():
        return
    excluded, selected, pools = selection()
    cache = {}
    for source in (
        PRIVATE / "projected_encrypted.json",
        LOCAL / "fd3/new_validation_encrypted.json",
        LOCAL / "fd3/fallback_encrypted.json",
    ):
        for q, v in read(source).items():
            cache[q] = {k: v[k] for k in ("query", "answer")}
    need = {r["qid"] for r in selected} - set(cache)
    nbytes = 0
    if need:
        fresh, nbytes = projected(need)
        cache.update(fresh)
    known = [decrypt(cache[q]["query"]) for q in excluded if q in cache]
    for stage in ("fd2", "fd3", "fd4"):
        known.extend(
            read(p)["question"] for p in (LOCAL / stage / "runs").glob("*.input.json")
        )

    def norm(text):
        return " ".join(re.findall(r"\w+", text.casefold()))

    out = []
    for i, r in enumerate(selected):
        q = r["qid"]
        case = r["case"]
        question = decrypt(cache[q]["query"])
        highest = max(
            SequenceMatcher(None, norm(question), norm(t), autojunk=False).ratio()
            for t in known
        )
        if highest >= 0.85:
            raise ValueError("Potential near duplicate: review before use")
        known.append(question)
        dump(FD / "runs" / (case + ".input.json"), {"case": case, "question": question})
        dump(
            FD / "scoring" / (case + ".gold.json"),
            {"qid": q, "target": decrypt(cache[q]["answer"])},
        )
        out.append(
            {k: v for k, v in r.items() if k != "qid"}
            | {
                "qid_sha256": sha(q.encode()),
                "question_sha256": sha(question.encode()),
                "max_normalized_similarity": round(highest, 4),
                "order": list(read(P / "plan.json")["arm_orders"][i]),
            }
        )
    dump(FD / "sample_private.json", selected)
    dump(FD / "excluded.json", sorted(excluded))
    dump(
        dest,
        {
            "cases": out,
            "initial_eligible_pools": pools,
            "excluded_count": len(excluded),
            "excluded_set_sha256": sha(canonical(sorted(excluded))),
            "validation_size": 100,
            "retrieval": "Pinned encrypted ID and QA projections only; no extra screening. Decrypt selected validation records only for actor/scorer. Previous question text used separately for duplicate checks.",
            "new_projection_bytes": nbytes,
            "fallback": "Any missing stratum takes the lowest hash among unclassified unseen validation questions; unknown externally scored items are not failures.",
            "frozen_utc": iso(),
        },
    )
    print([(r["case"], r["stratum"]) for r in selected], nbytes, flush=True)


if __name__ == "__main__":
    freeze()
