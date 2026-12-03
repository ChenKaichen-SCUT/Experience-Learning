"""Short real continuations, entered only from a verified, sealed main-run decision boundary."""

import asyncio
import importlib.util
import re
import sys
from functools import lru_cache

from common import canonical, dump, read, sha, write
from fd2_upstream import VENDOR
from fd5_audit import freeze_results
from fd5_paths import FD, REPORT, P, iso, left
from fd5_retrieve import client
from fd5_run import EvaluationAgent, FirstRun, experience
from fd5_schedule import isolated_grade
from fd5_tools import ArmTools
from fd5_wire import decode, replay
from search_ttl.agent.prompts import render_system_prompt


def skeleton():
    from search_ttl.experience.staged_playbook import StagedPlaybook

    full = experience("C")
    play = StagedPlaybook.from_text(full)
    counts = {sec: len(bs) for sec, bs in play._bullets.items()}
    if counts != {"FIND": 10, "VERIFY": 1, "DECIDE": 5}:
        raise ValueError("Unexpected staged manual")
    keep = []
    dropping = False
    for line in full.splitlines():
        if line.startswith("#"):
            dropping = False
        if re.match(r"^\[[A-Z]+-\d+\]\s*::", line):
            dropping = True
        if not dropping:
            keep.append(line)
    text = "\n".join(keep).rstrip() + "\n"
    empty = StagedPlaybook(bullets={}, header=play._header).render()
    original_lines = [s for s in text.splitlines() if s.strip()]
    official_lines = [
        s for s in empty.splitlines() if s.strip() and not s.startswith("(empty ")
    ]
    assert original_lines == official_lines
    assert not any(StagedPlaybook.from_text(text)._bullets.values())
    write(FD / "runtime/skeleton.md", text)
    return {
        "full_entries": counts,
        "skeleton_entries": 0,
        "fixed_lines": len(original_lines),
        "skeleton_sha256": sha(text.encode()),
        "manual_sha256": sha(full.encode()),
        "compiled_against": "StagedPlaybook.from_text/render",
    }


@lru_cache(maxsize=1)
def local_loop():
    path = VENDOR / "src/search_ttl/agent/search_agent.py"
    source = path.read_text(encoding="utf8")
    boundary = '        while state.status == "running":'
    if source.count(boundary) != 1:
        raise ValueError("Unrecognized upstream loop")
    copy = FD / "runtime/search_agent_fd5_local.py"
    write(
        copy,
        source.replace(boundary, "        self.restore_boundary(state)\n\n" + boundary),
    )
    name = "search_ttl.agent._fd5_local"
    spec = importlib.util.spec_from_file_location(name, copy)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module.SearchAgent.arun


class ContinuedAgent(EvaluationAgent):
    def restore_boundary(self, state):
        b = self.run.boundary
        wire = [
            {
                "role": "system",
                "content": render_system_prompt(experience(self.run.arm)),
            },
            *b.wire[1:],
        ]
        state.messages = decode(wire)
        state.turn = b.turns
        state.search_count = b.searches
        state.retrieved_docids = sorted(b.seen)
        state.last_successful_search_id = b.last_search_id
        for msg in state.messages:
            if msg.type == "ai":
                if msg.content:
                    state.raw_response = msg.content
                state.last_reasoning = (
                    msg.additional_kwargs.get("reasoning_content") or ""
                ).strip()


class LocalRun(FirstRun):
    def __init__(self, item, arm, mcp):
        super().__init__(item["case"], arm, mcp)
        b = self.boundary = replay(self.case, item["source_arm"], item["before_turn"])
        if sha(canonical(b.wire[1:])) != item["shared_history_sha256"]:
            raise ValueError("Frozen wire differs")
        self.prior_turns = b.turns
        self.prior_searches = b.searches
        self.cap = min(4, 50 - b.turns)
        self.tools = ArmTools(
            self.case,
            arm,
            mcp,
            limit=min(4, 50 - b.used),
            read_limit=min(4, 8 - b.reads),
            prior=b.seen,
        )

    async def invoke(self, cfg, question):
        agent = ContinuedAgent(self, cfg, experience(self.arm))
        result = await local_loop()(agent, qid=self.case, question=question, target="")
        return agent, result


def make_plan(items, reason):
    seal = freeze_results()
    require = REPORT / "main_review_seal.json"
    if not require.exists():
        raise RuntimeError("Freeze the human main analysis first")
    if len(items) > 2 or len({i["case"] for i in items}) != len(items):
        raise ValueError("At most two distinct states")
    states = []
    for index, item in enumerate(items):
        if item["case"] not in seal["review"]["selected"]:
            raise ValueError("State outside frozen review")
        b = replay(item["case"], item["source_arm"], item["before_turn"])
        if b.turns == 0 or b.used == 0 or not b.seen or b.used >= 50 or b.turns >= 50:
            raise ValueError("Ineligible state")
        states.append(
            dict(
                **item,
                shared_history_sha256=sha(canonical(b.wire[1:])),
                original_system_sha256=sha(b.wire[0]["content"].encode()),
                prior_turns=b.turns,
                prior_tools=b.used,
                prior_searches=b.searches,
                prior_read_attempts=b.reads,
                historical_visible_document_count=len(b.seen),
                order=["LB", "LK", "LC"] if index == 0 else ["LC", "LK", "LB"],
            )
        )
    path = P / "diagnostic_plan.json"
    if path.exists():
        raise RuntimeError("Diagnostic plan already frozen")
    count = skeleton() if items else None
    if items:
        write(
            P / "diagnostic_skeleton.md",
            (FD / "runtime/skeleton.md").read_text(encoding="utf8"),
        )
        count.update(
            artifact="protocol/fd5/diagnostic_skeleton.md",
            license="CC BY 4.0",
            attribution="FINDER authors, Yinxxx/finder-bcp-artifacts. Derived by removing 16 learned entries; the fixed stage guidance is preserved.",
        )
    dump(
        path,
        {
            "frozen_utc": iso(),
            "review_seal_sha256": sha(require.read_bytes()),
            "main_result_sha256": seal["result_sha256"],
            "reason": reason,
            "states": states,
            "skeleton": count,
            "samples_per_state_arm": 1,
        },
    )


def plans():
    result = [read(P / "diagnostic_plan.json")]
    if (P / "diagnostic_amendment.json").exists():
        result.append(read(P / "diagnostic_amendment.json"))
    if (P / "financial_authorization.json").exists():
        result.append(read(P / "financial_authorization.json"))
    return result


def amend_after_nondispatch(case, source, turn):
    from fd5_control import conservative, rows
    from fd5_http import payload, search_schema
    from fd5_tools import READ

    original = P / "diagnostic_plan.json"
    target = P / "diagnostic_amendment.json"
    first = read(original)
    seals = read(REPORT / "main_review_seal.json")
    if (
        target.exists()
        or len(first["states"]) != 1
        or any(r["account"] == "local" for r in rows())
    ):
        raise ValueError("Expected zero dispatched local attempts and one locked state")
    first_state = first["states"][0]
    if any(
        read(FD / "runs" / (case + "-" + a + ".trajectory.json"))["fault"]
        != "Phase cost cap or closing reserve"
        for a in first_state["order"]
    ):
        raise ValueError("Other failure at first admission")
    if f"{case}-{source}-t{turn:02d}" not in seals["decision_states"]:
        raise ValueError("Second state was not in the original sealed review")
    original_boundary = replay(
        case, first_state["source_arm"], first_state["before_turn"]
    )
    b = replay(case, source, turn)

    def estimates(boundary):
        out = {}
        for condition in ("LB", "LK", "LC"):
            wire = [
                {
                    "role": "system",
                    "content": render_system_prompt(experience(condition)),
                },
                *boundary.wire[1:],
            ]
            _, _, worst = conservative(payload(wire, [search_schema(), READ]))
            reserve = float(worst)
            floor = max(
                read(P / "plan.json")["final_and_grading_floor_usd"]["local"],
                reserve + 0.006 + 0.004 * 2,
            )
            out[condition] = {
                "request_bound_usd": round(reserve, 9),
                "closing_reserve_usd": round(floor, 9),
                "required_usd": round(reserve + floor, 9),
            }
        return out

    e0, e1 = estimates(original_boundary), estimates(b)
    cap = read(P / "plan.json")["phase_caps"]["local"]
    if not all(x["required_usd"] > cap for x in e0.values()) or not all(
        x["required_usd"] <= cap for x in e1.values()
    ):
        raise ValueError("No shared admissible comparison")
    state = dict(
        first_state,
        case=case,
        source_arm=source,
        before_turn=turn,
        order=["L2C", "L2K", "L2B"],
        carryover="三组共同继承 C 搜到二手篇名及同期读到家庭线索后的真实历史。两处历史分别封存，之间不做效果配对。",
        shared_history_sha256=sha(canonical(b.wire[1:])),
        original_system_sha256=sha(b.wire[0]["content"].encode()),
        prior_turns=b.turns,
        prior_tools=b.used,
        prior_searches=b.searches,
        prior_read_attempts=b.reads,
        historical_visible_document_count=len(b.seen),
    )
    dump(
        target,
        {
            "frozen_utc": iso(),
            "initial_plan_sha256": sha(original.read_bytes()),
            "review_seal_sha256": first["review_seal_sha256"],
            "reason": "第一个状态的三次准入全部在发送之前遭预算门禁拒绝，零 HTTP、零工具、零费用。第二状态取自已封存精读状态，所求原刊事实、成功保护和收益判据相同。两个状态及所有尝试均保留。第二状态按既定反序。",
            "first_projection": e0,
            "second_projection": e1,
            "phase_cap_usd": cap,
            "states": [state],
            "samples_per_state_arm": 1,
        },
    )


async def run():
    path = P / (
        "financial_authorization.json"
        if (P / "financial_authorization.json").exists()
        else "diagnostic_amendment.json"
        if (P / "diagnostic_amendment.json").exists()
        else "diagnostic_plan.json"
    )
    plan = read(path)
    if plan["review_seal_sha256"] != sha(
        (REPORT / "main_review_seal.json").read_bytes()
    ):
        raise ValueError("Changed main analysis")
    end = (
        FD
        / "system"
        / (
            "diagnostic_authorized_end.json"
            if path.name == "financial_authorization.json"
            else "diagnostic_second_end.json"
            if path.name == "diagnostic_amendment.json"
            else "diagnostic_end.json"
        )
    )
    if end.exists():
        return
    results = []
    if plan["states"]:
        async with client() as mcp:
            for item in plan["states"]:
                for arm in item["order"]:
                    if (
                        left("local") < 15
                        or (FD / "system/identity_stop.json").exists()
                    ):
                        break
                    runner = LocalRun(item, arm, mcp)
                    await runner.go()
                    await asyncio.to_thread(isolated_grade, item["case"], arm)
                    results.append(runner.rid)
    dump(end, {"utc": iso(), "runs": results})


if __name__ == "__main__":
    asyncio.run(run())


def publish():
    """Keep each local single draw and its supporting evidence separate from the first answer."""
    from common import jsonl
    from fd5_audit import locate
    from fd5_control import rows
    from fd5_report import stats

    states = [s for plan in plans() for s in plan["states"]]
    finished = {
        rid
        for p in (FD / "system").glob("diagnostic*end.json")
        for rid in read(p)["runs"]
    }
    notes = read(FD / "analysis/local_coding.json") if states else {}
    out = []
    ledger = rows()
    for state in states:
        case = state["case"]
        arms = []
        for arm in state["order"]:
            rid = case + "-" + arm
            code = notes.get(rid, {})
            anchors = [locate(*ref) for ref in code.get("refs", [])]
            result = stats(
                case,
                arm,
                ledger,
                {
                    "support": code.get("support", "unknown"),
                    "evidence": anchors,
                    "note": code.get("note"),
                    "first_sufficient": None
                    if code.get("first") is None
                    else anchors[code["first"]],
                },
            )
            if rid in finished and result["correct"] is not None and not code:
                raise ValueError("Unaudited local result")
            result["new_required_fact"] = code.get("new_fact")
            result["behavior"] = code.get("behavior")
            result["inherited_evidence"] = [
                locate(*r) for r in code.get("inherited", [])
            ]
            arms.append(result)
        item = notes.get(
            case + "-" + state["source_arm"] + str(state["before_turn"]), {}
        )
        out.append(
            {
                "case": case,
                "source_arm": state["source_arm"],
                "before_turn": state["before_turn"],
                "question": state["criterion"],
                "common_history_sha256": state["shared_history_sha256"],
                "order": state["order"],
                "arms": arms,
                "interpretation": item.get("conclusion"),
                "competing_explanations": item.get("limits"),
                "samples_per_arm": 1,
            }
        )
    groups = {}
    for row in out:
        key = (row["case"], row["source_arm"], row["before_turn"])
        if key in groups:
            previous = groups[key]
            if any(a["http_attempts"] for a in previous["arms"]):
                raise ValueError("A state cannot be sampled twice")
            row["initial_admission"] = {
                "arms": previous["arms"],
                "reason": "Original monetary reservation bound before any HTTP or tool execution.",
            }
        groups[key] = row
    if len(groups) > 2:
        raise ValueError("State count")
    jsonl(REPORT / "diagnostic_pairs.jsonl", list(groups.values()))
    return list(groups.values())
