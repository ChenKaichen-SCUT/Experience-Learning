"""Bind the verified FINDER control loop and pending-call dispatcher to a local model."""

import asyncio
import time

from fd9_qwen_common import (
    A,
    MANUAL,
    ROOT,
    WORK,
    digest,
    dump,
    read,
    sha,
    utc,
    verified_freeze,
)
from fd9_qwen_context import project
from fd9_qwen_model import ALIAS, BASE_URL, Capacity, LocalFault
from fd9_qwen_retrieval import ToolHost


def ordinary(choice, seen=()):
    from fd7_contracts import transport_issue

    issue = transport_issue(choice)
    if issue:
        raise LocalFault(issue)
    m = choice["message"]
    calls = m.get("tool_calls") or []
    visible = m.get("content") or ""
    if any(
        marker in visible
        for marker in ("<think>", "</think>", "<tool_call>", "</tool_call>")
    ):
        raise LocalFault("unparsed_visible_protocol_markup")
    if any(c["id"] in seen for c in calls):
        raise LocalFault("reused_call_id")
    if choice["finish_reason"] not in ("stop", "tool_calls"):
        raise LocalFault("invalid_finish_reason_" + str(choice["finish_reason"]))
    if choice["finish_reason"] == "tool_calls" and not calls:
        raise LocalFault("empty_native_tool_batch")
    message = {"role": "assistant", "content": visible}
    if calls:
        message["tool_calls"] = calls
    return message, ("tool_calls" if calls else choice["finish_reason"])


def asset(arm):
    if arm == "N":
        return None
    if arm == "K":
        return (ROOT / "assets/fd9/K.md").read_text(encoding="utf8")
    if arm == "F":
        return MANUAL.read_text(encoding="utf8")
    if arm == "L-T":
        verified_freeze()
        return (A / "L-T.md").read_text(encoding="utf8")
    raise ValueError("Invalid arm")


async def actor(backend, case, arm, question, conn, gate, phase="validation", rid=None):
    from fd3_run import SearchAgentConfig, finish_messages, wire_messages
    from fd6_runner import ai_message, loop, ordinary_terminal
    from fd8_runner import Agent
    from search_ttl.agent.prompts import render_system_prompt, render_user_prompt

    rid = rid or f"qwen-{case}-{arm}"
    path = WORK / "runs" / (rid + ".json")
    manual = asset(arm)
    sys = render_system_prompt(manual)
    base = [
        {"role": "system", "content": sys},
        {"role": "user", "content": render_user_prompt(question, template="bcp")},
    ]
    run = ToolHost(rid, case, arm, phase, conn)
    contract = {
        "case": case,
        "arm": arm,
        "phase": phase,
        "run": rid,
        "base_sha256": digest(base),
        "system_sha256": sha(sys.encode()),
        "schemas_sha256": digest(run.schemas),
        "config_sha256": digest(backend.config),
    }
    if phase == "validation":
        assert (
            contract["system_sha256"] == verified_freeze()["arms"][arm]["system_sha256"]
        )
    if path.exists():
        result = read(path)
        assert all(result[k] == v for k, v in contract.items())
        return result
    run.base.update(wire=base, turns=0, used=0, seen=[], last=None, fixed=None)
    decisions = []
    ids = set()
    state = {"fault": None, "last_wire": None}
    start = utc()
    t = time.monotonic()

    async def infer(wire, tools, ident, role):
        state["last_wire"] = wire
        async with gate:
            try:
                visible, log = await asyncio.to_thread(
                    project,
                    backend,
                    wire,
                    tools,
                    backend.config["minimum_output_space"],
                )
            except Capacity as err:
                dump(WORK / "checkpoints" / (ident + ".context.json"), err.audit)
                raise
            dump(WORK / "checkpoints" / (ident + ".context.json"), log)
            resp = await asyncio.to_thread(
                backend.generate,
                role,
                ident,
                visible,
                tools,
                phase=phase,
                projection={
                    "original_tokens": log["original_tokens"],
                    "actual_tokens": log["actual_tokens"],
                    "changed_messages": len(log["changes"]),
                    "sha256": digest(log),
                },
            )
            choice = resp["choices"][0]
            msg, finish = ordinary(choice, ids)
            if not tools and msg.get("tool_calls"):
                raise LocalFault("unexpected_tools_at_final")
            ids.update(c["id"] for c in msg.get("tool_calls", []))
            run.last_choice = {"message": msg, "finish_reason": finish}
            decisions.append(
                {
                    "id": ident,
                    "turn": run.turn,
                    "finish": finish,
                    "original_finish": choice["finish_reason"],
                    "prefix": log["projected_sha256"],
                    "projection": log["applied"],
                    "usage": resp["usage"],
                    "response_sha256": digest(resp),
                    "pending": len(msg.get("tool_calls", [])),
                }
            )
            return msg

    class LocalModel:
        async def ainvoke(self, messages):
            run.turn += 1
            try:
                wire = wire_messages(messages)
                return ai_message(
                    await infer(wire, run.schemas, rid + f"-d{run.turn:02d}", "actor")
                )
            except Exception as err:
                state["fault"] = err
                raise

    class LocalAgent(Agent):
        async def _async_init(self):
            self._llm = LocalModel()
            self._initialised = True

        async def _run_tools(self, s, calls):
            async with gate:
                try:
                    return await super()._run_tools(s, calls)
                except Exception as err:
                    state["fault"] = err
                    raise

    cfg = SearchAgentConfig(
        llm_model=ALIAS,
        llm_api_key="",
        llm_base_url=BASE_URL,
        user_prompt_template="bcp",
        max_search_limit=50,
        max_turn=50,
        mcp_url="http://127.0.0.1:18081/mcp",
        mcp_transport="sse",
        fd2_checkpoint="",
        reasoning_aware_retrieval=False,
    )
    agent = LocalAgent(run, cfg, manual)
    raw = await loop(True)(agent, qid=case, question=question, target="")
    fault = state["fault"]
    status = "unknown"
    final = ""
    if fault and not isinstance(fault, LocalFault):
        raise fault
    if not fault and raw.status == "error":
        raise RuntimeError("Upstream execution error before completion: " + rid)
    if isinstance(fault, Capacity) or raw.status in ("max_turn", "max_search"):
        wire = finish_messages(agent.final_state.messages)
        mode = "context_final" if isinstance(fault, Capacity) else "budget_final"
        if mode == "context_final":
            wire[-1] = {
                "role": "user",
                "content": "The local context capacity is exhausted. Using only material already visible, give your final answer now in the original format. No more tools are available.",
            }
        try:
            m = await infer(wire, None, rid + "-close", "terminal")
            if m["content"].strip():
                status, final = mode, m["content"]
        except (Capacity, LocalFault) as err:
            fault = err
    elif (
        not fault
        and raw.status == "completed"
        and run.last_choice.get("finish_reason") == "stop"
    ):
        status, final = ordinary_terminal(run.last_choice["message"], raw.final_answer)
    result = {
        **contract,
        "status": status,
        "upstream_status": raw.status,
        "fault": str(fault) if fault else None,
        "start_utc": start,
        "end_utc": utc(),
        "seconds": time.monotonic() - t,
        "turns": run.turn,
        "operations": run.used,
        "decisions": decisions,
        "ops": run.ops,
        "denials": run.denials,
        "final": final,
    }
    dump(path, result)
    print(rid, status, run.turn, run.used, flush=True)
    return result
