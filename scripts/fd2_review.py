"""Prepare blind local result packets and link semantic notes to real ranked windows."""

import argparse
import secrets

from common import canonical, dump, jsonl, read, sha
from fd2_control import FD, PROTO, REPORT
from fd2_http import save


def anonymize(docid):
    return "D-" + sha(("fd2-public-doc-v1|" + str(docid)).encode())[:14]


def windows(documents, history=False):
    result = []
    for rank, d in enumerate(documents, 1):
        snippet = d["text"] if history else d["snippet"]
        result.append(
            {
                "rank": rank,
                "doc": anonymize(d["docid"]),
                "score": d.get("score"),
                "window_sha256": sha(snippet.encode()),
                "snippet": snippet,
            }
        )
    return result


def packets():
    plan = read(PROTO / "local_plan.json")
    folder = FD / "blind"
    folder.mkdir(exist_ok=True)
    key_path = folder / "private_mapping.json"
    if key_path.exists():
        return
    queries = list(plan["queries"])
    secrets.SystemRandom().shuffle(queries)
    mapping = {}
    for i, q in enumerate(queries, 1):
        s = q["state"]
        p = read(FD / "prefixes" / (s + ".json"))
        if sha(canonical(p)) != q["prefix_hash"]:
            raise ValueError("Prefix changed")
        old = []
        # These two archived prefixes were independently matched to the original FD1 digests.
        source = next(
            row
            for row in read(PROTO.parent / "fd1/probe_plan.json")["states"]
            if row["id"] == s
        )
        trace = read(FD.parent / "fd1/timelines" / (source["run"] + ".json"))
        for c in trace["calls"][: source["after_search"]]:
            old.extend(windows(c["docs"], history=True))
        r = read(FD / "retrievals" / ("local-" + q["id"] + ".json"))
        if sha(r["query"].encode()) != q["query_sha256"]:
            raise ValueError("Real search differs from frozen action")
        new = windows(r["docs"])
        label = f"R{i}"
        mapping[label] = q["id"]
        save(
            folder / (label + ".json"),
            {
                "packet": label,
                "state": s,
                "original_question": p["question"],
                "targets": plan["states"][s],
                "prior_windows": old,
                "returned_windows": new,
            },
        )
    save(key_path, mapping)
    dump(
        PROTO / "blind_receipt.json",
        {
            "mapping_commitment": sha(canonical(mapping)),
            "packet_digests": {
                k: sha((folder / (k + ".json")).read_bytes()) for k in mapping
            },
            "blinded": ["query", "FD1 arm", "source receipt ID"],
            "visible": [
                "state",
                "original question",
                "earlier windows",
                "all five new windows",
            ],
            "limitations": "Single reviewer familiar with FD1; search direction can sometimes be inferred from returned text.",
        },
    )


def reveal():
    folder = FD / "blind"
    notes = read(PROTO / "blind_findings.json")
    mapping = read(folder / "private_mapping.json")
    lock = read(PROTO / "blind_receipt.json")
    if sha(canonical(mapping)) != lock["mapping_commitment"] or set(notes) != set(
        mapping
    ):
        raise ValueError("Incomplete blind audit")
    plan = read(PROTO / "local_plan.json")
    results = []
    for q in plan["queries"]:
        label = next(k for k, v in mapping.items() if v == q["id"])
        pp = folder / (label + ".json")
        if sha(pp.read_bytes()) != lock["packet_digests"][label]:
            raise ValueError("Packet changed")
        p = read(pp)
        note = notes[label]
        past = p["prior_windows"]
        new = p["returned_windows"]
        old_docs = {d["doc"] for d in past}
        old_windows = {d["window_sha256"] for d in past}
        if len(note["by_rank"]) != 5 or {n["rank"] for n in note["by_rank"]} != set(
            range(1, 6)
        ):
            raise ValueError("Each observed rank needs a review")
        if any(n["rank"] not in range(1, 6) for n in note["by_rank"]):
            raise ValueError("Invalid evidence locator")
        pos = [
            {k: v for k, v in d.items() if k != "snippet"}
            | {
                "doc_previously_seen": d["doc"] in old_docs,
                "window_previously_seen": d["window_sha256"] in old_windows,
            }
            for d in new
        ]
        r = read(FD / "retrievals" / ("local-" + q["id"] + ".json"))
        from fd2_control import rows

        receipt = next(l for l in rows("search") if l["id"] == "local-" + q["id"])
        results.append(
            {
                **q,
                "blind_packet": label,
                "case": "V01",
                "status": "executed",
                "actual_search_attempts": 1,
                "latency_seconds": receipt["latency_seconds"],
                "prior_slot_count": len(past),
                "ranked_windows": pos,
                "old_doc_count": sum(d["doc_previously_seen"] for d in pos),
                "old_window_count": sum(d["window_previously_seen"] for d in pos),
                "new_doc_count": sum(not d["doc_previously_seen"] for d in pos),
                "model_visible_sha256": sha(r["tool_str"].encode()),
                "raw_private_locator": ".local/fd2/retrievals/local-"
                + q["id"]
                + ".json",
                "review": note,
            }
        )
    jsonl(REPORT / "local_query_comparison.jsonl", results)
    print(
        [
            (
                r["id"],
                r["blind_packet"],
                r["old_window_count"],
                r["review"]["direct_missing_relation"],
            )
            for r in results
        ]
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("blind", "reveal"))
    (packets if p.parse_args().mode == "blind" else reveal)()
