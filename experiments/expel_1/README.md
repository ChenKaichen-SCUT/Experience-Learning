# ExpeL-1 · 经验更新协议与任务迁移

ExpeL-0 的 18 次成败比较中有 16 次产生了操作提议，却没有一条被原解析器接受。本轮用同一冻结 Qwen3-8B 和同一批历史轨迹，把提炼提示中的操作语法改成数字编号示例。P0 和 P1 均使用固定版官方 parser、updater、计数和排序。所有经验正文均由模型从历史交互中生成。[项目研究原则](../../AGENTS.md) · [完整委托](PROTOCOL.zh.md) · [冻结设计](design.json)

## 已核对的学习结果

| 18 次同题成败比较 | P0 | P1 |
| --- | ---: | ---: |
| 模型提出的操作 | 62 | 65 |
| 通过原 parser | 8 | 65 |
| 在原 updater 中实际写入 | 6 | 55 |
| 规则表有实际变化的调用 | 2 | 18 |
| 发生过实际更新的混合游戏 | 2/9 | 9/9 |
| 20 次全部学习调用后的规则条数 | 6 | 17 |

原 134 个 valid_unseen 游戏作为已知诊断基准。另在正式评估开始前，从 140 个官方 valid_seen 候选中冻结了 128 个独立游戏。公开清单列出每个候选的身份、旧暴露或静态示例匹配和排除依据。两个集合分别进行逐题配对与可见文本聚类分析。[独立游戏清单](outputs/independent_manifest.json) · [独立检索](outputs/independent_retrieval.jsonl) · [执行前冻结](outputs/execution_freeze.json)

## 学习证据与复现

已完成的仅规则组在已知 134 题诊断集上取得 83 胜，P0 为 60 胜，无学习组为 78 胜。相对 P0 为 34 题转胜、11 题转败，差值 +17.16 个百分点，游戏级配对 95% 区间 [+7.46, +26.87]。[P1 全部 134 份规则组原始执行记录](outputs/eval_insights_p1.jsonl)

同一诊断集上，完整 ExpeL 的 P0 与 P1 各胜 61 题，11 题转胜与 11 题转败，净差 0 个百分点，游戏级配对 95% 区间 [−6.72, +6.72]。两份规则表配合同一有序检索结果进行逐题比较。[P1 全部 134 份完整组原始执行记录](outputs/eval_full_p1.jsonl) · [P0 对照](../expel_0/outputs/eval_full_expel.jsonl)

独立 valid_seen 集上，仅规则组 P1 成功 79/128，P0 成功 74/128，无学习组成功 73/128。P1 相对 P0 有 16 题转胜、11 题转败，差值 +3.91 个百分点，配对 95% 区间 [−3.91, +11.72]。[独立 E0](outputs/independent/E0.jsonl) · [独立 E2-P0](outputs/independent/E2-P0.jsonl) · [独立 E2-P1](outputs/independent/E2-P1.jsonl)

- [格式差异](outputs/prompt_diff.patch)和[逐回复重放](outputs/parser_replay.jsonl)包含原编号、显示槽位和被拒绝的原始提议。
- [完整 P1 学习轨迹](outputs/learning_trace_p1.jsonl)保存全部 20 次请求、回复和更新前后规则表。[最终机器可读规则](outputs/final_rules_p1.json) · [正文与计数](outputs/final_rules_p1.md)
- [逐操作审计](outputs/operation_audit.jsonl)与[学习指标和规则沿革](outputs/learning_metrics.json)记录从提议到实际写入的过程。
- [实际配置](resolved_config.yaml)、[方法说明](reproduction_notes.md)和[复现命令](run_commands.md)列出环境、模型、检索、独立集选择和断点续跑方法。
