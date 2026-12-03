"""Reconcile the two diagnostic endpoints separately, including arm-level spending and reading exposure."""

from collections import Counter
from decimal import Decimal

from common import dump, jsonl, read, sha
from fd4_control import rows
from fd4_history import fixed_item, history
from fd4_paths import FD, REPORT, P, epoch, iso
from fd4_retrieve import visible_docs

PAIR_ORDER = (
    ("T07", "S", "R"),
    ("T02", "S", "R"),
    ("T03", "Q0", "Q1"),
    ("V01", "Q0", "Q1"),
)
TRANSITIONS = ("improved", "harmed", "both_correct", "both_wrong", "unknown")
D = Decimal


def transition(a, b):
    if a is None or b is None:
        return "unknown"
    return (
        "both_correct"
        if a and b
        else "both_wrong"
        if not a and not b
        else "improved"
        if b
        else "harmed"
    )


def money(items, field="known_cost_usd"):
    return float(
        sum((D(str(r[field])) for r in items if r.get(field) is not None), D(0))
    )


def reading_exposure(h, tools):
    pages = [r for r in tools if r["kind"] == "read" and r["status"] == "ok"]
    if not pages:
        return {
            "returned_qwen_tokens": 0,
            "carried_qwen_tokens": 0,
            "actor_request_occurrences": 0,
        }
    appearances = total = 0
    for row in h:
        if row["purpose"] not in ("actor", "terminal"):
            continue
        wire = read(FD / "http" / (row["id"] + ".request.json"))["messages"]
        for page in pages:
            content = read(FD / "retrievals" / (page["id"] + ".json"))["tool_str"]
            times = sum(
                m["role"] in ("tool", "user") and content in m["content"] for m in wire
            )
            appearances += times
            total += times * page["page_tokens"]
    return {
        "returned_qwen_tokens": sum(r["page_tokens"] for r in pages),
        "carried_qwen_tokens": total,
        "actor_request_occurrences": appearances,
        "attribution": "Qwen snippet-tokenizer text counts. Provider meters the complete request, including cached input; page-specific USD is not separately observable.",
    }


def arm(case, code, ledger):
    ident = case + "-" + code
    tr = FD / "runs" / (ident + ".trajectory.json")
    if not tr.exists():
        return {
            "arm": code,
            "status": "not_started",
            "correct": None,
            "necessary": None,
        }
    run = read(tr)
    held = read(FD / "review" / (ident + ".blind.json"))
    judged = read(FD / "scoring" / (ident + ".judgment.json"))
    mine = [r for r in ledger if r.get("arm") == code and r.get("case") == case]
    h = [r for r in mine if r["kind"] == "http"]
    tool = [r for r in mine if r["kind"] != "http"]
    item = fixed_item(case)
    old = read(history(case) / "http" / (item["decision_id"] + ".request.json"))[
        "messages"
    ]
    prior = {
        sha(d["snippet"].encode())
        for m in old
        if m["role"] == "tool"
        for d in visible_docs(m["content"])
    }
    actions = []
    for e in run["tools"]:
        raw = read(FD / "retrievals" / (e["id"] + ".json"))
        t = {k: e[k] for k in ("name", "id", "turn", "purpose", "visible_sha256")}
        if "docs" in raw:
            hashes = [sha(d["snippet"].encode()) for d in raw["docs"]]
            t.update(
                query_sha256=sha(raw["query"].encode()),
                new_vs_prefix=sum(x not in prior for x in hashes),
            )
        else:
            t.update(page=raw["result"]["page"], page_tokens=raw.get("page_tokens", 0))
        actions.append(t)
    status = judged["correct"]
    return {
        "arm": code,
        "correct": status,
        "scoring": judged["method"],
        "status": run["status"],
        "answer_sha256": judged["answer_sha256"],
        "trajectory_sha256": sha(tr.read_bytes()),
        "blind_support_sha256": sha(
            (FD / "review" / (ident + ".blind.json")).read_bytes()
        ),
        "necessary": held["necessary"],
        "support": held["level"],
        "necessary_evidence_first": held["first"],
        "evidence": held["evidence"],
        "other_locators": held["locators"],
        "judgment_sha256": sha(
            (FD / "scoring" / (ident + ".judgment.json")).read_bytes()
        ),
        "supported_correct": bool(status and held["necessary"]),
        "searches": run["searches"],
        "reads": run["reads"],
        "decisions": run["turns"],
        "terminal_requests": sum(r["purpose"] == "terminal" for r in h),
        "grader_requests": sum(r["purpose"] == "judge" for r in h),
        "actions": actions,
        "arm_wall_seconds": run["seconds"],
        "tool_seconds": round(sum(r.get("latency_seconds", 0) for r in tool), 3),
        "actor_http_seconds": round(
            sum(r.get("seconds", 0) for r in h if r["purpose"] != "judge"), 3
        ),
        "known_usd": money(h),
        "unsettled_usd": money(
            [r for r in h if r.get("known_cost_usd") is None], "reserved_usd"
        ),
        "provider_tokens": {
            k: sum((r.get("usage") or {}).get(k, 0) for r in h)
            for k in (
                "prompt_tokens",
                "completion_tokens",
                "total_tokens",
                "prompt_cache_hit_tokens",
                "prompt_cache_miss_tokens",
            )
        },
        "read_exposure": reading_exposure(h, tool),
    }


def build():
    ledger = rows()
    pairs = []
    for case, a, b in PAIR_ORDER:
        item = fixed_item(case)
        old = read(history(case) / "scoring" / (case + "-O.judgment.json"))
        arms = {k: arm(case, k, ledger) for k in (a, b)}
        rec = {
            "case": case,
            "diagnostic": "D1" if a == "S" else "D2",
            "role": "failure" if case in ("T07", "T03") else "success_control",
            "baseline_correct": old["correct"],
            "prefix": item,
            "tool_cap": 6 if a == "S" else 8,
            "decision_cap": 6 if a == "S" else 8,
            "samples_per_arm": 1,
            "order": [b, a] if case == "T02" else [a, b],
            "arms": arms,
            "transition": transition(arms[a]["correct"], arms[b]["correct"]),
            "supported_rescue": bool(
                arms[a]["correct"] is False and arms[b].get("supported_correct")
            ),
        }
        pairs.append(rec)
    for category, filename in (
        ("D1", "visibility_pairs.jsonl"),
        ("D2", "relation_repair_pairs.jsonl"),
    ):
        jsonl(REPORT / filename, [r for r in pairs if r["diagnostic"] == category])
    http = []
    tools = []
    for raw in ledger:
        r = dict(raw)
        if r.get("provider_request_id"):
            r["provider_request_id_sha256"] = sha(r.pop("provider_request_id").encode())
        if r["kind"] == "http":
            http.append(r)
        else:
            tools.append(r)
    jsonl(REPORT / "calls.redacted.jsonl", http)
    jsonl(REPORT / "tool_calls.redacted.jsonl", tools)
    p = read(P / "plan.json")
    end = max(r["finished_utc"] for r in ledger if "finished_utc" in r)
    totals = {k: money([r for r in http if r["account"] == k]) for k in ("D1", "D2")}
    transitions = {
        k: {
            z: sum(r["transition"] == z for r in pairs if r["diagnostic"] == k)
            for z in TRANSITIONS
        }
        for k in totals
    }
    cost = {
        "currency": "USD",
        "known_usd": money(http),
        "unsettled_usd": money(
            [r for r in http if r["known_cost_usd"] is None], "reserved_usd"
        ),
        "accounts": totals,
        "hard_caps": p["phase_caps"],
        "total_hard_cap": p["budget_usd"],
        "provider_http": len(http),
        "by_http_purpose": dict(Counter(r["purpose"] for r in http)),
        "tool_attempts": len(tools),
        "by_tool_and_purpose": dict(
            Counter(r["kind"] + "_" + r["purpose"] for r in tools)
        ),
        "tool_by_account": {
            k: dict(Counter(r["kind"] for r in tools if r["phase"] == k))
            for k in ("calibration", "D1", "D2")
        },
        "total_provider_tokens": {
            key: sum((r.get("usage") or {}).get(key, 0) for r in http)
            for key in (
                "prompt_tokens",
                "prompt_cache_hit_tokens",
                "prompt_cache_miss_tokens",
                "completion_tokens",
                "total_tokens",
            )
        },
        "transitions": transitions,
        "complete_new_tasks": 0,
        "tariff": read(P / "price_snapshot.json"),
        "start_utc": p["start_utc"],
        "last_attempt_finished_utc": end,
        "seconds_to_last_receipt": round(epoch(end) - epoch(p["start_utc"]), 3),
        "report_snapshot_utc": (
            read(REPORT / "cost_summary.json")["report_snapshot_utc"]
            if (REPORT / "cost_summary.json").exists()
            else iso()
        ),
        "publish_deadline_utc": p["publish_deadline_utc"],
        "reading_attribution": "Per-arm actual billed tokens and whole-arm USD include all effects. Read page tokens and repeated input exposure are separately reported using the original tokenizer.",
        "excluded_costs": "Local hardware, electricity and network are not monetized.",
    }
    dump(REPORT / "cost_summary.json", cost)
    return pairs, cost
