"""Render the case-level human assessment beside exact paired chronology."""

from collections import defaultdict
from alf3_common import R, lines, read, write_text

KINDS = [
    "",
    "取一件目标并放到指定位置",
    "持指定物品在亮灯处查看",
    "清洗目标并放到指定位置",
    "加热目标并放到指定位置",
    "冷却目标并放到指定位置",
    "把两件不同目标放到同一指定容器",
]
EVENTS = {
    "target_pickup": "拾取目标",
    "target_delivery": "交付目标",
    "first_delivery_of_instance": "首次交付该实例",
    "same_instance_redelivery": "再次交付旧实例",
    "pickup_after_delivery": "取回已交付实例",
    "target_treatment": "完成要求的处理",
    "treated_instance_delivery": "交付已处理的同一实例",
    "wrong_pickup": "拾取非目标",
    "wrong_treatment": "处理非目标",
    "wrong_delivery": "放置非目标",
    "wrong_destination": "目标放错地点",
    "other_treatment_of_target": "处理方式与任务要求不同",
    "official_win": "官方胜",
    "switch_on": "开灯",
    "switch_off": "关灯",
    "new_location": "首次到达该处",
    "new_target_mentioned": "新见目标",
    "ordinary_goal_satisfied": "普通回包已支持终局条件",
}
CATS = {
    "both_fail": "同败",
    "both_win": "同胜",
    "rescue": "救回",
    "regression": "退化",
    "unknown": "未知",
}
REPLY = {
    "take": "拾取确认",
    "place": "放置确认",
    "clean": "清洗确认",
    "cool": "冷却确认",
    "heat": "加热确认",
    "toggle": "开关确认",
    "arrive": "到达",
    "nothing_happens": "被拒",
    "look": "观察",
    "open": "打开",
    "close": "关闭",
    "inventory": "物品栏",
    "other_official_text": "普通说明",
    "description": "描述",
    "inspect": "检查",
    "format": "格式反馈",
    "stop": "主动结束",
}


def state_text(s):
    if s is None:
        return "仅原普通对话"

    def val(x):
        return "未确认" if not x else f"{x[0]}（第{x[1]}步）"

    notes = [f"持物 {val(s['holding'])}，位置 {val(s['location'])}"]
    target = ", ".join(s["targets"]) or "尚未见到目标实例"
    notes.append("已见目标 " + target if s["targets"] else target)
    if s["treatments"]:
        notes.append(
            "已确认处理 "
            + ", ".join(o + " " + op + " @" + str(d) for o, op, d in s["treatments"])
        )
    if s["placements"]:
        notes.append(
            "已确认放置 "
            + ", ".join(o + " → " + val(site) for o, site in s["placements"].items())
        )
    if s["lamps"]:
        notes.append("开关 " + ", ".join(o + " " + v[0] for o, v in s["lamps"].items()))
    notes.append("上次回包 " + s["last_feedback_class"])
    return "，".join(notes)


def anchor_text(e):
    if e is None:
        return "此前已终止"
    return f"第 {e['d']} 决策 \x60{e['action'] or '无环境动作'}\x60，{REPLY.get(e['feedback'], e['feedback'])}"


def five(e):
    return (
        "、".join(
            str(x["d"])
            + "步"
            + "/".join(
                EVENTS.get(t, t)
                for t in x["events"]
                if t
                not in (
                    "new_location",
                    "new_target_mentioned",
                    "ordinary_goal_satisfied",
                )
            )
            for x in e["goal_next_five"]
        )
        or "未见物体操作或获胜"
    )


def build():
    pairs = lines(R / "paired_evidence.jsonl")
    by = defaultdict(list)
    for p in pairs:
        by[p["case"]].append(p)
    observed = defaultdict(lambda: defaultdict(set))
    for e in lines(R / "object_events.redacted.jsonl"):
        roles = observed[e["run"].split("-")[0]]
        tags = set(e["events"])
        if tags & {"target_pickup", "target_delivery", "target_treatment"}:
            roles["已实际操作的目标实例"].add(e["confirmed_obj"])
        if "target_delivery" in tags:
            roles["已实际完成目标放置的接收处"].add(e["confirmed_with"])
        if "target_treatment" in tags:
            roles["已实际完成所需处理的设备"].add(e["confirmed_with"])
    notes = read(R / "case_review_notes.json")
    assert set(notes) == set(by), set(notes) ^ set(by)
    text = [
        "# 新游戏的配对成败证据",
        "",
        "收录五项比较的所有胜负不一致游戏，另列 ST−S 按题号最早的三个同胜、三个同败及全部初始异常或行为指标漏记游戏。一次操作获确认、目标是否推进、官方获胜三者分别记录。表内是游戏内一致的匿名实体，d 表示原始决策号。",
        "",
        "第一处分歧按实际派发命令或非动作类型界定。共同前缀要求此前普通输出和环境回包一致。同一完整回包可能由不同普通历史到达。五步窗口从所列动作起计算，提前终止时截短。拒绝恢复的正式指标另从拒绝后的下一步起算。",
        "",
        "R3 指同一命令连续至少三次被拒，S3 指连续至少三次原地查看并得到相同回包。E1 表示动作和回包的差异已经核实，E2 还要求当步可见事实与实际目标推进或遗漏吻合。E3-local 只用于四个固定旧前缀的一步对照。",
        "",
    ]
    for c, ps in sorted(by.items()):
        n = notes[c]
        text += [f"## {c}　{KINDS[ps[0]['kind']]}", "", n["finding"], ""]
        facts = [
            label + " " + "、".join(sorted(items))
            for label, items in observed[c].items()
        ]
        text += [
            "本题四条独立轨迹的肯定回包中，"
            + ("，".join(facts) if facts else "没有确认过目标实例的拿取、所需处理或交付")
            + "。编号对应本题内的同一实体。",
            "",
        ]
        if ps[0]["initial_anomaly"] or ps[0]["metric_mismatch"]:
            tags = []
            if ps[0]["initial_anomaly"]:
                tags.append("本题列入起始事实异常敏感性")
            if ps[0]["metric_mismatch"]:
                tags.append(
                    "旧顺序指标漏记或普通行为链不全的胜局 "
                    + ", ".join(ps[0]["metric_mismatch"])
                )
            text += ["。".join(tags) + "。", ""]
        sides = {s["run"]: s for p in ps for s in p["sides"]}
        text += [
            "| 运行 | 官方结果／环境动作 | 首次确认的目标子步骤（决策号） | 连续停滞或错物 |",
            "|---|---|---|---|",
        ]
        for run, s in sorted(sides.items()):
            goal = (
                "、".join(
                    EVENTS.get(k, k) + str(v)
                    for k, v in s["positive_goal"].items()
                    if v is not None
                )
                or "无"
            )
            trouble = [
                z["type"] + " 连续 " + str(z["length"]) + " 步" for z in s["strong"]
            ]
            trouble += [
                EVENTS.get(k, k) + " " + str(v) + " 次"
                for k, v in s["wrong_counts"].items()
            ]
            if s["old_unseen"]:
                trouble.append("未见旧编号被拒 " + str(s["old_unseen"]) + " 次")
            text.append(
                f"| {run} | {'胜' if s['won'] else '败'}／{s['steps']} | {goal} | {'、'.join(trouble) or '无上述事件'} |"
            )
        text += [""]
        for run, s in sorted(sides.items()):
            if not run.endswith(("-S", "-ST")):
                continue
            ds = n.get("anchors", {}).get(run)
            z = (
                next((x for x in s["anchors"] if x["d"] == ds), None)
                if ds is not None
                else next(
                    (
                        x
                        for x in s["anchors"]
                        if set(x["object_events"])
                        & {
                            "target_treatment",
                            "wrong_treatment",
                            "wrong_pickup",
                            "pickup_after_delivery",
                            "target_pickup",
                            "target_delivery",
                        }
                    ),
                    None,
                )
            )
            if z is None:
                z = next(iter(s["anchors"]), None)
            if z is None:
                continue
            text.extend(
                [
                    f"**{run}** 在第 {z['d']} 决策前看到的记录显示，{state_text(z['pre_action_state'])}。实际为{anchor_text(z)}。从该步起的窗口中，{five(z)}。",
                    "",
                ]
            )
        for p in ps:
            left, right = p["sides"]
            z = p["first_pair"]
            last = p["same_full_reply_different_history_first"]
            text.append(
                f"**{p['pair']}（{CATS[p['category']]}）**　相同普通前缀 {p['ordinary_prefix_decisions']} 轮。"
            )
            if z:
                text.append(
                    f"{left['run']} 为 {anchor_text(z[0])}，{right['run']} 为 {anchor_text(z[1])}。"
                )
                if all(z):
                    text.append(
                        f"{left['run']} 的五步窗中，{five(z[0])}。{right['run']} 的五步窗中，{five(z[1])}。"
                    )
            if last:
                text.append(
                    f"另有相同完整回包但先前经历不同的分歧，分别在 {left['run']} 第 {last[0]['d']} 步、{right['run']} 第 {last[1]['d']} 步。"
                )
            else:
                text.append(
                    "没有找到完整前置回包相同、普通历史不同且动作又分歧的位置。"
                )
            text.append("")
        text += [n["interpretation"], ""]
    text += [
        "[所有配对的回执哈希、前状态和后续五步](paired_evidence.jsonl) · [逐步实例证据](object_events.redacted.jsonl) · [实际目标与异常核查](goal_audit.json)",
        "",
    ]
    write_text(R / "qualitative_cases.md", "\n".join(text))


if __name__ == "__main__":
    build()
