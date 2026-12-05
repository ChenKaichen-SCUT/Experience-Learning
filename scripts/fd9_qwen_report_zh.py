"""Render public Chinese findings from measured counts and independently verified observation positions."""

from fd9_qwen_common import P, read


def fmt(v):
    return "未测" if v is None else f"{v:,.2f}"


def outcome(value):
    return {True: "对", False: "错", None: "待定"}[value]


def narrative(slots, comp, hw, rt, cost, checks, learning):
    m = hw["machine"]
    c = cost["local"]
    g = comp["groups"]
    done = checks["study_complete"]
    mode = "完整结果" if done else "阶段实况"
    out = [
        f"# FD9-Qwen 跨模型经验迁移{mode}",
        "",
        f"预选了 24 道独立验证题，每题四组首答。截至本次封存，已落盘 {checks['sealed_first_answers']}/96 条首答，已评分 {checks['graded']}/96 条。来源端沿用 DeepSeek 已完成的 90 条轨迹、7 份成败对照、6 份正式反思及原评分。原 FD9 的 DeepSeek 验证端仍为 0/96。",
        "",
        "## 双模型在这台机器上的实测",
        "",
        f"{m['processor']['Name'].strip()}，可用物理内存总量 {m['physical_installed_bytes'] / 1024**3:.2f} GiB，检查开始时 E 盘可用 {m['disk']['E']['free'] / 1024**3:.1f} GiB。显卡为 {m['gpu']['name']}，专用显存 {m['gpu']['memory.total']} MiB。生成使用官方 Qwen3-8B-Q4_K_M，推理服务和原检索器均监听本机回环地址。",
        "",
    ]
    for t in hw["retrieval_candidate_calibrations"]:
        out.append(
            f"- {t['configuration']} 检查了 {len(t['calibrations'])} 条历史查询，完整回包逐字一致 {sum(v['exact_wire'] for v in t['calibrations'])} 条，加载 {fmt(t['load_s'])} 秒，系统显存占用峰值 {t['vram_used_peak_mib']} MiB。"
        )
    if w := hw["longest_probed_window"]:
        out.extend(
            [
                "",
                f"单槽配置有 32,768 token。实际长输入 {w['actual_prompt_tokens']:,} token，输出 {w['generated_tokens']} token，末尾标记核对结果为 {w['visible_end_marker']}。该次预填充 {fmt(w['timings'].get('prompt_per_second'))} token/s，生成 {fmt(w['timings'].get('predicted_per_second'))} token/s。",
            ]
        )
    if x := hw["archived_history_projection"]:
        out.append(
            f"原历史示例带完整普通回包时占 {x['original_tokens']:,} token。按固定顺序压缩 {x['affected_messages']} 条旧消息后占 {x['actual_tokens']:,} token。最近一批回包、题面和工具配对 ID 均通过核对。"
        )
    if x := hw["possible_context_expansion"]:
        out.append(
            f"当前放置下，扩到 65,536 token 单是 KV 缓存还需 {x['additional_q8_KV_bytes_only'] / 1024**3:.2f} GiB，当次系统尚可提交 {x['available_system_commit'] / 1024**3:.2f} GiB。正式配置采用已实测的 32,768。"
        )
    for v in hw["measured_placements"]:
        rates = [x["timings"].get("predicted_per_second") for x in v.get("calls", [])]
        out.append(
            f"- 放置 {v['label']} 实测生成速度为 {'、'.join(fmt(x) for x in rates)} token/s，系统可用 RAM 最低 {v['ram_available'] / 1024**3:.2f} GiB。"
        )
    out.extend(["", "## 经验从哪里来", ""])
    for v in learning:
        if v["kind"] == "reflection":
            out.append(
                f"- {v['id']} 来自 {'本地 Qwen' if v['authorship'] == 'local_Qwen3' else '历史 DeepSeek'}，阶段 {v.get('stage') or '未指定'}，记录状态 {v['outcome']}，是否进入整理候选为 {v['eligible']}。"
            )
    freeze = P / "asset_freeze.json"
    if freeze.is_file():
        v = read(freeze)
        out.extend(
            [
                "",
                f"本地整理器经原作者的阶段编辑规则留下 {v['entries']} 条，完整通用文字保存在 [L-T 手册](../../assets/fd9_qwen/L-T.md)。",
            ]
        )
        for key, src in v["provenance"].items():
            out.append(f"- {key} 源于 {', '.join(src)}。")
    else:
        out.extend(["", "此快照尚未冻结迁移手册。"])
    out.extend(
        [
            "",
            "## 独立新题的首答",
            "",
            "| 组 | 首答已封存 | 已评分 | 对 | 错 | 评分未知 | 未评分 | 字段有据 | 字段有据且答对 | 发生过投影 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for arm, z in g.items():
        out.append(
            f"| {arm} | {z['sealed']}/24 | {z['graded']} | {z['correct']} | {z['wrong']} | {z['unknown_among_graded']} | {z['unscored_or_unrun']} | {z['field_supported']} | {z['supported_correct']} | {z['full_trajectories_with_projection']} |"
        )
    out.extend(
        [
            "",
            "N 没有手册，K 只有固定阶段指导，F 是作者完整手册，L-T 是固定指导加上本轮冻结的经验。每道题独立构成一对观察。表中有据要求存在可回查到本臂工具回包及原语料的字段引文。",
            "",
            "| 组间比较 | 救回 | 退化 | 都对 | 都错 | 未知配对 | 可评分对 | 差值在计划 24 题上的上下界 |",
            "|---|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for name, z in comp["paired"].items():
        d = z["correct"]
        t = d["counts"]
        lo, hi = d["planned_bounds"]
        out.append(
            f"| {name} | {t['rescued']} | {t['regressed']} | {t['both_correct']} | {t['both_wrong']} | {t['unknown']} | {d['scorable_pairs']} | {lo:.1%} 至 {hi:.1%} |"
        )
    out.extend(
        ["", "### 逐题结果", "", "| 题位 | N | K | F | L-T |", "|---|---|---|---|---|"]
    )
    for case in sorted({v["case"] for v in slots}):
        bucket = {v["arm"]: v for v in slots if v["case"] == case}
        out.append(
            "| "
            + case
            + " | "
            + " | ".join(
                outcome(bucket[a]["correct"])
                if bucket[a]["graded"]
                else (
                    "待评分"
                    if bucket[a]["sealed"]
                    else "进行中"
                    if bucket[a]["started"]
                    else "未运行"
                )
                for a in ("N", "K", "F", "L-T")
            )
            + " |"
        )
    out.extend(["", "## 如何解释验证结果", ""])
    if not done:
        out.append(
            "验证和独立证据复核尚未完成。当前快照无法判定这些经验能否帮助本地 Qwen 做对新题。"
        )
    else:
        matched = comp["paired"]["L-T minus K"]["correct"]
        f = comp["paired"]["L-T minus F"]["correct"]
        wins = matched["counts"]["rescued"]
        losses = matched["counts"]["regressed"]
        unknown = matched["counts"]["unknown"]
        sc = matched["scorable_pairs"]
        field_wins = sum(
            v["arm"] == "L-T"
            and v["correct"] is True
            and v["field"] == "supported"
            and any(
                b["case"] == v["case"] and b["arm"] == "K" and b["correct"] is False
                for b in slots
            )
            for v in slots
        )
        out.append(
            f"主比较中，L-T 相对 K 实际救回 {wins} 道、退化 {losses} 道。可评分的 {sc} 对中，有 {field_wins} 道救回同时取得了本臂可复核的字段证据。仍有 {unknown} 个配对无法确定。L-T 相对 F 的救回和退化分别是 {f['counts']['rescued']} 和 {f['counts']['regressed']} 道。"
        )
        ci = matched["conservative_paired95"]
        if ci:
            out.append(f"主比较的保守 95% 配对差值区间为 {ci[0]:.1%} 至 {ci[1]:.1%}。")
        out.append(
            "逐题精读同时追踪字段首次出现的位置、原文到终答时是否仍然可见、后续行动及对应条目。冻结文本来自异模型历史，没有同前缀干预，单条文字的因果贡献仍无法分离。作者完整手册有不同的学习数据量。"
        )
    if cal := checks["calibration_of_old_labels"]:
        out.append(
            f"对 {len(cal)} 条固定历史回执校准本地评分。正误标签与旧评分相同 {sum(v['historical']['correct'] == v['local']['correct'] for v in cal)} 条，字段支持相同 {sum(v['historical']['field'] == v['local']['field'] for v in cal)} 条，关系标签相同 {sum(v['historical']['relations'] == v['local']['relations'] for v in cal)} 条。旧标签也可能有误。"
        )
    out.extend(
        [
            "",
            "## 运行与费用",
            "",
            f"本轮本地账本有 {c['unique_requests']:,} 个逻辑请求，收到 {c['received']:,} 个合规响应。输入 {c['prompt_tokens']:,} token，生成 {c['generated_tokens']:,} token。新增远程模型请求 {c['new_remote_model_requests']} 笔，新增远程 API 费用 US${c['new_remote_api_cost_usd']:.2f}。既有 DeepSeek 的 1,658 笔、US$3.35603517 单列。电耗未计量。",
            "",
            f"已有时间戳的本地模型请求墙钟并集为 {rt['model_request_wall_union_s'] / 3600:.2f} 小时。操作累计时间、各角色预填充和生成速度、加载时间及采样内存见 [运行指标](runtime_metrics.json)。",
        ]
    )
    if not done:
        out.append("各阶段的本地校验和原子回执保留了恢复位置。")
    return "\n".join(out) + "\n"


def case_text(cases, slots):
    title = ["# 成败执行过程的配对复核", ""]
    if not cases:
        title.append("当前尚无符合预登记条件且完成本地证据复核的配对案例。")
    lookup = {(v["case"], v["arm"]): v for v in slots}
    cn = {
        "rescued": "左组救回",
        "regressed": "左组退化",
        "both_correct": "共同成功",
        "both_wrong": "共同失败",
    }
    for item in cases:
        title.extend(
            [
                f"## {item['case']}，{item['left']} 与 {item['right']}",
                "",
                f"{cn.get(item['outcome'], item['outcome'])}。",
            ]
        )
        for side in item["branches"]:
            row = lookup[item["case"], side["arm"]]
            first = side["first_field"]
            summary = f"{side['arm']} 作答{outcome(row['correct'])}，搜索 {row['search']} 次，阅读 {row['read']} 次，终止状态为 {row['status']}。"
            if first:
                pos = (
                    f"搜索第 {first['rank']} 名"
                    if first["rank"] is not None
                    else f"阅读第 {first['page']} 页"
                )
                summary += f"已核验证据锚点位于操作 {first['step']} 的{pos}，终答时该引文的可见状态为 {first['visible_on_final']}。"
                other = side["first_other_retrieval_of_this_field_doc"]
                summary += (
                    f"另一组的操作 {other} 已经检索到同一文档。"
                    if other is not None
                    else "另一组的已保存搜索结果没有该字段文档。"
                )
                after = [
                    op["tool"]
                    for op in side["ordinary_operations"]
                    if op["step"] > first["step"]
                ]
                summary += f"此锚点后仍有 {after.count('search')} 次搜索和 {after.count('read_document')} 次读页。"
            else:
                summary += "评审未给出可逐字复核的字段锚点。"
            if side["verified_projection_turns"]:
                summary += (
                    f"首次历史投影出现在决策轮 {side['verified_projection_turns'][0]}。"
                )
            title.extend(["", "- " + summary])
        title.append("")
        if refs := item["verified_refs"]:
            for d in refs:
                bullet = "、".join(d["frozen_rule_ids"]) or "未指定条目"
                title.append(
                    f"- 本地复核引用 {', '.join(d['events'])}，关联的冻结条目为 {bullet}。"
                )
        else:
            title.append("本地复核没有留下同时能核对事件和条目编号的额外解释。")
        title.extend(
            [
                "",
                "文档出现只说明有阅读机会。被本臂引用、核实的字段，才计入字段支持。",
                "",
            ]
        )
    return "\n".join(title).rstrip() + "\n"
