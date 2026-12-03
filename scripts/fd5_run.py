"""Start the real upstream FINDER loop from an empty state, with stage-local accounting."""

import asyncio
import dataclasses
import json
import time

from common import ART, canonical, read, sha
from fd3_run import (
    Cutoff,
    SearchAgent,
    SearchAgentConfig,
    finish_messages,
    wire_messages,
)
from fd5_http import payload, save, search_schema, send
from fd5_paths import FD, P, iso
from fd5_retrieve import URL
from fd5_tools import READ, ArmTools
from langchain_core.messages import AIMessage, ToolMessage


class LoggedModel:
    def __init__(self, run):
        self.run = run

    async def ainvoke(self, messages):
        run = self.run
        run.turns += 1
        wire = wire_messages(messages)
        checked = bool(
            run.checkpoint
            and wire[-1]["role"] == "user"
            and wire[-1]["content"] == run.checkpoint
        )
        prefix = wire[:-1] if checked else wire
        ident = run.rid + f"-t{run.turns:02d}"
        meta = {
            "case": run.case,
            "arm": run.arm,
            "turn": run.turns,
            "checkpoint_seen": checked,
            "base_prefix_sha256": sha(canonical(prefix)),
            "system_sha256": sha(wire[0]["content"].encode()),
            "checkpoint_sha256": sha(run.checkpoint.encode()) if checked else None,
        }
        run.events.append({"kind": "decision", "id": ident, **meta})
        run.persist()
        try:
            data = await asyncio.to_thread(
                send, ident, "actor", payload(wire, run.schema), **meta
            )
        except Exception as err:
            run.fault = str(err)
            raise
        choice = data["choices"][0]
        msg = choice["message"]
        run.events[-1]["finish_reason"] = choice.get("finish_reason")
        run.persist()
        if choice.get("finish_reason") == "length":
            run.fault = "truncated_model_output"
            raise Cutoff(run.fault)
        parsed = []
        for call in msg.get("tool_calls") or []:
            f = call["function"]
            parsed.append(
                {
                    "name": f["name"],
                    "args": json.loads(f["arguments"]),
                    "id": call["id"],
                    "type": "tool_call",
                }
            )
        return AIMessage(
            content=msg.get("content") or "",
            tool_calls=parsed,
            additional_kwargs={
                "reasoning_content": msg.get("reasoning_content") or "",
                "fd2_original_assistant": msg,
            },
        )


class EvaluationAgent(SearchAgent):
    def __init__(self, run, config, experience):
        super().__init__(config, experience)
        self.run = run

    async def _async_init(self):
        self._llm = LoggedModel(self.run)
        self._initialised = True

    async def _run_tools(self, state, calls):
        run = self.run
        visible = frozenset(run.tools.seen)
        for c in calls:
            name, args, ident = c["name"], c["args"], c["id"]
            if run.tools.used >= run.tools.limit:
                message = "(search budget exhausted; please answer with what you have.)"
                run.denials.append(
                    {
                        "turn": run.turns,
                        "id_sha256": sha(ident.encode()),
                        "reason": "total_cap",
                    }
                )
            else:
                try:
                    message = await run.tools.execute(
                        name, args, run.turns, ident, visible
                    )
                except Exception as exc:  # noqa: BLE001 - persist third-party failures as technical unknowns
                    run.fault = "tool_" + type(exc).__name__ + ": " + str(exc)[:120]
                    state.status = "infrastructure_error"
                    break
                state.steps.append(
                    {"type": "tool_call", "tool_name": name, "arguments": args}
                )
                state.steps.append(
                    {"type": "tool_result", "tool_name": name, "output": message}
                )
                if name == "search":
                    state.last_successful_search_id = ident
            state.messages.append(ToolMessage(content=message, tool_call_id=ident))
        state.retrieved_docids = list(
            dict.fromkeys([*state.retrieved_docids, *sorted(run.tools.seen)])
        )
        state.search_count = run.prior_searches + run.tools.searches
        if not run.fault and run.tools.used >= run.tools.limit:
            state.status = "max_search"
        run.persist()

    def _finalise(self, state):
        self.final_state = state
        return super()._finalise(state)


def experience(arm):
    arm = {
        "L1B": "LB",
        "L1K": "LK",
        "L1C": "LC",
        "L2B": "LB",
        "L2K": "LK",
        "L2C": "LC",
    }.get(arm, arm)
    if arm in ("B", "LB"):
        return ""
    if arm == "LK":
        return (FD / "runtime/skeleton.md").read_text(encoding="utf8")
    path = ART / "experience/deepseek/finder.md"
    if sha(path.read_bytes()) != read(P / "sources.lock.json")["manual"]["sha256"]:
        raise ValueError("Official full manual changed")
    return path.read_text(encoding="utf8")


class FirstRun:
    def __init__(self, case, arm, mcp):
        self.case, self.arm, self.rid = case, arm, case + "-" + arm
        self.events, self.denials = [], []
        self.turns = self.prior_searches = self.prior_turns = 0
        self.cap = 50
        self.fault = None
        self.checkpoint = ""
        self.schema = [search_schema()]
        self.tools = ArmTools(case, arm, mcp)
        if self.tools.allow_read:
            self.schema.append(READ)

    def persist(self):
        save(FD / "runs" / (self.rid + ".events.json"), self.events + self.tools.events)

    async def invoke(self, cfg, question):
        agent = EvaluationAgent(self, cfg, experience(self.arm))
        raw = await agent.arun(qid=self.case, question=question, target="")
        return agent, raw

    async def go(self):
        path = FD / "runs" / (self.rid + ".trajectory.json")
        if path.exists():
            return read(path)
        started, tick = iso(), time.monotonic()
        question = read(FD / "runs" / (self.case + ".input.json"))["question"]
        cfg = SearchAgentConfig(
            llm_model=read(P / "plan.json")["model"],
            llm_api_key="",
            llm_base_url="https://api.deepseek.com",
            user_prompt_template="bcp",
            max_search_limit=50,
            max_turn=self.prior_turns + self.cap,
            mcp_url=URL,
            mcp_transport="sse",
            tool_call_timeout_s=180,
            fd2_checkpoint="",
            reasoning_aware_retrieval=False,
        )
        status, final, raw = "infrastructure_error", "", None
        try:
            agent, raw = await self.invoke(cfg, question)
            status, final = raw.status, raw.final_answer
            if self.fault or status in ("error", "infrastructure_error"):
                status = (
                    "truncated"
                    if self.fault == "truncated_model_output"
                    else "infrastructure_error"
                )
                final = ""
            elif status in ("max_search", "max_turn"):
                wire = finish_messages(agent.final_state.messages)
                data = await asyncio.to_thread(
                    send,
                    self.rid + "-close",
                    "terminal",
                    payload(wire),
                    case=self.case,
                    arm=self.arm,
                    system_sha256=sha(wire[0]["content"].encode()),
                )
                choice = data["choices"][0]
                final = choice["message"].get("content") or ""
                status = (
                    "truncated"
                    if choice.get("finish_reason") == "length"
                    else "budget_final"
                    if final.strip()
                    else "natural_no_answer"
                )
                if status == "truncated":
                    final = ""
            elif not final.strip():
                status = "natural_no_answer"
        except Exception as exc:  # noqa: BLE001 - persist third-party failures as technical unknowns
            self.fault = type(exc).__name__ + ": " + str(exc)[:140]
            status, final = "infrastructure_error", ""
        result = {
            "case": self.case,
            "arm": self.arm,
            "rid": self.rid,
            "start_utc": started,
            "end_utc": iso(),
            "seconds": round(time.monotonic() - tick, 3),
            "status": status,
            "fault": self.fault,
            "turns": self.turns,
            "used": self.tools.used,
            "searches": self.tools.searches,
            "pages": self.tools.pages,
            "search_attempts": self.tools.search_attempts,
            "read_attempts": self.tools.read_attempts,
            "denied_reads": self.tools.denied_reads,
            "tool_limit": self.tools.limit,
            "read_limit": self.tools.read_limit,
            "decision_limit": self.cap,
            "prior_turns": self.prior_turns,
            "prior_searches": self.prior_searches,
            "final_text": final,
            "tools": self.tools.events,
            "unexecuted_after_cap": self.denials,
            "core_trajectory": dataclasses.asdict(raw) if raw else None,
        }
        save(path, result)
        self.persist()
        print(self.rid, status, self.turns, self.tools.used, flush=True)
        return result
