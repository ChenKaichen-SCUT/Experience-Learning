"""Isolated prospective adapter around the published host and the deployed FINDER arun."""

import asyncio
import time

from experiment_runtime.scheduler import immutable
from fd3_run import SearchAgentConfig, finish_messages
from fd4_tools import READ
from fd6_runner import (
    BUDGET,
    EMPTY,
    ToolMessage,
    experience,
    loop,
    ordinary_terminal,
    schema_for,
    search_schema,
)
from fd7_control import TransportUnknown, call, payload, rows
from fd7_paths import live
from fd7_runner import Agent as HostAgent
from fd7_runner import Model as HostModel
from fd7_runner import Run as HostRun
from fd8_common import FD, MANUAL, R, digest, read, tool, utc
from search_ttl.agent.prompts import render_system_prompt, render_user_prompt


def question(c):
    return read(FD / "cases" / (c + ".input.json"))["question"]


def boundary(c):
    path = FD / "cases" / (c + ".boundary.json")
    if path.exists():
        return read(path)
    return {
        "wire": [
            {
                "role": "system",
                "content": render_system_prompt(MANUAL.read_text(encoding="utf8")),
            },
            {
                "role": "user",
                "content": render_user_prompt(question(c), template="bcp"),
            },
        ],
        "used": 0,
        "turns": 0,
        "seen": [],
        "searches": 0,
        "last": None,
        "fixed": None,
        "schemas": [search_schema()],
    }


def bundle(arm, extra=False):
    assets = {**EMPTY, "tools": {}, "experience": []}
    if arm.startswith("G-"):
        code, schema, paths = tool(arm)
        assets["tools"][schema["name"]] = {**schema, "code": code}
        if extra:
            from fd8_common import ROOT

            assets["experience"] = [
                (ROOT / p).read_text(encoding="utf8")
                for p in sorted(paths)
                if p.endswith(".md")
            ]
    elif extra:
        raise ValueError("No learned text for this arm")
    return assets


class Model(HostModel):
    async def ainvoke(self, messages):
        try:
            return await super().ainvoke(messages)
        except Exception as e:
            self.r.model_error = e
            raise


class Agent(HostAgent):
    async def _async_init(self):
        self._llm = Model(self.r)
        self._initialised = True

    async def _run_tools(self, state, calls):
        r = self.r
        if r.cap == 50:
            return await super()._run_tools(state, calls)
        # Same common per-batch snapshot and budget denial, with the six-operation local contract.
        visible = frozenset(r.seen)
        for item in calls:
            name, args, ident = item["name"], item["args"], item["id"]
            if r.used >= r.cap:
                text = BUDGET
                r.denials.append({"turn": r.turn, "call": digest(ident)})
            else:
                op = await r.operate(name, args, ident, visible)
                text = op["text"]
                state.steps.extend(
                    [
                        {"type": "tool_call", "tool_name": name, "arguments": args},
                        {"type": "tool_result", "tool_name": name, "output": text},
                    ]
                )
            state.messages.append(ToolMessage(content=text, tool_call_id=ident))
        state.search_count = r.base["searches"]
        state.retrieved_docids = sorted(r.seen)
        if r.used >= r.cap:
            state.status = "max_search"


class Run(HostRun):
    def __init__(self, case, arm, phase, client, extra=False):
        self.id = f"{phase}-{case}-{arm}"
        self.arm, self.case, self.mcp = arm, case, client
        self.meta = {"case": case, "arm": arm, "run": self.id, "phase": phase}
        self.assets = bundle(arm, extra)
        self.base = boundary(case)
        self.local = phase in ("local", "bundle-base", "bundle-text")
        assert self.local == bool(self.base["used"])
        # Only the future menu changes. Prior assistant/tool bytes and IDs are retained.
        self.base = {**self.base, "schemas": [] if self.local else [search_schema()]}
        self.schemas = schema_for(self.base["schemas"], arm, self.assets)
        assert [s["function"]["name"] for s in self.schemas] == (
            [] if self.local else ["search"]
        ) + (
            []
            if arm == "O"
            else [
                READ["function"]["name"]
                if arm == "H"
                else next(iter(self.assets["tools"]))
            ]
        )
        self.used = self.base["used"]
        self.turn = self.base["turns"]
        self.cap = min(50, self.used + 6) if self.local else 50
        self.turn_cap = min(50, self.turn + 6) if self.local else 50
        self.seen = set(self.base["seen"])
        self.ops = []
        self.decisions = []
        self.routes = []
        self.denials = []
        self.last_choice = {}
        self.model_error = None

    async def go(self):
        live()
        if (
            not (R / "offline_seal.json").is_file()
            or not (FD / "system/sandbox.json").is_file()
            or not (FD / "system/format.json").is_file()
        ):
            raise RuntimeError("FD8 admission incomplete")
        if not self.local and not (FD / "system/ready.json").is_file():
            raise RuntimeError("Missing real scalar calibration")
        path = FD / "runs" / (self.id + ".json")
        contract = {
            "base_sha256": digest(self.base["wire"]),
            "assets_sha256": digest(self.assets),
            "schemas_sha256": digest(self.schemas),
            "operation_cap": self.cap,
            "decision_cap": self.turn_cap,
        }
        if path.exists():
            saved = read(path)
            assert all(saved[k] == v for k, v in {**contract, **self.meta}.items())
            return saved
        start = utc()
        tick = time.monotonic()
        manual = MANUAL.read_text(encoding="utf8")
        assert self.base["wire"][0]["content"] == render_system_prompt(manual)
        cfg = SearchAgentConfig(
            llm_model="deepseek-flash",
            llm_api_key="",
            llm_base_url="https://api.deepseek.com",
            user_prompt_template="bcp",
            max_search_limit=self.cap,
            max_turn=self.turn_cap,
            mcp_url="http://127.0.0.1:18081/mcp",
            mcp_transport="sse",
            fd2_checkpoint="",
            reasoning_aware_retrieval=False,
        )
        agent = Agent(self, cfg, experience(manual, self.assets))
        raw = await loop(True)(
            agent, qid=self.case, question=question(self.case), target=""
        )
        if self.model_error:
            unresolved = [
                x
                for x in rows()
                if x.get("run") == self.id
                and x["status"] in ("reserved", "unsettled", "identity_mismatch")
            ]
            if unresolved or not isinstance(self.model_error, TransportUnknown):
                raise self.model_error
        status, final = "unknown", ""
        upstream = raw.final_answer
        fault = type(self.model_error).__name__ if self.model_error else None
        if raw.status in ("max_turn", "max_search"):
            try:
                response = await asyncio.to_thread(
                    call,
                    self.id + "-close",
                    "terminal",
                    payload(finish_messages(agent.final_state.messages)),
                    **self.meta,
                )
                choice = response["choices"][0]
                msg = choice["message"]
                if (
                    choice["finish_reason"] == "stop"
                    and msg.get("content", "")
                    and not msg.get("tool_calls")
                ):
                    status, final = "budget_final", msg["content"]
            except TransportUnknown:
                if any(
                    x["status"] in ("reserved", "unsettled") and x.get("run") == self.id
                    for x in rows()
                ):
                    raise
                fault = "terminal_transport"
        elif (
            raw.status == "completed"
            and self.last_choice.get("finish_reason") == "stop"
        ):
            status, final = ordinary_terminal(self.last_choice["message"], upstream)
            if not final.strip():
                status = "unknown"
        result = {
            **self.meta,
            **contract,
            "start_utc": start,
            "end_utc": utc(),
            "seconds": round(time.monotonic() - tick, 4),
            "status": status,
            "official_status": raw.status,
            "prior_turns": self.base["turns"],
            "prior_operations": self.base["used"],
            "turns": self.turn - self.base["turns"],
            "operations": self.used - self.base["used"],
            "decisions": self.decisions,
            "ops": self.ops,
            "routes": self.routes,
            "denials": self.denials,
            "final": final,
            "upstream": upstream,
            "fault": fault,
        }
        immutable(path, result)
        print(self.id, status, result["turns"], result["operations"], flush=True)
        return result


async def run(c, arm, phase, extra=False):
    if phase in ("local", "bundle-base", "bundle-text"):
        return await Run(c, arm, phase, None, extra).go()
    from experiment_runtime.search import client

    async with client() as mcp:
        return await Run(c, arm, phase, mcp, extra).go()
