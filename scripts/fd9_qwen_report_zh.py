"""Render public Chinese findings from measured counts and independently verified observation positions."""

from fd9_qwen_common import CP, ORIGINAL, P, read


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
    ins = hw["downloaded_artifacts"]
    if selection := hw["selection"]:
        cfg = selection["config"]
        out.extend(
            [
                f"正式运行使用 llama.cpp {ins['tag']}，生成模型有 {cfg['layers']} 层放到 GPU，"
                f"KV 缓存采用 {cfg['kv']}，保留 {cfg['slots']} 个模型槽。"
                "检索仍使用原 FP16 权重，解码层权重存于主存并在 GPU 上计算，单次编码一条查询。"
                f"生成模型文件 {ins['artifacts'][0]['bytes']:,} 字节，来自 Qwen 官方修订 {ins['revision'][:12]}，文件哈希和程序版本均已核验。",
                "",
            ]
        )
    for t in hw["retrieval_candidate_calibrations"]:
        label = {
            "original scalar placement": "原检索器放置",
            "CPU placement candidate": "纯 CPU 候选",
            "GPU forward with decoder weights stored on host": "解码层权重存于主存、用 GPU 计算的候选",
        }.get(t["configuration"], t["configuration"])
        out.append(
            f"- {label}检查了 {len(t['calibrations'])} 条历史查询，完整回包逐字一致 {sum(v['exact_wire'] for v in t['calibrations'])} 条，加载 {fmt(t['load_s'])} 秒，系统显存占用峰值 {t['vram_used_peak_mib']} MiB。"
        )
    boundaries, pages = hw["hard_boundary_retrievals"], hw["original_pages"]
    if boundaries and pages:
        out.extend([
            "",
            f"另测两条历史边界查询，完整检索回包逐字一致 {sum(r['exact'] for r in boundaries)}/{len(boundaries)}。"
            f"原分页器的两个页回包逐字一致 {sum(r['exact_wire'] for r in pages)}/{len(pages)}。",
        ])
    native = hw["native_tools_and_schemas"]
    if native and native["passed"]:
        out.append(
            f"本地接口实测中，Qwen 在 {len(native['steps'])} 轮内发起搜索、读取已见文档的第 0 和第 1 页，随后正常终答。"
            f"工具调用 ID 均对上了回包，读取未见文档的请求被拒绝。反思、整理、证据、分块和判分的预检通过 "
            f"{sum(native['role_schema'].values())}/{len(native['role_schema'])} 种输出格式。"
        )
    if w := hw["longest_probed_window"]:
        out.extend(
            [
                "",
                f"单槽配置有 32,768 token。实际长输入 {w['actual_prompt_tokens']:,} token，输出 {w['generated_tokens']} token，末尾标记{'核对通过' if w['visible_end_marker'] else '未通过核对'}。该次预填充 {fmt(w['timings'].get('prompt_per_second'))} token/s，生成 {fmt(w['timings'].get('predicted_per_second'))} token/s。",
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
    out.append("")
    for v in hw["measured_placements"]:
        rates = [x["timings"].get("predicted_per_second") for x in v.get("calls", [])]
        out.append(
            f"- 放置 {v['label']} 实测生成速度为 {'、'.join(fmt(x) for x in rates)} token/s，系统可用 RAM 最低 {v['ram_available'] / 1024**3:.2f} GiB。"
        )
    if all(hw["scheduling_controls"]):
        solo, double = hw["scheduling_controls"]
        same = sum(
            v["hash"] == double["calls"][k]["hash"]
            and v["finish"] == double["calls"][k]["finish"]
            for k, v in solo["calls"].items()
        )
        out.extend(
            [
                "",
                f"相同输入与种子的四个短调度探针，单任务用时 {solo['seconds']:.1f} 秒，双任务用时 {double['seconds']:.1f} 秒。两种次序下普通输出哈希和终止类型均相同的有 {same}/4 个。部分探针触及各自用于计时的 256 token 边界，未用这个上限运行正式请求。单个本地模型槽和检索共用 GPU 闸门。",
            ]
        )
    out.extend(["", "## 经验从哪里来", ""])
    source = read(ORIGINAL / "source_seal.json")
    historical = read(CP / "milestone.json")
    distinct = len({p["case"] for p in source["pairs"]})
    mixed = sum(r["class"] == "mixed" for r in source["rows"])
    out.extend(
        [
            f"历史来源的 {historical['official_source_questions']} 道题各做 3 次，共 {historical['source_correct']} 对、{historical['source_wrong']} 错。{mixed} 道同时出现对与错，按事前条件能组成有字段证据的成败对照的有 {distinct} 道，提供 {len(source['pairs'])} 对。以下是原反思作者提出的行动建议。它们的独立新题价值由后面的对照检验。",
            "",
        ]
    )
    historical_actions = {
        "reflect-S10-r2": "候选实体已确定、片段只露出罕见线索时，先读已找到的文档，再考虑改写同一问题。",
        "reflect-S14-r1": "已核实中间实体的属性，而通用名单没有目标时，改用目标关系和所求字段搜索。",
        "reflect-S14-r3": "把已核实的区分线索、实体类别和所问字段放进同一查询，然后检查明确写出该字段的文档。",
        "reflect-S15-r1": "只有角色线索、尚无候选时，列出少量符合条件的具体候选，逐个把名字和硬条件一起检索。",
        "reflect-S18-r2": "已知中间实体但目标仍不明时，给目标本身的描述留一次查询，再回头核对两者关系。",
        "reflect-S18-r3": "题面用精确数量或结构来区分候选时，回到能逐项核数的来源，核不出就保留不确定性。",
    }
    for v in learning:
        if v["kind"] == "reflection":
            out.append(
                f"- {v['id']} 来自 {'本地 Qwen' if v['authorship'] == 'local_Qwen3' else '历史 DeepSeek'}，阶段 {v.get('stage') or '未指定'}，记录状态 {v['outcome']}，{'已进入' if v['eligible'] else '未进入'}整理候选。"
                + historical_actions.get(v["id"], "")
            )
    local_reflection = next((v for v in learning if v["kind"] == "reflection"
                             and v["authorship"] == "local_Qwen3"), None)
    if local_reflection:
        obs = local_reflection["coverage"]
        pieces = obs.get("blocks", [])
        if pieces:
            accepted = sum(z["verified"] for z in pieces)
            rejected = sum(z["discarded"] for z in pieces)
            out.extend([
                "",
                f"S21 的原始反思输入用本地模板计为 {obs['full_local_template_tokens']:,} token。"
                f"按时间顺序审阅了 {len(pieces)}/{obs['planned_blocks']} 块，"
                f"覆盖真实事件 {obs['covered']}/{obs['source_events']} 个。"
                f"本地审阅提出的引文中，{accepted} 条能在指定位置逐字找到，{rejected} 条未通过。"
                "只有通过的引文可进入最终反思。",
            ])
        if supplement := local_reflection.get("coverage_followthrough"):
            failed = [str(i) for i, row in enumerate(supplement["rows"], 1)
                      if row["state"].endswith("unusable")]
            out.append(
                f"保留已结束的响应后，余下各块也按原顺序实发，总计 {supplement['events_submitted']}/"
                f"{supplement['all_source_events']} 个事件进入了本地模型。有完整可核验块记录的事件为 "
                f"{supplement['events_in_usable_blocks']} 个。未获得可用结构化结果的块为第 "
                f"{'、'.join(failed)} 块。这一对的正式反思保留未知。"
            )
        if close := local_reflection.get("closing_source_review"):
            if close["submitted"]:
                out.append(
                    f"保留全事件索引及核过的 {close['quotes_presented']} 条引文后，"
                    f"末次综合占 {close['input_tokens']:,} 个输入 token，模型返回 {close['model_status']}。"
                    "该项审阅单列，未向整理器提供文字。"
                )
            else:
                out.append(
                    f"包含全事件索引及 {close['quotes_presented']} 条已核引文的综合输入实测 "
                    f"{close['input_tokens']:,} token，单槽 {close['slot_tokens']:,} token，"
                    f"结构化输出至少预留 {close['minimum_output_space']:,} token。按冻结规则记录为未知。"
                )
        if encoded := local_reflection.get("lossless_source_review"):
            receipt = encoded["lossless_index"]
            out.append(
                f"用可逆的编号表示重复调用与文档位置后，重建的 {receipt['matched_events']} 个事件"
                f"和 {receipt['matched_observation_positions']} 个观察位置逐项一致。"
                f"同一份综合材料占 {encoded['input_tokens']:,} 个本地 token。"
                + (f"Qwen 实际提交了末次意见，模型状态为 {encoded['model_status']}。"
                   if encoded["submitted"] and encoded.get("ordinary_response_sha256") else
                   "此次没有得到可用的结构化末次意见。")
                + "第五块仍缺少可验证的审阅记录，这项意见不进入手册。"
            )
            if cite := encoded.get("source_reference_crosscheck"):
                found = cite["counts"]["found_verbatim_anywhere_in_pair"]
                side_only = cite["counts"]["side_used_as_event"]
                total = cite["counts"]["proposed"]
                case_url = ("" if done else "../../") + "S21_source_review.zh.md"
                out.append(
                    f"Qwen 建议把可信候选名和罕见条件放入同一搜索。它交出的 {total} 条引文中，"
                    f"{side_only} 条在事件栏只写了成败侧别。事后逐字查找，能在这对轨迹中找到 {found} 条。"
                    f"逐条核验和建议原意见 [S21 反思复核]({case_url})。"
                )
    freeze = P / "asset_freeze.json"
    if freeze.is_file():
        v = read(freeze)
        book_url = ("../../" if done else "../../../../") + "assets/fd9_qwen/L-T.md"
        rules_url = ("" if done else "../../") + "learned_rules.zh.md"
        out.extend(
            [
                "",
                f"本地整理器经原作者的阶段编辑规则留下 {v['entries']} 条，完整通用文字见 [L-T 手册]({book_url}) 和[六条内容的中文释义]({rules_url})。",
            ]
        )
        for key, src in v["provenance"].items():
            out.append(f"- {key} 源于 {', '.join(src)}。")
        if v["arms"]["K"]["system_sha256"] == v["arms"]["L-T"]["system_sha256"]:
            out.extend(
                [
                    "",
                    "K 与 L-T 的实际系统提示字节相同。两组的配对差异只反映独立抽样和执行波动，无法估计新增经验的作用。",
                ]
            )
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
    if any(z["sealed"] for z in g.values()):
        out.extend(
            [
                "",
                "以下中位数按已封存轨迹计算。输入 token 累加同一题多轮实际请求，每题墙钟从启动计至落盘。",
                "",
                "| 组 | 决策轮 | 搜索 | 阅读 | 模型输入 token | 生成 token | 每题分钟 |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for arm, z in g.items():
            stats = z["resources"]
            wall = stats["seconds"]["median"]
            out.append(
                "| "
                + arm
                + " | "
                + " | ".join(
                    fmt(stats[k]["median"])
                    for k in (
                        "turns",
                        "search",
                        "read",
                        "actor_input_tokens",
                        "actor_output_tokens",
                    )
                )
                + " | "
                + fmt(wall / 60 if wall is not None else None)
                + " |"
            )
        out.extend(
            [
                "",
                "| 组 | 自然终答 | 预算终答 | 容量终答 | 已封存但无普通终答 | 有投影的实发请求 | 工具错误 |",
                "|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for arm in g:
            rr = [r for r in slots if r["arm"] == arm and r["sealed"]]
            out.append(
                f"| {arm} | {sum(r['status'] == 'completed' for r in rr)} | {sum(r['status'] == 'budget_final' for r in rr)} | {sum(r['status'] == 'context_final' for r in rr)} | {sum(not r['ordinary_terminal'] for r in rr)} | {sum(r['projected_actual_requests'] for r in rr)} | {sum(r['tool_errors'] for r in rr)} |"
            )
    out.extend(
        [
            "",
            "N 没有手册，K 只有固定阶段指导，F 是作者完整手册，L-T 是固定指导加上本轮冻结的经验。四组都使用相同的搜索、分页阅读和执行修复。每题每组只做一次，种子由各自的逻辑请求编号固定，配对差异会包含采样波动。表中有据要求存在可回查到本臂工具回包及原语料的字段引文。",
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
        by = {(v["case"], v["arm"]): v for v in slots}
        for ref in ("K", "F"):
            aided = []
            lost = []
            for case in sorted({v["case"] for v in slots}):
                left, right = by[case, "L-T"], by[case, ref]
                if (
                    left["correct"] is True
                    and right["correct"] is False
                    and left["field"] == "supported"
                ):
                    aided.append(case)
                if (
                    right["correct"] is True
                    and left["correct"] is False
                    and right["field"] == "supported"
                ):
                    lost.append(case)
            out.append(
                f"相对 {ref}，L-T 的有据救回为 {len(aided)} 道（{'、'.join(aided) or '无'}）。对照组答对且有字段证据、L-T 答错的退化为 {len(lost)} 道（{'、'.join(lost) or '无'}）。"
            )
        named = [(v["case"], sorted({rule for x in v["links"] for rule in x["frozen_rules"]}))
                 for v in checks.get("supported_primary_rescues_with_local_review_links", []) if v["links"]]
        if named:
            names = "，".join(case + "（" + "、".join(bullets) + "）" for case, bullets in named)
            out.append(
                f"在有字段证据的主比较救回中，本地配对审阅同时列出真实 L-T 工具步骤和手册条目的有 "
                f"{len(named)} 道，分别为 {names}。具体动作和对照见[逐例复核](qualitative_cases.md)。"
            )
        if len(named) < 2:
            out.append("按事前条件，有据救回且能关联实发步骤与条目的独立题不足两道。"
                       "现有逐例回执不足以确认达到了事前约定的探索信号。")
        else:
            out.append("至少两道独立题具备有据救回以及可查的步骤和条目编号。"
                       "这给出了可逐例研究的线索。模型引用条目和事件，仍不能单独证明该条经验导致了救回。")
        ci = matched["conservative_paired95"]
        if ci:
            out.append(f"主比较的保守 95% 配对差值区间为 {ci[0]:.1%} 至 {ci[1]:.1%}。")
        out.append(
            "逐题精读同时追踪字段首次出现的位置、原文到终答时是否仍然可见、后续行动及对应条目。冻结文本来自异模型历史，没有同前缀干预，单条文字的因果贡献仍无法分离。作者完整手册有不同的学习数据量。"
        )
        out.append(
            f"这个数据集能提供真实可对照的搜索路径，但来源端能进入整理的成败对照集中在 {distinct} 道题，独立验证端一题就占 {1 / 24:.1%}。稀少行为适合逐案核对，对小幅正确率变化的判断则受样本量限制。"
        )
    grading = checks.get("validation_evidence_grading_coverage", {})
    if grading.get("checked"):
        out.append(
            f"已逐字对照 {grading['checked']} 条独立轨迹的证据评审输入与本臂回包。"
            f"{grading['grades_with_unsubmitted_observations']} 条有部分真实观察未送达评审，"
            f"{grading['grades_with_technical_evidence_fault']} 条的证据评审出现技术异常。"
            f"另有 {grading['grades_with_field_support_downgraded_after_quote_check']} 条的字段被模型判为有据，"
            "经逐字引文核对后保留为待定。"
            f"有 {grading['grades_with_complete_relations_downgraded_after_quote_check']} 条被模型判为关系完整，"
            "其引文未同时核实目标字段和所需关系，关系标签保留为待定。[评分覆盖明细](grader_coverage.redacted.jsonl)"
        )
    if cal := checks["calibration_of_old_labels"]:
        out.append(
            f"对 {len(cal)} 条固定历史回执校准本地评分。正误标签与旧评分相同 {sum(v['historical']['correct'] == v['local']['correct'] for v in cal)} 条，字段支持相同 {sum(v['historical']['field'] == v['local']['field'] for v in cal)} 条，关系标签相同 {sum(v['historical']['relations'] == v['local']['relations'] for v in cal)} 条。旧标签也可能有误。"
        )
    if supplement := checks.get("unsupported_correct_calibration_supplement"):
        same = supplement["rows"]
        out.append(
            f"另对原 90 条中全部两条「历史答对、字段缺据」回执作盲评补查。两条均属 S28，正误与旧标签一致 {sum(v['historical']['correct'] == v['local']['correct'] for v in same)}/2，字段标签一致 {sum(v['historical']['field'] == v['local']['field'] for v in same)}/2。这两次复核与原八条分别报告。"
        )
    if checks["calibration_of_old_labels"]:
        out.extend(["", "### 旧回执逐条校准", "",
                    "| 组别 | 来源 | 正误（旧 → 本地） | 字段（旧 → 本地） | 关系（旧 → 本地） |",
                    "|---|---|---|---|---|"])
        cohorts = [("原八条", checks["calibration_of_old_labels"])]
        if additional := checks.get("unsupported_correct_calibration_supplement"):
            cohorts.append(("两条补查", additional["rows"]))
        terms = {"supported": "有据", "unsupported": "缺据", "uncertain": "待定",
                 "complete": "齐全", "partial": "部分"}
        for cohort, cases in cohorts:
            for case in cases:
                old, local = case["historical"], case["local"]
                fields = [f"{terms.get(old[k], old[k])} → {terms.get(local[k], local[k])}"
                          for k in ("field", "relations")]
                out.append(f"| {cohort} | {case['source']} | {outcome(old['correct'])} → "
                           f"{outcome(local['correct'])} | {fields[0]} | {fields[1]} |")
        declined = [a.removeprefix("qwen-cal-") for a in checks.get(
            "old_calibration_field_support_downgraded_after_quote_check", [])]
        if declined:
            out.append(f"旧回执中有 {len(declined)} 条的字段被本地模型判为有据，"
                       f"但没有相应的逐字字段引文通过核验，实际标签为待定（{'、'.join(declined)}）。")
        for name, label in (("original_eight", "原八条"), ("supplement", "两条补查")):
            members = {r["source"] for r in checks["historical_judge_prompt_replay"] if r["cohort"] == name}
            relation_changes = sorted(members.intersection(checks["old_calibration_relations_downgraded_after_quote_check"]))
            if members:
                out.append(f"{label}中有 {len(relation_changes)} 条的本地评审输出写作关系完整，"
                           f"逐字核验时缺少目标字段或关系引文，最终记为待定（{'、'.join(relation_changes) or '无'}）。")
            both = [r for r in checks.get("historical_judge_prompt_replay", [])
                    if r["cohort"] == name and r.get("identical_official_messages")
                    and all(r.get("ordinary_parse_success", [])) and "identical_normalized_extraction" in r]
            if both:
                changed = [r["source"] for r in both if r["historical_correct"] != r["local_correct"]]
                diff = sum(not r["identical_normalized_extraction"] for r in both)
                out.append(f"{label}中，两个模型都实际判分、官方提示完全相同且都返回可解析结果的有 "
                           f"{len(both)} 条。其中 {diff} 条抽出的答案文字经规范化后仍不同，"
                           f"{len(changed)} 条的正误标签不同（{'、'.join(changed) or '无'}）。")
    out.extend(
        [
            "",
            "## 运行与费用",
            "",
            f"本轮本地账本有 {c['unique_requests']:,} 个逻辑请求，收到并落盘 {c['received']:,} 个身份相符的服务响应，其中包含输出因长度而结束的回包。输入 {c['prompt_tokens']:,} token，生成 {c['generated_tokens']:,} token。新增远程模型请求 {c['new_remote_model_requests']} 笔，新增远程 API 费用 US${c['new_remote_api_cost_usd']:.2f}。既有 DeepSeek 的 1,658 笔、US$3.35603517 单列。电耗未计量。",
            "",
            f"已有时间戳的本地模型请求墙钟并集为 {rt['model_request_wall_union_s'] / 3600:.2f} 小时。操作累计时间、各角色预填充和生成速度、加载时间及采样内存见 [运行指标](runtime_metrics.json)。",
        ]
    )
    if span := rt.get("first_to_latest_completed_formal_request"):
        out.append(
            f"从第一笔已完成的正式请求开始，到最近一笔正式回执落盘，实际经过 "
            f"{span['wall_s'] / 3600:.2f} 小时，其中模型请求占用 {span['model_service_wall_union_s'] / 3600:.2f} 小时。"
            "这个区间包括工具执行、阶段切换和等待，排除了前面的部署预检。"
        )
    if done:
        ordinary = sum(r["ordinary_terminal"] for r in slots)
        supported = sum(r["correct"] is True and r["field"] == "supported" for r in slots)
        projected = sum(r["full_trajectories_with_projection"] for r in g.values())
        out.extend(["", "## 本机可承担的研究", "",
                    f"四组共封存 96 条首答，其中有普通终答的 {ordinary} 条，答对且有已核字段引文的 "
                    f"{supported} 条，实际用过旧消息投影的 {projected} 条。"
                    "本机能够承担已验证的搜索、读页、整理和逐题复核。"
                    "长轨迹的可用范围受单槽容量、实际生成速度和裁判引用准确性影响。"
                    "后续在这种硬件上研究经验迁移，应把每个判断追溯到已见原文，并单列技术未知及实际墙钟。"])
    else:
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
    field_labels = {"supported": "有据", "unsupported": "无据", "uncertain": "待定"}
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
            summary = (f"{side['arm']} 作答{outcome(row['correct'])}，字段支持判为{field_labels[row['field']]}。"
                       f"搜索 {row['search']} 次，阅读 {row['read']} 次，终止状态为 {row['status']}。")
            if first:
                pos = (
                    f"搜索第 {first['rank']} 名"
                    if first["rank"] is not None
                    else f"阅读第 {first['page']} 页"
                )
                visibility = {
                    True: "终答时仍能看到这段引文",
                    False: "终答时已看不到这段引文",
                    None: "终答时的可见性无法判定",
                }[first["visible_on_final"]]
                summary += (
                    f"评审引用的字段原句逐字见于操作 {first['step']} 的{pos}，{visibility}。"
                )
                counterpart = side["same_field_in_other_arm"]
                hit = counterpart["first_search_returning_same_doc"]
                page = counterpart["first_read_of_same_doc"]
                matched = counterpart["first_same_doc_observation_with_exact_quote"]
                if hit:
                    summary += f"另一组在操作 {hit['step']} 的第 {hit['rank']} 名也搜到该文档。"
                    if page:
                        summary += f"另一组在操作 {page['step']} 打开了该文档的第 {page['page']} 页。"
                if matched:
                    summary += f"同一字段引文的原字句在另一组操作 {matched['step']} 的该文档回包中也已出现。"
                    on_final = counterpart["exact_quote_visible_in_other_final_from_same_doc"]
                    if on_final is not None:
                        summary += ("另一组作答时仍可见此句。" if on_final else "另一组作答时的该文档回包已不含该原句。")
                else:
                    summary += "在另一组收到的该文档正文或片段中，未逐字匹配到这条字段引文。"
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
                "检索位置表示该组有机会读到这份文档。引文位置表示原句确实出现。字段支持还取决于本地评审对原句与目标字段关系的判断。",
                "",
            ]
        )
    return "\n".join(title).rstrip() + "\n"
