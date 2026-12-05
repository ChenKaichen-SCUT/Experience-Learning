"""Assemble the Chinese research report after all four frozen validation arms are scored."""

from collections import Counter

from common import write
from fd9_common import (
    FD,
    P,
    R,
    array,
    filehash,
    lock,
    read,
    require_seal,
    time_lock,
)


def analyze():
    from fd9_audit import engineering
    from fd9_evidence import audit_all
    from fd9_learning_report import learning_tables
    from fd9_manual_audit import compare_manuals
    from fd9_metrics import finance, tool_metrics
    from fd9_results import compare, pair_inventory, trajectory_rows

    require_seal("validation")
    read(FD / "system/validation-grades.json")
    runs = [read(p) for p in sorted((FD / "runs").glob("*.json"))]
    records, _fin = finance()
    stats, ops, _rt = tool_metrics(runs, records)
    src, new = trajectory_rows(runs, stats)
    inv = pair_inventory(src)
    comp = compare(new)
    audit_all(src, new, inv, comp)
    learnt = learning_tables()
    compare_manuals()
    lock(R / "learning_summary.json", learnt)
    engineering(runs, records, ops)


def percent(n):
    return "不可判" if n is None else f"{100 * n:.1f}%"


def interval(bounds, fac=1, prec=3):
    if bounds is None:
        return "不可判"
    a, b = (x * fac for x in bounds)
    return f"{a:.{prec}f}" if a == b else f"[{a:.{prec}f}, {b:.{prec}f}]"


def report():
    from fd9_annotations import check_reviews

    check_reviews()
    inv = array(R / "source_pair_inventory.jsonl")
    comp = read(R / "comparison_summary.json")
    fin = read(R / "cost_summary.json")
    clock = read(R / "runtime_metrics.json")
    learn = read(R / "learning_summary.json")
    gate = read(P / "source_reserve_gate.json")
    read(P / "asset_freeze.json")
    ex = read(P / "exposure_audit.json")
    m = read(P / "sample_manifest.redacted.json")
    notes = read(R / "reviewer_interpretation.json")
    src = array(R / "source_results.jsonl")
    new = array(R / "new_task_results.jsonl")
    active = [r for r in src if r["started"]]
    types = Counter(r["class"] for r in inv if r["class"] != "not_started")
    ncase = sum(types.values())
    groups = comp["groups"]
    paired = comp["paired"]
    money = fin["total"]
    roles = fin["by_role"]
    paired["L-K"]
    paired["L-F"]
    top = [
        "# 强工具基线下，历史经验还能帮助新题吗？",
        "",
        notes["headline"],
        "",
        "## 四种手册在独立新题上的首答",
        "",
        "每一行都是相同的一批题。每个模型从原题开始，使用相同搜索、人工分页阅读器和公共工具分发修复。正确率的分母只包括可评分的普通可见首答，同时单列全部计划题的上下界。",
        "",
        "| 手册 | 计划 / 启动 / 可评 | 对 / 错 / 未知 / 弃答 | 正确率 | 计划正确率范围 | 有字段据且答对 | 关系完整且答对 | 平均搜索 / 读页 | 演员费用 USD |",
        "|---|---|---|---:|---|---:|---:|---:|---:|",
    ]
    for a, name in [
        ("N", "无经验"),
        ("K", "作者固定说明"),
        ("F", "作者完整手册"),
        ("L", "固定说明＋新经验"),
    ]:
        g = groups[a]
        top.append(
            f"| {a} {name} | {g['planned']} / {g['started']} / {g['scorable']} | {g['correct']} / {g['wrong']} / {g['unknown']} / {g['explicit_abstentions']} | {percent(g['accuracy_scorable'])} | {interval(g['planned_accuracy_bounds'], 100, 1)}% | {g['supported_correct']} | {g['complete_correct']} | {g['search']['mean']:.1f} / {g['read']['mean']:.1f} | {interval(g['actor_usd_interval'], 1, 5)} |"
        )
    top += [
        "",
        "| 配对 | 救回 | 退化 | 同对 | 同错 | 未知 | 净差（百分点） | 保守 95% 区间（百分点） | 精确双侧 p |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for k in ("L-K", "L-F", "F-K", "K-N", "L-N"):
        z = paired[k]
        pv = z["McNemar_two_sided_exact"]
        net = z["net"]
        top.append(
            f"| {k.replace('-', '−')} | {z['rescued']} | {z['regressed']} | {z['both_correct']} | {z['both_wrong']} | {z['unknown']} | {100 * net:.1f} | {interval(z['conservative_paired_95'], 100, 1)} | {str(round(pv, 4)) if pv is not None else '无不一致对'} |"
            if net is not None
            else f"| {k} | — | — | — | — | {z['unknown']} | 不可判 | 不可判 | 不可判 |"
        )
    top += [
        "",
        "L−K 是预注册主比较。L−F 比较新手册与作者发布的完整手册，后者来自完整的 100 道学习题，训练资料量和成本不同。其余比较及行为分层均属探索。独立样本量是题数，每题每组只运行一次。逐题费用、操作数、配对差、区间和证据位置可在[逐题结果](new_task_results.jsonl)、[配对表](paired_results.jsonl)和[比较汇总](comparison_summary.json)复算。",
        "",
        "## 学习题究竟提供了多少机会",
        "",
        f"核心 24 题各独立执行三次，其中 {gate['distinct_wrong']} 题至少出现一次可评分错误，{gate['distinct_mixed_supported']} 题同时出现有字段证据的正确首答和错误首答。按预注册规则，6 道预备题{'全部启用' if gate['open'] else '保持未启动'}。最终有 {ncase} 道独立学习题、{len(active)} 条真实轨迹，其中 {sum(r['correct'] is True for r in active)} 对、{sum(r['correct'] is False for r in active)} 错、{sum(r['correct'] is None for r in active)} 未知。有 {sum(r['supported_correct'] > 0 for r in inv)} 题至少一次取得有据正确首答。",
        "",
        f"按题去重后，全对 {types['all_correct']}，混合 {types['mixed']}，全错 {types['all_wrong']}，未知或不足 {types['unknown_or_insufficient']}。共形成 {learn['eligible_pairs']} 个来源成败配对，接纳 {learn['grounded_reflections']} 份反思。{learn['batches']} 批整理后实际冻结 {learn['final_bullets']} 条新经验，其中 {learn['singletons']} 条只有一个独立来源题。每条接受或拒绝的修改和证据哈希都可追溯。[来源对照](source_cases.md) · [实际经验](learned_experience.md) · [冻结手册](../../assets/fd9/L.md)",
        "",
        "## 模型学到了什么",
        "",
        notes["learned"],
        "",
        "## 经验能帮助哪种失败",
        "",
        notes["transfer"],
        "",
        notes["failures"],
        "",
        notes["counterexamples"],
        "",
        "## 数据集和下一步取舍",
        "",
        notes["dataset"],
        "",
        notes["decision"],
        "",
        f"本轮验证集按题号排除 {ex['prior_excluded_validation_ids']} 个历史题位，从余下题中预先选 {m['validation_planned']} 道，另有 {m['withheld_validation_questions']} 个题位保留。历史上有 {ex['id_only_legacy_reserves']} 个旧预备题只能按题号排除。公开的测试集始终未用于填补样本。[曝光审计](../../protocol/fd9/exposure_audit.json) · [逐例审阅](qualitative_cases.md) · [研究取舍](next_direction.md)",
        "",
        "## 代价与可复核范围",
        "",
        f"实际送达并登记 {money['requests']} 个逻辑请求记录，{money['settled_ok']} 个正常返回，共 {money['usage']['total_tokens']:,} 个供应商 token，其中输入 {money['usage']['prompt_tokens']:,}，输出 {money['usage']['completion_tokens']:,}。按冻结费率和实际回执结算为 {interval(money['usd_interval'], 1, 6)} USD。实验机的电费和硬件折旧没有独立计量。",
        "",
        "| 角色 | 请求数 | token | USD |",
        "|---|---:|---:|---:|",
    ]
    for name, g in roles.items():
        top.append(
            f"| {name} | {g['requests']} | {g['usage'].get('total_tokens', 0):,} | {interval(g['usd_interval'], 1, 6)} |"
        )
    top += [
        "",
        f"来源与验证演员实际执行 {sum(r['operations'] for r in [*active, *new])} 次工具操作。首个至末个供应商请求历时 {clock['first_to_last_provider_s'] / 3600:.2f} 小时，各阶段墙钟并集 {clock['phase_wall_union_s'] / 3600:.2f} 小时。API 并发峰值 {clock['model_peak']}，单实例检索峰值 {clock['search_peak']}。检索排队中位数 {clock['search_queue_p50_s']:.2f} 秒，P95 为 {clock['search_queue_p95_s']:.2f} 秒。检索与 API 同时工作 {clock['api_search_overlap_s'] / 60:.1f} 分钟。请求耗时相加和实际经过的时间在账本中分别列示。",
        "",
        f"供应商技术重试 {fin['technical_requests']['requests']} 次，未决费用记录 {len(fin['unsettled_ids'])} 条。所有普通可见终答、工具回包及其分组隔离均做了本地字节核验。公开仓库只包含可复核的匿名地址、哈希、计量和人工释义。[费用](cost_summary.json) · [时间](runtime_metrics.json) · [工程核验](engineering_checks.json)",
        "",
    ]
    write(R / "summary.md", "\n".join(top))


def finish(action):
    if action == "analyze-new":
        return analyze()
    if action == "report":
        return report()
    from experiment_runtime.service import listening
    from fd9_audit import privacy
    from fd9_common import ledger_rows
    from fd9_release import seal, verify

    assert not listening()
    assert not any(
        r["status"] in ("reserved", "unsettled", "identity_mismatch")
        for r in ledger_rows()
    )
    private = privacy()
    lock(R / "privacy_check.json", private)
    seal()
    time_lock(
        FD / "system/closed.json",
        {
            "stage": "FD9",
            "manifest_sha256": filehash(R / "manifest.json"),
            "retrieval_service_listening": False,
            "unsettled": 0,
        },
    )
    return verify()
