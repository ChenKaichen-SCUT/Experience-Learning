# ExpeL-0 · 冻结 Qwen3-8B 的 ALFWorld 经验学习

本实验从 ALF1 的 90 条真实轨迹出发，复现 ExpeL 的迭代式规则提炼与相似成功轨迹召回。在 134 个固定的 valid_unseen 游戏上，无学习组成功 78 题，完整方法成功 61 题，配对差为 −12.69 个百分点（95% 区间 −23.88 至 −1.49）。恢复官方示例长度筛选时，完整方法成功 66 题。

| 研究交接 | 内容 |
|---|---|
| [实验报告](outputs/EXPEL_0_REPORT.md) | 四组成功率、六类任务结果、同题正负变化、配对区间、模型用量与时间 |
| [真实缺陷调查](outputs/EXPEL_0_FAILURE_INVESTIGATION.md) | 逐条规则、真实失败步骤、可复核的候选问题、重复实验及归因边界 |
| [最终规则](outputs/final_rules.md) · [学习日志](outputs/learning_trace.jsonl) | 从空表到冻结规则的每次模型输入、原回复、解析、票数与变更 |
| [数据统计](outputs/dataset_summary.json) · [经验池](outputs/experience_pool.jsonl) · [学习计划](outputs/learning_plan.json) | 每条 ALF1 轨迹的来源、环境结局与提炼参与情况 |
| [测试清单](outputs/test_manifest.json) · [检索日志](outputs/retrieval_trace.jsonl) | 游戏身份、历史诊断集排查、每题候选与距离、实际示例及长度阈值对照 |
| [E0 无学习](outputs/eval_no_learning.jsonl) · [E1 仅召回](outputs/eval_retrieve_only.jsonl) · [E2 仅规则](outputs/eval_insights_only.jsonl) · [E3 完整方法](outputs/eval_full_expel.jsonl) | 每行一题，包含逐步实际派发动作、完整环境回包与每次模型请求响应 |
| [逐题配对](outputs/task_comparison.csv) · [总体指标](outputs/metrics_summary.json) · [分题型指标](outputs/metrics_by_task_type.csv) | 计划与执行分母、成功与失败、资源消耗、六项百分点差及配对统计 |
| [问题证据](outputs/investigation_evidence.json) · [独立诊断](outputs/diagnostics/summary.json) | 按题号和轨迹号追溯证据，另查新进程复核与跨成功批次换序 |
| [原长度筛选对照](outputs/diagnostics/original_filter_comparison.json) · [历史清洗游戏复放](outputs/diagnostics/historical_clean_replay.json) | 16 个示例变动游戏的复跑，以及唯一清洗成功来源实际获胜所需的四步 |

方法适配、原始 token 筛选的实测影响和版本哈希记录在复现说明中。原工作站可以在独立目录重新提炼和执行。公开校验从仓库根目录运行以下命令。[方法复现](reproduction_notes.md) · [实际命令](run_commands.md) · [环境身份](outputs/environment_info.json) · [实验委托](PROTOCOL.zh.md)

```powershell
python experiments/expel_0/run.py verify
```
