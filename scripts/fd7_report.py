"""Offline paired outcomes, event provenance, real accounting and durable release tables."""

import asyncio
import json
from functools import lru_cache
from collections import Counter
from decimal import Decimal
from common import dump, jsonl
from fd6_report import pair, sums
from fd7_alignment import align, duration
from fd7_assets import publish
from fd7_control import rows, band, money
from fd7_evaluate import deployed
from fd7_natural import inspect
from fd7_operations import public_operation
from fd7_paths import FD, LOCAL, P, PRIOR, R, digest, read, sha
from fd7_study import actual, observed


def accounting(calls):
    z = sums(calls)
    lo = hi = Decimal(0)
    for x in calls:
        if x["status"] != "ok":
            continue
        u = x["usage"]
        ns = [
            u[k]
            for k in (
                "prompt_cache_hit_tokens",
                "prompt_cache_miss_tokens",
                "completion_tokens",
            )
        ]
        bands = sorted([band(x["start_utc"]), band(x["end_utc"])])
        lo += Decimal(str(money(ns, "CNY", bands[0])))
        hi += Decimal(str(money(ns, "CNY", bands[1])))
    z.update(
        cny_usage_interval=[float(lo), float(hi)],
        status_counts=dict(Counter(x["status"] for x in calls)),
        cross_band_requests=sum(
            c["status"] == "ok" and c["cost_usd"] is None for c in calls
        ),
    )
    return z


def public_trial(ref, calls):
    run, g = actual(ref)
    cur = [x for x in calls if ref["stage"] == "fd7" and x.get("run") == ref["run"]]
    result = observed(ref)
    result.update(
        run=run["run"],
        trajectory_sha256=ref["trajectory_sha256"],
        grade_sha256=ref["grade_sha256"],
        prior_operations=run["prior_operations"],
        prior_turns=run["prior_turns"],
        assets_sha256=run["assets_sha256"],
        base_sha256=run["base_sha256"],
        visible_answer_sha256=sha(run["final"].encode()) if run["final"] else None,
        grading=g["method"],
        compatibility_grading=g.get("compatible_method"),
        abstained=g.get("abstained", False),
        witnesses=g["witnesses"],
        seconds=run["seconds"],
        operations_by_tool=dict(Counter(o["name"] for o in run["ops"])),
        failed_operations=sum(not o["ok"] for o in run["ops"]),
        routing=dict(Counter(o["action"] for o in run["routes"])),
        budget_denials=len(run["denials"]),
        after_prefix_actor_cost=accounting(
            [x for x in cur if x["kind"] in ("actor", "terminal")]
        ),
        fd7_cost_with_grading=accounting(cur),
    )
    if ref["stage"] == "fd6":
        hist = [x for x in historical_calls() if x.get("run") == ref["run"]]
        result["prior_fd6_attributed_cost"] = sums(hist)
    return result


@lru_cache(maxsize=1)
def historical_calls():
    return [
        json.loads(line)
        for line in (R.parent / "fd6/calls.redacted.jsonl").read_bytes().splitlines()
        if line
    ]


def historical_compat(c):
    from fd7_cases import begin, wire6

    b = begin(c)
    m = b["fixed"]["choices"][0]["message"]
    assert not (m.get("content") or "").strip() and m["tool_calls"]
    if c in ("F04", "F05"):
        from fd6_cases import verified

        turn = {"F04": 17, "F05": 5}[c]
        assert digest(verified("fd5", f"{c}-B-t{turn:02d}", "response")) == digest(
            b["fixed"]
        )
        return read(LOCAL / "fd5/scoring" / (c + "-B.judgment.json"))["correct"]
    assert digest(wire6("new-N02-P-d36", "response")) == digest(b["fixed"])
    return read(PRIOR / "scoring/new-N02-P.verified.json")["compatibility"]


def transfers(calls):
    data = {}
    for p in sorted((FD / "frozen").glob("transfer-*.json")):
        z = read(p)
        key = (z["case"], z["arm"])
        ref = z["actual"]
        result = (
            public_trial(ref, calls)
            if ref
            else {
                "run": None,
                "ordinary_visible": False,
                "correct": None,
                "field": "unknown",
                "relations": "unknown",
                "upstream_compatible": historical_compat(z["case"]),
                "compatibility_grading": "identical_historical_response",
                "status": "fixed_response_stopped",
                "operations": 0,
                "turns": 0,
                "fd7_cost_with_grading": accounting([]),
            }
        )
        rp = FD / "replays" / (p.stem + ".json")
        ev = read(rp) if rp.exists() else {}
        data[key] = {
            **z,
            "actual": None if not ref else ref["stage"],
            **result,
            "synthetic_replay_pending": ev.get("pending"),
            "synthetic_replay_dispatched": ev.get("dispatched"),
            "synthetic_replay_matched": ev.get("matched"),
            "actual_batch_verified": (z.get("dispatch") or {}).get("batch_complete")
            if ref
            else False
            if ev
            else None,
        }
    for (c, a), x in data.items():
        o = data[c, "O"]
        x["comparison_to_O"] = pair(o, x)
        x["recovered_ordinary_visibility"] = (
            not o["ordinary_visible"] and x["ordinary_visible"]
        )
        x["reference_case"] = "O"
        x["same_deployed_assets_as_O"] = (
            x["asset_sha256"] == o["asset_sha256"] and a != "HT"
        )
    assert len(data) == 24
    jsonl(R / "transfer_pairs.jsonl", data.values())
    return data


def fresh(calls):
    seal = read(FD / "system/first_answers.json")
    source = read(P / "sample_manifest.redacted.json")
    data = {}
    for c in source["cases"]:
        for order, a in enumerate(c["order"], 1):
            k = c["case"] + "-" + a
            row = {
                "case": c["case"],
                "method": a,
                "arm": a,
                "order": order,
                "question_sha256": c["qid_sha256"],
                "assets_sha256": digest(deployed("F04", a)),
                "started": seal["started"],
            }
            if seal["started"]:
                ident = "new-" + k
                run = read(FD / "runs" / (ident + ".json"))
                g = read(FD / "scoring" / (ident + ".verified.json"))
                assert seal["runs"][k] == digest(run)
                row.update(
                    public_trial(
                        {
                            "case": c["case"],
                            "arm": a,
                            "stage": "fd7",
                            "run": ident,
                            "trajectory_sha256": digest(run),
                            "grade_sha256": digest(g),
                        },
                        calls,
                    )
                )
            else:
                row.update(
                    reason=seal["reason"],
                    status="not_started",
                    ordinary_visible=None,
                    correct=None,
                    field="unknown",
                    relations="unknown",
                    operations=None,
                )
            data[c["case"], a] = row
    for (c, a), row in data.items():
        row["comparison_to_O"] = (
            pair(data[c, "O"], row) if row["started"] else "not_started"
        )
        row["same_deployed_assets_as_O"] = (
            row["assets_sha256"] == data[c, "O"]["assets_sha256"]
        )
    jsonl(R / "new_task_pairs.jsonl", data.values())
    comp = {}
    for a in "OBDR":
        selected = [r for (c, arm), r in data.items() if arm == a]
        started = [r for r in selected if r["started"]]
        comp[a] = {
            "assigned": len(selected),
            "started": len(started),
            "scorable": sum(r["correct"] is not None for r in started),
            "correct": sum(r["correct"] is True for r in started),
            "incorrect": sum(r["correct"] is False for r in started),
            "unknown": sum(r["correct"] is None for r in started),
            "visible": sum(r["ordinary_visible"] for r in started),
            "field_supported": sum(r["field"] == "supported" for r in started),
            "correct_field_supported": sum(
                r["correct"] and r["field"] == "supported"
                for r in started
                if r["correct"] is not None
            ),
            "complete_support": sum(
                r["correct"] is True
                and r["field"] == "supported"
                and r["relations"] == "complete"
                for r in started
            ),
            "operations": sum(r["operations"] for r in started),
            "actor_cost": accounting(
                [
                    x
                    for x in calls
                    if (x.get("run") or "").startswith("new-")
                    and x.get("arm") == a
                    and x["kind"] in ("actor", "terminal")
                ]
            ),
        }
    pairs = {
        x + "_over_" + y: dict(
            Counter(
                (
                    pair(data[c["case"], y], data[c["case"], x])
                    if seal["started"]
                    else "not_started"
                )
                for c in source["cases"]
            )
        )
        for x, y in (("R", "D"), ("R", "B"), ("R", "O"), ("D", "O"), ("B", "O"))
    }
    return {
        "groups": comp,
        "paired": pairs,
        "gate": read(FD / "system/transfer_end.json"),
        "seal_digest": digest(seal),
        "assigned": len(data),
    }


def replay_events():
    data = []
    for p in sorted((FD / "replays").glob("*.json")):
        obj = read(p)
        for item in obj if isinstance(obj, list) else [obj]:
            meta = {"series": p.stem}
            if p.stem != "calibration":
                bits = p.stem.split("-")
                if bits[0] == "transfer":
                    meta.update(id=bits[1], arm=bits[2], partition="held")
                else:
                    meta.update(
                        id=item.get("id", bits[0]),
                        arm=bits[1][0],
                        partition=item.get("partition", "source"),
                        learning_source=bits[0],
                    )
            data.append({**meta, **item})
    originals = {
        (v["id"], v["provider_sha256"], v["prefix_sha256"]): v
        for v in data
        if v["series"] == "calibration" and v["arm"] == "O"
    }
    for v in data:
        base = originals[v["id"], v["provider_sha256"], v["prefix_sha256"]]
        v["original_control"] = {
            k: base[k]
            for k in (
                "dispatched",
                "matched",
                "next_decision",
                "termination",
                "visible_terminal",
                "budget_denials",
                "batch_complete",
            )
        }
        if (
            v["series"] == "calibration"
            and v["arm"] == "O"
            and v["id"] in ("F04", "F05", "N02")
        ):
            v["ordinary_correct"] = None
            v["original_historical_grade"] = historical_compat(v["id"])
    jsonl(R / "replay_events.redacted.jsonl", data)
    return data


def generate():
    assert (P / "asset_freeze.json").is_file() and (
        FD / "system/first_answers.json"
    ).is_file()
    calls = rows()
    assert not any(x["status"] == "reserved" for x in calls)
    runs = {p.stem: read(p) for p in (FD / "runs").glob("*.json")}

    def stage(c):
        return runs.get(c.get("run"), {}).get("phase", c["phase"])

    source_rows = []
    for case in ("T07", "T02"):
        ref = read(FD / "frozen" / ("baseline-" + case + ".json"))
        source_rows.append(
            {
                "case": case,
                "arm": "O",
                "phase": "matched_baseline",
                **public_trial(ref, calls),
            }
        )
    for run_id, r in sorted(runs.items()):
        if r["phase"] not in (
            "source",
            "protection",
            "future_control",
            "future_candidate",
        ):
            continue
        g = read(FD / "scoring" / (run_id + ".verified.json"))
        ref = {
            "stage": "fd7",
            "run": run_id,
            "case": r["case"],
            "arm": r["arm"],
            "trajectory_sha256": digest(r),
            "grade_sha256": digest(g),
        }
        source_rows.append(
            {
                "case": r["case"],
                "arm": r["arm"],
                "phase": r["phase"],
                **public_trial(ref, calls),
            }
        )
    jsonl(R / "source_runs.redacted.jsonl", source_rows)
    aligned = align(calls)
    publish()
    ev = replay_events()
    tr = transfers(calls)
    from fd7_visibility import audit as field_visibility

    field_visibility()
    new = fresh(calls)
    natural = asyncio.run(inspect())
    ops = [public_operation(read(p)) for p in sorted((FD / "ops").glob("*.json"))]
    jsonl(R / "tool_calls.redacted.jsonl", ops)
    jsonl(R / "calls.redacted.jsonl", calls)
    attempts = [
        json.loads(line)
        for line in (R / "diagnosis_attempts.redacted.jsonl").read_bytes().splitlines()
    ]
    diagnostic_checks = Counter(r["check"] for r in attempts)
    all_stages = sorted(set(map(stage, calls)))
    cost = {
        "total": accounting(calls),
        "technical_recovery_calls": len(
            [r for r in calls if r["id"].endswith("-technical")]
        ),
        "technical_recovery_accounting": accounting(
            [r for r in calls if r["id"].endswith("-technical")]
        ),
        "response_finish_counts": dict(
            Counter(r["finish"] for r in calls if r["status"] == "ok")
        ),
        "by_http_phase": {
            k: accounting([c for c in calls if c["phase"] == k])
            for k in sorted({c["phase"] for c in calls})
        },
        "by_attributed_stage": {
            k: accounting([c for c in calls if stage(c) == k]) for k in all_stages
        },
        "by_arm_and_stage": {
            k: {
                a: accounting([c for c in calls if c.get("arm") == a and stage(c) == k])
                for a in sorted(
                    {c["arm"] for c in calls if c.get("arm") and stage(c) == k}
                )
            }
            for k in all_stages
        },
        "learning_including_source_tests": {
            a: accounting(
                [
                    c
                    for c in calls
                    if c.get("arm") == a
                    and stage(c)
                    in (
                        "learning",
                        "source",
                        "protection",
                        "future_control",
                        "future_candidate",
                    )
                ]
            )
            for a in "OBDR"
        },
        "task_tools": dict(Counter(o["name"] for o in ops)),
        "diagnostic_checks": dict(diagnostic_checks),
        "calibration_searches": 1,
        "isolated_candidate_fixture_checks": sum(r["fixture_checks"] for r in attempts),
        "local_operation_seconds_sum": round(sum(o["seconds"] for o in ops), 4),
        "service_start": read(FD / "system/server.json")["start_utc"],
        "protocol_freeze": read(P / "plan.json")["frozen_utc"],
        "last_http": max(c["end_utc"] for c in calls),
        "accounting": "DeepSeek usage at published request-time tariff. Reasoning is a subset of output. Never add historical FD6 charges again. Candidate-level accounting includes paired future controls; arm O carries the controls in the per-arm ledger. Local hardware and human review not invoiced.",
    }
    cost["protocol_freeze_to_last_http_seconds"] = duration(
        cost["protocol_freeze"], cost["last_http"]
    )
    dump(R / "cost_summary.json", cost)
    summary = {
        "source": aligned,
        "new": new,
        "natural_events": len(natural),
        "natural_case_count": len(set(r["case"] for r in natural)),
        "natural_by_family": dict(Counter(i["family"] for i in natural)),
        "replay_rows": len(ev),
        "transfer_rows": len(tr),
        "transfer_cases": sorted({c for c, a in tr}),
        "all_live_runs": len(runs),
    }
    dump(R / "comparison_summary.json", summary)
    return summary


if __name__ == "__main__":
    generate()
