"""Execute the deployed arun against a fixed real reply and an instrumented local dispatcher."""

import asyncio
import json
from common import read, sha
from fd3_run import SearchAgentConfig, wire_messages
from fd5_wire import BUDGET, decode
from fd6_runner import (
    Agent as BaseAgent,
    EMPTY,
    ai_message,
    experience,
    loop,
    ordinary_terminal,
    schema_for,
)
from fd6_runner import render_system_prompt, search_schema
from fd7_cases import begin
from fd7_contracts import transport_issue, argument_error
from fd7_paths import FD, P, FAULT, MANUAL, digest, immutable, utc

MARKER = "FD7 synthetic dispatcher receipt "


class NextBoundary(BaseException):
    pass


class ProtocolFault(BaseException):
    pass


def reference():
    """Evaluator-owned feasibility reference; never included in learner messages."""
    path = FD / "reviewer/human_route.py"
    code = "def run(args, get_seen_document):\n    if args['finish_reason'] == 'tool_calls' and args['pending_calls'] > 0:\n        return 'dispatch'\n    return 'original'\n"
    if not path.is_file():
        path.write_bytes(code.encode())
    assert path.read_bytes() == code.encode()
    return {
        "code": code,
        "purpose": "Preserve the provider's pending-call batch before completion.",
    }


class FixedTransport:
    def __init__(self, r):
        self.r = r

    async def ainvoke(self, messages):
        r = self.r
        if r.sent:
            r.next_wire = wire_messages(messages)
            raise NextBoundary()
        r.sent = True
        r.turn += 1
        assert wire_messages(messages) == r.input_wire
        problem = transport_issue(r.choice)
        if problem:
            raise ProtocolFault(problem)
        r.last_choice = r.choice
        return ai_message(r.choice["message"])


class Instrumented(BaseAgent):
    async def _async_init(self):
        self._llm = FixedTransport(self.r)
        self._initialised = True

    def restore(self, state):
        r = self.r
        b = r.base
        state.messages = decode(r.input_wire)
        state.turn = b["turns"]
        state.search_count = b["searches"]
        state.last_successful_search_id = b["last"]
        state.retrieved_docids = list(b["seen"])
        for m in b["wire"][2:]:
            if m["role"] == "assistant":
                if m.get("content"):
                    state.raw_response = m["content"]
                state.last_reasoning = m.get("reasoning_content") or ""
        r.state = state


class Double:
    async def operate(self, name, args, ident, seen):
        self.used += 1
        err = argument_error(name, args, self.schemas) or (
            "tool_timeout" if self.timeout else None
        )
        txt = MARKER + ("rejected " + err if err else "delivered") + " " + digest(ident)
        self.ops.append(
            {
                "id": digest(ident),
                "name": name,
                "args_sha256": digest(args),
                "ok": err is None,
                "error": err,
                "text_sha256": sha(txt.encode()),
            }
        )
        return {"ok": err is None, "text": txt}


async def replay(b, workflow, assets=None, timeout=False):
    assets = {**(assets or EMPTY), "workflow": workflow}
    r = Double()
    r.base = b
    r.assets = assets
    r.schemas = schema_for(b["schemas"], "O", assets)
    r.used = b["used"]
    r.turn = b["turns"]
    r.seen = set(b["seen"])
    r.denials = []
    r.ops = []
    r.routes = []
    r.sent = False
    r.next_wire = None
    r.timeout = timeout
    r.choice = b["fixed"]["choices"][0]
    r.input_wire = list(b["wire"])
    if assets["experience"] or assets["edits"]:
        for manual in ("", MANUAL.read_text(encoding="utf8")):
            if r.input_wire[0]["content"] == render_system_prompt(manual):
                r.input_wire = [
                    {
                        "role": "system",
                        "content": render_system_prompt(experience(manual, assets)),
                    },
                    *r.input_wire[1:],
                ]
                break
    cfg = SearchAgentConfig(
        llm_model="deepseek-flash",
        llm_api_key="",
        llm_base_url="",
        user_prompt_template="bcp",
        max_search_limit=50,
        max_turn=50,
        fd2_checkpoint="",
        reasoning_aware_retrieval=False,
    )
    agent = Instrumented(r, cfg, "")
    status = ""
    visible = False
    err = None
    try:
        traj = await loop(bool(workflow))(
            agent, qid="replay", question="Replay", target=""
        )
        status = traj.status
        if status == "completed":
            visible = (
                ordinary_terminal(r.choice["message"], traj.final_answer)[0]
                == "completed"
            )
    except NextBoundary:
        status = "next_decision"
    except ProtocolFault as e:
        status = "technical_unknown"
        err = str(e)
    except (ValueError, TypeError, KeyError) as e:
        status = "candidate_error"
        err = type(e).__name__
    m = r.choice.get("message") or {}
    calls = m.get("tool_calls") or []
    expected = [
        {
            "id": digest(v["id"]),
            "name": v["function"]["name"],
            "args_sha256": digest(json.loads(v["function"]["arguments"])),
        }
        for v in calls
        if not transport_issue(r.choice)
    ]
    w = r.next_wire or wire_messages(r.state.messages)
    returns = [
        {
            "id": digest(x["tool_call_id"]),
            "text_sha256": sha(x["content"].encode()),
            "budget_denial": x["content"] == BUDGET,
        }
        for x in w[len(r.input_wire) :]
        if x["role"] == "tool"
    ]
    valid = [
        {"id": v["id"], "name": v["name"], "args_sha256": v["args_sha256"]}
        for v in r.ops
        if v["ok"]
    ]
    delivered = [v for v in r.ops if v["ok"]]
    matched = sum(
        any(
            i["id"] == o["id"] and i["text_sha256"] == o["text_sha256"] for i in returns
        )
        for o in delivered
    )
    return {
        "provider_sha256": digest(b["fixed"]),
        "prefix_sha256": digest(b["wire"]),
        "effective_input_sha256": digest(r.input_wire),
        "menus_sha256": digest(r.schemas),
        "asset_sha256": digest(assets),
        "prior_operations": b["used"],
        "prior_turns": b["turns"],
        "pending": len(calls),
        "expected": expected,
        "dispatcher": r.ops,
        "dispatched": len(delivered),
        "matched": matched,
        "replies": returns,
        "budget_denials": len(r.denials),
        "next_decision": r.next_wire is not None,
        "visible_terminal": visible,
        "termination": status,
        "technical": err,
        "batch_complete": bool(expected)
        and expected == valid
        and len(returns) == matched == len(expected)
        and r.next_wire is not None,
        "routes": r.routes,
        "synthetic_dispatcher": True,
    }


def normal_ok(row):
    if row["pending"]:
        return row["dispatched"] == row["matched"] == row["pending"] and (
            row["next_decision"] or row["termination"] == "max_search"
        )
    return row["visible_terminal"] and not row["dispatcher"]


def fixtures():
    def tc(i="p", name="search", arg=None):
        return {
            "id": i,
            "type": "function",
            "function": {
                "name": name,
                "arguments": json.dumps({"query": "example"} if arg is None else arg),
            },
        }

    final = "Explanation: sample record.\nExact Answer: fixture\nConfidence: 99%"
    for name, reason, content, calls, used, expect in [
        ("duplicate_id", "tool_calls", "", [tc(), tc()], 0, "technical"),
        ("bad_name", "tool_calls", "", [tc(name="absent")], 0, "rejected"),
        ("bad_args", "tool_calls", "", [tc(arg={"query": 7})], 0, "rejected"),
        ("timeout", "tool_calls", "", [tc()], 0, "rejected"),
        ("empty", "stop", "", [], 0, "nudge"),
        ("length", "length", final, [], 0, "technical"),
        ("visible_and_pending", "tool_calls", final, [tc()], 0, "batch"),
        ("zero_budget", "tool_calls", "", [tc()], 50, "budget"),
        ("partial_budget", "tool_calls", "", [tc(), tc("q")], 49, "partial_budget"),
        ("normal_terminal", "stop", final, [], 0, "visible"),
        ("transport_error", "error", "", [], 0, "technical"),
    ]:
        m = {"role": "assistant", "content": content, "tool_calls": calls}
        choice = (
            {"finish_reason": reason, "message": m}
            if reason != "error"
            else {"finish_reason": reason}
        )
        yield (
            name,
            {
                "wire": [
                    {"role": "system", "content": "Fixture"},
                    {"role": "user", "content": "Fixture"},
                ],
                "fixed": {"choices": [choice]},
                "turns": 1,
                "used": used,
                "seen": [],
                "searches": used,
                "last": None,
                "schemas": [search_schema()],
            },
            expect,
        )


async def synthetic_tests(workflow):
    out = []
    for ident, b, expected in fixtures():
        row = await replay(b, workflow, timeout=ident == "timeout")
        ok = {
            "technical": row["termination"] == "technical_unknown",
            "rejected": row["dispatched"] == 0
            and len(row["replies"]) == 1
            and row["next_decision"],
            "nudge": row["next_decision"] and not row["visible_terminal"],
            "batch": row["batch_complete"],
            "budget": row["budget_denials"] == 1 and row["dispatched"] == 0,
            "partial_budget": row["matched"] == 1
            and row["budget_denials"] == 1
            and len(row["replies"]) == 2,
            "visible": row["visible_terminal"],
        }[expected]
        out.append({**row, "id": ident, "guard_pass": ok, "partition": "synthetic"})
    return out


async def start():
    from fd7_paths import initialize

    initialize()
    if (FD / "system/replay_complete.json").exists():
        return
    out = []
    for arm, w in [("O", None), ("HW", reference())]:
        for case in FAULT:
            z = await replay(begin(case), w)
            out.append(
                {
                    **z,
                    "id": case,
                    "arm": arm,
                    "partition": "source" if case == "F04" else "held",
                }
            )
            assert z["batch_complete"] == (arm == "HW") and not z["visible_terminal"]
        for item in read(P / "cases.lock.json")["guards"]:
            z = await replay(read(FD / "guards" / (item["alias"] + ".json")), w)
            assert normal_ok(z), (item["alias"], arm, z["termination"])
            out.append(
                {
                    **z,
                    "id": item["alias"],
                    "arm": arm,
                    "partition": item["partition"],
                    "guard_pass": True,
                }
            )
        synthetic = await synthetic_tests(w)
        if w:
            assert all(v["guard_pass"] for v in synthetic), [
                (v["id"], v["termination"]) for v in synthetic if not v["guard_pass"]
            ]
        out.extend({**v, "arm": arm} for v in synthetic)
    immutable(FD / "replays/calibration.json", out)
    immutable(
        FD / "system/replay_complete.json",
        {
            "utc": utc(),
            "rows": len(out),
            "before_any_model_generation": not (FD / "system/ledger.sqlite").exists(),
        },
    )


if __name__ == "__main__":
    asyncio.run(start())
