"""Chinese reports generated from measured, auditable outcomes."""

from collections import Counter

from common2 import COHORTS, OUT, lines, write


def table(headers, rows):
    def line(v):
        return "| " + " | ".join(str(x) for x in v) + " |"

    return "\n".join(
        [line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)]
    )


def fmt(x, digits=3):
    return "不可估计" if x is None else f"{x:.{digits}f}"


def ci(values, digits=2):
    return (
        "不可估计"
        if values is None
        else f"[{values[0]:.{digits}f}, {values[1]:.{digits}f}]"
    )


def label_counts(r):
    return f"{r['positive']} / {r['negative']} / {r['both_win']} / {r['both_fail']}"


def estimate_text(estimate):
    if estimate["mean"] is None:
        return "不可估计"
    return fmt(estimate["mean"]) + " " + ci(estimate["target_95"], 3)


def label_distribution(counts):
    return "、".join(f"{label} {n}" for label, n in counts.items())


def ids(values):
    return "、".join(values) if values else "无"


def pairs_table(paired, names):
    rows = []
    for name, label in names:
        for c in COHORTS:
            p = paired[c][name]
            count = p["counts"]
            rows.append(
                [
                    label,
                    c,
                    p["n"],
                    f"{p['new_wins']} / {p['reference_wins']}",
                    f"{count['gain']} / {count['loss']}",
                    fmt(p["pp"], 2),
                    ci(p["paired_game_95_pp"]),
                    ci(p["paired_cluster_95_pp"]),
                    f"{p['exact_mcnemar_two_sided']:.4g}",
                ]
            )
    return table(
        [
            "比较",
            "组",
            "题",
            "干预胜 / 对照胜",
            "转胜 / 转败",
            "差值 pp",
            "游戏 95% CI",
            "可见文本簇 95% CI",
            "精确 p",
        ],
        rows,
    )


def render(plan, a, targets, position_table, interactions):
    catalog = lines(OUT / "experience_target_catalog.jsonl")
    co = a["cohorts"]
    p = a["direct_paired"]
    ann = a["annotations"]
    profile = a["pooled_trajectory_profile"]
    opposite = [
        h for h, v in profile.items() if v["opposite_signs_on_different_targets"]
    ]
    neg = [h for h in opposite if profile[h]["net"] < 0]
    maj = [
        h
        for h, v in profile.items()
        if v["majority_of_all_eligible_targets_positive_mean"]
    ]
    hcounts = [plan["phase_a"][c]["history_counts"] for c in COHORTS]
    swapped = Counter(
        b["target_cohort"]
        for b in plan["phase_b"]
        if "matched_SS" in b
        and b["matched_SS"] != b["SS"]
        and not plan["executions"][b["matched_SS"]]["existing"]
    )
    pooledwins = [
        [
            sum(r["arms"][k]["success"] for r in catalog if r["target_cohort"] == c)
            for k in ("E0", "E2-P0", "E2-P1", "E3-P0", "E3-P1")
        ]
        for c in COHORTS
    ]
    cost = a["execution_costs"]
    actual = sum(v["episodes"] for v in cost.values())
    matched = {c: p[c]["history_used_matched"] for c in COHORTS}
    hnet = {c: v["new_wins"] - v["reference_wins"] for c, v in matched.items()}

    def selective_result(c):
        v = co[c]["helpful_vs_abstention"]["valid_labels"]["all"]
        if v["mean"] is None:
            return "不可估计"
        return f"{100 * v['mean']:+.2f} pp（95% CI {ci([100 * x for x in v['target_95']])}）"

    slot_total = [
        r
        for r in position_table
        if r["scope"] == "matrix" and r["example_position"] is None
    ]
    r = [
        "# ExpeL-2 · 成功轨迹在新任务中的实际迁移效果",
        f"固定 17 条 P1 规则、示例位置及同伴后，实际召回历史在 valid_unseen 的 {matched['U']['n']} 题中净变化 {hnet['U']:+d} 题，在 valid_seen 的 {matched['V']['n']} 题中净变化 {hnet['V']:+d} 题。后一组的静态顺序分量为 {a['additive_decomposition']['V']['order_component_all']:+d} 题，计入顺序后原召回总体为 {a['additive_decomposition']['V']['retrieval_vs_native']:+d} 题。在完整单位置矩阵中，{len(opposite)}/27 条成功轨迹都在不同目标游戏上出现过转胜和转败。",
        pairs_table(
            p,
            [
                ("retrieval_vs_native", "原召回 − 原静态"),
                ("history_used_matched", "实际使用历史 − 匹配静态"),
                ("order_component_all", "静态顺序分量"),
            ],
        ),
        "匹配静态比较覆盖全部 205 道实际使用历史的题。顺序分量使用全部 262 题，对顺序相同的游戏记零。区间来自种子 42 的 10,000 次配对重采样，p 为双侧精确 McNemar。两个集合均已参与研究决策。",
        "## 样本、执行与数据来源",
        table(
            [
                "诊断集",
                "任务",
                "零 / 一 / 两条历史",
                "有候选的任务",
                "源轨迹 × 目标",
                "位置干预",
                "E0",
                "E2-P0",
                "E2-P1",
                "E3-P0",
                "E3-P1",
            ],
            [
                [
                    c + " · " + COHORTS[c],
                    len([x for x in targets if x["target_cohort"] == c]),
                    " / ".join(map(str, hcounts[n])),
                    co[c]["eligible_targets"],
                    co[c]["cells"] // 2,
                    co[c]["cells"],
                    *pooledwins[n],
                ]
                for n, c in enumerate(COHORTS)
            ],
        ),
        f"候选来自 90 条真实 ALF1 轨迹中的 27 次成功、14 个来源游戏。{sum(v['no_candidate_targets'] for v in co.values())} 个目标在原有同类过滤下没有历史候选，完整保留其基线和顺序诊断。{actual} 个不同的目标执行条件有回执，其中 {cost['new']['episodes']} 个本轮实跑，{cost['published']['episodes']} 个复用已发布执行。相同内容的来源尝试分别有矩阵行。共享执行同时要求同一游戏身份、reset、设置、两个示例的有序内容及完整首轮请求都相同。[冻结清单](intervention_manifest.json) · [逐题基线](experience_target_catalog.jsonl) · [执行回执索引](intervention_episodes.jsonl)",
        "执行使用同一 Qwen3-8B-Q4_K_M、原 40,960 上下文、贪心解码、原 ReAct 解析器与 20 环境步上限。保留静态示例、MPNet / FAISS 的平方 L2 距离和正式召回过滤。矩阵扩展到每个同类来源的所有成功尝试。统计展示的成本含每次完整模型响应的 token，用时沿用真实执行记录。[冻结配置](../resolved_config.yaml) · [运行与重现](../run_commands.md)",
        "## 召回差异的逐题分解",
        f"本轮新增执行发出了 {cost['new']['requests_attempted']:,} 次模型请求。其中 {cost['new']['terminations'].get('native_context_exhausted', 0)} 个游戏条件在原生窗口耗尽时终止，其已执行动作及后端终止回执一同计入结果。",
        pairs_table(
            p,
            [
                ("single_history", "单历史，固定同伴及位置"),
                ("single_static_order", "单历史题的静态对照顺序"),
                ("double_joint", "双历史 HH − SS"),
                ("static_only_reversed", "仅静态且反序"),
            ],
        ),
        f"单历史题先在原位置用缺少的另一条静态示例替换历史，再与原静态顺序对照。U、V 为此分别实跑了 {swapped['U']}、{swapped['V']} 道反序静态对照。双历史题固定原静态顺序，另测 HS、SH 和 HH。仅静态题的两组差值全部归入静态顺序分量。逐题相加满足“原召回差值 = 静态顺序分量 + 匹配后的历史分量”。同一题上的两个分量可以相互抵消，转胜和转败的边际数量不能直接相加。[干预逐题对照](intervention_comparison.csv) · [双历史四格结果](two_history_interactions.csv)",
        table(
            [
                "组",
                "静态顺序",
                "单历史替换",
                "双历史题 H1 − S1（伴 S2）",
                "双历史题 H2 − S2（伴 S1）",
                "双历史交互",
                "合计净胜题数",
            ],
            [
                [
                    c,
                    *[
                        f"{v[k]:+d}"
                        for k in (
                            "order_component_all",
                            "single_history",
                            "H1_with_static",
                            "H2_with_static",
                            "interaction",
                            "retrieval_vs_native",
                        )
                    ],
                ]
                for c, v in a["additive_decomposition"].items()
            ],
        ),
        "双历史的两项单效应都以同题原 SS 为参照。它们与交互项之和恰好等于 HH − SS，表中全体目标的各列也按这一恒等式相加。",
        "## 完整单轨迹矩阵",
        table(
            [
                "诊断集",
                "单位置替换数",
                "正 / 负 / 双胜 / 双败",
                "净变化",
                "平均环境步变化",
                "平均输入 token 变化",
                "平均输出 token 变化",
            ],
            [
                [
                    v["target_cohort"],
                    v["uses"],
                    label_counts(v),
                    v["net"],
                    fmt(v["mean_step_delta"], 2),
                    fmt(v["mean_input_token_delta"], 1),
                    fmt(v["mean_output_token_delta"], 1),
                ]
                for v in slot_total
            ],
        ),
        "![两组诊断任务的全部经验位置干预](transfer_matrix.png)",
        "横轴为原顺序的目标游戏，纵轴为成功尝试。绿格代表静态对照失败而替换成功，红格代表静态对照成功而替换失败。灰蓝色区分双胜、双败，浅灰表示原过滤下没有候选资格。两行分别为两个位置。表中的总次数是可追溯的替换次数，统计推断以游戏为单位。[来源 × 目标宽表](transfer_matrix_by_source.csv) · [逐单元数据](transfer_matrix.csv) · [按来源](transfer_by_source.csv) · [按目标](transfer_by_target.csv) · [按位置与同伴](transfer_by_position.csv)",
        f"两个集合分别有 {co['U']['target_heterogeneity']} 和 {co['V']['target_heterogeneity']} 个目标在固定位置、固定静态同伴时，随候选变化出现过成功和失败。同一目标共用一个二元静态对照，因此它在固定对照下只可能出现 0 与 +1，或 0 与 −1。存在其他候选能完成而原召回失败的目标分别为 {len(co['U']['diagnostic_oracle_improvements'])} 和 {len(co['V']['diagnostic_oracle_improvements'])} 个。这是看到全部实测结果后的诊断。",
        "## 哪些信息区分得出候选的实际效果",
        "对每个目标、每个位置分别比较候选，分数与胜负均有变化才计算带并列秩的 Spearman 相关。每题先平均可计算位置，再对目标等权。下表括号内为主要配对单位的游戏 bootstrap 区间。适用性只比较明确的帮助和误导判断，不确定与格式异常计入弃判。无可比较变化时保留“不可估计”。",
        table(
            ["先验信号", "U 目标数", "U ρ [95% CI]", "V 目标数", "V ρ [95% CI]"],
            [
                [
                    lab,
                    *sum(
                        (
                            [
                                co[c]["within_target"][k]["spearman"]["targets"],
                                estimate_text(co[c]["within_target"][k]["spearman"]),
                            ]
                            for c in COHORTS
                        ),
                        [],
                    ),
                ]
                for k, lab in (
                    ("similarity", "相似度（负距离）"),
                    ("length_tokens", "源轨迹 token 数"),
                    ("source_steps", "源环境步数"),
                    ("repeat_actions", "重复动作次数"),
                    ("no_effect_feedback", "无效果回执次数"),
                    ("source_successes", "该来源成功次数"),
                    ("coverage", "盲评过程展示"),
                    ("compatibility", "盲评适用性"),
                    ("conditions_supported", "盲评称已支持的条件数"),
                    ("conditions_contradicted", "盲评称有矛盾的条件数"),
                    ("conditions_unknown", "盲评称未知的条件数"),
                )
            ],
        ),
        "原始排名包含静态示例。此处的历史第一名按来源文档的原始距离计算，并列尝试全部保留。下表把容易出现的“并列最好”和有候选胜负差异时真正能区分的情况分开。",
        table(
            [
                "组",
                "目标×位置",
                "第一名中含并列最优",
                "候选胜负有别",
                "其中第一名含胜者",
                "较低名胜且所有第一名败",
                "最高组 − 较低组平均成功差 [95% CI]",
            ],
            [
                [
                    c,
                    v["ranking"]["counts"]["target_slots"],
                    v["ranking"]["counts"]["top_contains_an_outcome_max"],
                    v["ranking"]["counts"].get("outcome_variable_slots", 0),
                    v["ranking"]["counts"].get("top_contains_max_in_variable_slots", 0),
                    v["ranking"]["counts"].get("lower_win_top_all_fail", 0),
                    fmt(v["ranking"]["top_minus_lower_mean_success"]["mean"])
                    + " "
                    + ci(v["ranking"]["top_minus_lower_mean_success"]["target_95"], 3),
                ]
                for c, v in co.items()
            ],
        ),
        f"盲评覆盖 27 条来源和 1,167 个来源—目标组合。完整可见请求相同的记录共享同一原始回执，共 {ann['source']['unique']} 次来源判断和 {ann['compatibility']['unique']} 次适用性判断。来源覆盖标签为 {label_distribution(ann['source']['labels'])}，适用性标签为 {label_distribution(ann['compatibility']['labels'])}。每个判断的原文、确切引文核对、解析状态、原始请求和回复均已归档；执行器没有接收这些标注。[来源盲评](source_experience_analysis.jsonl) · [适用性盲评](target_compatibility_analysis.jsonl)",
        "按冻结清单的原顺序，下面列出每种条件状态第一次出现时的原文。引文列为逐字匹配数 / 模型给出的引文数，0 / 0 表示模型没有给出该侧的引文。完整原文和字段出处可在盲评与统计记录中反查。",
        table(
            ["模型给出的状态", "来源 → 目标", "模型写下的条件", "源引文", "目标引文"],
            [
                [
                    k,
                    v["source_trajectory_id"] + " → " + v["target_task_id"],
                    v["raw_condition"]["condition"],
                    f"{v['source_exact']} / {len(v['raw_condition']['source_evidence'])}",
                    f"{v['target_exact']} / {len(v['raw_condition']['target_evidence'])}",
                ]
                for k, v in ann["compatibility"]["first_condition_by_status"].items()
            ],
        ),
        "另在同一目标、同一位置同时有“帮助”和有效“不确定”判断时，分别求两组候选的平均实测收益，再按目标等权。这衡量模型选择明确表态的候选是否更有效；不确定仍表示弃判。表内差值使用百分点。",
        table(
            [
                "组",
                "可配对目标",
                "帮助组减弃判组 pp",
                "游戏 95% CI",
                "可见文本簇 95% CI",
            ],
            [
                [
                    c,
                    s["targets"],
                    fmt(100 * s["mean"], 2) if s["mean"] is not None else "不可估计",
                    ci([100 * x for x in s["target_95"]])
                    if s["target_95"]
                    else "不可估计",
                    ci([100 * x for x in s["visible_cluster_95"]])
                    if s["visible_cluster_95"]
                    else "不可估计",
                ]
                for c in COHORTS
                for s in [co[c]["helpful_vs_abstention"]["valid_labels"]["all"]]
            ],
        ),
        "原始分组率另按静态基线胜负分层。完整统计提供目标等权、可见文本簇重采样、来源游戏等权、去重可见文本、每来源等权和每来源原最短尝试的敏感性结果，以及固定单条来源时两个位置与静态对照的配对区间和精确检验。同时改变历史位置和静态同伴的对比，只能解释二者共同改变的结果。[预测信号与配对统计](predictive_signal_analysis.json)",
        "## 对十个研究问题的回答",
    ]

    def net(p):
        return p["counts"]["gain"] - p["counts"]["loss"]

    def estimate_for(k, c):
        return estimate_text(co[c]["within_target"][k]["spearman"])

    def across_cohorts(feature):
        intervals = [
            co[c]["within_target"][feature]["spearman"]["target_95"] for c in COHORTS
        ]
        if any(interval is None for interval in intervals):
            return "至少一个集合缺少可估计的目标内对比。"
        if all(interval[0] > 0 for interval in intervals):
            return "两个集合的游戏区间均在零以上，观察到同方向的正关联。"
        if all(interval[1] < 0 for interval in intervals):
            return "两个集合的游戏区间均在零以下，观察到同方向的负关联。"
        return "这两个集合未共同确认稳定方向，完整逐题和来源敏感性结果可供复查。"

    sib = [co[c]["same_source"]["counts"].get("different_outcomes", 0) for c in COHORTS]
    same = [
        co[c]["same_source"]["counts"].get("distinct_visible_attempts", 0)
        for c in COHORTS
    ]
    variation = (
        "同一任务语义下不同轨迹的效果差异也值得单独验证。"
        if all(sib)
        else "同源差异的支持范围见逐来源分母。"
    )
    lower = [
        co[c]["ranking"]["counts"].get("lower_win_top_all_fail", 0) for c in COHORTS
    ]
    r.extend(
        [
            f"1. **实际召回的历史替换。** 固定匹配静态对照，U、V 分别有 {p['U']['history_used_matched']['counts']['loss']} 和 {p['V']['history_used_matched']['counts']['loss']} 题转败，也分别有 {p['U']['history_used_matched']['counts']['gain']} 和 {p['V']['history_used_matched']['counts']['gain']} 题转胜。",
            f"2. **原差值可以逐题分解。** U 的 −22 题由静态顺序 {net(p['U']['order_component_all']):+d}、匹配历史 {net(p['U']['history_component_all']):+d} 构成；V 的 −7 题由 {net(p['V']['order_component_all']):+d}、{net(p['V']['history_component_all']):+d} 构成。双历史交互非零分别有 {sum(x['interaction'] != 0 and x['target_cohort'] == 'U' for x in interactions)}/15 和 {sum(x['interaction'] != 0 and x['target_cohort'] == 'V' for x in interactions)}/17 题。",
            f"3. **同一成功轨迹的跨目标表现。** {len(opposite)}/27 条在不同目标上出现相反方向，{len(neg)} 条总体净负同时至少帮助过一题。按两个位置的平均增益统计，超过半数适格目标受益的来源有 {len(maj)} 条。",
            f"4. **相似度与实际收益。** 以较近为高分，U、V 的目标内 ρ 分别为 {estimate_for('similarity', 'U')}、{estimate_for('similarity', 'V')}。{across_cohorts('similarity')} 较低排名候选获胜而所有第一名失败的目标×位置分别有 {lower[0]}、{lower[1]} 个。",
            f"5. **同源、同 embedding 的不同过程。** 对有多种可见轨迹文本的同来源，在 {same[0]}、{same[1]} 个目标×位置×来源条件中分别有 {sib[0]}、{sib[1]} 个出现胜负差异。逐字相同的尝试获得相同执行回执。",
            f"6. **过程展示程度与收益。** {ann['source']['logical']} 条轨迹的盲评覆盖标签为 {label_distribution(ann['source']['labels'])}。U、V 能用覆盖标签做目标内对比的游戏数分别为 {co['U']['within_target']['coverage']['spearman']['targets']}、{co['V']['within_target']['coverage']['spearman']['targets']}。本轮标签无法检验过程展示充分性的作用。B13-r1 的可见轨迹提供了具体的漏判案例。",
            f"7. **模型能提出适用条件，条件的真实性仍需证据。** 适用性盲评的条件状态计数为 {label_distribution(ann['compatibility']['condition_status_logical_counts'])}。{ann['compatibility']['exact_quotes']}/{ann['compatibility']['evidence_quotes']} 段独立请求的引文可在可见输入中逐字找到。逐字匹配检验引文出处，不能证明推断正确。",
            f"8. **适用性判断能否预测收益。** 模型给出“误导”的次数为 {ann['compatibility']['labels'].get('misleading', 0)}，明确的正负判断缺少可比较的样本。同题同位置内，“帮助”组相对有效弃判组的平均胜率差为 U {selective_result('U')}、V {selective_result('V')}。这次盲评没有可靠地区分受益与受损候选。",
            f"9. **后续研究依据。** B13-r1 的可见原文与盲评分歧支持调查逐项目标证据能否被自动核对。{variation}两批任务合计观察到 {sum(sib)} 个同源同距离、不同成功尝试改变目标胜负的条件。后续正式方法需另行冻结，在新任务上评价。",
            f"10. **原假设受到的限制。** 两组分别有 {lower[0]}、{lower[1]} 个目标×位置由较低排名获胜、全部最高排名失败。另一项值得区分的结果是历史无效果反馈次数与收益的目标内 ρ，U 为 {estimate_for('no_effect_feedback', 'U')}，V 为 {estimate_for('no_effect_feedback', 'V')}。后一组的关联未在前一组复现，当前证据不足以把该计数用作通用筛选条件。",
            "每个结论所用的目标身份、来源与回执可从逐题表反查。已知案例的移除收益与损失在专项调查中逐题列出。[真实缺陷调查](EXPEL_2_FAILURE_INVESTIGATION.md)",
        ]
    )
    write(OUT / "EXPEL_2_REPORT.md", ("\n\n".join(r) + "\n").encode())
    failure_report(a, interactions)


def failure_report(a, interactions):
    case = a["b13"]
    paired = a["direct_paired"]
    co = a["cohorts"]
    judged = case["source_judgment"]
    goals = (judged["parsed"] or {}).get("goals", [])
    goal_records = [
        (
            g["goal"],
            g["status"],
            " / ".join(q.replace("\n", " ↵ ").replace("|", "¦") for q in g["evidence"]),
        )
        for g in goals
    ]
    f = [
        "# ExpeL-2 · 成功经验迁移的缺陷调查",
        "## B13-r1 的成功标签与过程证据",
        "B13-r1 的第 15 个环境动作产生成功回执。源任务要求清洗杯子并放入咖啡机；可见轨迹展示了清洗，随后环境终止。早期对训练游戏初始事实的复核解释了放置条件如何已经满足。本轮只在事后解释这个案例时读取该事实。[原始 ALF1 轨迹](../../expel_0/outputs/experience_pool.jsonl) · [训练游戏复核](../../expel_0/outputs/diagnostics/historical_clean_replay.json)",
        f"冻结模型的盲评给出覆盖标签 **{judged['label']}**。它把清洗和放置合写为一个已展示目标，所引轨迹片段只覆盖清洗。它在 nonportable 字段复述整项目标，没有指出放置过程缺失。这是一条可核实的盲评错误；其余正式候选仍按同一计划完整执行。[完整模型原话与请求](source_experience_analysis.jsonl)",
        table(["来源盲评的目标原文", "模型状态", "模型引用的可见片段"], goal_records),
        "## 原召回位置与静态同伴",
        f"正式召回在 U 的 31 题和 V 的 27 题选中 B13-r1。保留原位置和同伴，把它换回匹配的静态示例后，U 有 {case['cohorts']['U']['actual']['negative']} 题恢复成功、{case['cohorts']['U']['actual']['positive']} 题失去成功，V 对应为 {case['cohorts']['V']['actual']['negative']} 题和 {case['cohorts']['V']['actual']['positive']} 题。表中“添加”按相反方向计数。统一位置 1 和位置 2 的替换都与各题原 SS 对照。",
        pairs_table(
            case["paired"],
            [
                ("actual_B13_added", "原召回位置添加"),
                ("position_1_vs_SS", "位置 1 − SS"),
                ("position_2_vs_SS", "位置 2 − SS"),
            ],
        ),
        table(
            ["组", "上下文", "匹配题数", "移除后恢复成功", "移除后失去成功"],
            [
                [
                    c,
                    lab,
                    d["uses"],
                    ids(d["removal_restores"]),
                    ids(d["removal_loses_win"]),
                ]
                for c in COHORTS
                for k, lab in (
                    ("actual", "真实召回"),
                    ("slot1", "统一位置 1"),
                    ("slot2", "统一位置 2"),
                )
                for d in [case["cohorts"][c][k]]
            ],
        ),
        table(
            ["组", "上下文", "伴随示例", "正 / 负 / 双胜 / 双败"],
            [
                [c, k, h, label_counts(v)]
                for c in COHORTS
                for k, d in case["cohorts"][c].items()
                for h, v in d["by_companion"].items()
            ],
        ),
        "### 只看初始观察时的适用性预测",
        table(
            ["组", "上下文", "盲评标签", "正 / 负 / 双胜 / 双败"],
            [
                [c, k, h, label_counts(v)]
                for c in COHORTS
                for k, d in case["cohorts"][c].items()
                for h, v in d["by_blind_label"].items()
            ],
        ),
        "这三种上下文包含重叠的目标及部分相同请求。它们分别回答原召回条件下移除会怎样、以及统一位置替换会怎样。逐题对应的模型判断只使用源任务、完整可见源轨迹和目标初始观察。[判定原文](target_compatibility_analysis.jsonl) · [所有单元的动作与回执索引](intervention_episodes.jsonl)",
        "## 相同任务描述能否替代轨迹过程",
        "同一来源游戏的所有成功尝试共享同一个 MPNet 距离；其中部分尝试的动作和反馈逐字相同。下表只统计可见过程有多个版本的来源，计数单位为目标×位置×来源。",
        table(
            ["组", "来源", "有不同过程的条件数", "这些条件中胜负有别"],
            [
                [
                    c,
                    s,
                    v.get("distinct_visible_attempts", 0),
                    v.get("different_outcomes", 0),
                ]
                for c in COHORTS
                for s, v in co[c]["same_source"]["source_games"].items()
                if v.get("distinct_visible_attempts")
            ],
        ),
        "按清单顺序取每组首个已观察到的同源分歧，给出直接复查位置。完整枚举见统计 JSON 的 same_source.discordant。",
    ]
    for c in COHORTS:
        examples = co[c]["same_source"]["discordant"]
        if examples:
            v = examples[0]
            f.append(
                f"- {c} 的 {v['target_task_id']} 在位置 {v['position']} 收到来源 {v['source_game']} 的不同成功尝试。各尝试的环境胜负为 "
                + ", ".join(f"{h}={y}" for h, y in v["outcomes"].items())
                + "。"
            )
    f.extend(
        [
            "## 单条历史与两条历史的组合",
            pairs_table(
                paired,
                [
                    ("H1_with_static", "H1 搭配 S2"),
                    ("H1_with_history", "H1 搭配 H2"),
                    ("H2_with_static", "H2 搭配 S1"),
                    ("H2_with_history", "H2 搭配 H1"),
                ],
            ),
            table(
                [
                    "组",
                    "双历史目标",
                    "交互 −2",
                    "交互 −1",
                    "交互 0",
                    "交互 +1",
                    "交互 +2",
                ],
                [
                    [
                        c,
                        len([r for r in interactions if r["target_cohort"] == c]),
                        *[a["interaction"][c].get(str(i), 0) for i in range(-2, 3)],
                    ]
                    for c in COHORTS
                ],
            ),
            "交互等于 HH − HS − SH + SS。非零值说明替换某条历史的效果随另一位置上的同伴改变。二元结局会产生天花板与地板效应，这个差分本身不能识别内部推理机制。[四种执行组合逐题结果](two_history_interactions.csv)",
            "## 27 条历史各自表现如何",
            "下表对每条轨迹分别列出两组的正迁移、负迁移、双胜和双败次数，包含两个位置。相同可见文本的历史身份各自保留。各行的目标集合取决于原有同类资格；跨行比较总数时应结合分母。",
            table(
                [
                    "来源尝试",
                    "U 正 / 负 / 双胜 / 双败",
                    "U 净",
                    "V 正 / 负 / 双胜 / 双败",
                    "V 净",
                ],
                [
                    [
                        h,
                        *sum(
                            (
                                [label_counts(v), v["net"]]
                                for c in COHORTS
                                for v in [co[c]["by_trajectory"][h]]
                            ),
                            [],
                        ),
                    ]
                    for h in sorted(a["pooled_trajectory_profile"])
                ],
            ),
            "更细的伴随示例、位置和成本分组使用 transfer_by_source.csv 的 scope 与 level 列区分。相同执行只计算一次的资源账本见 predictive_signal_analysis.json 的 execution_costs；逻辑矩阵按设计保留每个候选尝试。[来源和同伴分组](transfer_by_source.csv) · [源游戏等权与原始排名](predictive_signal_analysis.json)",
            "## 证据边界与后续研究",
            "冻结来源分析把全部 27 次成功归入同一覆盖类别，因而无法用本轮标签估计覆盖充分性与收益的关联。B13-r1 是可见证据与模型标签不符的实例。模型能列出若干依赖，但其确切措辞、引文匹配及在同目标内能否区分候选需要分别核对。研究者的解释始终停留在报告中。",
            "实例层面的判断可直接追溯到同一目标、位置和同伴的成对回执。若研究后续机制，需用新任务检验。在这两个诊断集上事后取到的最佳候选只用于定位可研究的差异。",
        ]
    )
    write(OUT / "EXPEL_2_FAILURE_INVESTIGATION.md", ("\n\n".join(f) + "\n").encode())
