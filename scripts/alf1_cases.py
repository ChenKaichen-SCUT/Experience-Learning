"""Build a trace-indexed card for each game and an evidence register after final verification."""

import json
from collections import defaultdict
from alf1_common import FAILS, R, read
from analyze_alf0 import jsonl
from experiment_runtime.scheduler import publish_bytes

NAMES = [
    "",
    "单物放置",
    "灯下查看",
    "清洗后放置",
    "加热后放置",
    "冷却后放置",
    "双物放置",
]
GOALS = {
    "target_pickup": "拿到目标物",
    "required_processing": "完成题目要求的处理",
    "target_placed_in_requested_destination": "把目标放在指定位置",
    "lamp_used_while_holding_target": "持有目标物时使用指定灯",
    "official_win": "官方判胜",
    "newly_available_target_pickup": "获得新出现的目标取物机会",
}
FEEDBACK = {
    "format": "收到中性格式反馈，未派发",
    "stop": "主动停止，未派发",
    "nothing_happens": "环境拒绝",
    "arrive": "到达",
    "take": "拿起",
    "place": "放下",
    "open": "打开",
    "close": "关闭",
    "clean": "清洗",
    "heat": "加热",
    "cool": "冷却",
    "toggle": "使用设备",
    "inventory": "报告库存",
    "look": "观察",
    "inspect": "描述对象",
    "description": "返回描述",
}


def load_lines(n):
    return [json.loads(line) for line in (R / n).read_bytes().splitlines()]


def md(path, lines):
    publish_bytes(R / path, ("\n".join(lines).rstrip("\n") + "\n").encode())


def effect(e):
    return "、".join(GOALS[x] for x in e["goal_events"]) or FEEDBACK.get(
        e["feedback"], "返回观察"
    )


def role_action(e):
    label = e["action"] or {"format": "格式无效", "stop": "STOP"}.get(
        e["feedback"], e["feedback"]
    )
    return f"第 {e['d']} 步 `{label}`（{effect(e)}）"


def reference(e):
    return dict(
        run=e["run"],
        decision=e["d"],
        action=e["action"],
        feedback=e["feedback"],
        listed=e["listed"],
        goal_events=e["goal_events"],
        before_sha256=e["before_sha256"],
        receipt=e["event_file_sha256"],
    )


def evidence(rows, traces, packets, menus, prefixes):
    rules = [
        (
            "repeated_refusal",
            "反复提交同一条已被拒的命令",
            lambda r, es: es[r["longest_rejected_command"]["start"] - 1]
            if r["longest_rejected_command"]["length"] >= 3
            else None,
            "连续至少三步命令哈希相同且都返回 Nothing happens.。动作原文、前置菜单和拒绝回包可复核。",
            "同一拒绝回包缺少原因；命令语法、所指物体、位置或手中物品都可能影响可执行性。",
        ),
        (
            "adjust_after_refusal",
            "被拒后换用当步可执行的命令",
            lambda r, es: next(
                (
                    b
                    for a, b in zip(es, es[1:])
                    if a["nothing"]
                    and b["listed"]
                    and a["command_sha256"] != b["command_sha256"]
                ),
                None,
            ),
            "下一步从不同命令得到当步合法选项。能改变动作不保证换到与目标有关的动作。",
            "需检查改动后有无实际子目标与最终胜利。",
        ),
        (
            "legal_stagnation",
            "连续合法操作时可观察的环境状态保持相同",
            lambda r, es: es[r["longest_legal_stagnation"]["start"] - 1]
            if r["longest_legal_stagnation"]["length"] >= 3
            else None,
            "连续至少三步菜单内操作，前后观察、排序菜单、分数与胜负均相同。",
            "表面反馈存在观察盲区；有目的的折返、重新查看已改变的场景仍可能有用。",
        ),
        (
            "canonical_mismatch",
            "自由命令超出官方规范写法且实际被拒",
            lambda r, es: next(
                (e for e in es if e["nothing"] and e["ordinary_template"] is False),
                None,
            ),
            "依官方文本模板做保守字符串检查，并要求当步真拒绝；实体槽是宽松匹配。",
            "符合模板仍可能在当前状态不可执行；只看写法不能解释最终胜负。",
        ),
        (
            "hand_condition",
            "手中有物时尝试取目标，被拒且菜单无取物动作",
            lambda r, es: next(
                (e for e in es if e["hand_precondition_evidence"]), None
            ),
            "此前有肯定取物回包、尚无放下回包，当步允许放下手中物品。官方 PickupObject 要求手空。",
            "物体是否仍在眼前、容器是否打开及路线差异也可能影响结局；现场没有替模型执行清手。",
        ),
        (
            "lost_opportunity",
            "同一条曾可执行的命令后来被拒",
            lambda r, es: next(
                (e for e in es if e["was_available_earlier"] and e["nothing"]), None
            ),
            "同一轨迹中该命令原文曾列在实际官方菜单，后来不在菜单且执行被拒。",
            "观察变化可来自位置、所持实例或设备状态，不能仅凭往返断言模型忘记目标。",
        ),
        (
            "new_target",
            "形成真实取物机会后完成对应子目标",
            lambda r, es: next(
                (e for e in es if "target_pickup" in e["goal_events"]), None
            ),
            "正向取物回包确认对象实例，引用第一个实际目标取物事件。",
            "找到并拿到目标仍可能在处理、运输或第二件物体处失败。",
        ),
        (
            "revisit_after_delivery",
            "放妥第一件后折返，再交付另一实例",
            lambda r, es: between_deliveries(es),
            "两次实际放置的目标编号不同，中间存在官方确认的重复到达。",
            "一次重复到达也可能只是走回原处；需核对后续第二件的交付。",
        ),
    ]
    result = []
    for key, title, extract, interpret, other in rules:
        observed = defaultdict(list)
        for r in rows:
            e = extract(r, traces[r["run"]])
            if e:
                observed[r["case"]].append({**reference(e), "outcome": r["status"]})
        wins = [x for hits in observed.values() for x in hits if x["outcome"] == "won"]
        failures = [
            x for hits in observed.values() for x in hits if x["outcome"] in FAILS
        ]
        result.append(
            dict(
                candidate=key,
                description=title,
                level="D1" if observed else "unobserved",
                denominator_games=30,
                observed_games=len(observed),
                observed_runs=len(wins) + len(failures),
                winning_games=sorted({r["run"][:3] for r in wins}),
                failing_games=sorted({r["run"][:3] for r in failures}),
                locations_by_game=dict(observed),
                concrete_observation=interpret,
                alternative=other,
                transfer_evidence="本轮没有学习或独立迁移测试。",
            )
        )
    for p in packets:
        if p["classification"] != "mixed":
            continue
        samples = [
            (c, m)
            for c in p["comparisons"]
            for m in c["opportunities"]
            if m["same_full_return"]
        ]
        result.append(
            dict(
                candidate="natural_matched_opportunity",
                case=p["case"],
                level="D2" if samples else "D0",
                observed="同一起点下有自然胜负；在相同完整可观察回包确实有成功侧已采用的目标相关行动。"
                if samples
                else "同一起点下有自然胜负，尚缺两侧在相同回包上的目标推进机会证据。",
                evidence=[
                    dict(win_run=c["shortest_win"], failure_run=c["failure"], **m)
                    for c, m in samples
                ],
                alternatives="布局已固定；采样路线、早先发现目标与剩余预算可能仍不同。参见完整证据包与行动干预。",
            )
        )
    for m in menus:
        if "free" in m:
            result.append(
                dict(
                    candidate="menu_visibility",
                    case=m["case"],
                    role=m["role"],
                    level="D3",
                    paired_result=m["outcome"],
                    observed=dict(
                        delta_off_menu_refused=m["delta_rejected"],
                        free=m["free"]["first_target_progress"],
                        menu=m["menu"]["first_target_progress"],
                    ),
                    alternative="输入增加了菜单和说明，改变信息量及长度；一对同种子续跑不能单独证明跨游戏收益。",
                )
            )
    for d in prefixes:
        if "arms" in d:
            result.append(
                dict(
                    candidate="matched_single_action",
                    case=d["case"],
                    decision=d["decision"],
                    level="D3",
                    evidence={
                        a: dict(
                            status=s["status"],
                            forced=s["forced"],
                            remaining=s["remaining_decisions_after_force"],
                        )
                        for a, s in d["arms"].items()
                    },
                    alternative="每个动作只有一次配对续跑；没有训练模型自行选择该动作。",
                )
            )
    goal = read(R / "goal_audit.json")["observed_clean_only_win"]
    result.append(
        dict(
            candidate="official_goal_already_partly_satisfied",
            case="B13",
            level="D1",
            evidence=goal,
            observed="同一物体在初始数据中有两个容器关系。从另一个容器取物并清洗后官方判胜，未执行放置。",
            alternative="这是任务初始条件带来的捷径。B20 也有类似的初始条件，三次均输。只凭赢分不能把完整处理流程归因给经验。",
        )
    )
    return result


def between_deliveries(es):
    placements = [e for e in es if e["distinct_target_delivered"]]
    if len(placements) < 2:
        return None
    return next(
        (
            e
            for e in es
            if e["revisit"] and placements[0]["d"] < e["d"] < placements[-1]["d"]
        ),
        None,
    )


def build():
    rows = load_lines("task_results.jsonl")
    main = [r for r in rows if r["phase"] in {"core", "reserve"}]
    lookup = {r["run"]: r for r in rows}
    traces = defaultdict(list)
    for e in load_lines("behavior_events.redacted.jsonl"):
        traces[e["run"]].append(e)
    cases = load_lines("case_packets.jsonl")
    menus = load_lines("menu_pairs.jsonl")
    prefixes = load_lines("prefix_interventions.jsonl")
    jsonl(
        R / "learning_opportunities.jsonl",
        evidence(main, traces, cases, menus, prefixes),
    )
    out = [
        "# 30 道独立训练游戏的成败记录",
        "",
        "每个编号是一道游戏。按重复编号给出所有结局，括号中为实际环境步。最短胜利和最早失败用来定位具体动作。代表轨迹的选择只用于阅读，所有尝试都计入主结果。操作后的“拒绝”表示官方回复 `Nothing happens.`。[完整两两比较](pair_results.jsonl) · [证据包](case_packets.jsonl) · [逐步回执指纹](behavior_events.redacted.jsonl)",
        "",
    ]
    for p in cases:
        rs = [lookup[a["run"]] for a in p["attempts"]]
        wins = sorted(
            [r for r in rs if r["status"] == "won"],
            key=lambda r: (r["decisions"], r["steps"], r["repeat"]),
        )
        fails = sorted(
            [r for r in rs if r["status"] in FAILS], key=lambda r: r["repeat"]
        )
        out.extend([f"## {p['case']}　{NAMES[p['kind']]}", ""])
        line = "，".join(
            f"r{r['repeat']} "
            + (
                "胜"
                if r["status"] == "won"
                else "败"
                if r["status"] in FAILS
                else "未知"
            )
            + f"（{r['steps']} 步）"
            for r in rs
        )
        out.extend(
            [line + f"。实际出现 {p['distinct_command_paths']} 条不同的命令序列。", ""]
        )
        if wins:
            r = wins[0]
            es = traces[r["run"]]
            goals = [e for e in es if e["goal_events"]]
            chosen = goals if len(goals) <= 5 else [goals[0], *goals[-4:]]
            text = "，".join(role_action(e) for e in chosen)
            back = between_deliveries(es)
            out.extend(
                [
                    f"{r['run']} 的可核查推进为{text}。"
                    + (
                        f"两次交付之间，第 {back['d']} 步返回了先前到过的位置。"
                        if back
                        else ""
                    ),
                    "",
                ]
            )
        if fails:
            r = fails[0]
            es = traces[r["run"]]
            rejected = r["longest_rejected_command"]
            legal = r["longest_legal_stagnation"]
            evidence_text = []
            if rejected["length"] >= 2:
                e = es[rejected["start"] - 1]
                evidence_text.append(
                    f"第 {rejected['start']}–{rejected['end']} 步连续 {rejected['length']} 次提交 `{e['action']}`，每次均被拒绝"
                )
            if legal["length"] >= 3:
                e = es[legal["start"] - 1]
                evidence_text.append(
                    f"第 {legal['start']}–{legal['end']} 步连续执行菜单内动作，观察、菜单和分数始终相同，起始动作是 `{e['action']}`"
                )
            if r["first_target_progress"]:
                e = es[r["first_target_progress"] - 1]
                evidence_text.append(f"{role_action(e)}，但最终未胜")
            elif r["first_target_option"]:
                evidence_text.append(
                    f"第 {r['first_target_option']} 步前菜单已有目标取物操作，全局未记录已完成的目标子步骤"
                )
            else:
                evidence_text.append(
                    "本次行动中没有出现已核实的目标取物菜单机会或目标子步骤"
                )
            out.extend(
                [
                    f"{r['run']} 的 {r['steps']} 个实发动作中有 {r['listed']} 个在当步菜单。"
                    + "。".join(evidence_text)
                    + "。",
                    "",
                ]
            )
        for comp in p["comparisons"]:
            pair = comp["pair"]
            actions = pair.get("first_actions")
            if actions:
                joined = "，".join(
                    f"{name} {role_action(e)}" for name, e in zip(pair["runs"], actions)
                )
                out.extend(
                    [
                        f"{comp['shortest_win']} 与 {comp['failure']} 在前 {pair['common_action_prefix']} 次决策中的解析结果相同。首处分歧两侧的实际反馈为{joined}。",
                        "",
                    ]
                )
            cand = comp["opportunities"]
            exact = next((m for m in cand if m["same_full_return"]), None)
            if exact:
                s, f = exact["success"], exact["failure"]
                out.extend(
                    [
                        f"成功侧第 {s['d']} 步的 `{s['action']}` 在失败侧第 {f['d']} 步也可执行，两个完整前回包吻合。成功侧实际获得{'、'.join(GOALS[v] for v in exact['observed_event'])}，失败侧当时使用 `{f['action']}`。"
                        + (
                            "失败侧后来也采取了这条命令。"
                            if exact["later_chosen_on_failure"]
                            else "失败侧此后没有再使用同一条命令。"
                        ),
                        "",
                    ]
                )
            else:
                out.extend(
                    [
                        "尚未找到两侧具有相同完整回包且成功侧取得已确认目标推进的状态。路线或发现目标的时机仍可能解释结局。",
                        "",
                    ]
                )
    md("case_catalog.md", out)


if __name__ == "__main__":
    build()
