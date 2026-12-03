"""Run the upstream SearchAgent.arun with bounded, logged DeepSeek and real local MCP adapters."""

import argparse
import asyncio
import dataclasses
import json
import os
import sys
import time

from common import ART, canonical, read, sha
from fd2_control import FD, PROTO, rows, stamp
from fd2_http import payload, save, search_schema, send
from fd2_retrieve import URL, client, fetch
from fd2_upstream import VENDOR, evaluation

os.environ.update(
    LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false", WANDB_MODE="disabled"
)
sys.path.insert(0, str(VENDOR / "src"))
from langchain_core.messages import AIMessage
from search_ttl.agent import extract
from search_ttl.agent.search_agent import SearchAgent, SearchAgentConfig

# The upstream wrapper delegates to this exact function. Avoid eager training/telemetry package imports.
extract.extract_exact_answer = evaluation("answer_extract").extract_exact_answer
CLOSE = "The search and decision budget is exhausted. Using only the material already visible, give your final answer now in the original format. No further searches are available."


def wire_messages(messages):
    result = []
    for m in messages:
        if m.type in ("human", "system"):
            result.append(
                {
                    "role": "user" if m.type == "human" else "system",
                    "content": m.content,
                }
            )
        elif m.type == "tool":
            result.append(
                {"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content}
            )
        elif m.type == "ai":
            original = m.additional_kwargs["fd2_original_assistant"]
            result.append(
                {
                    k: original[k]
                    for k in ("role", "content", "tool_calls", "reasoning_content")
                    if k in original
                }
            )
        else:
            raise ValueError("Unsupported upstream message class")
    return result


def finish_messages(messages):
    wire = wire_messages(messages)
    # A multi-call batch at the cap may include several unexecuted calls. Pair every ID for API continuity.
    outstanding = {}
    for m in wire:
        if m["role"] == "assistant":
            for c in m.get("tool_calls") or []:
                outstanding[c["id"]] = True
        elif m["role"] == "tool":
            outstanding.pop(m["tool_call_id"], None)
    for key in outstanding:
        wire.append(
            {
                "role": "tool",
                "tool_call_id": key,
                "content": "(search budget exhausted; please answer with what you have.)",
            }
        )
    return [*wire, {"role": "user", "content": CLOSE}]


class Cutoff(Exception):
    """A provider, infrastructure or reservation failure that cannot be scored as ordinary task failure."""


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


class LoggedSearch:
    name = "search"

    def __init__(self, run):
        self.run = run

    async def ainvoke(self, args):
        run = self.run
        if run.fault:
            raise Cutoff("Prior infrastructure or budget stop")
        if run.searches >= run.plan["search_per_arm"]:
            raise Cutoff("Search cap")
        run.searches += 1
        ident = run.rid + f"-s{run.searches:02d}"
        query = args["query"]
        private = FD / "retrievals" / (ident + ".json")
        try:
            if private.exists():
                record = read(private)
                prior = next(r for r in rows("search") if r["id"] == ident)
                if (
                    record["query"] != query
                    or prior["status"] != "ok"
                    or sha(record["tool_str"].encode()) != prior["visible_sha256"]
                ):
                    raise Cutoff("Inconsistent prior private receipt")
            else:
                record = await fetch(
                    run.mcp,
                    ident,
                    query,
                    "actor",
                    case=run.case,
                    arm=run.arm,
                    turn=run.turns,
                )
        except Exception as err:
            run.fault = "search_" + type(err).__name__
            raise
        run.events.append(
            {
                "kind": "search",
                "id": ident,
                "turn": run.turns,
                "search": run.searches,
                "query_sha256": sha(query.encode()),
                "visible_sha256": sha(record["tool_str"].encode()),
                "received": len(record["docs"]),
            }
        )
        run.persist()
        return record["wire"]


class BoundedAgent(SearchAgent):
    def __init__(self, run, cfg, manual):
        super().__init__(cfg, manual)
        self.run = run

    async def _async_init(self):
        self._llm = LoggedModel(self.run)
        self._tool_by_name = {"search": LoggedSearch(self.run)}
        self._initialised = True

    async def _connect_tools(self):
        if self.run.fault:
            raise Cutoff("Recorded tool failure")
        self._tool_by_name = {"search": LoggedSearch(self.run)}

    async def _run_tools(self, state, tool_calls):
        await super()._run_tools(state, tool_calls)
        if self.run.fault:
            state.status = "infrastructure_error"
        elif self.run.searches >= self.config.max_search_limit:
            state.status = "max_search"

    def _finalise(self, state):
        self.final_state = state
        return super()._finalise(state)


class ArmRun:
    def __init__(self, case, arm, mcp, checkpoint):
        self.case = case
        self.arm = arm
        self.rid = case + "-" + arm
        self.mcp = mcp
        self.checkpoint = checkpoint
        self.plan = read(PROTO / "plan.json")
        self.schema = search_schema()
        self.events = []
        self.turns = 0
        self.searches = 0
        self.fault = None

    def persist(self):
        save(FD / "runs" / (self.rid + ".events.json"), self.events)

    async def go(self):
        path = FD / "runs" / (self.rid + ".trajectory.json")
        if path.exists():
            return read(path)
        started = stamp()
        before = time.monotonic()
        manual = (ART / "experience/deepseek/finder.md").read_text(encoding="utf-8")
        if (
            sha((ART / "experience/deepseek/finder.md").read_bytes())
            != "9a807b3d9f3a0e52d40c28d3f55b7532692df6603e0d2654e0acced848215bc5"
        ):
            raise ValueError("Official manual changed")
        question = read(FD / "runs" / (self.case + ".input.json"))["question"]
        cfg = SearchAgentConfig(
            llm_model=self.plan["model"],
            llm_api_key="",
            llm_base_url="https://api.deepseek.com",
            user_prompt_template="bcp",
            max_search_limit=self.plan["search_per_arm"],
            max_turn=self.plan["decisions_per_arm"],
            mcp_url=URL,
            mcp_transport="sse",
            tool_call_timeout_s=180,
        )
        cfg.fd2_checkpoint = self.checkpoint if self.arm == "M" else ""
        agent = BoundedAgent(self, cfg, manual)
        official = await agent.arun(qid=self.case, question=question, target="")
        status = official.status
        final = official.final_answer
        if self.fault or status == "error":
            status = (
                "truncated"
                if self.fault == "truncated_model_output"
                else "infrastructure_error"
            )
            final = ""
        elif status in ("max_search", "max_turn"):
            wire = finish_messages(agent.final_state.messages)
            ident = self.rid + "-close"
            try:
                data = await asyncio.to_thread(
                    send,
                    ident,
                    "terminal",
                    payload(wire),
                    case=self.case,
                    arm=self.arm,
                    checkpoint_seen=False,
                    system_sha256=sha(wire[0]["content"].encode()),
                )
                c = data["choices"][0]
                final = c["message"].get("content") or ""
                if c.get("finish_reason") == "length":
                    status = "truncated"
                else:
                    status = "budget_final" if final.strip() else "natural_no_answer"
            except Exception as e:
                self.fault = str(e)
                status = "infrastructure_error"
                final = ""
        elif status == "completed" and not final.strip():
            status = "natural_no_answer"
        result = {
            "rid": self.rid,
            "case": self.case,
            "arm": self.arm,
            "start_utc": started,
            "end_utc": stamp(),
            "seconds": round(time.monotonic() - before, 3),
            "turns": self.turns,
            "searches": self.searches,
            "official_status": official.status,
            "status": status,
            "fault": self.fault,
            "final_text": final,
            "extracted_answer": evaluation("answer_extract").extract_exact_answer(final)
            if final
            else None,
            "core_trajectory": dataclasses.asdict(official),
            "events": self.events,
        }
        save(path, result)
        print(self.rid, status, self.turns, self.searches, flush=True)
        return result


async def run_queue(only_case=None):
    from fd2_score import score

    if not (FD / "system/format_ok.json").exists():
        raise RuntimeError("Real provider tool format preflight required")
    decision = read(PROTO / "intervention_decision.json")
    cpfile = PROTO / "frozen_checkpoint.txt"
    checkpoint = (
        cpfile.read_text(encoding="utf-8").strip() if decision["run_modified"] else ""
    )
    if (
        decision["run_modified"]
        and sha(checkpoint.encode()) != decision["checkpoint_text_sha256"]
    ):
        raise ValueError("Checkpoint differs from freeze")
    async with client() as conn:
        for row in read(PROTO / "sample_manifest.redacted.json")["cases"]:
            if only_case and row["case"] != only_case:
                continue
            for arm in row["order"]:
                if arm == "M" and not decision["run_modified"]:
                    continue
                run = ArmRun(row["case"], arm, conn, checkpoint)
                outcome = await run.go()
                if outcome["status"] == "infrastructure_error":
                    raise RuntimeError(
                        "Technical stop; audit private record " + run.rid
                    )
                score(row["case"], arm)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", choices=("V01", "V04", "V03"))
    asyncio.run(run_queue(p.parse_args().case))
