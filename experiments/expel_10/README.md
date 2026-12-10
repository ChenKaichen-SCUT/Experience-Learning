# ExpeL-10

本实验验证冻结的行动风险预测 E 和相对进展预测 P 在真实环境分叉处的作用。16 个历史游戏各保留一个严格分歧的决策点，每个动作在两种固定后续策略下分别执行。联合选择在受控执行前封存，沿用对应的真实 E 或 P 分支。

- [实验报告](EXPEL_10_REPORT.md) 和[失败调查](EXPEL_10_FAILURE_INVESTIGATION.md)
- [原始研究协议](PROTOCOL.zh.md)、[事前标准](design.json)和[运行记录](run_commands.md)
- [受控对照](outputs/controlled_comparison.csv)、[逐条执行与原始回执索引](outputs/controlled_execution_episodes.jsonl)、[新成功见证](outputs/progress_witness_updates.jsonl)
- [仲裁训练记录](outputs/arbitration_model_manifest.json)、[执行前选择](outputs/controlled_predictions.jsonl)、[新游戏名单](outputs/new_game_manifest.json)和[正式实验状态](outputs/formal_evaluation_freeze.json)

核心决策只读取可见状态、两个规范化后的候选动作及冻结预测，训练监督来自真实历史续程。环境拼写、观察显示、重复停止与静态示例只在 ALFWorld 适配层使用。更换任务环境时，可替换该层和基础 Agent，保留本轮的分歧抽样、仲裁、分叉与评价算法。跨环境和跨模型迁移仍待实验验证。
