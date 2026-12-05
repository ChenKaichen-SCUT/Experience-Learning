"""Per-trajectory records, source opportunities and paired first-answer estimates."""

from collections import Counter
from random import Random
from statistics import mean, median

from common import jsonl, write
from fd8_compare import exact_p, paired_interval, semantics
from fd8_metrics import quantile
from fd9_common import ARMS, FD, P, R, digest, lock, manifest, read, sha, source_seal

PAIRS = (("L", "K"), ("L", "F"), ("F", "K"), ("K", "N"), ("L", "N"))


def task_matrix(cases, data):
    labels = {
        "rescued": "救回",
        "regressed": "退化",
        "both_correct": "同对",
        "both_wrong": "同错",
        "unknown": "未知",
    }
    field = {"supported": "有据", "unsupported": "缺据", "uncertain": "待定"}
    rows = [
        "# 逐题首次执行",
        "",
        "每格依次给出答案评分、正确字段的可见证据、工具操作数、演员费用（USD）。字段有据但答错也照实记录。费用区间和评分器费用见[原始统计表](new_task_results.jsonl)。",
        "",
        "| 独立题 | N | K | F | L | L−K | L−F |",
        "|---|---|---|---|---|---|---|",
    ]
    for c in cases:
        cells = []
        for a in ARMS:
            r = data[c, a]
            if not r["started"]:
                cells.append("未启动")
                continue
            verdict = {True: "对", False: "错", None: "未知"}[r["correct"]]
            low, high = r["actor"]["usd_interval"]
            cost = f"{low:.4f}" if low == high else f"{low:.4f}–{high:.4f}"
            cells.append(
                f"{verdict} / {field[r['field']]} / {r['operations']} / {cost}"
            )
        contrasts = [
            labels[semantics(data[c, "L"]["correct"], data[c, a]["correct"])]
            for a in ("K", "F")
        ]
        rows.append("| " + " | ".join([c, *cells, *contrasts]) + " |")
    write(R / "task_matrix.md", "\n".join([*rows, ""]))


def trajectory_rows(runs, stats, *, source_only=False):
    rows = []
    for r in runs:
        rid = r["run"]
        g = read(FD / "scoring" / (rid + ".verified.json"))
        assert g["trajectory_sha256"] == digest(r)
        first = sorted(
            (w for w in g["witnesses"] if w["role"] == "field"),
            key=lambda w: (w["first"]["step"], w["first"]["rank"] or 0),
        )
        count = Counter(x["name"] for x in r["ops"])
        row = {
            k: r[k]
            for k in (
                "run",
                "case",
                "arm",
                "phase",
                "rep",
                "turns",
                "operations",
                "status",
                "official_status",
                "system_sha256",
                "schemas_sha256",
                "base_sha256",
                "seconds",
                "start_utc",
                "end_utc",
                "fault",
            )
        }
        row.update(
            {
                "started": True,
                "correct": g["correct"],
                "method": g["method"],
                "field": g["field"],
                "relations": g["relations"],
                "explicit_abstention": g["explicit_abstention"],
                "supported_correct": g["correct"] is True and g["field"] == "supported",
                "complete_correct": g["correct"] is True
                and g["field"] == "supported"
                and g["relations"] == "complete",
                "operations_after_budget_denied": len(r["denials"]),
                "search": count["search"],
                "read": count["read_document"],
                "other_operations": sum(count.values())
                - count["search"]
                - count["read_document"],
                "natural_terminal": r["status"] == "completed",
                "budget_terminal": r["status"] == "budget_final",
                "ordinary_final_sha256": sha(r["final"].encode()),
                "action_and_observation_sequence_sha256": digest(
                    [
                        [
                            op["turn"],
                            op["name"],
                            op["args_sha256"],
                            op["visible_sha256"],
                        ]
                        for op in r["ops"]
                    ]
                ),
                "first_decision_action_sequence_sha256": digest(
                    [
                        [op["name"], op["args_sha256"]]
                        for op in r["ops"]
                        if op["turn"] == 1
                    ]
                ),
                "trajectory_sha256": digest(r),
                "score_sha256": digest(g),
                "first_supported_field": first[0]["first"]
                if first and g["field"] == "supported"
                else None,
                "first_quoted_field_candidate": first[0]["first"] if first else None,
                "witnesses": g["witnesses"],
                **stats[rid],
            }
        )
        rows.append(row)
    opened = {r["run"] for r in rows}
    for m in manifest()["cases"]:
        if source_only and m["split"] == "validation":
            continue
        for a in m["order"]:
            rid = m["case"] + "-" + a
            if rid not in opened:
                assert (
                    m["cohort"] == "source-reserve"
                    and not read(P / "source_reserve_gate.json")["open"]
                )
                rows.append(
                    {
                        "run": rid,
                        "case": m["case"],
                        "arm": "K",
                        "rep": a,
                        "phase": m["cohort"],
                        "started": False,
                        "status": "not_started",
                        "correct": None,
                        "reason": "preregistered_reserve_not_triggered",
                    }
                )
    source = [r for r in rows if r["case"].startswith("S")]
    new = [r for r in rows if r["case"].startswith("V")]
    jsonl(R / "source_results.jsonl", source)
    if not source_only:
        jsonl(R / "new_task_results.jsonl", new)
    return source, new


def pair_inventory(source):
    sealed = source_seal()
    lookup = {r["case"]: r for r in sealed["rows"]}
    out = []
    for m in manifest()["cases"]:
        c = m["case"]
        if not c.startswith("S"):
            continue
        rows = [v for v in source if v["case"] == c]
        row = lookup.get(c, {})
        status = row.get("class", "not_started")
        refs = [p for p in sealed["pairs"] if p["case"] == c]
        reason = (
            "eligible_control"
            if refs
            else "reserve_closed"
            if not row
            else "all_correct_control"
            if status == "all_correct"
            else "all_wrong_without_success"
            if status == "all_wrong"
            else "no_field_supported_success"
            if not row["supported_correct"]
            else "no_scorable_error"
        )
        out.append(
            {
                "case": c,
                "cohort": m["cohort"],
                "class": status,
                "reason": reason,
                "selected_reference": row.get("reference"),
                "pairs": refs,
                "attempts": [
                    {
                        "run": v["run"],
                        "status": v["status"],
                        "grade": v.get("correct"),
                        "field": v.get("field"),
                        "relations": v.get("relations"),
                        "operations": v.get("operations"),
                        "decisions": v.get("turns"),
                        "cost_usd": v["actor_and_grading"]["usd_interval"]
                        if v["started"]
                        else None,
                        "first_supported_field": v.get("first_supported_field"),
                    }
                    for v in rows
                ],
                "scorable": sum(
                    v["started"] and v["correct"] is not None for v in rows
                ),
                "correct": row.get("correct", 0),
                "wrong": row.get("wrong", 0),
                "supported_correct": row.get("supported_correct", 0),
                "unknown": row.get("unknown", 0),
                "unstarted": sum(not v["started"] for v in rows),
                "distinct_first_action_sequences": len(
                    {
                        v["first_decision_action_sequence_sha256"]
                        for v in rows
                        if v["started"]
                    }
                ),
                "distinct_complete_action_and_observation_sequences": len(
                    {
                        v["action_and_observation_sequence_sha256"]
                        for v in rows
                        if v["started"]
                    }
                ),
            }
        )
    jsonl(R / "source_pair_inventory.jsonl", out)
    return out


def boot(v):
    if not v:
        return None
    rng = Random(906)
    n = len(v)
    draws = [sum(rng.choices(v, k=n)) / n for _ in range(10000)]
    return [quantile(draws, 0.025), quantile(draws, 0.975)]


def describe(v):
    return {
        "n": len(v),
        "mean": mean(v) if v else None,
        "median": median(v) if v else None,
        "min": min(v) if v else None,
        "max": max(v) if v else None,
    }


def compare(new):
    cases = sorted({r["case"] for r in new})
    data = {(r["case"], r["arm"]): r for r in new}
    groups = {}
    for a in ARMS:
        eligible = [r for r in new if r["arm"] == a]
        rs = [r for r in eligible if r["started"]]
        n = len(eligible)
        correct = sum(r["correct"] is True for r in rs)
        wrong = sum(r["correct"] is False for r in rs)
        unk = len(rs) - correct - wrong
        groups[a] = {
            "planned": n,
            "started": len(rs),
            "not_started": n - len(rs),
            "correct": correct,
            "wrong": wrong,
            "unknown": unk,
            "scorable": correct + wrong,
            "accuracy_scorable": correct / (correct + wrong)
            if correct + wrong
            else None,
            "planned_accuracy_bounds": [correct / n, (n - wrong) / n],
            "explicit_abstentions": sum(r["explicit_abstention"] for r in rs),
            "supported_correct": sum(r["supported_correct"] for r in rs),
            "complete_correct": sum(r["complete_correct"] for r in rs),
            "budget_terminal": sum(r["budget_terminal"] for r in rs),
            "operations": describe([r["operations"] for r in rs]),
            "search": describe([r["search"] for r in rs]),
            "read": describe([r["read"] for r in rs]),
            "turns": describe([r["turns"] for r in rs]),
            "wall_seconds": describe([r["seconds"] for r in rs]),
            "tool_context_qwen_tokens": sum(
                r["cumulative_tool_context_qwen_tokens"] for r in rs
            ),
            "actor_requests": sum(r["actor"]["requests"] for r in rs),
            "first_prompt_provider_tokens": describe(
                [
                    r["first_actor_prompt_tokens"]
                    for r in rs
                    if r["first_actor_prompt_tokens"] is not None
                ]
            ),
            "actor_provider_tokens": sum(
                r["actor"]["usage"].get("total_tokens", 0) for r in rs
            ),
            "actor_usd_interval": [
                sum(r["actor"]["usd_interval"][i] for r in rs) for i in (0, 1)
            ],
            "actor_and_grade_usd_interval": [
                sum(r["actor_and_grading"]["usd_interval"][i] for r in rs)
                for i in (0, 1)
            ],
        }
    details = []
    summaries = {}
    for left, right in PAIRS:
        rows = []
        for c in cases:
            x = data[c, left]
            y = data[c, right]
            z = {
                "case": c,
                "left": left,
                "right": right,
                "outcome": semantics(x["correct"], y["correct"]),
                "evidence_outcome": semantics(
                    x["supported_correct"], y["supported_correct"]
                )
                if x["correct"] is not None and y["correct"] is not None
                else "unknown",
            }
            if x["started"] and y["started"]:
                for f in (
                    "operations",
                    "search",
                    "read",
                    "turns",
                    "seconds",
                    "cumulative_tool_context_qwen_tokens",
                ):
                    z[f + "_diff"] = x[f] - y[f]
                for name in ("actor", "actor_and_grading"):
                    xcost = x[name]["usd_interval"]
                    ycost = y[name]["usd_interval"]
                    z[name + "_usd_diff"] = [xcost[0] - ycost[1], xcost[1] - ycost[0]]
                    z[name + "_usd_midpoint_diff"] = (sum(xcost) - sum(ycost)) / 2
            rows.append(z)
        details += rows
        cats = Counter(r["outcome"] for r in rows)
        n = len(rows)
        u = cats["unknown"]
        s = n - u
        w = cats["rescued"]
        l = cats["regressed"]
        ds = {}
        for f in (
            "operations_diff",
            "search_diff",
            "read_diff",
            "turns_diff",
            "seconds_diff",
            "cumulative_tool_context_qwen_tokens_diff",
            "actor_usd_midpoint_diff",
            "actor_and_grading_usd_midpoint_diff",
        ):
            arr = [r[f] for r in rows if f in r and r["outcome"] != "unknown"]
            ds[f] = {**describe(arr), "mean_paired_bootstrap95": boot(arr)}
        summaries[left + "-" + right] = {
            **{
                k: cats[k]
                for k in (
                    "rescued",
                    "regressed",
                    "both_correct",
                    "both_wrong",
                    "unknown",
                )
            },
            "planned": n,
            "paired_scorable": s,
            "net": (w - l) / s if s else None,
            "planned_net_bounds": [(w - l - u) / n, (w - l + u) / n],
            "McNemar_two_sided_exact": exact_p(w, l),
            "conservative_paired_95": paired_interval(w, l, s),
            "resource_differences": ds,
            "case_ids": {
                k: [r["case"] for r in rows if r["outcome"] == k]
                for k in (
                    "rescued",
                    "regressed",
                    "both_correct",
                    "both_wrong",
                    "unknown",
                )
            },
        }
    jsonl(R / "paired_results.jsonl", details)
    task_matrix(cases, data)
    return lock(
        R / "comparison_summary.json",
        {
            "independent_questions": len(cases),
            "first_executions": sum(r["started"] for r in new),
            "unit": "independent official validation question",
            "primary": "L-K",
            "groups": groups,
            "paired": summaries,
            "bootstraps": "Paired by task on jointly scorable questions, resampled 10,000 times with seed 906. The cost bootstrap uses band midpoints. Exact per-task cost intervals and the costs of unknown outcomes are reported separately.",
            "multiplicity": "All secondary contrasts and behavior strata exploratory.",
        },
    )
