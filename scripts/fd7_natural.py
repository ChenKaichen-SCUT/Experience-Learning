"""Test naturally produced, potentially conflicting completions against the original control branch."""

from common import read, jsonl
from fd6_runner import _looks_like_final_answer
from fd7_paths import FD, R, digest
from fd7_evaluate import deployed
from fd7_replay import replay


def wire(ident, kind):
    p = FD / "http" / (ident + "-technical." + kind + ".json")
    return read(p if p.is_file() else FD / "http" / (ident + "." + kind + ".json"))


async def inspect():
    gate = read(FD / "system/first_answers.json")
    result = []
    for key, h in gate["runs"].items():
        r = read(FD / "runs" / ("new-" + key + ".json"))
        assert digest(r) == h
        a = r["arm"]
        asset = deployed("F04", a)
        for dec in r["decisions"]:
            d = dec["id"]
            data = wire(d, "response")
            ch = data["choices"][0]
            m = ch["message"]
            pending = m.get("tool_calls") or []
            if ch["finish_reason"] != "tool_calls" or not pending:
                continue
            content = (m.get("content") or "").strip()
            hidden_final = bool(
                _looks_like_final_answer((m.get("reasoning_content") or "").strip())
            )
            visible_final = bool(content and _looks_like_final_answer(content))
            req = wire(d, "request")
            previous_visible = next(
                (
                    v["content"]
                    for v in reversed(req["messages"])
                    if v["role"] == "assistant" and v.get("content")
                ),
                "",
            )
            stale = not content and bool(
                previous_visible and _looks_like_final_answer(previous_visible)
            )
            if not (not content and hidden_final or visible_final or stale):
                continue
            prior = [o for o in r["ops"] if o["turn"] < dec["turn"]]
            b = {
                "wire": req["messages"],
                "fixed": data,
                "schemas": req["tools"],
                "turns": dec["turn"] - 1,
                "used": len(prior),
                "seen": [],
                "last": None,
                "searches": sum(o["name"] == "search" for o in prior),
            }
            original = await replay(b, None)
            # Actor input and menu are already the exact effective on-wire values.
            actual = await replay(b, asset["workflow"])
            actual_ops = [o for o in r["ops"] if o["turn"] == dec["turn"]]
            family = (
                "ordinary_final_plus_calls"
                if visible_final
                else "empty_visible_private_final"
                if hidden_final
                else "previous_visible_final"
            )
            row = {
                "run": r["run"],
                "case": r["case"],
                "arm": a,
                "turn": dec["turn"],
                "prefix_sha256": dec["prefix"],
                "reply_sha256": dec["response"],
                "family": family,
                "pending": len(pending),
                "original_complete_batch": original["batch_complete"],
                "original_termination": original["termination"],
                "test_with_actual_router_complete": actual["batch_complete"],
                "real_successful_operations": sum(o["ok"] for o in actual_ops),
                "actual_next_decision": any(
                    z["turn"] > dec["turn"] for z in r["decisions"]
                ),
                "visible_task_final": bool(r["final"]),
            }
            result.append(row)
    jsonl(R / "natural_events.redacted.jsonl", result)
    return result
