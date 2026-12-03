"""Export actual billed usage and every returned tool call. This script never contacts a model."""

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal

from common import canonical, dump, jsonl, read, sha
from fd1_probe import LEDGER, WORK, form
from fd1_review import load_trace
from fd1_sources import MODELS, PLAN, PUBLIC


def make_probes(rows):
    plan = read(PLAN / "probe_plan.json")
    ratings = read(PLAN / "probe_review_blind.json")["ratings"]
    actors = sorted(
        (r for r in rows if r["purpose"] == "actor"),
        key=lambda r: sha(("FD1-probe-blind|" + r["call_id"]).encode()),
    )
    alias = {r["call_id"]: f"X{i:02}" for i, r in enumerate(actors, 1)}
    states = {s["id"]: s for s in plan["states"]}
    result = []
    for r in rows:
        summary = {
            "call_id": r["call_id"],
            "purpose": r["purpose"],
            "status": r["status"],
            "model_returned": r.get("model_returned"),
            "system_fingerprint": r.get("system_fingerprint"),
            "finish_reason": r.get("finish_reason"),
            "tool_executions": 0,
            "new_visible_windows": 0,
            "measured_repair": False,
        }
        if r["purpose"] != "actor":
            summary.update(
                {
                    "source_kind": "API_PREFLIGHT",
                    "state": None,
                    "synthetic": r["purpose"] == "format",
                    "action_kind": r.get("action_kind"),
                    "n_actions": r.get("n_actions", 0),
                    "foreign_prefix": False,
                    "description": "模型清单检查"
                    if r["purpose"] == "model_list"
                    else "单次合成格式探针；正常返回 search 调用，未执行。",
                }
            )
            result.append(summary)
            continue
        s = states[r["state"]]
        a = alias[r["call_id"]]
        receipt = WORK / (r["call_id"] + ".receipt.json")
        output = read(receipt).get("action", {}) if receipt.exists() else {}
        actual = output.get("actions", [])
        if r["status"] == "ok" and a not in ratings:
            raise ValueError("Unreviewed new decision")
        used, tests, descriptions = ratings.get(a, ["unknown", None, []])
        if len(actual) != len(descriptions):
            raise ValueError("Lost or added a tool call in blinded review")
        cid = s["run"].split("-")[0]
        previous = {
            c["arguments"]["query"].encode()
            for m in MODELS
            for c in load_trace(cid + "-" + m)["calls"]
        }
        moves = []
        for i, (call, note) in enumerate(zip(actual, descriptions, strict=True), 1):
            query = json.loads(call["arguments_raw"]).get("query")
            if call["name"] != "search" or not isinstance(query, str):
                raise ValueError("Unknown API action schema")
            moves.append(
                {
                    "order": i,
                    "tool": call["name"],
                    "query_sha256": sha(query.encode()),
                    "description": note,
                    "exact_query_present_in_same_question_external_runs": query.encode()
                    in previous,
                    "execution": "action_proposed_unexecuted",
                    "retrieved_window": None,
                }
            )
        # Validate matching request payload and exact official rendering without re-sending it.
        request = read(WORK / (r["call_id"] + ".request.json"))
        if request != form(plan, s, r["arm"]):
            raise ValueError("Actual request differs from frozen design")
        summary.update(
            {
                "source_kind": "FINDER_NEW_LOCAL" if r["arm"] == "finder" else "VANILLA_NEW_LOCAL",
                "comparison_family": "FINDER_NEW_LOCAL",
                "arm": r["arm"],
                "case": cid,
                "state": s["id"],
                "foreign_prefix": True,
                "foreign_run": s["run"],
                "after_search": s["after_search"],
                "state_sha256": s["state_sha256"],
                "user_history_sha256": r["visible_user_message_sha256"],
                "tool_schema_sha256": sha(canonical(request["tools"])),
                "thinking": request["thinking"],
                "reasoning_effort": request["reasoning_effort"],
                "max_tokens": request["max_tokens"],
                "blind_review_id": a,
                "action_kind": output.get("kind", "unknown"),
                "n_actions": len(actual),
                "ordered_actions": moves,
                "uses_visible_person": used,
                "tests_unsettled_link_with_visible_person": tests,
                "local_evidence_level": "L1 actual next decision; no retrieval or terminal answer in these draws.",
            }
        )
        result.append(summary)
    return result


def cost(rows, frozen_time):
    p = read(PLAN / "plan.json")
    lock = read(PLAN / "sources.lock.json")
    start = datetime.fromisoformat(p["first_preflight_utc"])
    paid = Decimal(0)
    holds = Decimal(0)
    high = Decimal(0)
    usage = Counter()
    reasons = 0
    purposes = Counter()
    by_purpose = Counter()
    for r in rows:
        purposes[r["purpose"]] += 1
        # Execution was serial; every preceding receipt had been written before this reservation.
        high = max(high, paid + holds + Decimal(str(r["reserved_usd"])))
        if r["known_cost_usd"] is None:
            holds += Decimal(str(r["reserved_usd"]))
        else:
            amount = Decimal(str(r["known_cost_usd"]))
            paid += amount
            by_purpose[r["purpose"]] += amount
        usage.update({k: v for k, v in (r.get("usage") or {}).items() if v is not None})
        reasons += r.get("reasoning_tokens_included") or 0
    first = datetime.fromisoformat(rows[0]["started_utc"])
    last = datetime.fromisoformat(rows[-1]["finished_utc"])
    end = datetime.fromisoformat(frozen_time)
    return {
        "currency": "USD",
        "basis": "usage receipts × official off-peak list rates; account invoice/balance was not queried",
        "actual_attempts": len(rows),
        "purpose_counts": dict(purposes),
        "actor_requests": purposes["actor"],
        "peak_concurrent_model_requests": 1,
        "complete_new_agent_tasks": 0,
        "new_search_executions": 0,
        "retries": 0,
        "unknown_billing_attempts": sum(r["known_cost_usd"] is None for r in rows),
        "known_cost_usd": float(paid),
        "unsettled_holds_usd": float(holds),
        "cost_by_purpose_usd": {k: float(v) for k, v in by_purpose.items()},
        "maximum_spend_plus_inflight_reservation_usd": float(high),
        "budget_usd": p["probe"]["limits"]["new_usd"],
        "settled_plus_unsettled_usd": float(holds + paid),
        "tokens": dict(usage),
        "reasoning_tokens_already_in_completion": reasons,
        "first_preflight_utc": start.isoformat(),
        "first_api_attempt_utc": first.isoformat(),
        "last_api_receipt_utc": last.isoformat(),
        "model_call_window_elapsed_seconds": round((last - first).total_seconds(), 3),
        "analysis_release_preparation_frozen_utc": end.isoformat(),
        "elapsed_preflight_to_freeze_seconds": round((end - start).total_seconds(), 3),
        "no_new_model_after_utc": p["no_new_model_after_utc"],
        "stage_deadline_utc": p["deadline_utc"],
        "local_resources": {
            "official_encrypted_run_bytes": sum(
                v["bytes"] for v in lock["external_runs"]["files"].values()
            ),
            "QA_and_qrel_column_range_bytes": lock["benchmark"]["bytes_projected"],
            "new_large_model_weights_or_index_bytes": 0,
            "local_computation": "CPU, disk and network; not assigned a monetary value. No GPU inference or paid grading.",
        },
        "unknown_usage_policy": "Unknown usage holds the full reservation. Reasoning is included in completion tokens. No prior-stage credit was applied.",
    }


def main(freeze):
    if not LEDGER.is_file():
        raise SystemExit(
            "Private historical API receipts absent. Use the released redacted ledger and offline verifier."
        )
    rows = read(LEDGER)
    if freeze or not (PUBLIC / "cost_summary.json").exists():
        instant = datetime.now(UTC).isoformat()
    else:
        instant = read(PUBLIC / "cost_summary.json")["analysis_release_preparation_frozen_utc"]
    jsonl(PUBLIC / "calls.redacted.jsonl", rows)
    probes = make_probes(rows)
    jsonl(PUBLIC / "local_probes.redacted.jsonl", probes)
    dump(PUBLIC / "cost_summary.json", cost(rows, instant))
    print(
        f"{len(rows)} HTTP attempts; {sum(p.get('n_actions', 0) for p in probes if p['purpose'] == 'actor')} actual actor tool calls; no retrieval"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--freeze-time",
        action="store_true",
        help="Set the release-preparation timestamp to the current UTC time",
    )
    main(p.parse_args().freeze_time)
