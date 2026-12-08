# ExpeL-1 · 经验更新协议与任务迁移

ExpeL-0 的 18 次成败比较中有 16 次产生了操作提议，却没有一条被原解析器接受。本轮用同一冻结 Qwen3-8B 和同一批历史轨迹，把提炼提示中的操作语法改成数字编号示例。P0 和 P1 均使用固定版官方 parser、updater、计数和排序。所有经验正文均由模型从历史交互中生成。[项目研究原则](../../AGENTS.md) · [完整委托](PROTOCOL.zh.md) · [冻结设计](design.json)

完整 ExpeL 在两批游戏中均未观察到成功数增加。仅规则组在已知诊断集的净收益较大，独立集上的效应估计较小、区间跨零。训练、逐题执行和统计证据可以分别追溯。[主报告与七个研究问题](outputs/EXPEL_1_REPORT.md) · [真实失败调查](outputs/EXPEL_1_FAILURE_INVESTIGATION.md) · [逐题对照](outputs/task_comparison.csv) · [完整统计](outputs/metrics_summary.json)

## 学习结果

| 18 次同题成败比较 | P0 | P1 |
| --- | ---: | ---: |
| 模型提出的操作 | 62 | 65 |
| 通过原 parser | 8 | 65 |
| 在原 updater 中实际写入 | 6 | 55 |
| 规则表有实际变化的调用 | 2 | 18 |
| 发生过实际更新的混合游戏 | 2/9 | 9/9 |
| 20 次全部学习调用后的规则条数 | 6 | 17 |
| 最终正文最后由同题比较写入的条目 | 3 | 15 |

原 134 个 valid_unseen 游戏作为已知诊断基准。另在正式评估开始前，从 140 个官方 valid_seen 候选中冻结了 128 个独立游戏。公开清单列出每个候选的身份、旧暴露或静态示例匹配和排除依据。两个集合分别进行逐题配对与可见文本聚类分析。[独立游戏清单](outputs/independent_manifest.json) · [独立检索](outputs/independent_retrieval.jsonl) · [执行前冻结](outputs/execution_freeze.json)

## 游戏结果与原始执行记录

表中数字为环境确认的成功游戏数。每个数字链接到该组全部请求、原回复和环境回执。独立集执行了预先登记的五组。

| 条件 | 诊断 valid_unseen（134 题） | 独立 valid_seen（128 题） |
| --- | ---: | ---: |
| E0 无学习 | [78](../expel_0/outputs/eval_no_learning.jsonl) | [73](outputs/independent/E0.jsonl) |
| E1 仅检索 | [64](../expel_0/outputs/eval_retrieve_only.jsonl) | — |
| E2-P0 仅原规则 | [60](../expel_0/outputs/eval_insights_only.jsonl) | [74](outputs/independent/E2-P0.jsonl) |
| E2-P1 仅修复协议所得规则 | [83](outputs/eval_insights_p1.jsonl) | [79](outputs/independent/E2-P1.jsonl) |
| E3-P0 原完整方法 | [61](../expel_0/outputs/eval_full_expel.jsonl) | [75](outputs/independent/E3-P0.jsonl) |
| E3-P1 修复协议后的完整方法 | [61](outputs/eval_full_p1.jsonl) | [72](outputs/independent/E3-P1.jsonl) |

另在原 134 题比较官方 953-token 长度筛选下的两份规则表。两个设置的完整输入发生变化的 16 题重新执行，其余 118 题逐题校验复用条件。[同设置逐题对照](outputs/original_filter_comparison.json) · [筛选后新执行的轨迹](outputs/original_filter_p1_episodes.jsonl)

## 学习证据与复现

- [格式差异](outputs/prompt_diff.patch)和[逐回复重放](outputs/parser_replay.jsonl)包含原编号、显示槽位和被拒绝的原始提议。
- [完整 P1 学习轨迹](outputs/learning_trace_p1.jsonl)保存全部 20 次请求、回复和更新前后规则表。[最终机器可读规则](outputs/final_rules_p1.json) · [正文与计数](outputs/final_rules_p1.md)
- [逐操作审计](outputs/operation_audit.jsonl)与[学习指标和规则沿革](outputs/learning_metrics.json)记录从提议到实际写入的过程。
- [固定前状态诊断](outputs/fixed_prefix_diagnostic.jsonl)记录两次单独的学习探针。[独立排除审计输入](outputs/cohort_audit_inputs.json) · [逐题案例证据](outputs/case_evidence.json) · [发布文件哈希](outputs/release_manifest.json)
- [实际配置](resolved_config.yaml)、[方法说明](reproduction_notes.md)和[复现命令](run_commands.md)列出环境、模型、检索、独立集选择和断点续跑方法。
