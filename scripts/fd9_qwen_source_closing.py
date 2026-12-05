"""One closing local review of a technically incomplete source pair. Its output cannot enter the playbook."""

import json
import sys

from fd9_qwen_common import HISTORY, ORIGINAL, P, WORK, digest, dump, filehash, hermetic, host, read
from fd9_qwen_learn import archive_packet, message, structured
from fd9_qwen_model import Capacity, LocalFault, serve
from fd9_qwen_schemas import REFLECT


def closing(backend, primary, history, lossless=False):
    from fd9_learn import bundle, check_quotes, instance_risk

    pair = primary["pair"]
    observations = bundle(pair)
    _, index, lookup = archive_packet(pair, observations)
    assert digest(index) == primary["coverage"]["event_index_sha256"]
    accepted = []
    for row in history["rows"]:
        if row["state"] == "original_verified_block":
            path = WORK / "checkpoints" / (row["id"] + "-verified.json")
        elif row["state"] == "coverage_only_verified_block":
            path = WORK / "checkpoints" / (row["id"] + "-coverage-only.json")
        else:
            continue
        for item in read(path)["accepted"]:
            assert item["quote"] in lookup[item["key"]]
            accepted.append(item)
    packet = {
        "question": observations["question"],
        "training_grading_reference": observations["training_grading_reference"],
        "fixed_stages": observations["fixed_stages"],
        "tools": observations["tools"],
        "index_columns": "All rows start [side,turn,event,kind]. Assistant suffix [ordinary content hash, native calls [id,name,args]]. Tool suffix [call ID,args,observations [key,docid,rank,page,exact duplicate key]]. The complete event index is shown. Every chronological block was submitted. A block with an unusable output has no validated quotes.",
        "event_index": index,
        "verified_block_quotes": accepted,
        "block_statuses": [{"block": i, "events": x["events"], "status": x["state"],
                            "verified_quotes": x["accepted"]} for i, x in enumerate(history["rows"], 1)],
        "previous_open_review": read(HISTORY / "learning/compare-S21-r1.json")["raw"],
        "outcomes": {
            side: {k: v for k, v in observations[side].items() if k != "events"}
            for side in ("correct", "incorrect")
        },
    }
    prompt = (ORIGINAL / "prompts/reflect.txt").read_text(encoding="utf8")
    msgs = message(prompt, packet)
    ident = "qwen-reflect-S21-r1-coverage-final"
    encoding = None
    if lossless:
        from fd9_qwen_index_codec import COLUMNS, pack, unpack

        first = read(WORK / "learning/S21-coverage-closing.json")
        assert not first["submitted"] and first["closing_input_sha256"] == digest(msgs)
        compressed = pack(index)
        restored = unpack(compressed)
        assert restored == index and digest(restored) == primary["coverage"]["event_index_sha256"]
        packed = {**packet, "index_columns": COLUMNS, "event_index": compressed}
        unchanged = [k for k in packet if k not in ("index_columns", "event_index")]
        assert all(packed[k] == packet[k] for k in unchanged)
        msgs = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(packed, ensure_ascii=False, separators=(",", ":"))},
        ]
        ident = "qwen-reflect-S21-r1-lossless-closing"
        encoding = {
            "canonical_message_sha256": first["closing_input_sha256"],
            "canonical_input_tokens": first["input_tokens"],
            "exact_event_index_sha256": digest(restored),
            "all_other_fields_sha256": digest({k: packet[k] for k in unchanged}),
            "matched_events": len(restored),
            "matched_observation_positions": sum(len(r[6]) for r in restored if r[3] != "assistant"),
        }
    result = {
        "id": ident, "primary_reflection_sha256": history["primary_reflection_sha256"],
        "source_coverage_sha256": filehash(WORK / "system/source-history-coverage.json"),
        "closing_input_sha256": digest(msgs), "input_tokens": backend.count(msgs, schema=REFLECT),
        "slot_tokens": backend.context, "minimum_output_space": backend.config["minimum_output_space"],
        "quotes_presented": len(accepted), "eligible": False, "lossless_index": encoding,
    }
    out = None
    try:
        out = structured(backend, "reflect", ident, msgs, REFLECT, "learning")
    except (Capacity, LocalFault) as exc:
        result["technical"] = str(exc)
    req = WORK / "http" / (ident + ".request.json")
    result["submitted"] = req.is_file()
    result["wire_request_sha256"] = filehash(req) if req.is_file() else None
    result["ordinary_response_sha256"] = digest(out) if out else None
    result["model_status"] = out["status"] if out else "unknown"
    result["raw"] = out
    result["verified_witnesses"] = []
    result["quoted_in_visible_block_record"] = 0
    if out:
        for item in out["evidence"]:
            k, q = item["event"], item["exact_quote"]
            if len(q.strip()) < 4:
                continue
            matches = {key for key, text in lookup.items() if (key == k or key.startswith(k + "-r")) and q in text}
            if matches:
                result["verified_witnesses"].extend(check_quotes([item], pair))
                if any(w["key"] in matches and q in w["quote"] for w in accepted):
                    result["quoted_in_visible_block_record"] += 1
        result["candidate_text_risks"] = sorted({
            risk for name in ("condition", "action", "why", "do_not_apply_if", "falsifier")
            if (risk := instance_risk(out.get(name, "")))
        })
    return result


def main():
    hermetic()
    from fd9_qwen_model import records
    from fd9_qwen_protocol import check
    from fd9_qwen_telemetry import monitor

    primary_path = WORK / "learning/qwen-reflect-S21-r1.json"
    primary = read(primary_path)
    coverage = primary["coverage"]
    if coverage.get("mode") != "deduplicated_chronological_blocks" or coverage["covered"] == coverage["source_events"]:
        return
    history = read(WORK / "system/source-history-coverage.json")
    lossless = sys.argv[1:] == ["--lossless-index"]
    assert not sys.argv[1:] or lossless
    output = WORK / "learning" / ("S21-lossless-closing.json" if lossless else "S21-coverage-closing.json")
    if lossless:
        reg = read(P / "source_index_encoding.json")
        from fd9_qwen_common import ROOT
        first = WORK / "learning/S21-coverage-closing.json"
        assert reg["canonical_attempt_sha256"] == filehash(first) and not read(first)["submitted"]
        assert filehash(ROOT / "scripts/fd9_qwen_index_codec.py") == reg["codec_sha256"]
        assert filehash(ROOT / "scripts/fd9_qwen_source_closing.py") == reg["driver_sha256"]
    study = read(P / "source_coverage_followthrough.json")
    assert history["primary_reflection_sha256"] == study["primary_sha256"] == filehash(primary_path)
    assert history["events_submitted"] == history["all_source_events"]
    assert not primary["admit"] and primary["raw"]["status"] == "unknown"
    if output.is_file():
        assert read(output)["source_coverage_sha256"] == filehash(WORK / "system/source-history-coverage.json")
        return
    assert not any(r["id"] == "qwen-reflect-S21-r1" or r["id"].startswith("qwen-curate-") for r in records())
    assert not list((WORK / "cases").glob("V*.input.json"))
    model = check()
    with host(), monitor("source-closing"), serve(model["config"], "source-closing") as (b, identity):
        assert identity["actual_slot_context"] == model["n_ctx_per_slot"]
        assert identity["template_sha256"] == model["template_sha256"]
        result = closing(b, primary, history, lossless)
        dump(output, result)
    print("S21 closing review", result["id"], result["input_tokens"], "input tokens; submitted", result["submitted"],
          "ordinary status", result["model_status"], "eligible", result["eligible"], flush=True)


if __name__ == "__main__":
    main()
