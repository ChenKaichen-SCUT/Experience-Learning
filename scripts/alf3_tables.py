"""Render measured tables for the Chinese report from the sealed machine outputs."""

from alf3_common import ARMS, R, lines, read
from alf3_stats import MEASURES
from alf3_case_report import KINDS


def percent(x):
    return "未知" if x is None else f"{100 * x:.1f}%"


def diff(x):
    return "未知" if x is None else f"{100 * x:+.1f}"


def interval(two):
    return "未知" if not two else " 至 ".join(diff(v) for v in two)


def ratio(x, y):
    return f"{x}/{y}（{percent(x / y) if y else '未知'}）"


def tables():
    c = read(R / "comparison_summary.json")
    b = read(R / "behavior_summary.json")
    goal = read(R / "goal_state_metrics.json")["by_arm"]
    times = read(R / "runtime_metrics.json")
    out = {}
    t = [
        "| 组别 | 首答胜／计划 | 官方胜率 | 真败 | 技术未知／未启动 |",
        "|---|---:|---:|---:|---:|",
    ]
    for a in ARMS:
        r = c["rates"][a]
        t.append(
            f"| {a} | {r['won']}/{r['planned']} | {percent(r['planned_rate'])} | {r['lost']} | {r['unknown']}/{r['not_started']} |"
        )
    out["rates"] = "\n".join(t)
    t = [
        "| 比较 | 救回 | 退化／原胜 | 同胜／同败 | 游戏配对净差（百分点） | 类别内配对 95% 区间 | 房间等权净差 | 房间聚类 95% 区间¹ |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key in MEASURES:
        r = c["contrasts"][key]
        pair = key != "interaction"
        t.append(
            f"| {'四组交互项' if not pair else key.replace('-', ' − ')} | {len(r['rescues']) if pair else '—'} | {str(len(r['regressions'])) + '/' + str(r['reference_wins']) if pair else '—'} | {(str(len(r['both_win'])) + '/' + str(len(r['both_fail']))) if pair else '—'} | {diff(r['difference'])} | {interval(c['bootstrap95']['within_family_games'][key])} | {diff(r['equal_floor'])} | {interval(c['bootstrap95']['equal_floor_clusters'][key])} |"
        )
    out["contrasts"] = (
        "\n".join(t)
        + "\n\n¹ 房间列使每个房间布局权重相同，区间按房间整簇抽样。另提供保持游戏权重的房间聚类区间、类别等权估计和未知结局最坏／最好界。交互项在同题四组上计算，允许负值。[完整配对估计](comparison_summary.json)"
    )
    t = [
        "| 任务类型（每类 4 题） | O 胜 | T 胜 | S 胜 | ST 胜 |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in lines(R / "per_family.jsonl"):
        t.append(
            "| "
            + KINDS[row["kind"]]
            + " | "
            + " | ".join(str(row["rates"][a]["won"]) for a in ARMS)
            + " |"
        )
    out["families"] = "\n".join(t)
    t = ["| 可观察行为（正式首答） | O | T | S | ST |", "|---|---:|---:|---:|---:|"]
    for name, fn in [
        ("派发动作／模型决策", lambda a: f"{b[a]['actions']}/{b[a]['decisions']}"),
        (
            "收到过拒绝的游戏／24",
            lambda a: f"{len(b[a]['by_trigger']['R1']['games_with_segment'])}/24",
        ),
        (
            "全部拒绝／仍有下一决策的拒绝",
            lambda a: f"{b[a]['by_trigger']['R1']['segments']}/{b[a]['by_trigger']['R1']['opportunities']}",
        ),
        (
            "拒绝后下一步换命令",
            lambda a: ratio(
                b[a]["by_trigger"]["R1"]["different_command"],
                b[a]["by_trigger"]["R1"]["opportunities"],
            ),
        ),
        (
            "拒绝后下一步被接受",
            lambda a: ratio(
                b[a]["by_trigger"]["R1"]["accepted"],
                b[a]["by_trigger"]["R1"]["opportunities"],
            ),
        ),
        (
            "拒绝后五步内有目标子步骤（原口径）",
            lambda a: ratio(
                b[a]["by_trigger"]["R1"]["target_substep_5"],
                b[a]["by_trigger"]["R1"]["opportunities"],
            ),
        ),
        (
            "拒绝后五步内有新增实例进展或重新满足完整目标",
            lambda a: ratio(
                b[a]["by_trigger"]["R1"]["new_confirmed_progress_5"],
                b[a]["by_trigger"]["R1"]["opportunities"],
            ),
        ),
        (
            "拒绝后五步内成功操作了非目标物体",
            lambda a: ratio(
                b[a]["by_trigger"]["R1"]["wrong_object_5"],
                b[a]["by_trigger"]["R1"]["opportunities"],
            ),
        ),
        (
            "同命令连续被拒至少三次，涉及游戏",
            lambda a: len(b[a]["by_trigger"]["R3"]["games_with_segment"]),
        ),
        (
            "原地查看至少三次、回包相同，涉及游戏",
            lambda a: len(b[a]["by_trigger"]["S3"]["games_with_segment"]),
        ),
        ("全程无明确拒绝的胜局", lambda a: len(b[a]["won_without_refusal"])),
        (
            "拿到正确实例的游戏／其中首次拾取中位决策号",
            lambda a: f"{b[a]['first']['target_pickup']['games']} / {b[a]['first']['target_pickup']['conditional_median']}",
        ),
        (
            "成功拿非目标物体，次数／游戏",
            lambda a: f"{goal[a]['wrong_pickup']['events']}/{goal[a]['wrong_pickup']['games']}",
        ),
        (
            "成功处理非目标物体，次数／游戏",
            lambda a: f"{goal[a]['wrong_treatment']['events']}/{goal[a]['wrong_treatment']['games']}",
        ),
        (
            "成功放置非目标物体，次数／游戏",
            lambda a: f"{goal[a]['wrong_delivery']['events']}/{goal[a]['wrong_delivery']['games']}",
        ),
        (
            "再次交付同一目标，次数／游戏",
            lambda a: f"{goal[a]['same_instance_redelivery']['events']}/{goal[a]['same_instance_redelivery']['games']}",
        ),
        (
            "取回已交付的目标，次数／游戏",
            lambda a: f"{goal[a]['pickup_after_delivery']['events']}/{goal[a]['pickup_after_delivery']['games']}",
        ),
        (
            "与旧编号命令完全相同，次数／游戏",
            lambda a: f"{b[a]['old_numbered_matches']}/{b[a]['old_numbered_games']}",
        ),
        (
            "其中有本局未见操作数且被拒，次数／游戏",
            lambda a: f"{b[a]['old_unseen_rejections']}/{len(b[a]['old_unseen_games'])}",
        ),
    ]:
        t.append("| " + name + " | " + " | ".join(str(fn(a)) for a in ARMS) + " |")
    out["behavior"] = "\n".join(t)
    t = [
        "| 正式组别 | 输入 token | 生成 token | 重复呈现的状态 token² | 最大模型输入 | 每局墙钟 P50／P90（秒） |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for a, r in times["formal_by_arm"].items():
        t.append(
            f"| {a} | {r['sums']['input_tokens']:,} | {r['sums']['output_tokens']:,} | {r['sums']['state_tokens']:,} | {r['max_input']} | {r['per_run_wall_s']['median']:.1f}／{r['per_run_wall_s']['p90']:.1f} |"
        )
    out["time"] = (
        "\n".join(t)
        + "\n\n² 状态 token 按每步本地分词、单独编码求和。模板连接边界和采样出的轨迹长度均影响完整输入，各臂 token 差额不能直接视作摘要的净开销。"
    )
    return out
