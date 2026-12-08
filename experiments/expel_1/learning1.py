"""Replay the frozen learner, and execute P1 from an empty rule list."""

import re
from study import BASE_OUT, OUT, RUN, jsonl, lines, packed, read, save, sha, write
from protocol1 import p1_messages, prove_syntax
import upstream as official
from learn import update
from model import generate

OP = re.compile(r"^\s*(ADD|EDIT|AGREE|REMOVE)\b")
TAG = re.compile(r"^<NEW RULE (\d+)>:\s*")
HEAD = re.compile(
    r"^(ADD|EDIT|AGREE|REMOVE)(?:\s+(?:(\d+)|<NEW RULE (\d+)>))?:\s*(.*)$"
)


def messages_for(call, pool, state):
    src = [pool[i] for i in call["trajectory_ids"]]
    if call["stage"] == "compare":
        a, b = src
        assert (
            a["game_id"] == b["game_id"]
            and a["reset_sha256"] == b["reset_sha256"]
            and a["success"]
            and not b["success"]
        )
        pos, neg, task = (
            a["trajectory_text"].strip(),
            b["trajectory_text"].strip(),
            a["task_description"],
        )
    else:
        assert all(r["success"] for r in src)
        pos = "\n\n".join(
            r["task_description"] + "\n" + r["trajectory_text"] for r in src
        ).strip()
        neg = task = None
    msgs = official.critique_prompt(pos, neg, task, state)
    assert all(r["trajectory_text"] in msgs[0]["content"] for r in src)
    return msgs


def inspect_proposals(raw, before, final):
    result = []
    for index, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        cleaned = line.strip()
        m = HEAD.fullmatch(cleaned)
        parsed = official.rules.parse_rules(cleaned)
        record = dict(
            line=index, raw=line, proposal=bool(OP.match(cleaned)), parsed=parsed
        )
        if m:
            op, number, tag, body = m.groups()
            n = int(number or tag) if number or tag else None
            tagged = [
                j
                for j, (text, _) in enumerate(before, 1)
                if tag and (match := TAG.match(text)) and int(match[1]) == n
            ]
            plain = TAG.sub("", body)
            matched = [
                j
                for j, (text, _) in enumerate(before, 1)
                if TAG.sub("", text).casefold() == plain.casefold()
            ]
            slot = n if n and 1 <= n <= len(before) and op != "ADD" else None
            flags = []
            if tag and not parsed:
                flags.append("invalid_operation_syntax")
            if op != "ADD":
                if slot is None:
                    flags.append("no_displayed_slot_at_written_number")
                if tag and tagged != ([slot] if slot else []):
                    flags.append("label_and_displayed_slot_differ")
                if tag and not tagged:
                    flags.append("no_such_embedded_label")
                if slot and matched and slot not in matched:
                    flags.append("body_points_to_a_different_slot")
            if op == "ADD" and plain in [TAG.sub("", t) for t, _ in before]:
                flags.append("body_already_present_without_label")
            if not body.strip().endswith("."):
                flags.append("no_final_period")
            if TAG.fullmatch(body.strip() + ":") or re.fullmatch(
                r"<[^>]+>", body.strip()
            ):
                flags.append("body_is_only_a_label")
            if any(word in body for word in ("AGREE", "ADD", "EDIT")):
                flags.append("parser_banned_word_in_body")
            record.update(
                op=op,
                written_integer=n,
                integer_form="embedded_label"
                if tag
                else "integer"
                if number
                else "none",
                displayed_slot=slot,
                displayed_text=before[slot - 1][0] if slot else None,
                slots_with_embedded_label=tagged,
                exact_body_matching_slots_ignoring_leading_label=matched,
                proposed_body=body,
                flags=flags,
                wording_in_final_ignoring_leading_label=any(
                    TAG.sub("", t) == plain for t, _ in final
                ),
            )
        result.append(record)
    return result


def replay():
    prove_syntax()
    old = lines(BASE_OUT / "learning_trace.jsonl")
    pool = {r["trajectory_id"]: r for r in lines(BASE_OUT / "experience_pool.jsonl")}
    plan = read(BASE_OUT / "learning_plan.json")["calls"]
    final = read(BASE_OUT / "final_rules.json")["rules"]
    audit = []
    before = []
    for measured, call in zip(old, plan, strict=True):
        assert before == measured["rules_before"]
        assert (
            messages_for(call, pool, before)
            == measured["messages"]
            == measured["request"]["messages"]
        )
        raw = measured["raw_model_output"]
        out = update(raw, before)
        for key in out:
            assert packed(out[key]) == packed(measured[key]), (call["call_id"], key)
        audit.append(
            dict(
                **call,
                raw_model_output=raw,
                rules_before=before,
                **out,
                lines=inspect_proposals(raw, before, final),
                matches_reference=True,
            )
        )
        before = measured["rules_after"]
    assert before == final and len(audit) == 20
    jsonl(OUT / "parser_replay.jsonl", audit)


def inputs():
    return read(BASE_OUT / "learning_plan.json")["calls"], {
        r["trajectory_id"]: r for r in lines(BASE_OUT / "experience_pool.jsonl")
    }


def learn_p1():
    plan, pool = inputs()
    state = []
    history = []
    for call in plan:
        original = messages_for(call, pool, state)
        messages = p1_messages(original)
        directory = RUN / "learning_p1" / call["call_id"]
        sig = sha(packed([call, messages, state]))
        checkpoint = directory / "checkpoint.json"
        if checkpoint.exists():
            row = read(checkpoint)
            assert row["signature"] == sig and row["rules_before"] == state
        else:
            receipt = generate(directory, messages)
            body = receipt["response"]
            raw = body["choices"][0]["message"]["content"]
            row = dict(
                **call,
                signature=sig,
                p0_wording_same_state_sha256=sha(packed(original)),
                messages=messages,
                request=read(directory / "request.json"),
                **receipt,
                usage=body["usage"],
                raw_model_output=raw,
                rules_before=state,
                **update(raw, state),
            )
            save(checkpoint, row)
        history.append(row)
        state = row["rules_after"]
        jsonl(OUT / "learning_trace_p1.jsonl", history)
        print(
            f"{call['call_id']}: {len(row['parsed_operations'])} parsed, {len(state)} rules",
            flush=True,
        )
    save(
        OUT / "final_rules_p1.json",
        dict(rules=state, calls=len(history), trace_sha256=sha(packed(history))),
    )
    write(
        OUT / "final_rules_p1.md",
        (
            "# P1 最终规则\n\n规则正文与计数按官方更新器的输出顺序保存。\n\n"
            + "\n\n".join(
                f"{i}. **{n} 票** · " + chr(96) + t + chr(96)
                for i, (t, n) in enumerate(state, 1)
            )
            + "\n"
        ).encode(),
    )


def fixed_prefix_diagnostic():
    plan, pool = inputs()
    measured = {r["call_id"]: r for r in lines(BASE_OUT / "learning_trace.jsonl")}
    rows = []
    for call in plan:
        if call["call_id"] not in ("L002", "L018"):
            continue
        r = measured[call["call_id"]]
        state = r["rules_before"]
        messages = p1_messages(messages_for(call, pool, state))
        folder = RUN / "shadow" / call["call_id"]
        receipt = generate(folder, messages)
        raw = receipt["response"]["choices"][0]["message"]["content"]
        rows.append(
            dict(
                **call,
                state_source="unmodified P0 pre-call checkpoint",
                rule_state=state,
                request=read(folder / "request.json"),
                **receipt,
                raw_model_output=raw,
                **update(raw, state),
            )
        )
    jsonl(OUT / "fixed_prefix_diagnostic.jsonl", rows)
