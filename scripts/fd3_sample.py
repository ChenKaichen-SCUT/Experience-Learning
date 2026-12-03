"""Reconstruct the validation-only strata from FD1 and screen only external terminal answers."""

import json
import time
from concurrent.futures import ThreadPoolExecutor

import pyarrow.parquet as pq
from common import BCP_REV, LOCAL, ROOT, dump, read, sha
from download_public import BCP_REPO, ProjectedFile, fetch
from fd1_data import auto_score, decrypt, extract_answer
from fd1_sources import MODELS, PRIVATE, RUNS, scan_ids, verified_splits
from fd3_paths import FD, P, iso


def ordered(items, task):
    return sorted(items, key=lambda q: (sha(("FD3-v1|" + task + "|" + q).encode()), q))


def additional_projection(wanted):
    old = read(PRIVATE / "projection_receipts.json")
    sizes = {s["path"]: s["file_bytes"] for s in read(LOCAL / "id_receipts.json")}

    def shard(s):
        size = sizes[s["path"]]
        parts = [(0, b"PAR1")]

        def take(r):
            start = r["offset"]
            end = start + r["bytes"]
            url = f"https://huggingface.co/datasets/{BCP_REPO}/resolve/{BCP_REV}/{s['path']}?fd1range={start}-{end - 1}"
            b = fetch(url, r["bytes"], region=(start, end, size))
            if sha(b) != r["sha256"]:
                raise ValueError("Changed official projected range")
            return start, b

        with ThreadPoolExecutor(6) as pool:
            parts.extend(pool.map(take, s["ranges"]))
        rows = (
            pq.ParquetFile(ProjectedFile(size, parts))
            .read(columns=["query_id", "query", "answer"])
            .to_pylist()
        )
        return {x["query_id"]: x for x in rows if x["query_id"] in wanted}

    result = {}
    with ThreadPoolExecutor(4) as pool:
        for part in pool.map(shard, old):
            result.update(part)
    if set(result) != set(wanted):
        raise ValueError("Missing selected question metadata")
    return result


def stratum(out):
    if len(out) != 2 or "unknown" in out:
        return "unknown"
    return "mixed" if out[0] != out[1] else "both_" + out[0]


def select():
    if (P / "sample_manifest.redacted.json").exists():
        return
    started = time.monotonic()
    started_utc = iso()
    val = set(verified_splits()["validation"])
    ids = scan_ids()
    assert ids == read(PRIVATE / "scan_ids.json")
    used = {r["qid"] for r in read(PRIVATE / "chosen.json")}
    scores = read(PRIVATE / "scores_private.json")
    review = read(ROOT / "protocol/fd1/grade_review.json")
    pools = {k: [] for k in ("mixed", "both_correct", "both_incorrect", "unknown")}
    for i, q in enumerate(ids, 1):
        if q in used:
            continue
        values = [
            review.get(f"S{i:02}-{m}", [scores[q][m]["outcome"]])[0] for m in MODELS
        ]
        pools[stratum(values)].append(q)
    initial = {k: len(v) for k, v in pools.items()}
    extras = ordered(val - set(ids) - used, "screen")[:12]
    qa = read(PRIVATE / "projected_encrypted.json")
    enc = FD / "new_validation_encrypted.json"
    if not enc.exists():
        dump(enc, additional_projection(extras))
    qa.update(read(enc))
    screened = {q: {} for q in extras}
    if all((RUNS / (m + ".jsonl")).exists() for m in MODELS):
        for m in MODELS:
            with (RUNS / (m + ".jsonl")).open("rb") as file:
                for line in file:
                    if time.monotonic() - started >= 180:
                        break
                    row = json.loads(line)
                    q = str(row["query_id"])
                    if q not in screened:
                        continue
                    ev = row["result"]
                    final = ev[-1] if ev else {}
                    if (
                        row["status"] != "completed"
                        or final.get("type") != "output_text"
                        or sum(e["type"] == "output_text" for e in ev) != 1
                    ):
                        continue
                    out = extract_answer(decrypt(final["output"]))
                    t = decrypt(qa[q]["answer"])
                    v, b = auto_score(t, out)
                    screened[q][m] = {
                        "outcome": v,
                        "basis": b,
                        "line_sha256": sha(line),
                    }
    for q, s in screened.items():
        if stratum([s.get(m, {}).get("outcome", "unknown") for m in MODELS]) == "mixed":
            pools["mixed"].append(q)
    # If no confirmed mixed item, use a previously unscreened validation member in fixed hash order.
    fallback = ordered(val - set(ids) - set(extras) - used, "sample")
    added = {}
    selected = []
    public = []
    for i, k in enumerate(
        [
            "both_incorrect",
            "both_correct",
            "both_incorrect",
            "mixed",
            "both_incorrect",
            "both_correct",
            "both_incorrect",
            "mixed",
        ],
        1,
    ):
        left = set(pools[k]) - used
        if left:
            q = ordered(left, "sample")[0]
            s = k
        else:
            q = next(x for x in fallback if x not in used)
            s = "unstratified"
        used.add(q)
        case = f"T{i:02}"
        selected.append({"case": case, "qid": q, "stratum": s})
    missing = {s["qid"] for s in selected} - set(qa)
    if missing:
        # The official validated ranges have the same projection for any allowed ID.
        added = additional_projection(missing)
        qa.update(added)
        dump(FD / "fallback_encrypted.json", added)
    for s in selected:
        case, q = s["case"], s["qid"]
        question = decrypt(qa[q]["query"])
        dump(FD / "runs" / (case + ".input.json"), {"case": case, "question": question})
        dump(
            FD / "scoring" / (case + ".gold.json"),
            {"qid": q, "target": decrypt(qa[q]["answer"])},
        )
        public.append(
            {
                "case": case,
                "stratum": s["stratum"],
                "qid_sha256": sha(q.encode()),
                "question_sha256": sha(question.encode()),
                "role": "core" if int(case[1:]) <= 6 else "reserve",
                "source": "FD1 final-only"
                if q in ids
                else "additional external final-only"
                if q in extras
                else "previously unscreened fallback",
            }
        )
    dump(FD / "sample_private.json", selected)
    dump(FD / "screen.json", screened)
    dump(
        P / "sample_manifest.redacted.json",
        {
            "cases": public,
            "fd1_remaining_strata": initial,
            "excluded_deep_read": 6,
            "validation": len(val),
            "screen_started_utc": started_utc,
            "new_screen_count": sum(bool(v) for v in screened.values()),
            "new_confirmed_mixed": len(pools["mixed"]) - initial["mixed"],
            "sampling": "SHA256 FD3-v1|sample|qid; screening FD3-v1|screen|qid, 12 at most; new screening uses conservative final-only automatic scores",
            "frozen_utc": iso(),
        },
    )
    print("Frozen queue", [(s["case"], s["stratum"]) for s in selected], flush=True)


if __name__ == "__main__":
    select()
