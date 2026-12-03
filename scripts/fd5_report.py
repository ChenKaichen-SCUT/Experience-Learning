"""Build per-arm usage, pairwise outcomes and cost tables from the sealed receipts."""

import json
from collections import Counter
from statistics import mean

from common import dump, jsonl, read, sha, table
from fd5_audit import SUPPORT, answer_origin, freeze_results, outcome
from fd5_control import rows
from fd5_paths import FD, REPORT, P, epoch

TOKENS = (
    "prompt_tokens",
    "prompt_cache_hit_tokens",
    "prompt_cache_miss_tokens",
    "completion_tokens",
    "total_tokens",
)
KNOWN = ("rescued", "regressed", "both_correct", "both_wrong")


def money(x):
    return round(x, 9)


def costs(ops):
    http = [r for r in ops if r["kind"] == "http"]
    known = money(sum((r.get("known_cost_usd") or 0) for r in http))
    pending = [r for r in http if r.get("known_cost_usd") is None]
    unsettled = money(sum(r["reserved_usd"] for r in pending))
    return dict(
        http_attempts=len(http),
        known_usd=known,
        unsettled_attempts=len(pending),
        unsettled_reserved_usd=unsettled,
        exposure_usd=money(known + unsettled),
        **{k: sum((r.get("usage", {}).get(k) or 0) for r in http) for k in TOKENS},
        reasoning_tokens_included=sum(
            r.get("reasoning_tokens_included") or 0 for r in http
        ),
        http_seconds=round(sum(r.get("seconds", 0) for r in http), 3),
    )


def stats(case, arm, records, review):
    rid = case + "-" + arm
    path = FD / "runs" / (rid + ".trajectory.json")
    judgment = FD / "scoring" / (rid + ".judgment.json")
    run = read(path) if path.exists() else {}
    score = read(judgment) if judgment.exists() else {}
    ops = [r for r in records if r.get("case") == case and r.get("arm") == arm]
    billed = costs(ops)
    actor = costs([r for r in ops if r["purpose"] in ("actor", "terminal")])
    grade = costs([r for r in ops if r["purpose"] == "judge"])
    tool = [r for r in ops if r["kind"] != "http"]
    searches = [r for r in tool if r["kind"] == "search"]
    reads = [r for r in tool if r["kind"] == "read"]
    pages = [r for r in reads if r["status"] == "ok"]
    qkeys = [r["query_sha256"] for r in searches if r.get("query_sha256")]
    pkeys = [(r["doc"], r["page"]) for r in pages]
    repeats = {r["call_sha256"]: 0 for r in pages}
    psize = {r["call_sha256"]: r["page_tokens"] for r in pages}
    for h in ops:
        if h["purpose"] not in ("actor", "terminal") or h["kind"] != "http":
            continue
        req = FD / "http" / (h["id"] + ".request.json")
        if req.exists():
            seen = {
                sha(m["tool_call_id"].encode())
                for m in read(req)["messages"]
                if m["role"] == "tool"
            }
            for k in seen & repeats.keys():
                repeats[k] += 1
    origin = answer_origin(run)
    support = review.get("support", "unknown")
    if support not in SUPPORT:
        raise ValueError("Unknown support label")
    first = review.get("first_sufficient")
    turns_after = (
        None
        if first is None
        else sum(e["turn"] > first["turn"] for e in run.get("tools", []))
    )
    return dict(
        case=case,
        arm=arm,
        started=bool(run or ops),
        status=run.get("status", "infrastructure_error" if ops else "not_started"),
        correct=score.get("correct"),
        grade_method=score.get("method"),
        trajectory_sha256=sha(path.read_bytes()) if path.exists() else None,
        answer_sha256=score.get("answer_sha256"),
        grade_sha256=sha(judgment.read_bytes()) if judgment.exists() else None,
        final_origin=origin["origin"],
        final_origin_details=origin,
        visible_only_correct=score.get("correct")
        if origin["origin"] == "provider_visible_content"
        else None,
        **billed,
        actor_known_usd=actor["known_usd"],
        grader_known_usd=grade["known_usd"],
        grader_http=grade["http_attempts"],
        actor_tokens={k: actor[k] for k in TOKENS},
        grader_tokens={k: grade[k] for k in TOKENS},
        start_utc=run.get("start_utc"),
        end_utc=run.get("end_utc"),
        wall_seconds=run.get("seconds"),
        decisions=sum(r["kind"] == "http" and r["purpose"] == "actor" for r in ops),
        controller_decision_entries=run.get("turns", 0),
        terminal_http=sum(
            r["purpose"] == "terminal" for r in ops if r["kind"] == "http"
        ),
        total_tool_attempts=len(tool),
        search_attempts=len(searches),
        search_success=sum(r["status"] == "ok" for r in searches),
        search_errors=sum(r["status"] != "ok" for r in searches),
        repeated_exact_queries=len(qkeys) - len(set(qkeys)),
        read_proposals_charged=len(reads),
        read_attempts_in_allowance=run.get("read_attempts", 0),
        read_success=len(pages),
        read_errors_or_denials=len(reads) - len(pages),
        read_allowance_denied=run.get("denied_reads", 0),
        repeat_same_page=len(pkeys) - len(set(pkeys)),
        search_seconds=round(sum(r.get("latency_seconds", 0) for r in searches), 3),
        read_seconds=round(sum(r.get("latency_seconds", 0) for r in reads), 3),
        budget_messages_after_total_cap=len(run.get("unexecuted_after_cap", [])),
        page_tokens=sum(psize.values()),
        later_page_appearances=sum(repeats.values()),
        page_tokens_carried=sum(psize[k] * v for k, v in repeats.items()),
        later_tools_after_sufficient_batch=turns_after,
        support=support,
        first_sufficient=first,
        field_evidence=review.get("evidence", []),
        review_note=review.get("note"),
        novel_required_fact_from_read=review.get("novel_required_fact_from_read"),
        extra_claims=review.get("extra_claims"),
    )


def comparisons(arms):
    matrix = {(a["case"], a["arm"]): a for a in arms}
    cases = sorted({k for k, _ in matrix})
    all_pairs = []
    summary = {}
    for original in "AB":
        key = "C-" + original
        pairs = []
        for case in cases:
            a, c = matrix[case, original], matrix[case, "C"]
            how = outcome(a["correct"], c["correct"])
            complete = how in KNOWN
            pair = {
                "case": case,
                "comparison": key,
                "original_correct": a["correct"],
                "C_correct": c["correct"],
                "transition": how,
                "original_support": a["support"],
                "C_support": c["support"],
                "supported_rescue": how == "rescued"
                and c["support"] == "supported_correct",
                "partially_supported_rescue": how == "rescued"
                and c["support"] == "correct_partial_disambiguation",
                "read_supported_rescue": (
                    how == "rescued"
                    and c["support"]
                    in ("supported_correct", "correct_partial_disambiguation")
                    and c["novel_required_fact_from_read"] is True
                ),
                "C_minus_original_cost_usd": money(c["known_usd"] - a["known_usd"])
                if complete and not (c["unsettled_attempts"] or a["unsettled_attempts"])
                else None,
                "C_minus_original_actor_usd": money(
                    c["actor_known_usd"] - a["actor_known_usd"]
                )
                if complete and not (c["unsettled_attempts"] or a["unsettled_attempts"])
                else None,
                "C_minus_original_tools": c["total_tool_attempts"]
                - a["total_tool_attempts"]
                if complete
                else None,
            }
            pairs.append(pair)
        n = Counter(p["transition"] for p in pairs)
        u = n["unknown"]
        net = n["rescued"] - n["regressed"]
        comparable = [p for p in pairs if p["C_minus_original_cost_usd"] is not None]
        summary[key] = dict(
            planned=len(pairs),
            scorable_pairs=len(pairs) - u,
            **{k: n[k] for k in (*KNOWN, "unknown")},
            net=net,
            conservative_net_interval=[net - u, net + u],
            supported_rescues=sum(p["supported_rescue"] for p in pairs),
            partial_rescues=sum(p["partially_supported_rescue"] for p in pairs),
            rescues_with_novel_fact_from_read=sum(
                p["read_supported_rescue"] for p in pairs
            ),
            cost_pair_denominator=len(comparable),
            mean_paired_total_cost_difference_usd=money(
                mean(p["C_minus_original_cost_usd"] for p in comparable)
            )
            if comparable
            else None,
            mean_paired_actor_cost_difference_usd=money(
                mean(p["C_minus_original_actor_usd"] for p in comparable)
            )
            if comparable
            else None,
        )
        all_pairs.extend(pairs)
    return all_pairs, summary


def public_rows(records):
    for r in records:
        out = {
            k: v for k, v in r.items() if k not in ("provider_request_id", "error_type")
        }
        if r.get("provider_request_id"):
            out["provider_request_id_sha256"] = sha(r["provider_request_id"].encode())
        if r.get("error_type"):
            out["error_sha256"] = sha(r["error_type"].encode())
        yield out


def generate():
    seal = freeze_results()
    records = rows()
    verified = read(REPORT / "main_review_seal.json")
    reviews = verified["arm_reviews"]
    arms = [
        stats(rid.split("-")[0], rid[-1], records, reviews.get(rid, {}))
        for rid in sorted(seal["arms"])
    ]
    for a in arms:
        if a["correct"] is not None and a["case"] + "-" + a["arm"] not in reviews:
            raise ValueError("Missing manual evidence review")
    pairs, summary = comparisons(arms)
    jsonl(REPORT / "arm_results.jsonl", arms)
    jsonl(REPORT / "paired_results.jsonl", pairs)
    visible_arms = [dict(a, correct=a["visible_only_correct"]) for a in arms]
    _, visible_pairs = comparisons(visible_arms)
    by_arm = {}
    for name in "ABC":
        group = [r for r in arms if r["arm"] == name]
        graded = [r for r in group if r["correct"] is not None]
        good = [r for r in graded if r["correct"]]
        by_arm[name] = {
            "planned": len(group),
            "started": sum(i["started"] for i in group),
            "scorable": len(graded),
            "correct": len(good),
            "status": dict(Counter(r["status"] for r in group)),
            "support": dict(Counter(r["support"] for r in group)),
            "unknown": len(group) - len(graded),
            "searches": sum(r["search_attempts"] for r in group),
            "read_proposals": sum(r["read_proposals_charged"] for r in group),
            "successful_reads": sum(r["read_success"] for r in group),
            "known_usd": money(sum(r["known_usd"] for r in group)),
            "actor_usd": money(sum(r["actor_known_usd"] for r in group)),
            "grading_usd": money(sum(r["grader_known_usd"] for r in group)),
            "known_usd_on_correct_tasks": money(sum(r["known_usd"] for r in good)),
            "mean_usd_among_correct_tasks": money(mean(r["known_usd"] for r in good))
            if good
            else None,
            "all_graded_usd_per_correct": money(
                sum(r["known_usd"] for r in graded) / len(good)
            )
            if good
            else None,
        }
    dump(
        REPORT / "comparison_summary.json",
        {
            "visible_only_sensitivity": visible_pairs,
            "reasoning_fallback_arms": [
                a["case"] + "-" + a["arm"]
                for a in arms
                if a["final_origin"] == "upstream_reasoning_fallback"
            ],
            "comparisons": summary,
            "by_arm": by_arm,
            "complete_scored_triplets": sum(
                all(seal["arms"][c + "-" + a]["correct"] is not None for a in "ABC")
                for c in sorted({r["case"] for r in arms})
            ),
            "basis": "First answer only. Strictly supported and partially disambiguated rescues reported separately. A novel page fact is an observation, not a controlled ablation.",
        },
    )
    omit = {
        "final_origin_details",
        "field_evidence",
        "review_note",
        "novel_required_fact_from_read",
        "extra_claims",
        "first_sufficient",
        "actor_tokens",
        "grader_tokens",
        "start_utc",
        "end_utc",
        "answer_sha256",
        "trajectory_sha256",
        "grade_sha256",
    }
    keys = [k for k in arms[0] if k not in omit]
    table(REPORT / "tool_usage.csv", keys, ({k: a[k] for k in keys} for a in arms))
    jsonl(
        REPORT / "calls.redacted.jsonl",
        public_rows([r for r in records if r["kind"] == "http"]),
    )
    jsonl(
        REPORT / "tool_calls.redacted.jsonl",
        public_rows([r for r in records if r["kind"] != "http"]),
    )
    totals = costs(records)
    breakdown = {
        k: costs([r for r in records if r["purpose"] == k])
        for k in sorted({r["purpose"] for r in records})
    }
    budget = read(P / "plan.json")
    totals.update(
        budget_usd=budget["budget_usd"],
        by_purpose=breakdown,
        by_account={
            k: costs([r for r in records if r["account"] == k])
            for k in ("main", "local")
        },
        by_model_fingerprint=dict(
            Counter(
                str(r.get("provider_fingerprint"))
                for r in records
                if r["kind"] == "http"
            )
        ),
        tools=dict(Counter(r["kind"] for r in records if r["kind"] != "http")),
        group_admissions={
            p.stem: read(p) for p in sorted((FD / "system").glob("*.admission.json"))
        },
        fee_source="DeepSeek returned usage x frozen public tariff. No provider invoice or exchange conversion.",
        page_token_basis="Qwen tokenizer; later appearances count the same page separately in each subsequent actor/close request, never a separately invoiced USD amount.",
        pricing_reference="protocol/fd5/price_snapshot.json",
        main_stop=seal["queue_end"],
    )
    milestones = {
        "start": budget["start_utc"],
        "preflight_done": read(FD / "system/format_ok.json")["utc"],
        "sample_frozen": read(P / "sample_manifest.redacted.json").get("frozen_utc"),
        "first_main_request": next(
            (r["start_utc"] for r in records if r["purpose"] == "actor"), None
        ),
        "main_end": seal["queue_end"]["utc"],
        "main_review_sealed": verified["sealed_utc"],
    }
    for key, file, field in (
        ("local_end", "diagnostic_end", "utc"),
        ("local_end", "diagnostic_second_end", "utc"),
        ("local_end", "diagnostic_authorized_end", "utc"),
        ("ledger_closed", "closed", "utc"),
        ("service_end", "service_end", "end_utc"),
    ):
        path = FD / "system" / (file + ".json")
        if path.exists():
            milestones[key] = read(path)[field]
    totals["fee_change"] = (
        {
            "scope": "Previously undisbursed original local state only",
            "authorization": "protocol/fd5/financial_authorization.json",
            "after_new_authorization": costs(
                [r for r in records if r.get("financial_authorization")]
            ),
            "under_initial_monetary_policy": costs(
                [r for r in records if not r.get("financial_authorization")]
            ),
        }
        if (P / "financial_authorization.json").exists()
        else None
    )
    totals["milestones_utc"] = milestones
    totals["elapsed_minutes"] = {
        k: round((epoch(v) - epoch(milestones["start"])) / 60, 3)
        for k, v in milestones.items()
        if v
    }
    dump(REPORT / "cost_summary.json", totals)
    return arms, pairs, summary


def render_summary(narrative):
    """Render the dated first-answer counts, including all planned unknowns and both cost denominators."""
    from common import write

    s = read(REPORT / "comparison_summary.json")
    c = read(REPORT / "cost_summary.json")
    arms = [
        json.loads(line)
        for line in (REPORT / "arm_results.jsonl").read_text("utf8").splitlines()
    ]
    pairs = [
        json.loads(line)
        for line in (REPORT / "paired_results.jsonl").read_text("utf8").splitlines()
    ]
    ac, bc = s["comparisons"]["C-A"], s["comparisons"]["C-B"]
    n = sum(x["planned"] for x in s["by_arm"].values())
    unknow = sum(x["unknown"] for x in s["by_arm"].values())
    names = {
        "rescued": "救回",
        "regressed": "退化",
        "both_correct": "同对",
        "both_wrong": "同错",
        "unknown": "未知",
    }
    sup = {
        "supported_correct": "有据",
        "correct_partial_disambiguation": "字段有据",
        "correct_unsupported": "缺依据",
        "incorrect_supported_or_misbound": "错接或相关材料",
        "incorrect_unsupported": "缺依据",
        "unknown": "未确定",
    }
    m = [
        "# FD5 新开发题的阅读与经验对照",
        "",
        f"计划 {ac['planned']} 题、{n} 条主轨迹，实际 {s['complete_scored_triplets']} 个三臂均可评分的题组，{unknow} 条首答未知。C 对 A 救回 {ac['rescued']} 题、退化 {ac['regressed']} 题。C 对 B 救回 {bc['rescued']} 题、退化 {bc['regressed']} 题。两项比较中严格有据救回分别为 {ac['supported_rescues']}、{bc['supported_rescues']}。包含预检、评分和局部诊断的费用为 US${c['known_usd']:.9f}，未结预约 US${c['unsettled_reserved_usd']:.9f}。",
        "",
        narrative["read"],
        "",
        narrative["manual"],
        "",
        narrative["visible"],
        "",
        "## 每道题的第一次完整作答",
        "",
        "| 开发题 | A 原版，仅搜 | B 无手册，搜读 | C 完整手册，搜读 | A→C | B→C | 事实首次出现或仍缺什么 |",
        "|---|---|---|---|---|---|---|",
    ]
    for case in sorted({a["case"] for a in arms}):
        group = [a for a in arms if a["case"] == case]
        labels = [
            (
                "对"
                if a["correct"] is True
                else "错"
                if a["correct"] is False
                else "未知"
            )
            + " · "
            + sup[a["support"]]
            + ("†" if a["final_origin"] == "upstream_reasoning_fallback" else "")
            for a in group
        ]
        trans = [
            names[
                next(p for p in pairs if p["case"] == case and p["comparison"] == x)[
                    "transition"
                ]
            ]
            for x in ("C-A", "C-B")
        ]
        m.append(
            "| " + " | ".join([case, *labels, *trans, narrative["cases"][case]]) + " |"
        )
    m += [
        "",
        "[逐臂判分、哈希和支持链](arm_results.jsonl) · [逐题配对](paired_results.jsonl) · [完整性检验](engineering_checks.json)",
        "",
        "| 主比较 | 完整可评分 / 计划 | 救回 | 退化 | 同对 | 同错 | 未知 | 净数及全部计划题界限 | 救回且字段有据但消歧不全 | 救回且读页新补必要事实 |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    for key, x in s["comparisons"].items():
        lo, hi = x["conservative_net_interval"]
        m.append(
            f"| {key} | {x['scorable_pairs']} / {x['planned']} | {x['rescued']} | {x['regressed']} | {x['both_correct']} | {x['both_wrong']} | {x['unknown']} | {x['net']:+d} [{lo:+d}, {hi:+d}] | {x['partial_rescues']} | {x['rescues_with_novel_fact_from_read']} |"
        )
    m += [
        "",
        narrative["remaining"],
        "",
        "## 操作与费用",
        "",
        "| 版本 | 启动 / 可评分 / 答对 | 搜索 | 读页成功 / 提议 | 全部工具尝试 | 常规决策 / 预算终答 | 执行 USD | 评分 USD | 正确任务合计 USD | 可评分总费用 / 答对数 USD |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for k, v in s["by_arm"].items():
        group = [i for i in arms if i["arm"] == k]
        unit = v["all_graded_usd_per_correct"]
        m.append(
            f"| {k} | {v['started']} / {v['scorable']} / {v['correct']} | {v['searches']} | {v['successful_reads']} / {v['read_proposals']} | {sum(i['total_tool_attempts'] for i in group)} | {sum(i['decisions'] for i in group)} / {sum(i['terminal_http'] for i in group)} | {v['actor_usd']:.6f} | {v['grading_usd']:.6f} | {v['known_usd_on_correct_tasks']:.6f} | "
            + (f"{unit:.6f}" if unit is not None else "未定义")
            + " |"
        )
    diff = "，".join(
        f"{k} 为 US${v['mean_paired_total_cost_difference_usd']:+.6f}（{v['cost_pair_denominator']} 对）"
        if v["cost_pair_denominator"]
        else f"{k} 缺少可比费用"
        for k, v in s["comparisons"].items()
    )
    minutes = c["elapsed_minutes"]
    acct = c["by_account"]
    m += [
        "",
        f"完整可评分任务的同题平均费用差计入独立评分，{diff}。主实验含校准及格式探针 US${acct['main']['known_usd']:.9f}，局部实验 US${acct['local']['known_usd']:.9f}。总曝光为 US${c['exposure_usd']:.9f}，按提供方返回用量和当时官方费率核算。原定总金额为 US${c['budget_usd']:.2f}。后续授权仅用于原前缀首次实跑时的金额准入。",
        "",
        f"从预检起算，首次正式请求在第 {minutes.get('first_main_request', 0):.1f} 分钟，首答队列在第 {minutes['main_end']:.1f} 分钟结束，主分析在第 {minutes['main_review_sealed']:.1f} 分钟封存，局部阶段在第 {minutes.get('local_end', 0):.1f} 分钟结束，服务在第 {minutes.get('service_end', 0):.1f} 分钟关闭。各次检索与读页延迟、读入和重带页面 token 及缓存用量可单独复核。[工具用量](tool_usage.csv) · [费用和时间](cost_summary.json)",
        "",
        "## 对研究方向的判断",
        "",
        narrative["diagnosis"],
        "",
        narrative["priority"],
        "",
        "[具有对照的实际决策](qualitative_cases.md) · [研究问题、竞争解释与可证伪条件](research_candidates.md) · [局部结果](diagnostic_pairs.jsonl)",
        "",
        "## 适用范围",
        "",
        "六题从排除既有研究题后的 100 道官方验证题中按事前顺序抽取。两个原定外部成绩一对一错的题位没有合格候选，依协议改取未分层题。外部成绩只用于选题。每题每版本一次，轨迹内多次动作彼此相关。判断证据时由一名知道结果的审阅者分析真实窗口和页，使用原 BCP 规范单独判首答。局部诊断共用其历史行为。对完整手册在新工具环境里的观察只限本批开发题。[选样与版本](../../protocol/fd5/sample_manifest.redacted.json) · [评分与审阅规则](../../protocol/fd5/review_rules.md)",
    ]
    write(REPORT / "summary.md", "\n".join(m) + "\n")


def render_cases(narrative):
    from common import write

    def load_lines(name):
        return [
            json.loads(s)
            for s in (REPORT / name).read_text(encoding="utf8").splitlines()
        ]

    events = load_lines("decision_events.redacted.jsonl")
    memory = {r["state"]: r for r in load_lines("memory_alignment.jsonl")}
    vis = load_lines("visibility_audit.redacted.jsonl")
    seal = read(REPORT / "main_review_seal.json")
    primary = read(REPORT / "primary_seal.json")
    out = [
        "# 同一题里的成功、失败与可见证据",
        "",
        "首答封存后按五种事前类别各取第一题，跨类别去重。第一遍看实际搜索、阅读和回包，再看终答、独立参考以及其他臂。审阅者知道分组和部分成绩，没有第二位盲审者。一次决策中的多条操作共享当时的可见信息。",
        "",
        "| 精读类别 | 满足条件的题数 | 选中 |",
        "|---|---:|---|",
    ]
    labels = {
        "C_wrong_B_correct": "B 对、C 错",
        "C_correct_B_wrong": "B 错、C 对",
        "CA_discordant": "A 与 C 一对一错",
        "CB_both_wrong": "B 和 C 同错",
        "CB_both_correct": "B 和 C 同对",
    }
    for k, label in labels.items():
        out.append(
            f"| {label} | {len(primary['review']['eligible'][k])} | {seal['first_per_category'][k] or '无'} |"
        )
    for c in seal["selected_cases"]:
        out += [
            "",
            "## " + c + "　" + narrative["deep"][c]["title"],
            "",
            narrative["deep"][c]["intro"],
        ]
        for e in [x for x in events if x["case"] == c]:
            m = memory[e["id"]]
            rules = "、".join(i["id"] for i in m["learned_entries"])

            def brief(loc):
                where = (
                    f"第 {loc['rank']} 位"
                    if loc["rank"] is not None
                    else f"第 {loc['page']} 页"
                )
                return f"{loc['receipt']} {where}"

            refs = "，".join(
                dict.fromkeys(
                    brief(loc)
                    for loc in e["prior_locators"]
                    + e["action_locators"]
                    + e["comparison_locators"]
                )
            )
            out += [
                "",
                f"### {e['arm']} 臂第 {e['turn']} 轮",
                "",
                e["missing"] + " " + e["visible_state"],
                "",
                e["action"] + " " + e["feedback"],
                "",
                e["success_contrast"] + " " + e["prefix_comparability"],
                "",
                (
                    f"对照作者条目 {rules}。"
                    if rules
                    else "原手册没有一条在此状态直接给出这个具体操作。"
                )
                + m["applicability"]
                + " "
                + m["manifest_action"],
                "",
                e["alternative"] + " " + m["alternative_explanation"],
                "",
                "证据位置为 "
                + refs
                + "。[实际行动与窗口定位](decision_events.redacted.jsonl) · [经验适用条件与例外](memory_alignment.jsonl)",
            ]
    out += [
        "",
        "## F03　第一次就搜对书，错答仍发生在最后的篇名",
        "",
        narrative["failure_detail"],
        "",
        "这道题的 B、C 终答均截断，未进入按可评分配对选取的精读类别。这里记录逐臂核查及限时全文检查获得的实证。来源中真实段落可以独立复核。[首答与支持度](arm_results.jsonl) · [全文及页边界哈希](visibility_audit.redacted.jsonl)",
        "",
        "## 两次上游提前结束",
        "",
        narrative["visible"],
        "",
        "104 次普通内容为空且模型提出工具调用的主实验决策中，上游完成格式命中 2 次，分别落在两道题。分臂依次是 A 的 0/44、B 的 2/47、C 的 0/13。按独立题仍只计两题。[受影响答复与账本](arm_results.jsonl) · [实际结束条件](engineering_checks.json)",
    ]
    out += [
        "",
        "## 对已召回原文的限时核查",
        "",
        f"核查共 {len(vis)} 篇，覆盖 {len({v['case'] for v in vis})} 道旧题和新题。每个来源均来自标明的原臂真实检索结果。原题回答所需的事实、首窗、已读页和全文后部逐项比较。全文只供审阅者检查。",
        "",
        "| 题与来源 | 实际可见范围及与必答字段的关系 | 其他当时可见证据 |",
        "|---|---|---|",
    ]
    for v in vis:
        out.append(
            f"| {v['case']} · {v['receipt']} 第 {v['rank']} 位 | {v.get('note', '未核定')} | {v.get('other_visible', '未核定')} |"
        )
    out += [
        "",
        "全文裁决限于表内抽取的文档。未覆盖的其他返回文档及全部语料保留未知。重复窗口只能说明展示内容相同。[全文定位、页和哈希](visibility_audit.redacted.jsonl) · [机会分母](behavior_counts.csv)",
    ]
    local = load_lines("diagnostic_pairs.jsonl")
    if local:
        out += [
            "",
            "## 两个共同前缀上的局部结果",
            "",
            "| 共同前缀 | 系统消息 | 新增搜 / 读 | 结算 USD | 新原刊篇目 | 普通可见终答 |",
            "|---|---|---:|---:|---|---|",
        ]
        for row in local:
            for arm in row["arms"]:
                condition = {"B": "无手册", "K": "仅固定骨架", "C": "完整手册"}[
                    arm["arm"][-1]
                ]
                origin = (
                    "答对"
                    if arm["visible_only_correct"] is True
                    else "答错"
                    if arm["visible_only_correct"] is False
                    else "未知"
                )
                fact = {True: "取得", False: "未取得", None: "未知"}[
                    arm["new_required_fact"]
                ]
                out.append(
                    f"| {row['source_arm']} 第 {row['before_turn']} 轮前 | {condition} | {arm['search_attempts']} / {arm['read_success']} | {arm['known_usd']:.9f} | {fact} | {origin} |"
                )
        out += [
            "",
            narrative["diagnosis"],
            "",
            "表中只计真实发出的六条续跑。每个状态重新核对系统消息之外的全部历史，每次工具查询均实际执行。[配对与回执](diagnostic_pairs.jsonl) · [接口和工具用量](cost_summary.json)",
        ]
    write(REPORT / "qualitative_cases.md", "\n".join(out) + "\n")
