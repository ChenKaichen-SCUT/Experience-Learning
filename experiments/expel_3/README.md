# ExpeL-3 真实使用反馈与经验选择

本轮用已有真实配对结果研究任务开始前的经验选择。第一位置允许拒绝的情境反馈策略在 262 题上完成 156 题，强制使用为 130 题，静态示例为 162 题。收益来自减少负迁移。现有证据不足以支持把它当作已超越静态基线的通用选择器。两个集合均已用于前期研究。

- [研究报告](outputs/EXPEL_3_REPORT.md)按跨集合方向、位置和合格候选分母报告结果，也提供组内五折、采集成本、配对区间和诊断上界。
- [真实失败调查](outputs/EXPEL_3_FAILURE_INVESTIGATION.md)检查同题排序、拒绝带来的收益与损失，以及可见输入完全相同的收益反转。
- [经验使用反馈](outputs/experience_feedback.jsonl)、[数据规模](outputs/feedback_dataset_summary.json)和[划分清单](outputs/split_manifest.json)保留真实回执与完整血缘关系。
- [封存预测](outputs/selection_predictions.jsonl)、[学习记录索引](outputs/prediction_support.json.gz)和[逐游戏回放](outputs/offline_task_comparison.csv)分开保存。回放表一行是一种策略在一个目标、划分和位置模式下的结果。
- [配对统计](outputs/metrics_summary.json)、[预测质量](outputs/prediction_analysis.json)、[逐种子数据效率](outputs/feedback_efficiency.csv)和[环境采集成本](outputs/feedback_collection_cost.csv)支持重新分析。
- [两条学习曲线](outputs/EXPEL_3_REPORT.md#反馈量采集成本与任务表现)、[原始委托](PROTOCOL.zh.md)、[冻结设计](design.json)、[实际配置](resolved_config.yaml)、[复现命令](run_commands.md)和[字段说明](reproduction_notes.md)。

在仓库根目录运行 `python -E experiments/expel_3/run.py verify` 可离线核验。加 `--full-stats` 会用 NumPy 再计算全部自助区间。本轮没有新增环境尝试、Qwen 调用或 P1 规则，也未启动下一轮实验。
