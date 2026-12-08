"""Render both research reports and case evidence from completed, hash-bound measurements."""

import csv
from analysis1 import views
from study import BASE_OUT, OUT, PRIMARY_CONTRASTS, filehash, lines, read, save, write

CO = {"diagnostic": "已知诊断集", "independent": "独立 valid_seen 集"}
TYPES = {
    "look_at_obj": "光照检查",
    "pick_and_place": "拿取放置",
    "pick_clean_then_place": "清洗放置",
    "pick_cool_then_place": "冷却放置",
    "pick_heat_then_place": "加热放置",
    "pick_two_obj": "双物放置",
}


def table(header, rows):
    def line(row):
        return (
            "| "
            + " | ".join(str(v).replace("|", "\\|").replace("\n", " ") for v in row)
            + " |"
        )

    return "\n".join(
        [line(header), line(["---"] * len(header)), *(line(r) for r in rows)]
    )


def write_md(name, paras):
    write(OUT / name, ("\n\n".join(paras) + "\n").encode())


def interval(v):
    return f"[{v[0]:+.2f}, {v[1]:+.2f}]"


def paired_row(title, c):
    return [
        title,
        c["new_wins"],
        c["reference_wins"],
        c["counts"]["gain"],
        c["counts"]["loss"],
        f"{c['pp']:+.2f}",
        interval(c["paired_game_95_pp"]),
        interval(c["paired_cluster_95_pp"]),
        f"{c['exact_mcnemar_two_sided']:.4g}",
    ]


def main_delta(c):
    return (
        f"{c['new_wins']}/{c['n']} 对 {c['reference_wins']}/{c['n']}，差 {c['pp']:+.2f} 个百分点"
        f"（95% 游戏配对区间 {interval(c['paired_game_95_pp'])}，p={c['exact_mcnemar_two_sided']:.4g}）"
    )


def question_answers(m, s, shadow):
    old, new = s["P0"], s["P1"]
    parsed = [str(len(r["parsed_operations"])) for r in shadow]
    results = [
        f"**1. 占位符如何污染后续学习？** 原提示使用占位符。L001 把字面标签写入三个正文，L002 及后续比较开始在操作头复制这些标签。单独固定 P0 的 L002 和 L018 前状态时，原格式各解析 0 项，换用 P1 格式后分别解析 {'、'.join(parsed)} 项。记录支持格式模仿和后续上下文污染共同参与。两个固定前缀无法估计各自独立贡献。",
        f"**2. 最小修复能否减少格式错误？** 同题比较的未识别提议从 {old['compare']['unparsed_proposals']} 降到 {new['compare']['unparsed_proposals']}。P1 的 {new['all']['parsed_operations']} 个可解析操作中有 {new['all']['updater_rejections']} 个被更新器拒绝，格式与实际写入需要分开衡量。",
        f"**3. 更多历史经验是否进入规则集合？** 产生实际变化的比较覆盖 {len(old['compare']['changed_mixed_games'])} → {len(new['compare']['changed_mixed_games'])} 个混合成败游戏、{len(old['compare']['contributing_trajectory_ids'])} → {len(new['compare']['contributing_trajectory_ids'])} 条不同输入轨迹。进一步只追溯最终保留下来的正文，直接由同题比较最后写入的条目从 {old['final']['retained_wordings_from_comparisons']} 增到 {new['final']['retained_wordings_from_comparisons']} 条，其训练游戏从 {len(old['final']['mixed_games_with_retained_wording'])} 增到 {len(new['final']['mixed_games_with_retained_wording'])} 个。仅改变票数的调用不计入这项正文指标。",
        f"**4. 最终经验发生了什么变化？** P0 与 P1 分别保留 {old['final']['count']} 和 {new['final']['count']} 条，逐字重合 {new['final']['exact_wording_overlap_other_learner']} 条。P1 多次写出持有、位置和搜索条件，另出现冷却条件的专门规则。最高票规则在重写之前已累计了不同正文的票数。{new['final']['all_uppercase_bodies']} 条 P1 正文为全大写。[最终原文](final_rules_p1.md) · [来源与投票过程](learning_metrics.json)",
    ]
    transfer = []
    negative = []
    for co, label in CO.items():
        group = m["cohorts"][co]

        def diff(a, b):
            return f"{group['contrasts'][a + ' minus ' + b]['pp']:+.2f}"

        transfer.append(
            f"{label}上，P1 相对 P0 的仅规则、完整方法分别变化 {diff('E2-P1', 'E2-P0')} 和 {diff('E3-P1', 'E3-P0')} 个百分点。相对 E0 分别为 {diff('E2-P1', 'E0')} 和 {diff('E3-P1', 'E0')} 个百分点。"
        )
        n = group["negative_transfer_relative_to_E0"]
        negative.append(
            f"{label}中仅规则组为 {n['E2']['p0']} → {n['E2']['p1']} 题，完整组为 {n['E3']['p0']} → {n['E3']['p1']} 题。"
        )
    results += [
        "**5. 新任务上是否取得收益？** " + "".join(transfer),
        "**6. 负迁移是否减少？** " + "".join(negative),
        "**7. 修复后还剩什么问题？** 更新器仍可能依据正文匹配改动另一个编号，规则改写后还会继承已有票数。执行端同样会在含有相关规则时重复动作或耗尽真实窗口。当前对照识别整张规则表改变后的结果，单条经验的适用条件仍待验证。",
    ]
    return results


def first_diff(a, b):
    ac = [s["dispatched"] for s in a["trajectory"]]
    bc = [s["dispatched"] for s in b["trajectory"]]
    i = 0
    while i < min(len(ac), len(bc)) and ac[i] == bc[i]:
        i += 1
    return dict(
        identical_prefix=i,
        first_distinct_p0=ac[i] if i < len(ac) else None,
        first_distinct_p1=bc[i] if i < len(bc) else None,
    )


def learning_rows(stats):
    rows = []

    def add(label, func):
        rows.append([label, *(func(stats[v]) for v in ("P0", "P1"))])

    for stage, label in (
        ("compare", "同题成败比较"),
        ("success", "跨成功批次"),
        ("all", "全部学习"),
    ):

        def field(key, s=stage):
            return lambda g: g[s][key]

        add(label + " · 调用", field("calls"))
        add(label + " · 模型提议行", field("proposed_lines"))
        add(
            label + " · 零可解析操作的调用",
            lambda g, s=stage: len(g[s]["zero_parsed_calls"]),
        )
        add(label + " · 未解析的提议", field("unparsed_proposals"))
        add(label + " · 解析操作", field("parsed_operations"))
        add(label + " · 更新器拒绝", field("updater_rejections"))
        add(label + " · 实际写入的操作", field("actual_operations"))
        add(label + " · 发生变化的调用", lambda g, s=stage: len(g[s]["changed_calls"]))
    add(
        "混合成败游戏发生过实际更新",
        lambda g: f"{len(g['compare']['changed_mixed_games'])}/9",
    )
    add(
        "发生变化的同题调用所见的不同轨迹",
        lambda g: len(g["compare"]["contributing_trajectory_ids"]),
    )
    add("最终条目", lambda g: g["final"]["count"])
    add(
        "最终正文直接来自成败比较的条目",
        lambda g: g["final"]["retained_wordings_from_comparisons"],
    )
    add(
        "实际留下最终正文的混合游戏",
        lambda g: f"{len(g['final']['mixed_games_with_retained_wording'])}/9",
    )
    add("最终正文含占位符", lambda g: g["final"]["contains_placeholders"])
    add("学习输入 token", lambda g: f"{g['all']['input_tokens']:,}")
    add("学习输出 token", lambda g: f"{g['all']['output_tokens']:,}")
    add(
        "学习 token 合计",
        lambda g: f"{g['all']['input_tokens'] + g['all']['output_tokens']:,}",
    )
    return rows


def failure_report(stats, shadow, old, metrics, cases, notes):
    p0, p1 = stats["P0"], stats["P1"]
    defects = stats["p0_malformed"]
    replay = lines(OUT / "parser_replay.jsonl")
    audits = lines(OUT / "operation_audit.jsonl")
    flags = defects["flags"]
    proof = defects["add_only_single_line_check"]
    absent = next(l for l in replay[1]["lines"] if l["op"] == "EDIT")
    absent_texts = {}
    for call in replay:
        for line in call["lines"]:
            if (
                line.get("integer_form") == "embedded_label"
                and not line["parsed"]
                and not line["wording_in_final_ignoring_leading_label"]
                and line["proposed_body"].strip()
                and "body_is_only_a_label" not in line["flags"]
            ):
                ref = f"{call['call_id']} 行 {line['line']} ({line['op']})"
                absent_texts.setdefault(line["proposed_body"], []).append(ref)
    absent_table = table(
        ["原调用、行及操作", "模型提出但未进入 P0 最终表的正文"],
        [["、".join(refs), txt] for txt, refs in absent_texts.items()],
    )
    report = [
        "# ExpeL-1 · 经验写入与迁移失败调查",
        "以下追踪从原始模型回复经过解析、更新和规则排序，一直连到两批新任务上的实际动作及环境回执。学习轨迹中的规则和编号均与当时模型看到的文本对应。[20 次原始重放](parser_replay.jsonl) · [20 次独立迭代提炼](learning_trace_p1.jsonl)",
        "## 旧格式错误从哪里开始",
        "L001 收到空规则表，输出一个 EDIT 和三个带整数前缀的 ADD。官方 parser 接受四行，updater 拒绝对空表的 EDIT，将带有字面标签的三个正文依次存入第 1、2、3 项。它们的标签整数依次为 2、3、4。这个首轮错误发生在任何旧规则进入提示词之前。",
        "L002 读到这三项，原样输出 `EDIT <NEW RULE 3>:`。标签 3 出现在当前第 2 项，第 3 项的正文带标签 4。将它解释成第 3 项会选择不同的正文。L003 至 L018 又出现同类写法。L007 是这一段中仍产生可解析操作的例外。当轮四行在操作名后给出整数，正文继续携带旧标签。[逐行原文、当时两个编号和解析结果](parser_replay.jsonl)",
        table(
            ["旧提议的可观测属性", "行数", "判定依据"],
            [
                [
                    "带标签的操作头未通过原 parser",
                    defects["lines"],
                    "同题比较中按原始行重放",
                ],
                [
                    "有目标的 EDIT / REMOVE / AGREE",
                    defects["targeted_lines"],
                    "逐行对照当时列表",
                ],
                [
                    "标签所指正文与同号显示槽不一致",
                    defects["unexpected_number_targets"],
                    "历史标签在另一槽位，或该整数无显示槽",
                ],
                [
                    "整数超出当轮显示范围",
                    flags["no_displayed_slot_at_written_number"],
                    "可与上一行重叠",
                ],
                [
                    "正文精确匹配另一个显示槽",
                    flags["body_points_to_a_different_slot"],
                    "剥离正文最前的历史标签后比较",
                ],
                [
                    "REMOVE 正文只有标签且缺少句号",
                    flags["body_is_only_a_label"],
                    "同时还有正文格式和证据不足的问题",
                ],
                ["ADD 操作头带历史标签", defects["add_lines"], "ADD 不使用目标槽位"],
                [
                    "ADD 内容剥离标签后与现有正文相同",
                    flags["body_already_present_without_label"],
                    "内容重合",
                ],
                [
                    "在 P0 最终表中找不到相同的提议正文",
                    defects["exact_body_absent_from_final"],
                    f"{defects['distinct_absent_wordings']} 种不同措辞，忽略最前的标签",
                ],
            ],
        ),
        f"只对 {len(proof)} 条 ADD 单独使用原更新前状态，将操作头换成 ADD，{sum(l['would_change_this_single_archived_state'] for l in proof)} 条会写入。其余有目标的操作同时涉及引用解释，表内文字匹配也会影响实际修改位置。每个局部检验都在自己的旧状态结束，模型意图与反事实后续轨迹无法从这份旧输出恢复。[逐项分类与单行局部诊断](learning_metrics.json)",
        "例如 L002 第一行提出的正文为 “"
        + absent["proposed_body"]
        + "”。P0 最终表中没有这段原文。缺失按字面核对，不能据此推断该提议能提高任务分数，也不能将它补进规则表。",
        f"<details><summary>查看排除纯标签后全部 {len(absent_texts)} 种原文，合计 {sum(map(len, absent_texts.values()))} 次提议</summary>\n\n{absent_table}\n\n</details>",
        "## 在同一份已污染的前状态切换提示格式",
        "独立诊断取第一次受污染的下游比较 L002 和末次比较 L018 的 P0 规则表、相同成败轨迹及相同推理配置。分别重新生成一份只改变格式描述的回复，其后续状态止于本次诊断。主实验 P1 仍然完全以自己的实际前状态递推。[两个独立请求和原始回包](fixed_prefix_diagnostic.jsonl)",
        table(
            [
                "调用",
                "冻结前状态条数",
                "P0 解析",
                "P0 实际写入",
                "同状态 P1 解析",
                "同状态 P1 实际写入",
            ],
            [
                [
                    r["call_id"],
                    len(r["rule_state"]),
                    len(old[r["call_id"]]["parsed_operations"]),
                    sum(c["after"] is not None for c in old[r["call_id"]]["changes"]),
                    len(r["parsed_operations"]),
                    sum(c["after"] is not None for c in r["changes"]),
                ]
                for r in shadow
            ],
        ),
        *notes.get("shadow", []),
        "两条轨迹展示固定前状态时措辞变化与输出的关系。主实验同时改变了后续可见规则，不能据这两次诊断单独估计示例与既存标签各自的平均效应。",
        "## 语法进入了更新器，正文和实际目标仍可能分离",
        f"全部 20 次提炼中，官方解析后，P0 实际写入 {p0['all']['actual_operations']}/{p0['all']['parsed_operations']} 项，P1 为 {p1['all']['actual_operations']}/{p1['all']['parsed_operations']} 项。P1 L001 在空表仍输出 AGREE 1、REMOVE 2、EDIT 3，书写顺序与三条语法示例相符。三个操作都缺少目标，只有 ADD 真正写入。",
        f"P1 共 {p1['all']['accepted_edits_reinterpreted_as_agree']} 个 EDIT 因与既有正文匹配，被官方更新器转成 AGREE。{p1['all']['accepted_targeted_writes_with_different_index']} 个有目标的操作最终修改了另一个显示编号，P0 对应为 {p0['all']['accepted_edits_reinterpreted_as_agree']} 和 {p0['all']['accepted_targeted_writes_with_different_index']} 个。下表是 L003 当时的四行。索引均指当轮排序前显示的列表。[全部变动、正文与票数](operation_audit.jsonl)",
        table(
            ["P1 L003 原操作", "实际处理", "实际变更位置", "原票数", "新票数"],
            [
                [
                    a["submitted"],
                    a["applied_as"],
                    a["actual_table_index"],
                    a["before"][1] if a["before"] else "新增",
                    a["after"][1],
                ]
                for a in next(
                    x for x in audits if x["learner"] == "P1" and x["call_id"] == "L003"
                )["operations"]
            ],
        ),
        "## 规则的来源、改写与票数",
        "P1 在 L008 后达到 10 条，L009 起触发上游提示后缀，要求优先考虑 REMOVE、谨慎 ADD。该阈值改变提示措辞，条目仍由更新器照常写入。L018 后达到 15 条，L019 和 L020 的 REMOVE 各按上游满表逻辑扣 3 票。17 条最终规则由这个原始流程产生。",
        f"同一份 90 条历史池按原学习计划选中了 32 条不同轨迹。18 次同题比较涉及其中 27 条，两个成功批次每批各 7 条。发生实际变化的同题比较来自 {len(p0['compare']['changed_mixed_games'])} → {len(p1['compare']['changed_mixed_games'])} 个不同训练游戏，覆盖 {len(p0['compare']['contributing_trajectory_ids'])} → {len(p1['compare']['contributing_trajectory_ids'])} 条不同的成败轨迹。计入两个成功批次后，发生变化的调用共见到 {len(p0['all']['contributing_trajectory_ids'])} → {len(p1['all']['contributing_trajectory_ids'])} 条不同轨迹。一次写入与一次调用中的数据关联，无法从联合输入中给每条轨迹分配单独贡献。",
        f"P0 保留 {p0['final']['count']} 条，P1 保留 {p1['final']['count']} 条，两表正文逐字相同的条目有 {p1['final']['exact_wording_overlap_other_learner']} 条。P0 的表涉及搜索、交互位置和检查容器。P1 的第 4、5、7、11、16 项多次表达对手持物或交互位置的确认。第 2、8、9、13、15 项涉及搜索顺序。第 1 和 6 项包含冷却条件。第 14 项关于重复 LOOK 的措辞来自 L018 训练比较。此处分类只用于读表。[P0 最终原文](../../expel_0/outputs/final_rules.md) · [P1 全部正文与计数](final_rules_p1.md)",
        "最终排在首位的条目在 L003 被加为一条关于搜索位置的规则。L004 将其改写为处理多个物体，后续多次获得加分。L014 后计数为 12。L015 在 B22-r1 与 B22-r3 的比较中，将其改为冷却条件并带入前面的计数，更新后为 13。L016 达到 14，两批成功轨迹 L019 与 L020 的 REMOVE 再扣为 11 和 8。这个 8 票包含不同措辞阶段的票数，不等于八次独立验证冷却规则成功。[逐次改写与投票来源](learning_metrics.json)",
        f"P1 格式说明里的英文 “in uppercase” 容许把大写要求读到正文。P1 最终 {p1['final']['all_uppercase_bodies']}/{p1['final']['count']} 条正文是全大写，P0 为 {p0['final']['all_uppercase_bodies']}/{p0['final']['count']}。官方正文匹配也区分大小写。数量、内容、排序和大小写随同一干预共同变化，当前游戏对照估计的是整套学习结果的变化。[实际提示差异](prompt_diff.patch)",
        table(
            [
                "最终显示编号",
                "首次产生的调用",
                "当时输入轨迹",
                "最后产生现存正文的调用",
                "最后修改计数或正文",
                "变动事件数",
                "最终计数",
            ],
            [
                [
                    r["number"],
                    r["history"][0]["call_id"],
                    ", ".join(r["history"][0]["trajectory_ids"]),
                    r["retained_wording_source"]["call_id"],
                    r["history"][-1]["call_id"],
                    len(r["history"]),
                    r["votes"],
                ]
                for r in p1["final"]["history"]["final"]
            ],
        ),
        "## 正文长度、执行终止与行为",
        "用第一条动作请求的后端 token 回执衡量实际注入长度。同题同组 P0 和 P1 首轮完整输入经过逐字核对，只有已生成的规则表发生变化。后续动作和环境反馈会分叉，故后续输入总量同时受轨迹长度影响。[全组成本与首轮差分](metrics_summary.json)",
        table(
            ["集合", "组", "P1−P0 首轮输入平均 token", "最小", "最大"],
            [
                [CO[co], name, f"{v['mean']:.2f}", v["minimum"], v["maximum"]]
                for co, cell in metrics["cohorts"].items()
                for name, v in cell["initial_prompt_token_change"].items()
            ],
        ),
        table(
            [
                "集合",
                "组",
                "环境获胜",
                "连续重复动作终止",
                "其中重复 look",
                "20 步终止",
                "达到真实窗口",
                "其他环境终止",
            ],
            [
                [
                    CO[co],
                    name,
                    v["successes"],
                    v["endings"].get("repeated_action", 0),
                    len(v["two_bare_look_stops"]),
                    v["endings"].get("max_steps", 0),
                    len(v["native_capacity_events"]),
                    v["endings"].get("environment_done", 0),
                ]
                for co, cell in metrics["cohorts"].items()
                for name, v in cell["groups"].items()
            ],
        ),
        "重复 look 按最终实际派发的动作和原执行器的连续重复终止标记计数。原始 actor 的动作解析、步数与停机逻辑在所有组相同。各题后端容量回执和其前缀均随原始轨迹发布。",
        "## 同一游戏处于转胜、转败或共同失败时",
        "对两个集合的 E2 和 E3 各取清单顺序中的首个转胜、转败和共同失败游戏。缺少该类型时留空。每例保留全部实验组的动作、观察、终止、示例与首个分歧。下表的前缀长度按实际派发的环境动作计数。[完整动作与环境回执摘录](case_evidence.json) · [全体游戏胜负](task_comparison.csv)",
    ]
    case_rows = []
    for key, c in cases.items():
        for tag in c["selected_as"]:
            arm, _, kind = tag.split("/")
            arm = arm.split("-")[0]
            a, b = c["arms"][arm + "-P0"], c["arms"][arm + "-P1"]
            diff = c["p0_p1"][arm]
            case_rows.append(
                [
                    key,
                    arm,
                    {"gain": "转胜", "loss": "转败", "both_fail": "共同失败"}[kind],
                    c["task"],
                    diff["identical_prefix"],
                    diff["first_distinct_p0"] or "已终止",
                    diff["first_distinct_p1"] or "已终止",
                    a["ending"],
                    b["ending"],
                ]
            )
    report += [
        table(
            [
                "游戏",
                "组",
                "配对结果",
                "目标",
                "共同前缀",
                "P0 下一动作",
                "P1 下一动作",
                "P0 终止",
                "P1 终止",
            ],
            case_rows,
        ),
        *notes.get("failure", []),
        "这份调查只使用执行后的日志。两份规则表完整保留模型输出，经官方更新器生成并冻结。报告中的解释、个案和事后统计均不参与学习、检索或执行。",
    ]
    write_md("EXPEL_1_FAILURE_INVESTIGATION.md", report)


def case_book(metrics):
    result = {}
    for co in CO:
        games, data = views(co)
        by_id = {r["task_id"]: i for i, r in enumerate(games)}
        cell = metrics["cohorts"][co]
        selection = {}
        for new, ref in PRIMARY_CONTRASTS[:2]:
            for label in ("gain", "loss", "both_fail"):
                members = cell["contrasts"][new + " minus " + ref]["task_ids"][label]
                if members:
                    selection.setdefault(members[0], []).append(
                        new + "/" + ref + "/" + label
                    )
        for tid, tags in selection.items():
            i = by_id[tid]
            group = {}
            for a, rows in data.items():
                r = rows[i]
                steps = r["trajectory"]
                final = steps[-1]["environment"] if steps else r["initial"]
                group[a] = dict(
                    won=r["success"],
                    ending=r["termination_reason"],
                    steps=len(steps),
                    selected_ids=r["selected_ids"],
                    commands=[s["dispatched"] for s in steps],
                    observations=[s["environment"]["observation"] for s in steps],
                    last_environment=final["observation"],
                    input_tokens=r["input_tokens"],
                    output_tokens=r["output_tokens"],
                )
            result[co + "/" + tid] = dict(
                selected_as=tags,
                task=games[i]["official_task"].split("Your task is to:")[-1].strip(),
                type=games[i]["task_type"],
                arms=group,
                p0_p1={
                    arm: first_diff(data[arm + "-P0"][i], data[arm + "-P1"][i])
                    for arm in ("E2", "E3")
                },
            )
    save(OUT / "case_evidence.json", result)
    return result


def reports():
    m = read(OUT / "metrics_summary.json")
    s = read(OUT / "learning_metrics.json")
    assert m["complete"]
    cases = case_book(m)
    diag = m["cohorts"]["diagnostic"]
    ind = m["cohorts"]["independent"]
    shadow = lines(OUT / "fixed_prefix_diagnostic.jsonl")
    old = {r["call_id"]: r for r in lines(BASE_OUT / "learning_trace.jsonl")}
    notes = (
        read(OUT / "reviewed_findings.json")
        if (OUT / "reviewed_findings.json").exists()
        else {}
    )
    if notes:
        assert notes["metrics_sha256"] == filehash(
            OUT / "metrics_summary.json"
        ) and notes["learning_sha256"] == filehash(OUT / "learning_metrics.json")
    main = [
        "# ExpeL-1 · 更新协议与任务迁移",
        f"将操作语法写清后，同题比较中实际写入的操作从 {s['P0']['compare']['actual_operations']} 增至 {s['P1']['compare']['actual_operations']}。仅规则组在已知诊断集上从 {diag['groups']['E2-P0']['successes']}/{diag['games']} 提高到 {diag['groups']['E2-P1']['successes']}/{diag['games']}，在独立集上从 {ind['groups']['E2-P0']['successes']}/{ind['games']} 变为 {ind['groups']['E2-P1']['successes']}/{ind['games']}。两批游戏中，P1 相对 P0 的游戏级配对 95% 区间依次为 {interval(diag['contrasts']['E2-P1 minus E2-P0']['paired_game_95_pp'])} 和 {interval(ind['contrasts']['E2-P1 minus E2-P0']['paired_game_95_pp'])} 个百分点。",
        f"换用冻结的检索示例后，完整方法的 P1 相对 P0 在已知诊断集上为 {main_delta(diag['contrasts']['E3-P1 minus E3-P0'])}，在独立集上为 {main_delta(ind['contrasts']['E3-P1 minus E3-P0'])}。",
        "## 对照与研究范围",
        "P1 改写提炼模板内的操作格式说明、四个语法示例与编号说明。规则正文均由真实轨迹驱动的冻结模型生成。P1 从空表依序完成 18 次同题比较和 2 次跨成功批次，保留官方解析、更新、计数和排序。使用同一 Qwen3-8B-Q4_K_M，greedy、seed 42、40,960 后端窗口，沿用 ReAct 及 20 步上限。"
        "[新旧提示词差异](prompt_diff.patch) · [完整学习轨迹](learning_trace_p1.jsonl) · [方法与通用性自检](../reproduction_notes.md)",
        f"原 134 个 valid_unseen 游戏已用于 ExpeL-0 的研究决策，本轮用作诊断。确认 140 个 valid_seen 候选后，在任何 P1 正式评估前固定 {ind['games']} 个独立游戏。旧研究暴露身份共 219 个（85 个早期游戏和 134 个 ExpeL-0 游戏）。独立集允许环境类型或房间分布在 ALFWorld 训练分布中出现，游戏实例和旧暴露分开。"
        "[冻结设计](../design.json) · [独立清单、排除和身份](independent_manifest.json) · [模型与执行冻结](execution_freeze.json)",
        "诊断集新增 268 次正式尝试，独立集新增 640 次，合计 908 次。每题每组各执行一次。另有 16 次筛选设置变化后的游戏尝试和 2 次固定旧规则表的提炼诊断，分别计账。独立游戏的所有胜负都取自真实环境回执。",
        "## 经验更新经过了哪些环节",
        table(["指标", "P0", "P1"], learning_rows(s)),
        f"以全部同题提议为分母，实际写入率从 {s['P0']['compare']['actual_operations'] / s['P0']['compare']['proposed_lines']:.2%} 升至 {s['P1']['compare']['actual_operations'] / s['P1']['compare']['proposed_lines']:.2%}。"
        "提议以原始操作行计数，解析操作由上游正则返回，实际写入按官方更新器真实产生的加分、扣分、改写或新增事件计数。比较中发生变化的游戏按训练游戏去重。一个操作可以通过语法检查，然后因为空表、目标不存在、旧文本不匹配或重复而被更新器拒绝。"
        "[离线逐行重放](parser_replay.jsonl) · [逐操作应用、目标与计数](operation_audit.jsonl) · [最终规则及来源](learning_metrics.json)",
        "## 正式执行结果",
    ]
    for co, label in CO.items():
        cell = m["cohorts"][co]
        n = cell["games"]
        group_order = ("E0", "E1", "E2-P0", "E2-P1", "E3-P0", "E3-P1")
        ordered_groups = [
            (a, cell["groups"][a]) for a in group_order if a in cell["groups"]
        ]
        main += [
            "### " + label,
            table(
                [
                    "组",
                    "成功 / 计划",
                    "成功率",
                    "平均环境步",
                    "总调用",
                    "总输入 token",
                    "总输出 token",
                    "累计秒",
                    "容量终止",
                ],
                [
                    [
                        a,
                        f"{g['successes']}/{n}",
                        f"{100 * g['successes'] / n:.2f}%",
                        f"{g['all']['env_steps']['mean']:.2f}",
                        g["all"]["calls"]["total"],
                        f"{g['all']['input_tokens']['total']:,}",
                        f"{g['all']['output_tokens']['total']:,}",
                        f"{g['all']['seconds']['total']:.1f}",
                        len(g["native_capacity_events"]),
                    ]
                    for a, g in ordered_groups
                ],
            ),
            table(
                [
                    "比较",
                    "P1 胜",
                    "对照胜",
                    "转胜",
                    "转败",
                    "差值 pp",
                    "游戏级 95%",
                    "可见文本聚类 95%",
                    "精确 p",
                ],
                [
                    paired_row(a + " − " + b, cell["contrasts"][a + " minus " + b])
                    for a, b in PRIMARY_CONTRASTS
                ],
            ),
        ]
    if (OUT / "transfer_intervals.png").exists():
        main.append("![两批游戏上协议变化的配对区间](transfer_intervals.png)")
    main += [
        "游戏级区间在同一行同时重采样各组结果。聚类敏感性分析按相同的完整初始可见文本分组，各抽中簇保留全部游戏，并按游戏计算成功率差。"
        f"诊断集有 {diag['visible_clusters']} 个文本簇，最大簇 {diag['largest_cluster']} 题。独立集有 {ind['visible_clusters']} 个文本簇，最大簇 {ind['largest_cluster']} 题。两种区间均使用 10,000 次重采样、种子 42。双侧精确 McNemar 检验使用结果不同的游戏，多个比较的区间和 p 值均为名义值。"
        "[逐题胜负、终止与成本](task_comparison.csv) · [全部与仅成功尝试的成本](metrics_summary.json)",
        "### 按六类任务核对",
    ]
    bytype = list(
        csv.DictReader(
            (OUT / "metrics_by_task_type.csv").read_text(encoding="utf8").splitlines()
        )
    )
    main.append(
        table(
            [
                "集合",
                "任务类型",
                "游戏",
                "E0 胜",
                "E2-P0 胜",
                "E2-P1 胜",
                "E3-P0 胜",
                "E3-P1 胜",
            ],
            [
                [
                    CO[r["cohort"]],
                    TYPES[r["task_type"]],
                    r["n"],
                    *[r[a] for a in ("E0", "E2-P0", "E2-P1", "E3-P0", "E3-P1")],
                ]
                for r in bytype
            ],
        )
    )
    main += [
        "## 相对无学习组的负迁移",
        "这里把同一个游戏中 E0 能完成、某一方法未完成记为该方法的负迁移。表中“恢复”与“新增”分别追踪 P0 失分被 P1 挽回、以及 P0 原本能完成而 P1 失分的游戏。这一口径与直接计算 P1−P0 的全部转胜、转败不同。",
        table(
            ["集合", "方法", "P0 负迁移", "P1 负迁移", "恢复", "新增", "两者均失分"],
            [
                [
                    CO[c],
                    a,
                    n["p0"],
                    n["p1"],
                    len(n["recovered"]),
                    len(n["introduced"]),
                    len(n["persistent"]),
                ]
                for c in CO
                for a, n in m["cohorts"][c]["negative_transfer_relative_to_E0"].items()
            ],
        ),
        "## 官方示例长度设置的敏感性",
        f"同一 134 题上，恢复官方 953-token 筛选后，P1 相对同为该设置的 P0 为 {main_delta(m['original_filter']['p1_minus_p0'])}。其中 {m['original_filter']['rerun']} 题示例变化后实际重跑，{m['original_filter']['reused']} 题逐字核对完整首轮请求、示例顺序及 reset 后复用。"
        "[逐题输入哈希、复用原因和胜负](original_filter_comparison.json) · [新执行的完整筛选版轨迹](original_filter_p1_episodes.jsonl)",
        table(
            [
                "同设置比较",
                "P1 胜",
                "P0 胜",
                "转胜",
                "转败",
                "差值 pp",
                "游戏级 95%",
                "可见文本聚类 95%",
                "精确 p",
            ],
            [
                paired_row(
                    "官方 953 筛选下 E3-P1 − E3-P0", m["original_filter"]["p1_minus_p0"]
                )
            ],
        ),
        "## 七个研究问题",
        *question_answers(m, s, shadow),
        *notes.get("main", []),
        "四组历史对照沿用同一冻结提交。绝对耗时受共享工作站负载影响。单轮贪心解码与当前历史池支持同模型、同条件的比较，将结论推广到不同模型和环境还需独立实测。"
        "[真实失败调查](EXPEL_1_FAILURE_INVESTIGATION.md) · [运行与核验命令](../run_commands.md)",
    ]
    write_md("EXPEL_1_REPORT.md", main)
    failure_report(s, shadow, old, m, cases, notes)
