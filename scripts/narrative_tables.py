"""Render the reconciliation tables from audit outputs (no external services)."""

from common import REPORT, write


def render(inventory, profile):
    checks = inventory["accuracy_checks"]
    text = [
        "# 数据对账",
        "",
        "作者将同一个模型和方法在一道题上的一次评估作为一条记录。评分器判定答案，随后另一套标注流程为每条错轨迹指定一个主要家族。论文说明失败家族来自单个 LLM 标注者。以下的“对”均指原论文配置的判对结果。",
        "",
        "## 题目与文件",
        "",
        "从官方六个 Parquet 分片仅读取页脚与题号列。三个集合互斥，所有发布的失败题号都在最后一个集合里。哈希的输入是按字符串排序、无多余空白的 UTF-8 JSON 数组。",
        "",
        "| 划分 | 唯一题数 | SHA-256 |",
        "|---|---:|---|",
    ]
    for key, title in (
        ("learn", "学习"),
        ("validation", "验证"),
        ("evaluation", "最终评估"),
    ):
        row = inventory["split_fingerprints"][key]
        text.append(f"| {title} | {row['n']} | {row['sha256']} |")
    text.extend(
        [
            "",
            "59 个发布文件包含 21 对 details / summary、16 份原经验和一份数据卡。"
            "12 组轨迹共 4,451 条，9 组经验共 747 条，均与发布声明相符。逐目录的原始类别直方图和总数全部与 summary 一致。"
            "配置内无无效 ID、相同重复或冲突重复。每个发布的失败题号在其配置内只出现一次，r_idx 全是 0。"
            "各配置重复评估同一批题，4,451 是记录数。",
            "",
            "## 逐配置的准确率校验",
            "",
            "“未列比例”统一按 (630 − 已列错题数) / 630 计算，是完整性诊断。差值是该比例减表 1，以百分点计。"
            "只有最后一列通过时，逐题补集才标为原实验判对。",
            "",
            "| 模型 | 方法 | 已列失败 | 图 1 判对 | 表 1 准确率 | 未列比例 | 差值 pp | 补集 |",
            "|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for x in checks:
        ok = "通过" if x["complement_verified"] else "保留未知"
        text.append(
            f"| {x['model']} | {x['method']} | {x['listed_failures']} | {x['fig1_correct']} | {x['published_accuracy_pct']:.2f}% | {x['unlisted_share_pct']:.4f}% | {x['unlisted_minus_table1_pp']:+.4f} | {ok} |"
        )
    text.extend(
        [
            "",
            "DeepSeek ACE 的图 1 判对 336 道，加上已列判错 293 道，合计 629。Qwen3.6 ACE 分别为 176、452，合计 628。"
            "用 336/629、176/628 计算可以复得表 1 的两个百分比。图 3(b) 明说缺评按错计。两处差额与缺评解释相容，但公开资料无法指出缺的是哪个 ID。"
            "因此保留已发布失败集合，用 UNLISTED 表示其表外记录。",
            "",
            "## 配对与分类图的交叉校验",
            "",
            "下表全部以 Vanilla 为起点。公开集合两列是“仅 Vanilla 列错、仅比较方法列错”。图 3(b) 两列分别是错转对、对转错。",
            "",
            "| 模型 | 比较方法 | 集合差 | 图 3(b) | 集合差减图中值 |",
            "|---|---|---|---|---|",
        ]
    )
    for x in checks:
        if x["method"] == "vanilla":
            continue
        a, b = x["observed_vanilla_only_and_method_only"], x["fig3_fixed_regressed"]
        text.append(
            f"| {x['model']} | {x['method']} | {a[0]} / {a[1]} | {b[0]} / {b[1]} | {a[0] - b[0]:+d} / {a[1] - b[1]:+d} |"
        )
    text.extend(
        [
            "",
            "图 1 逐一核对有印字的类别条段及灰色总数。图 3(a) 的 54 个单元均以 Vanilla 减比较方法的类别数，再除以 630，四舍五入到一位小数。以下是所有带印字类别数或热图单元的差异。",
            "",
            "| 模型／方法 | 位置 | 类别 | 论文 | 发布数据重算 | 差值 |",
            "|---|---|---|---:|---:|---:|",
        ]
    )
    for x in inventory["figure_differences"]:
        mark = "图 1（题）" if x["source"].startswith("Fig1") else "图 3(a)（百分点）"
        text.append(
            f"| {x['model']} / {x['method']} | {mark} | {x['family']} | {x['published']} | {x['computed']} | {x['difference']:+g} |"
        )
    text.extend(
        [
            "",
            "Qwen3.6 HiExp 的原数据有一项 ERROR，附带分类服务报错。这道题留在失败集合，家族记作 UNKNOWN。原论文图 1 的 SR 多一条；具体归属无法核实。其余 4,450 条轨迹和全部 747 条经验均有六类之一的有效代码。图 3(a) 的小差异保留原始精度，未重分标签。全部逐格数值见 [figure_checks.csv](figure_checks.csv)。",
            "",
            "## 四法共同失败与可确认的替代成功",
            "",
            "逐题先数四法都有失败标签，再数至少一种已对账方法确实判对的题。剩下的是三法列错、第四法 ACE 结果未核实的题。",
            "",
            "| 模型 | FINDER 错 | 四法均列错 | 已定位其他方法判对 | 逐题悬而未决 | 仅结合图 1 的替代成功总数界 |",
            "|---|---:|---:|---:|---:|---|",
        ]
    )
    for m in ("deepseek", "gptoss", "qwen36_35b"):
        v = profile[m]
        lo, hi = v["conditional_other_correct_bounds_assuming_fig1_correct_totals"]
        text.append(
            f"| {m} | {v['finder_failed']} | {v['all_four_listed']} | {v['verified_other_correct']} | {v['other_outcome_unresolved']} | {lo}–{hi} |"
        )
    text.extend(
        [
            "",
            "最后一列另有假设。若图 1 的正确总数来自同一批运行且包含所有已列失败以外的正确结果，DeepSeek 有 1 个、Qwen3.6 有 2 个未列结果可能并非判对。于是 DeepSeek 12 个悬而未决的题中至少 11 个 ACE 判对。该计数界无法识别具体题，未用于给题目补结果。",
            "",
            "## 手册核对",
            "",
            "| 模型 | ACE | HiExp E1 + E2 | FINDER | 找／验／决 | 表 3 条数 |",
            "|---|---:|---|---:|---|---|",
        ]
    )
    for r in inventory["learned_manuals"]:
        text.append(
            f"| {r['model']} | {r['ace']} | {r['hiexp_e1']} + {r['hiexp_e2']} | {r['finder']} | {' / '.join(map(str, r['stage_fvd']))} | {'一致' if r['matches_table3'] else '差异'} |"
        )
    text.extend(
        [
            "",
            "三个有经验分类的模型逐项核对作者标签和手册 ID。FINDER 条目在折叠空白后文字相同，四种模型的固定说明均与代码一致。Qwen3.5-9B 只有手册，准确率可见于表 1，逐题失败分布未知。",
            "",
            "## 可核查的原件",
            "",
            "逐文件哈希、下载渠道与修订在 [来源锁](../../protocol/fd0/sources.lock.json)，逐目录审计在 [inventory.json](inventory.json)。论文图表转录与本地重算分开保存。[论文](https://arxiv.org/html/2611.35455v1) · [作者发布包](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts) · [官方题库](https://huggingface.co/datasets/Tevatron/browsecomp-plus)",
        ]
    )
    write(REPORT / "reconciliation.md", "\n".join(text) + "\n")
