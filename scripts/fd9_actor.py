"""Run the unchanged FD8-H search+page host with an explicitly selected manual."""

import asyncio
import time

from experiment_runtime.scheduler import immutable
from fd3_run import SearchAgentConfig, finish_messages
from fd6_runner import EMPTY, loop, ordinary_terminal, schema_for, search_schema
from fd7_control import TransportUnknown, call, payload, rows
from fd7_paths import live
from fd7_runner import Run as NativeRun
from fd8_runner import Agent
from fd9_common import (
    FD,
    P,
    digest,
    manual,
    question,
    read,
    sha,
    utc,
    verified_asset,
)
from search_ttl.agent.prompts import render_system_prompt, render_user_prompt


def messages(case, arm):
    return [
        {"role": "system", "content": render_system_prompt(manual(arm))},
        {"role": "user", "content": render_user_prompt(question(case), template="bcp")},
    ]


def menu():
    return schema_for([search_schema()], "H", EMPTY)


class Run(NativeRun):
    def __init__(self, case, arm, phase, rep, client):
        self.case, self.mcp = case, client
        self.id = case + "-" + (rep or arm)
        self.meta = {
            "run": self.id,
            "case": case,
            "arm": arm,
            "phase": phase,
            "rep": rep,
        }
        self.arm = (
            "H"  # The common host always dispatches to the pinned reference reader.
        )
        self.assets = EMPTY
        self.base = {
            "wire": messages(case, arm),
            "used": 0,
            "turns": 0,
            "searches": 0,
            "seen": [],
            "last": None,
            "fixed": None,
            "schemas": [search_schema()],
        }
        self.schemas = menu()
        self.used = self.turn = 0
        self.cap = self.turn_cap = 50
        self.seen = set()
        self.decisions = []
        self.routes = []
        self.ops = []
        self.denials = []
        self.model_error = None
        self.last_choice = {}

    async def go(self):
        live()
        arm = self.meta["arm"]
        phase = self.meta["phase"]
        if phase == "validation":
            verified_asset()
        elif arm != "K":
            raise ValueError("Source collection requires K")
        assert (
            read(FD / "system/format.json")["roundtrip"]
            and read(FD / "system/ready.json")["rank_window_matches"] == 5
        )
        assert read(FD / "system/engineering.json")["page0_page1_exact"]
        contract = {
            "base_sha256": digest(self.base["wire"]),
            "assets_sha256": digest(self.assets),
            "system_sha256": sha(self.base["wire"][0]["content"].encode()),
            "schemas_sha256": digest(self.schemas),
            "operation_cap": 50,
            "decision_cap": 50,
        }
        assert (
            contract["schemas_sha256"]
            == read(P / "config.redacted.json")["schema_sha256"]
        )
        path = FD / "runs" / (self.id + ".json")
        if path.exists():
            saved = read(path)
            assert all(saved[k] == v for k, v in {**self.meta, **contract}.items())
            return saved
        start = utc()
        tick = time.monotonic()
        cfg = SearchAgentConfig(
            llm_model="deepseek-flash",
            llm_api_key="",
            llm_base_url="https://api.deepseek.com",
            user_prompt_template="bcp",
            max_search_limit=50,
            max_turn=50,
            mcp_url="http://127.0.0.1:18081/mcp",
            mcp_transport="sse",
            fd2_checkpoint="",
            reasoning_aware_retrieval=False,
        )
        agent = Agent(self, cfg, manual(arm))
        raw = await loop(True)(
            agent, qid=self.case, question=question(self.case), target=""
        )
        if self.model_error:
            pending = [
                r
                for r in rows()
                if r.get("run") == self.id
                and r["status"] in ("reserved", "unsettled", "identity_mismatch")
            ]
            if pending or not isinstance(self.model_error, TransportUnknown):
                raise self.model_error
        status, final = "unknown", ""
        fault = type(self.model_error).__name__ if self.model_error else None
        if raw.status in ("max_turn", "max_search"):
            try:
                data = await asyncio.to_thread(
                    call,
                    self.id + "-close",
                    "terminal",
                    payload(finish_messages(agent.final_state.messages)),
                    **self.meta,
                )
                ch = data["choices"][0]
                m = ch["message"]
                if (
                    ch["finish_reason"] == "stop"
                    and (m.get("content") or "").strip()
                    and not m.get("tool_calls")
                ):
                    status, final = "budget_final", m["content"]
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
            status, final = ordinary_terminal(
                self.last_choice["message"], raw.final_answer
            )
            if not final.strip():
                status = "unknown"
        rec = {
            **self.meta,
            **contract,
            "start_utc": start,
            "end_utc": utc(),
            "seconds": round(time.monotonic() - tick, 4),
            "status": status,
            "official_status": raw.status,
            "turns": self.turn,
            "operations": self.used,
            "decisions": self.decisions,
            "ops": self.ops,
            "denials": self.denials,
            "final": final,
            "fault": fault,
        }
        immutable(path, rec)
        print(self.id, status, self.turn, self.used, flush=True)
        return rec


async def actor(case, arm, phase, rep=None):
    from experiment_runtime.search import client

    async with client() as conn:
        return await Run(case, arm, phase, rep, conn).go()
