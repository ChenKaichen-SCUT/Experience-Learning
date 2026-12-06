"""Publish each preregistered discordance and ordered common-outcome control with receipt anchors."""

from alf2r_common import R, lines, read, write_text

LABEL = {
    "target_pickup": "取到目标",
    "required_processing": "完成目标处理",
    "target_placed_in_requested_destination": "交付目标",
    "lamp_used_while_holding_target": "持目标用灯",
    "official_win": "官方胜",
}
CATEGORY = {
    "rescue": "救回",
    "regression": "退化",
    "both_win": "同胜",
    "both_fail": "同败",
    "unknown": "未知",
}


def goals(xs):
    return (
        "、".join(
            "第" + str(x["d"]) + "步" + "并".join(LABEL[k] for k in x["goal"])
            for x in xs
        )
        or "全程未观察到目标子步骤"
    )


def describe():
    pairs = lines(R / "paired_evidence.jsonl")
    memory = (
        {r["run"]: r for r in lines(R / "direct_memory_checks.jsonl")}
        if (R / "direct_memory_checks.jsonl").is_file()
        else {}
    )
    notes = read(R / "case_review_notes.json")
    head = [
        "# 独立新游戏的成败复盘",
        "",
        "覆盖历史臂相对 O、G 的所有胜负不一致游戏，以及各比较按游戏编号排序的前三个同胜、前三个同败和初始关系异常游戏。以下步号均为模型决策号，地点和物体使用同一游戏内一致的脱敏别名。每一对都从相同的完整 reset 开始；系统指导不同。",
        "",
        "共同前缀表示起点之后实际普通动作和回包均相同的轮数。另核对最后一条普通观察相同、完整经历不同的情形。R3 指同一动作连续三次被拒，S3 指无新信息的连续原地重复。真实示例中出现的可检验顺序为拒绝后立即成功到达新地点，五个决策内拿到目标。每对列出两组各自发生的次数。相符只能证明动作顺序可见。",
        "",
    ]
    for p in pairs:
        k = p["case"] + " " + p["comparison"]
        n = notes[k]
        left, right = p["sides"]
        head.extend(["## " + k + "（" + CATEGORY[p["category"]] + "）", ""])
        idx = p["first_action"]
        prefix = p["shared_ordinary_prefix"]
        parts = [f"共有 {prefix} 轮相同普通历史"]
        if idx is None:
            parts.append("两侧派发的动作序列一致")
        else:
            actions = [
                "\x60" + str(a["action"]) + "\x60（" + str(a["feedback"]) + "）"
                if a
                else "已终止"
                for a in p["first_pair"]
            ]
            parts.append(
                f"第 {idx} 决策首次选了不同动作，依次为 {actions[0]} 与 {actions[1]}"
            )
        head.extend(["，".join(parts) + "。", ""])
        other = p["earliest_other_history_comparison"]
        if other:
            x, y = other["left"], other["right"]
            head.extend(
                [
                    f"另有最后一条普通观察相同、此前经历不同的动作选择。例如 {left['run']} 第 {x['d']} 步选了 `{x['action']}`，{right['run']} 第 {y['d']} 步选了 `{y['action']}`。",
                    "",
                ]
            )
        for side in (left, right):
            name = side["run"]
            r = (
                "胜"
                if side["won"] is True
                else "败"
                if side["won"] is False
                else "未知"
            )
            text = f"- **{name}**　{side['steps']} 个环境动作，{r}。{goals(side['goal_sequence'])}。"
            stop = side["earliest_sustained"]
            if stop:
                text += f" 第 {stop['at']} 步首次达到 {stop['type']} 阈值，该段长 {stop['length']}。"
            if name in memory:
                count = sum(
                    r["target_taken_within_five"]
                    for r in memory[name]["recovery_motif"]
                )
                text += f" 出现上述拒绝、换地点、取目标的顺序 {count} 次。"
            head.append(text)
        head.extend(["", n["interpretation"] + "（" + n["grade"] + "）", ""])
    head += [
        "[逐步证据指纹](paired_evidence.jsonl) · [初始条件全样本审计](goal_audit.json) · [每题首次结果](per_game.jsonl)",
        "",
    ]
    write_text(R / "qualitative_cases.md", "\n".join(head))


if __name__ == "__main__":
    describe()
