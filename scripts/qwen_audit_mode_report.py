"""Score only the shape and evidence available to each one-step engineering response, offline."""

import json

from fd2_upstream import evaluation
from fd7_contracts import argument_error
from fd9_qwen_actor import ordinary
from fd9_qwen_common import ALIAS, WORK, filehash, hermetic, read, sha
from fd9_qwen_model import LocalFault, encoded
from fd9_qwen_release import interval_union
from qwen_audit_modes import AUDIT, PLAN, archived
from qwen_capability_audit import (
    OUT,
    SEALED,
    answer_features,
    book_parts,
    elapsed,
    has,
    lines,
    save,
)


def prefix_docs(ident):
    run_id, turn = ident.rsplit("-d", 1)
    docs, already_read = {}, set()
    for o in read(WORK / "runs" / (run_id + ".json"))["ops"]:
        if o["turn"] >= int(turn):
            continue
        rec = read(WORK / "receipts" / (o["id"] + ".json"))
        if o["name"] == "search":
            for rank, d in enumerate(rec["docs"], 1):
                docs.setdefault(str(d["docid"]), (rank, d["snippet"]))
        elif o["name"] == "read_document":
            a = rec["request"]["args"]
            already_read.add((str(a["docid"]), a.get("page", 0)))
    return docs, already_read


def describe(ident, req, resp):
    case = ident.split("-")[1]
    gold = read(WORK / "scoring" / (case + ".gold.json"))["target"]
    docs, pages = prefix_docs(ident)
    seen_ids = {c["id"] for m in req["messages"] for c in m.get("tool_calls", [])}
    ch = resp["choices"][0]
    assert resp["model"] == ALIAS
    t = resp["timings"]
    out = dict(
        finish=ch["finish_reason"],
        input_tokens=resp["usage"]["prompt_tokens"],
        completion_tokens=resp["usage"]["completion_tokens"],
        cache_tokens=t["cache_n"],
        prefill_s=round(t["prompt_ms"] / 1000, 4),
        decode_s=round(t["predicted_ms"] / 1000, 4),
        reasoning_channel_nonempty=bool(ch["message"].get("reasoning_content")),
        actions=[],
    )
    try:
        msg, _ = ordinary(ch, seen_ids)
    except LocalFault as exc:
        return dict(**out, protocol=str(exc), field=None)
    calls = msg.get("tool_calls") or []
    for c in calls:
        name = c["function"]["name"]
        args = json.loads(c["function"]["arguments"])
        err = argument_error(name, args, req["tools"])
        item = {"name": name, "schema_valid": err is None}
        if name == "read_document" and not err:
            did, page = str(args["docid"]), args.get("page", 0)
            item.update(
                seen_document=did in docs,
                page=page,
                same_page_previously_read=(did, page) in pages,
            )
            if did in docs:
                rank, snippet = docs[did]
                item["first_search_rank"] = rank
                if case == "V01":
                    ns, title = book_parts(gold)
                    item["returned_snippet_has_title_and_both_names"] = all(
                        has(snippet, s) for s in [*ns, title]
                    )
        elif name == "search" and not err:
            item["query_chars"] = len(args["query"])
            earlier = [
                json.loads(o["function"]["arguments"])["query"]
                for m in req["messages"]
                for o in m.get("tool_calls", [])
                if o["function"]["name"] == "search"
            ]
            item["repeats_an_identical_prior_query"] = args["query"] in earlier
        out["actions"].append(item)
    exact = evaluation("answer_extract").extract_exact_answer(msg["content"])
    out.update(protocol="valid", field=None)
    if not calls:
        feat = answer_features(
            case, exact, msg["content"].split("Exact Answer:")[0], gold, []
        )
        out["field"] = {
            "present": bool(exact),
            "matches": feat["field_matches"],
            "explicit_no_answer": feat.get("explicit_no_answer_in_field", False),
        }
    return out


def build():
    hermetic()
    plan = read(PLAN)
    log = {r["id"]: r for r in lines(SEALED / "calls.redacted.jsonl")}
    archived_rows = {}
    cells = []
    private = []
    for ident, mode in plan["sequence"]:
        req = read(archived(ident, "request"))
        if ident not in archived_rows:
            archived_rows[ident] = dict(
                **describe(ident, req, read(archived(ident, "response"))),
                http_s=log[ident]["seconds"],
            )
        tag = ident + "-" + mode
        marker, meta, resp = (
            read(AUDIT / (tag + s))
            for s in (".dispatch.json", ".receipt.json", ".response.json")
        )
        assert all(meta[k] == v for k, v in marker.items())
        assert meta["source_request_sha256"] == filehash(archived(ident, "request"))
        assert meta["response_sha256"] == filehash(AUDIT / (tag + ".response.json"))
        req["chat_template_kwargs"] = {"enable_thinking": mode == "on"}
        req["max_tokens"] = min(req["max_tokens"], plan["output_cap"])
        assert sha(encoded(req)) == meta["request_sha256"] and meta["http"] == 200
        assert meta["prefilled_closed_think"] == (mode == "off")
        cell = dict(**meta, **describe(ident, req, resp))
        cells.append(cell)
        m = resp["choices"][0]["message"]
        private.append(
            dict(
                id=ident,
                mode=mode,
                ordinary_content=m.get("content"),
                native_calls=m.get("tool_calls") or [],
            )
        )
    assert len(cells) == 8 and len({(c["id"], c["mode"]) for c in cells}) == 8
    assert len(list(AUDIT.glob("*.dispatch.json"))) == len(cells)
    assert len(list(AUDIT.glob("*.response.json"))) == len(cells)
    assert all(c["cache_tokens"] == 0 for c in cells)
    paired = []
    for ident in archived_rows:
        on = next((c for c in cells if c["id"] == ident and c["mode"] == "on"), None)
        off = next(c for c in cells if c["id"] == ident and c["mode"] == "off")
        if on:
            assert on["template_sha256"] != off["template_sha256"]
            paired.append(
                dict(
                    id=ident,
                    on_seconds=on["wall_s"],
                    off_seconds=off["wall_s"],
                    on_tokens=on["completion_tokens"],
                    off_tokens=off["completion_tokens"],
                    same_next_action_type=[a["name"] for a in on["actions"]]
                    == [a["name"] for a in off["actions"]],
                )
            )
    metrics = {}
    for key in ("tokens", "seconds"):
        on = sum(c["on_" + key] for c in paired)
        off = sum(c["off_" + key] for c in paired)
        metrics[key] = {
            "on": round(on, 4),
            "off": round(off, 4),
            "relative_saving": round(1 - off / on, 6),
            "ratio_on_over_off": round(on / off, 4),
        }
    private_path = AUDIT / "engineering_ordinary_only.json"
    save(private_path, private)
    spans = [(c["start_utc"], c["end_utc"]) for c in cells]
    cost = dict(
        local_generations=len(cells),
        matched_fresh_pairs=len(paired),
        archive_controls=len(archived_rows),
        new_actor_trajectories=0,
        executed_tool_calls=0,
        new_grader_generations=0,
        remote_model_requests=0,
        remote_api_usd=0,
        purchased_compute_usd=0,
        electricity_kwh=None,
        prompt_tokens=sum(c["input_tokens"] for c in cells),
        completion_tokens=sum(c["completion_tokens"] for c in cells),
        sum_http_s=round(sum(c["wall_s"] for c in cells), 4),
        http_union_s=interval_union(spans),
        sum_readiness_s=round(sum(c["load_s"] for c in cells), 4),
        first_dispatch_to_last_end_s=round(elapsed(spans[0][0], spans[-1][1]), 4),
        phase_scope="Engineering completions only. Model startup, tokenizer RPCs and initial failed slot-shape readiness check consumed no generation tokens. No electricity meter.",
    )
    save(
        OUT / "mode_results.json",
        dict(
            plan_sha256=filehash(PLAN),
            historical_thinking=archived_rows,
            fresh=cells,
            paired_controls=paired,
            matched_aggregate=metrics,
            ledger=cost,
        ),
    )


if __name__ == "__main__":
    build()
