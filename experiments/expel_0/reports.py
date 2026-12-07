"""Render the two Chinese handoff reports from the preserved experimental evidence."""

import csv

from expel_paths import ARMS, OUT, filehash, lines, read, write
from audit import audit

ARM_NAMES = {
    "E0": "No-Learning",
    "E1": "Retrieve",
    "E2": "Insights",
    "E3": "Full ExpeL",
}
FAMILIES = {
    "pick_and_place": "拿取放置",
    "look_at_obj": "光照检查",
    "pick_clean_then_place": "清洗放置",
    "pick_heat_then_place": "加热放置",
    "pick_cool_then_place": "冷却放置",
    "pick_two_obj": "双物放置",
}
CONTRAST_NAMES = {
    "full_minus_base": "完整方法 E3−E0",
    "retrieve_minus_base": "直接召回 E1−E0",
    "insights_minus_base": "抽象规则 E2−E0",
    "rules_with_retrieval": "有召回时加入规则 E3−E1",
    "retrieval_with_rules": "有规则时加入召回 E3−E2",
    "interaction": "交互 E3−E2−E1+E0",
}
CELL_NAMES = {
    "gain": "E0 败、E3 胜",
    "loss": "E0 胜、E3 败",
    "both_fail": "双方均败",
    "both_win": "双方均胜",
}


def md(path, paragraphs):
    write(path, ("\n\n".join(paragraphs) + "\n").encode())


def table(header, rows):
    def line(row):
        return "| " + " | ".join(str(v).replace("|", "\\|") for v in row) + " |"

    return "\n".join(
        [line(header), line(["---"] * len(header)), *(line(r) for r in rows)]
    )


def rate(w, n):
    return f"{w}/{n}（{100 * w / n:.1f}%）"


def reports():
    s = read(OUT / "metrics_summary.json")
    if not s["complete"]:
        raise ValueError("A complete four-arm run is required for the investigation")
    e = audit()
    data = read(OUT / "dataset_summary.json")
    diag = read(OUT / "diagnostics/summary.json")
    recount = read(OUT / "diagnostics/token_recount.json")
    filter_check = read(OUT / "diagnostics/original_filter_comparison.json")
    rules = read(OUT / "final_rules.json")["rules"]
    md(
        OUT / "final_rules.md",
        [
            "# ExpeL-0 学习所得规则",
            "按官方重要性计数降序排列。新规则以 2 分加入。正文原样保留在代码样式中。",
            table(
                ["编号", "重要性计数", "规则原文"],
                [[i, n, "`" + text + "`"] for i, (text, n) in enumerate(rules, 1)],
            ),
        ],
    )
    queries = lines(OUT / "retrieval_trace.jsonl")
    groups = s["per_arm"]
    g0, g3 = groups["E0"], groups["E3"]
    d = s["contrasts"]["full_minus_base"]
    low, high = d["paired_bootstrap_95_pp"]
    paired = s["paired_task_ids"]
    type_rows = list(
        csv.DictReader(
            (OUT / "metrics_by_task_type.csv").read_text(encoding="utf8").splitlines()
        )
    )
    lead = (
        f"在 {g0['scheduled']} 个独立游戏上，无学习 E0 完成 {rate(g0['successes'], g0['scheduled'])}，"
        f"完整 ExpeL E3 完成 {rate(g3['successes'], g3['scheduled'])}。配对差值为 {d['pp']:+.2f} 个百分点，"
        f"95% 配对 bootstrap 区间为 [{low:+.2f}, {high:+.2f}]。"
        f"其中 {len(paired['gain'])} 题从失败转为成功，{len(paired['loss'])} 题从成功转为失败。"
    )
    main = [
        "# ExpeL-0 实验报告",
        lead,
        "## 问题与实施",
        "在冻结本地 Qwen3-8B 的条件下，比较 ALF1 经验提炼、成功轨迹召回及二者组合对独立 ALFWorld 游戏的影响。"
        "规则从空表开始，只学一次。训练游戏按真实 reset 配对，四组按同一顺序、同一开局、贪心解码各尝试一次，最多 20 个环境步。"
        "每次成功均来自环境 won。测试不更新规则或索引。[方法、源码及适配](../reproduction_notes.md) · [配置](resolved_config.yaml)",
        "上游代码固定为 `e41ec9a`。本地用 90 条封存轨迹替代上游采集，使用固定历史池替代交叉验证。"
        "官方提示、规则解析更新与 ReAct 单步均直接取自该版本。采用可通过本机语法独立复核的放置命令映射，"
        "并取消旧 GPT 的固定长度筛选。四组使用相同的 40,960 token 后端窗口。"
        "[官方源码](https://github.com/LeapLabTHU/ExpeL/tree/e41ec9a24823e7b560c561ab191441b56d9bcefc) · [放置命令复核](grammar_smoke.json)",
        "## 历史数据与经验提炼",
        f"90 条轨迹来自 30 个官方训练游戏，{data['successes']} 胜、{data['failures']} 败。"
        "9 个游戏有成败两种结局，5 个全胜，16 个全败。各轨迹的步骤、token、回执来源和缺失字段均列入经验池。"
        "[逐轨迹统计](dataset_summary.json) · [完整经验池](experience_pool.jsonl)",
        table(
            ["ALF1 题型", "游戏", "轨迹", "成功轨迹"],
            [
                [
                    name,
                    *[
                        data["by_task_type"][k][m]
                        for m in ("games", "trajectories", "successes")
                    ],
                ]
                for k, name in FAMILIES.items()
            ],
        ),
        f"18 次同题比较后，14 份各题首胜按官方函数分为 7+7 两组。共有 {e['distinct_sources_in_extraction']} 条不同轨迹实际进入提炼，"
        f"27 条成功轨迹全部进入候选池，最终 {e['distinct_alf1_sources_selected']} 条不同 ALF1 轨迹至少被一个测试游戏召回。"
        f"20 次提炼消费输入 {s['learning']['input_tokens']:,}、输出 {s['learning']['output_tokens']:,} token，"
        f"模型调用共 {s['learning']['seconds']:.1f} 秒。"
        "[学习计划](learning_plan.json) · [完整提示、回复及逐次规则演化](learning_trace.jsonl)",
        table(
            ["终态编号", "重要性计数", "模型生成且被上游更新器保留的原文"],
            [[i, n, "`" + text + "`"] for i, (text, n) in enumerate(rules, 1)],
        ),
        "## 新任务与四组结果",
        f"筛选前有 134 个可执行的 valid_unseen 游戏。冻结后计划 {g0['scheduled']} 个，覆盖六类。"
        f"四组共执行 {sum(v['executed'] for v in groups.values())} 个游戏尝试，未完成基础设施异常共 {sum(v['exceptions'] for v in groups.values())} 个。"
        "所有均值按游戏计算。输入与输出 token 为同题全部生成调用之和。通常从 reset 计时至终局，包含推理、环境和逐步写盘。"
        "若后端因窗口耗尽结束，则用第一份原请求到容量回执的实际时间，另在轨迹中标明计时起点。"
        "[完整测试清单](test_manifest.json) · [计数、分母与时长](metrics_summary.json)",
        table(
            [
                "组",
                "计划/执行",
                "胜",
                "败",
                "成功率",
                "平均步数",
                "平均输入 token",
                "平均输出 token",
                "总调用",
                "总耗时 s",
            ],
            [
                [
                    a + " " + ARM_NAMES[a],
                    f"{m['scheduled']}/{m['executed']}",
                    m["successes"],
                    m["failures"],
                    f"{100 * m['success_rate']:.2f}%",
                    f"{m['all_executed']['mean_env_steps']:.2f}",
                    f"{m['all_executed']['mean_input_tokens']:.1f}",
                    f"{m['all_executed']['mean_output_tokens']:.1f}",
                    m["all_executed"]["sum_calls"],
                    f"{m['all_executed']['sum_seconds']:.1f}",
                ]
                for a, m in groups.items()
            ],
        ),
        "### 仅成功游戏的成本",
        table(
            [
                "组",
                "成功数",
                "平均步数",
                "平均调用",
                "平均输入 token",
                "平均输出 token",
                "平均秒",
            ],
            [
                [
                    a,
                    m["n"],
                    *[
                        f"{m[k]:.2f}" if m[k] is not None else "—"
                        for k in (
                            "mean_env_steps",
                            "mean_calls",
                            "mean_input_tokens",
                            "mean_output_tokens",
                            "mean_seconds",
                        )
                    ],
                ]
                for a, group in groups.items()
                for m in [group["successful"]]
            ],
        ),
        "### 分题型成绩",
        table(
            ["任务类型", *ARMS],
            [
                [
                    family,
                    *[
                        rate(int(r["successes"]), int(r["scheduled"]))
                        for a in ARMS
                        for r in type_rows
                        if r["arm"] == a and r["task_type"] == k
                    ],
                ]
                for k, family in FAMILIES.items()
            ],
        ),
        "分题型的全部游戏与仅成功游戏的成本可从表格独立核算。[分类指标](metrics_by_task_type.csv)",
        "## 逐题配对与消融",
        *(
            [
                "![六项同题成功率差的配对区间](paired_contrasts.png)\n\n点为同题成功率差，横线为 95% 配对 bootstrap 区间。虚线表示两种设置的成功率相同。"
            ]
            if (OUT / "paired_contrasts.png").exists()
            else []
        ),
        table(
            ["比较", "差值 pp", "95% 配对 bootstrap 区间 pp"],
            [
                [
                    CONTRAST_NAMES[k],
                    f"{v['pp']:+.2f}",
                    f"[{v['paired_bootstrap_95_pp'][0]:+.2f}, {v['paired_bootstrap_95_pp'][1]:+.2f}]",
                ]
                for k, v in s["contrasts"].items()
            ],
        ),
        f"bootstrap 使用 {s['bootstrap']['replicates']:,} 次同题重采样。E0/E3 的双侧精确 McNemar p = {s['mcnemar_exact_two_sided']['p']:.4g}。"
        "表内区间均按独立游戏抽样，同一测试游戏的四个结果始终作为一行。[逐题四臂结果](task_comparison.csv)",
        table(
            ["配对结果", "数量", "对应游戏 ID"],
            [[CELL_NAMES[k], len(v), ", ".join(v) or "—"] for k, v in paired.items()],
        ),
        "## 检索与资源",
        f"本地 MPNet 为 {len(queries)} 个查询累计编码 {s['retrieval']['embedding_query_tokens']:,} 个输入 token，查询与筛选用时 "
        f"{s['retrieval']['seconds']:.2f} 秒。{len(e['queries_with_alf1'])} 题召回至少一条 ALF1 成功轨迹，其他仅召回官方基础示例。"
        f"取消官方 953 token 长度筛选实际改变 {s['retrieval']['length_filter_changed']} 个查询的示例选择。"
        f"四组推理提示按旧 GPT 编码超过 15,800 的调用共 {sum(v['over_official_15800'] for v in s['inference_token_audit'].values())} 次。"
        "[完整候选、距离与原阈值对照](retrieval_trace.jsonl) · [冻结索引目录](index/)",
        f"在四组主实验结束后，对示例发生变化的 {filter_check['reruns']} 题恢复官方长度筛选，按 E3 配置重新执行。"
        f"其余 {filter_check['reused']} 题的有序示例逐字相同，沿用主实验原始记录。恢复筛选后完整方法完成 "
        f"{rate(filter_check['filtered_wins'], filter_check['n'])}，相对本轮主设置有 {len(filter_check['gains'])} 题转为成功、{len(filter_check['losses'])} 题转为失败。"
        "[逐题筛选设置对照](diagnostics/original_filter_comparison.json) · [实际复跑](diagnostics/original_filter_episodes.jsonl)",
        f"将提炼及执行的原始请求按相同的 Qwen 聊天模板重新分词，共核对 {sum(v['calls'] for v in recount['groups'].values()):,} 份调用回执。"
        f"完整输入长度与后端回执不符的有 {sum(len(v['mismatches']) for v in recount['groups'].values()):,} 份。"
        f"后端另列 reasoning token 数的执行回执有 {sum(v['responses_with_reported_reasoning_tokens'] for v in s['inference_token_audit'].values()):,} 份。ReAct 的显式 `think` 文本计入普通输出，单列推理 token 的缺失值在统计文件中保留为 null。"
        "下表给出各组后端报告的生成吞吐分位数。各组先后运行，总耗时受当时 GPU 负载影响。"
        "[独立 token 复算](diagnostics/token_recount.json)"
        + (
            " · [共享 GPU 实测](diagnostics/runtime_observation.json)"
            if (OUT / "diagnostics/runtime_observation.json").exists()
            else ""
        ),
        table(
            [
                "组",
                "请求耗时合计 s",
                "后端处理提示 s",
                "后端生成 s",
                "生成速度 P10 / P50 / P90（token/s）",
            ],
            [
                [
                    a,
                    f"{c['model_http_seconds']:.1f}",
                    f"{c['llama_prefill_seconds']:.1f}",
                    f"{c['llama_decode_seconds']:.1f}",
                    " / ".join(
                        f"{v:.1f}" for v in c["decode_tokens_per_second_p10_p50_p90"]
                    ),
                ]
                for a, group in groups.items()
                for c in [group["recorded_cost"]]
            ],
        ),
        "## 解释边界与交接",
        f"结果限于当前模型、量化、单次解码及 ALF1 的 30 个来源游戏。E1/E2 可估计在本测试集加入某类上下文后的成绩差异，"
        "单条经验的因果效应仍需逐规则干预。按题型划分后样本较少，同一测试分布的布局也可能相关。"
        f"只改变跨成功轨迹顺序的诊断得到 {len(diag['alternate_rules'])} 条规则，与主实验逐字相同的有 {diag['exact_text_overlap']} 条；"
        "该替代规则表仅用于提炼稳定性复核。"
        "[缺陷调查与案例](EXPEL_0_FAILURE_INVESTIGATION.md) · [独立诊断](diagnostics/summary.json) · [复现命令](../run_commands.md)",
    ]
    review = OUT / "reviewed_issues.json"
    notes = read(review) if review.exists() else {}
    if notes and (
        notes["outcome_patterns"] != s["outcome_patterns_E0_E1_E2_E3"]
        or notes["evaluation_sha256"]
        != {a: filehash(OUT / f"eval_{name}.jsonl") for a, name in ARMS.items()}
    ):
        raise ValueError("Notes refer to a different set of scored episodes")
    main.extend(notes.get("main_sections", []))
    md(OUT / "EXPEL_0_REPORT.md", main)
    investigate(s, e, diag, notes)


def investigate(s, e, diag, notes):
    stages = e["learning_stages"]
    parts = [
        "# ExpeL-0 真实缺陷调查",
        "以下证据来自已完成的四组主实验。每题的动作、模型原始输入输出、环境成败及终止原因可按相同题号复查。"
        "[逐题四组结果](task_comparison.csv) · [逐题对照证据](investigation_evidence.json)",
        *notes.get("lead", []),
        "## 提炼过程与规则",
        table(
            [
                "阶段",
                "调用",
                "上游识别操作",
                "parser 未识别行",
                "更新器拒绝项",
                "更新前后完全相同的调用",
            ],
            [
                [
                    k,
                    m["calls"],
                    ", ".join(f"{op} {n}" for op, n in sorted(m["parsed"].items())),
                    m["rejected"].get("parser", 0),
                    m["rejected"].get("updater", 0),
                    ", ".join(m["state_unchanged"]) or "—",
                ]
                for k, m in stages.items()
            ],
        ),
        table(
            ["规则", "重要性计数", "首次出现", "最后一次变更", "原文"],
            [
                [
                    r["number"],
                    r["votes"],
                    r["history"][0]["call_id"],
                    r["history"][-1]["call_id"],
                    "`" + r["text"] + "`",
                ]
                for r in e["rule_history"]
            ],
        ),
        "## 执行端实测",
        table(
            ["观察", "E0", "E1", "E2", "E3"],
            [
                [label, *[len(e["actor"][a]["task_ids"].get(k, [])) for a in ARMS]]
                for k, label in [
                    ("environment_won", "环境确认获胜"),
                    ("repeated_action", "连续相同动作终止"),
                    ("max_steps", "20 步用尽"),
                    ("native_context_exhausted", "本机真实上下文耗尽"),
                    (
                        "terminated_on_repeated_rejection",
                        "终止于重复动作且末次环境拒绝",
                    ),
                    ("at_least_one_NA", "至少一次连续思考后派发 N/A"),
                ]
            ],
        ),
        "“环境拒绝”按原始环境反馈 Nothing happens. 计数。具体在哪一步失去有效进展，需要与同题其他组的动作和回包一起查看。"
        "[E0 完整轨迹](eval_no_learning.jsonl) · [E1 完整轨迹](eval_retrieve_only.jsonl) · [E2 完整轨迹](eval_insights_only.jsonl) · [E3 完整轨迹](eval_full_expel.jsonl)",
        "## 同题独立复核",
        table(
            [
                "选择依据",
                "游戏",
                "组",
                "原始胜",
                "复核胜",
                "动作序列相同",
                "解析消息相同",
            ],
            [
                [
                    CELL_NAMES[r["selection"]],
                    r["task_id"],
                    r["arm"],
                    int(r["original_win"]),
                    int(r["repeated_win"]),
                    r["same_actions"],
                    r["same_parsed_messages"],
                ]
                for r in diag["repeats"]
            ],
        ),
        "复核从冻结开局重新运行模型并派发动作，使用相同贪心参数。另一个提炼种子只重排最后两个成功组，复用同一末次成败比较状态。"
        "[复核结论](diagnostics/summary.json) · [复核执行日志](diagnostics/episode_repeats.jsonl) · [换序提炼](diagnostics/learning_seed_43.jsonl)",
    ]
    parts.extend(notes.get("sections", []))
    for issue in notes.get("issues", []):
        parts.append(f"## {issue['id']} · {issue['title']}")
        parts.append(table(["调查项", "实测记录"], issue["fields"].items()))
    parts.extend(notes.get("handoff", []))
    parts.append("## 四种配对结局的完整动作对照")
    for key, ids in s["paired_task_ids"].items():
        if not ids:
            continue
        tid = ids[0]
        c = e["cases"][tid]
        parts.extend(
            [
                f"### {CELL_NAMES[key]}代表游戏 {tid}",
                f"E0 与 E3 的共同派发前缀为 {c['common_action_prefix_E0_E3']} 步。E3 收到的示例为 "
                + ", ".join(c["arms"]["E3"]["selected_ids"])
                + "。",
                table(
                    ["组", "胜负", "终止", "实际命令序列"],
                    [
                        [
                            a,
                            "胜" if r["success"] else "败",
                            r["ending"],
                            " → ".join(r["commands"]),
                        ]
                        for a, r in c["arms"].items()
                    ],
                ),
            ]
        )
    md(OUT / "EXPEL_0_FAILURE_INVESTIGATION.md", parts)
