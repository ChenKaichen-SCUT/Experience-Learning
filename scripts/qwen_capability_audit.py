"""Read the three closed FD9-Qwen cases. No inference, private gold only after generation."""

import json
import re
import sqlite3
from datetime import datetime
from statistics import median

from fd2_upstream import evaluation
from fd5_score import norm
from fd7_contracts import argument_error
from fd9_qwen_actor import ordinary
from fd9_qwen_common import ROOT, WORK, digest, filehash, hermetic, read, sha
from fd9_qwen_release import interval_union
from qwen_audit_modes import ARMS, AUDIT, CASES, archived, source_ids

OUT = ROOT / "reports/qwen_capability_audit"
SEALED = ROOT / "reports/fd9_qwen/three_cases"
WEIGHT = re.compile(
    r"(?<![\w.])(\d+)\s*(?:lbs?|pounds?)\s*,?\s*(\d+)\s*(?:oz|ounces?)\b", re.I
)
BOOK = re.compile(r'(.+?)\s+Title\s*:\s*-?\s*["“](.+?)["”]\s*', re.I)
ABSTENTION = re.compile(
    r"^(?:unable to determine\b|the birth weight information is not available\b)", re.I
)


def lines(path):
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf8").splitlines()
        if line
    ]


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())


def weight(text):
    m = WEIGHT.fullmatch(text.strip().rstrip("."))
    return tuple(map(int, m.groups())) if m else None


def has(text, phrase):
    return re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text, re.I) is not None


def book_parts(reference):
    m = BOOK.fullmatch(reference.strip())
    if not m:
        raise ValueError("Unrecognized book reference")
    given = re.split(r"\s+and\s+", m[1], flags=re.I)
    assert len(given) == 2
    return given, m[2]


def answer_features(case, exact, body, reference, observations):
    """Explicit case-specific checks, not a replacement benchmark grader."""
    if case == "V01":
        names, title = book_parts(reference)
        title_hits = [o for o in observations if has(o["text"], title)]

        def all_in(s):
            return all(has(s, name) for name in names) and has(s, title)

        surnames = re.split(r"\s+and\s+", exact, flags=re.I)
        pair_links = [[has(body, f"{g} {s}") for s in surnames] for g in names]
        surname_pair = len(surnames) == 2 and (
            pair_links[0][0]
            and pair_links[1][1]
            or pair_links[0][1]
            and pair_links[1][0]
        )
        return {
            "field_matches": all_in(exact),
            "answer_elements_in_explanation": all_in(body),
            "submitted_two_surnames_linked_in_explanation": surname_pair,
            "title_in_exact": has(exact, title),
            "title_in_own_observations": bool(title_hits),
            "title_and_both_given_names_in_one_observation": any(
                all_in(o["text"]) for o in title_hits
            ),
        }
    if case == "V02":
        expected = weight(reference)
        assert expected is not None
        hits = []
        for obs in observations:
            if any(
                tuple(map(int, m.groups())) == expected
                for m in WEIGHT.finditer(obs["text"])
            ):
                hits.append({k: obs[k] for k in ("step", "rank", "page")})
        return {
            "field_matches": weight(exact) == expected,
            "parsed_both_units": weight(exact) is not None,
            "explicit_no_answer_in_field": bool(ABSTENTION.search(exact)),
            "observed_matching_unit_pairs": hits,
        }
    assert case == "V03"
    ref_words = set(reference.casefold().split())
    return {
        "field_matches": exact.casefold() == reference.casefold(),
        "reference_name_words_in_field": len(ref_words & set(exact.casefold().split())),
        "reference_surname_in_own_observations": any(
            has(o["text"], reference.split()[-1]) for o in observations
        ),
    }


def audit_case(case, arm, log):
    key = f"qwen-{case}-{arm}"
    r = read(WORK / "runs" / (key + ".json"))
    grade = read(WORK / "scoring" / (key + ".verified.json"))
    question = read(WORK / "cases" / (case + ".input.json"))["question"]
    reference = read(WORK / "scoring" / (case + ".gold.json"))["target"]
    assert grade["trajectory_sha256"] == digest(r)
    assert (
        r["status"] == r["upstream_status"] == "completed"
        and not r["fault"]
        and not r["denials"]
    )
    assert r["operations"] == len(r["ops"]) and r["turns"] == len(r["decisions"])
    used_ids, docs, obs, decisions, op_times = set(), set(), [], [], []
    history = None
    for n, dec in enumerate(r["decisions"]):
        ident = dec["id"]
        req, resp = read(archived(ident, "request")), read(archived(ident, "response"))
        assert filehash(archived(ident, "response")) == log[ident]["response_sha256"]
        assert (
            digest(resp) == dec["response_sha256"]
            and digest(req["messages"]) == dec["prefix"]
        )
        ctx = read(WORK / "checkpoints" / (ident + ".context.json"))
        assert (
            not dec["projection"]
            and not ctx["applied"]
            and ctx["original_sha256"] == dec["prefix"]
        )
        assert {sc["function"]["name"] for sc in req["tools"]} == {
            "search",
            "read_document",
        }
        assert digest(req["tools"]) == r["schemas_sha256"]
        if history is None:
            assert digest(req["messages"]) == r["base_sha256"]
            assert question in req["messages"][1]["content"]
        else:
            assert req["messages"] == history
        ch = resp["choices"][0]
        msg, finish = ordinary(ch, used_ids)
        calls = msg.get("tool_calls") or []
        assert dec["finish"] == dec["original_finish"] == ch["finish_reason"] == finish
        assert dec["pending"] == len(calls)
        ops = [o for o in r["ops"] if o["turn"] == dec["turn"]]
        assert len(ops) == len(calls)
        history = [*req["messages"], msg]
        visible_before = set(docs)
        for c, o in zip(calls, ops):
            f = c["function"]
            args = json.loads(f["arguments"])
            receipt = read(WORK / "receipts" / (o["id"] + ".json"))
            expected = {
                "name": f["name"],
                "args": args,
                "call_id": c["id"],
                "seen_sha256": digest(sorted(visible_before)),
            }
            assert receipt["request"] == expected and receipt["ok"] and o["ok"]
            assert argument_error(f["name"], args, req["tools"]) is None
            assert (
                digest(receipt) == o["receipt_sha256"]
                and sha(receipt["text"].encode()) == o["visible_sha256"]
            )
            assert o["call_sha256"] == digest(c["id"]) and o["args_sha256"] == digest(
                args
            )
            assert read(WORK / "ops" / (o["id"] + ".json")) == o
            used_ids.add(c["id"])
            history.append(
                {"role": "tool", "tool_call_id": c["id"], "content": receipt["text"]}
            )
            if f["name"] == "search":
                for rank, d in enumerate(receipt["docs"], 1):
                    docs.add(str(d["docid"]))
                    obs.append(
                        dict(
                            doc=str(d["docid"]),
                            text=d["snippet"],
                            step=o["step"],
                            rank=rank,
                            page=None,
                        )
                    )
            else:
                assert str(args["docid"]) in visible_before
                page = json.loads(receipt["text"])
                obs.append(
                    dict(
                        doc=str(page["docid"]),
                        text=page["text"],
                        step=o["step"],
                        rank=None,
                        page=page["page"],
                    )
                )
            timing = read(WORK / "checkpoints" / (o["id"] + ".time.json"))
            assert (
                not timing["historical_receipt_after_interruption"]
                and timing["seconds"] == o["seconds"]
            )
            op_times.append(dict(name=o["name"], **timing))
        if n < r["turns"] - 1:
            assert finish == "tool_calls" and not msg["content"].strip() and calls
        else:
            assert finish == "stop" and not calls and r["final"] == msg["content"]
            assert not archived(key + "-close", "request").exists()
        decisions.append(
            dict(
                id=ident,
                finish=finish,
                native_calls=len(calls),
                ordinary_chars=len(msg["content"]),
                visible_schemas=len(req["tools"]),
                actual_prefix_tokens=ctx["actual_tokens"],
                remaining_context=ctx["remaining_space"],
                projected=ctx["applied"],
                returned_to_next_request=len(ops),
            )
        )
    judge = evaluation("judge")
    judge_id = key + "-judge"
    judge_req, judge_resp = (
        read(archived(judge_id, "request")),
        read(archived(judge_id, "response")),
    )
    expected_prompt = judge.render_grader_prompt(
        question=question, response=r["final"], correct_answer=reference
    )
    assert judge_req["messages"] == [{"role": "user", "content": expected_prompt}]
    jm, jf = ordinary(judge_resp["choices"][0])
    parsed = judge.parse_judge_response(jm["content"])
    assert (
        jf == "stop"
        and not parsed["parse_error"]
        and parsed["correct"] == grade["correct"]
    )
    assert grade["method"] == "local_official_BCP_judge"
    exact = evaluation("answer_extract").extract_exact_answer(r["final"])
    assert norm(exact) != norm(reference)  # All twelve used the model-judge branch.
    explain = re.split(r"Exact Answer\s*:", r["final"], maxsplit=1, flags=re.I)[0]
    assert exact and re.search(r"(?im)^\s*Confidence:\s*\d+", r["final"])
    feat = answer_features(case, exact, explain, reference, obs)
    for w in grade["witnesses"]:
        assert any(
            w["quote"] in o["text"]
            and w["step"] == o["step"]
            and w["rank"] == o["rank"]
            and w["page"] == o["page"]
            and digest(o["doc"]) == w["doc_sha256"]
            for o in obs
        )
        assert w["visible_on_final"] and sha(w["quote"].encode()) == w["quote_sha256"]
    summary = dict(
        run=key,
        case=case,
        arm=arm,
        archived_correct=grade["correct"],
        archived_explicit_abstention=grade["explicit_abstention"],
        archived_field=grade["field"],
        archived_relations=grade["relations"],
        grader_parsed=True,
        grader_extracted_none=parsed["extracted_final_answer"] in (None, "None"),
        grader_confidence_output=parsed["confidence"],
        actor_confidence=int(re.search(r"(?im)^\s*Confidence:\s*(\d+)", r["final"])[1]),
        **feat,
        turns=r["turns"],
        actions=[o["name"] for o in r["ops"]],
        remaining_operations=50 - r["operations"],
        remaining_turns=50 - r["turns"],
        run_sha256=filehash(WORK / "runs" / (key + ".json")),
        judge_response_sha256=log[judge_id]["response_sha256"],
    )
    dossier = dict(
        run=key,
        question=question,
        reference=reference,
        **{"ordinary_actor_reply": r["final"]},
        extracted_field=exact,
        ordinary_judge_reply=jm["content"],
        grader_parsed=parsed,
        verified_grade=grade,
        audit=summary,
        source_directory=".local/parallel_runs/fd9_qwen",
    )
    return summary, dossier, decisions, op_times, (r["start_utc"], r["end_utc"])


def elapsed(a, b):
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()


def summarize(rows, channels):
    m = [channels[r["id"]] for r in rows]

    def total(key):
        return sum(r["timings"][key] for r in rows)

    spans = [(r["start_utc"], r["end_utc"]) for r in rows]
    result = dict(
        requests=len(rows),
        http_sum_s=round(sum(r["seconds"] for r in rows), 4),
        http_union_s=interval_union(spans),
        span_first_to_last_s=round(
            elapsed(min(a for a, b in spans), max(b for a, b in spans)), 4
        ),
        prefill_s=round(total("prompt_ms") / 1000, 4),
        decode_s=round(total("predicted_ms") / 1000, 4),
        input_tokens=sum(r["usage"]["prompt_tokens"] for r in rows),
        evaluated_input_tokens=total("prompt_n"),
        cache_tokens=total("cache_n"),
        completion_tokens=total("predicted_n"),
        prefill_tok_per_s=round(1000 * total("prompt_n") / total("prompt_ms"), 3),
        decode_tok_per_s=round(1000 * total("predicted_n") / total("predicted_ms"), 3),
        reasoning_retokenized=sum(c["reasoning"] for c in m),
        ordinary_retokenized=sum(c["ordinary"] for c in m),
        tool_names_args_retokenized=sum(c["function_names_and_arguments"] for c in m),
    )
    result["http_other_s"] = round(
        result["http_sum_s"] - result["prefill_s"] - result["decode_s"], 4
    )
    result["serialization_remainder_tokens"] = result["completion_tokens"] - sum(
        result[k]
        for k in (
            "reasoning_retokenized",
            "ordinary_retokenized",
            "tool_names_args_retokenized",
        )
    )
    return result


def timing_report(log, times, run_times, channels):
    by_role = {
        role: [log[i] for i, r in source_ids() if r == role]
        for role in ("actor", "answer_judge", "evidence_judge", "pair_review")
    }
    by_role["actor_tool"] = [r for r in by_role["actor"] if r["finish"] == "tool_calls"]
    by_role["actor_final"] = [r for r in by_role["actor"] if r["finish"] == "stop"]
    by_role["grading_both"] = by_role["answer_judge"] + by_role["evidence_judge"]
    services = {k: summarize(v, channels) for k, v in by_role.items()}
    tools = {}
    for name in ("search", "read_document"):
        op = [x for x in times if x["name"] == name]
        tools[name] = dict(
            count=len(op),
            seconds=sum(x["seconds"] for x in op),
            median_s=median(x["seconds"] for x in op),
            interval_union_s=interval_union((x["start_utc"], x["end_utc"]) for x in op),
        )
    actors = [(r["start_utc"], r["end_utc"]) for r in by_role["actor"]]
    ops = [(o["start_utc"], o["end_utc"]) for o in times]
    joined = interval_union(actors + ops)
    task_union = interval_union(run_times)
    span = round(elapsed(min(a for a, b in run_times), max(b for a, b in run_times)), 4)
    return dict(
        services=services,
        tools=tools,
        actor_task_interval_union_s=task_union,
        actor_first_start_to_last_end_s=span,
        inter_task_gaps_s=round(span - task_union, 4),
        actor_http_and_tools_union_s=joined,
        remaining_inside_tasks_s=round(task_union - joined, 4),
        model_tool_overlap_s=round(
            interval_union(actors) + interval_union(ops) - joined, 4
        ),
        remaining_in_first_to_last_actor_window_s=round(span - joined, 4),
    )


def render_private(dossiers):
    parts = [
        "# 三道题十二条首答逐字底稿",
        "仅本机。各项引号内为普通最终回复和已送出的评分回复。每条保存的原始文件可在所列路径核对。",
    ]
    for x in dossiers:
        k = x["run"]
        s = x["audit"]
        sealed_outcome = "对" if s["archived_correct"] else "错"
        field_outcome = "对" if s["field_matches"] else "错"
        parts += [
            f"## {k}",
            f"封存判分为{sealed_outcome}，本次按题意核对指定答案栏为{field_outcome}。"
            + (
                " 解释中包含全部所求信息。"
                if s.get("answer_elements_in_explanation")
                else ""
            )
            + (" 答案栏明确弃答。" if s.get("explicit_no_answer_in_field") else ""),
            "### 原题",
            x["question"],
            "### 参考答案",
            x["reference"],
            "### 执行模型的普通最终回复",
            x["ordinary_actor_reply"],
            "### 确定性抽取",
            x["extracted_field"],
            "### 原裁判普通输出",
            x["ordinary_judge_reply"],
            "### 评分程序解析结果",
            json.dumps(x["grader_parsed"], ensure_ascii=False, indent=2),
            "### 自身工具回包中逐字复核的引文",
        ]
        for w in x["verified_grade"]["witnesses"]:
            place = f"检索排名 {w['rank']}" if w["rank"] else f"页号 {w['page']}"
            parts.append(
                f"- {w['event']}，{place}，{w['role']}，字符区间 {w['char_range']}。{w['quote']}"
            )
        parts.append(
            f"原始文件位于 {x['source_directory']} 下的 runs/{k}.json、http/{k}-judge.response.json、scoring/{x['audit']['case']}.gold.json。"
        )
    path = AUDIT / "answers.zh.md"
    path.write_bytes(("\n\n".join(parts) + "\n").encode())


def analyze():
    hermetic()
    AUDIT.mkdir(exist_ok=True, parents=True)
    deployed_loop = ROOT / "vendor/finder/src/search_ttl/agent/search_agent.py"
    deployed_hash = read(ROOT / "protocol/fd6/sources.lock.json")[
        "deployed_search_agent_sha256"
    ]
    assert filehash(deployed_loop) == deployed_hash
    sealed_calls = {r["id"]: r for r in lines(SEALED / "calls.redacted.jsonl")}
    channels = {v["id"]: v for v in read(AUDIT / "archived_channel_counts.json")}
    assert set(channels) == {i for i, _ in source_ids()}
    for i, role in source_ids():
        v, ledger = read(archived(i, "response")), sealed_calls[i]
        assert channels[i]["role"] == role
        assert (
            filehash(archived(i, "response"))
            == channels[i]["response_sha256"]
            == ledger["response_sha256"]
        )
        assert filehash(archived(i, "request")) == ledger["request_sha256"]
        assert v["usage"] == ledger["usage"] and v["timings"] == ledger["timings"]
        assert (
            channels[i]["completion"]
            == v["usage"]["completion_tokens"]
            == v["timings"]["predicted_n"]
        )
    rows, dossiers, dec, times, run_times = [], [], [], [], []
    sealed_runs = {r["run"]: r for r in lines(SEALED / "new_task_results.jsonl")}
    stopped = read(ROOT / "protocol/fd9_qwen/three_case_stop.json")["included_attempts"]
    for case in CASES:
        for arm in ARMS:
            s, d, steps, ops, span = audit_case(case, arm, sealed_calls)
            key = s["run"]
            assert s["run_sha256"] == sealed_runs[key]["run_sha256"] == stopped[key]
            assert (
                filehash(WORK / "scoring" / (key + ".verified.json"))
                == sealed_runs[key]["grade_sha256"]
            )
            assert s["archived_correct"] == sealed_runs[key]["correct"]
            rows.append(s)
            dossiers.append(d)
            dec.extend(steps)
            times.extend(ops)
            run_times.append(span)
    render_private(dossiers)
    save(OUT / "grade_comparison.redacted.json", rows)
    save(OUT / "decisions.redacted.json", dec)
    save(OUT / "timing.json", timing_report(sealed_calls, times, run_times, channels))
    save(OUT / "channel_counts.json", list(channels.values()))
    frozen = read(SEALED / "manifest.json")["files"]
    assert all(filehash(ROOT / path) == h for path, h in frozen.items())
    # Read-only URI; never instantiate an experimental Backend or acquire its coordinator.
    with sqlite3.connect(
        (WORK / "system/local.sqlite").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        counts = dict(
            db.execute("select status,count(*) from calls group by status").fetchall()
        )
    assert counts == {"dispatched": 1, "received": 137}
    save(
        OUT / "archive_checks.json",
        dict(
            frozen_files_verified=len(frozen),
            sealed_manifest_sha256=filehash(SEALED / "manifest.json"),
            original_ledger_status=counts,
            original_requests_in_scope=len(channels),
            actor_decisions=len(dec),
            returned_native_calls=sum(d["returned_to_next_request"] for d in dec),
            new_formal_tasks=0,
            audited_cases=list(CASES),
            deployed_loop_sha256=deployed_hash,
            local_private_dossier=".local/qwen_capability_audit/answers.zh.md",
        ),
    )


if __name__ == "__main__":
    analyze()
