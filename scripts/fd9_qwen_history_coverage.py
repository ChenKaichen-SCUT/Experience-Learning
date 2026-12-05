"""Finish any chronological S21 blocks left unseen after a confirmed unusable local response."""

import json

from fd9_qwen_common import ORIGINAL, WORK, digest, dump, filehash, hermetic, host, read, utc
from fd9_qwen_learn import CHUNK_PROMPT, archive_packet, chunks, message, structured
from fd9_qwen_model import Capacity, LocalFault, records, serve
from fd9_qwen_schemas import BLOCK


def complete(backend, primary):
    from fd9_learn import bundle

    case = "qwen-reflect-S21-r1"
    pair = next(x for x in read(ORIGINAL / "source_seal.json")["pairs"] if x["id"] == "S21-r1")
    source = bundle(pair)
    batches, index, lookup = archive_packet(pair, source)
    header = {"question": source["question"], "training_grading_reference": source["training_grading_reference"]}
    make = lambda parts: message(CHUNK_PROMPT, {**header, "batches": parts})
    blocks = chunks(backend, batches, make, BLOCK)
    coverage = primary["coverage"]
    assert len(blocks) == coverage["planned_blocks"] and digest(index) == coverage["event_index_sha256"]
    assert len(lookup) == coverage["all_keys"]
    rows = []
    for number, group in enumerate(blocks, 1):
        ident = f"{case}-block{number:02d}"
        msgs = make(group)
        count = sum(len(g["events"]) for g in group)
        fp = WORK / "checkpoints" / (ident + "-verified.json")
        extra = WORK / "checkpoints" / (ident + "-coverage-only.json")
        req = WORK / "http" / (ident + ".request.json")
        res = WORK / "http" / (ident + ".response.json")
        if req.is_file():
            assert read(req)["messages"] == msgs
        if fp.is_file():
            row = read(fp)["receipt"]
            assert row["events"] == count and row["request_sha256"] == digest(msgs)
            state = "original_verified_block"
            accepted, rejected = row["verified"], row["discarded"]
        elif extra.is_file():
            row = read(extra)
            assert row["input_sha256"] == digest(msgs)
            state, accepted, rejected = row["state"], len(row["accepted"]), len(row["rejected"])
        elif res.is_file():
            # A scientific response already exists and its original reviewer sealed it as unusable.
            # Do not retry or complete an interrupted output with a new model call.
            state, accepted, rejected = "already_attempted_unusable", 0, 0
        else:
            try:
                result = structured(backend, "reflection_chunk", ident, msgs, BLOCK, "learning")
            except (Capacity, LocalFault) as error:
                state, accepted, rejected = "coverage_only_unusable", 0, 0
                dump(extra, {"input_sha256": digest(msgs), "state": state, "accepted": [],
                             "rejected": [], "fault": str(error)})
            else:
                observed = {
                    o["key"]: o["text"] for g in group for e in g["events"]
                    for o in e.get("observations", []) if "text" in o
                }
                good, bad = [], []
                for w in result["witnesses"]:
                    ok = (len(w["quote"].strip()) >= 4 and w["key"] in observed
                          and w["quote"] in observed[w["key"]])
                    (good if ok else bad).append(w)
                state, accepted, rejected = "coverage_only_verified_block", len(good), len(bad)
                dump(extra, {"input_sha256": digest(msgs), "output_sha256": digest(result),
                             "state": state, "accepted": good, "rejected": bad,
                             "uncertainties": result["missing_or_uncertain"]})
        assert req.exists() and read(req)["messages"] == msgs
        rows.append({"id": ident, "events": count, "state": state,
                     "accepted": accepted, "rejected": rejected,
                     "input_sha256": digest(msgs), "wire_request_sha256": filehash(req),
                     "wire_response_sha256": filehash(res) if res.exists() else None})
    assert sum(x["events"] for x in rows) == coverage["source_events"]
    return rows


def main():
    hermetic()
    from fd9_qwen_protocol import check
    from fd9_qwen_telemetry import monitor

    seal = WORK / "learning/qwen-reflect-S21-r1.json"
    primary = read(seal)
    c = primary["coverage"]
    if c.get("mode") != "deduplicated_chronological_blocks" or c.get("covered", 0) == c["source_events"]:
        return
    assert not primary["admit"] and primary["raw"]["status"] == "unknown"
    output = WORK / "system/source-history-coverage.json"
    fingerprint = filehash(seal)
    if output.exists():
        assert read(output)["primary_reflection_sha256"] == fingerprint
        return
    assert not (WORK / "learning/curated.json").exists()
    assert not any(v["id"].startswith("qwen-curate-") for v in records())
    assert not list((WORK / "cases").glob("V*.input.json"))
    with host(), monitor("source-history-coverage"):
        model = check()
        with serve(model["config"], "source-history-coverage") as (backend, identity):
            assert identity["template_sha256"] == model["template_sha256"]
            assert identity["actual_slot_context"] == model["n_ctx_per_slot"]
            rows = complete(backend, primary)
    assert filehash(seal) == fingerprint
    result = {"utc": utc(), "primary_reflection_sha256": fingerprint,
              "primary_usable_events": c["covered"], "all_source_events": c["source_events"],
              "events_submitted": sum(r["events"] for r in rows if r["wire_response_sha256"]),
              "events_in_usable_blocks": sum(r["events"] for r in rows if r["state"].endswith("verified_block")),
              "outcome": "unknown", "eligible": False, "rows": rows}
    dump(output, result)
    print("S21 historical coverage", result["events_submitted"], "/", c["source_events"],
          "events received a local response; primary remains unknown", flush=True)


if __name__ == "__main__":
    main()
