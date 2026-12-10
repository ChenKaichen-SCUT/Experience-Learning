# ExpeL-11 自适应行动风险干预

32 个固定游戏，两个配对策略，每组每题一条真实路径。A 使用原生静态 P1。B 对原提议的实际派发命令计算冻结 M2 无效果风险，达到 0.50 时生成一个替代动作。替代风险严格低于 0.50 且风险至少降低 0.20 时才替换。完整规则见[事前设计](design.json)。

- [正式实验报告](EXPEL_11_REPORT.md)与[失败和成功调查](EXPEL_11_FAILURE_INVESTIGATION.md)
- [逐游戏胜负](outputs/task_comparison.csv)、[首次实际行动分叉](outputs/first_divergence_evidence.jsonl)、[所有决策与实际反馈](outputs/decision_trace.jsonl.gz)
- [原始环境和模型回执索引](outputs/execution_episodes.jsonl)、[模型校准](outputs/risk_calibration.json)、[干预覆盖](outputs/intervention_statistics.json)及[成本](outputs/cost_summary.json)
- [正式配置冻结](outputs/formal_evaluation_freeze.json)、[结果封存](outputs/outcome_freeze.json)与[复核命令](run_commands.md)

核心代码见 risk_intervention.py。环境动作拼写、原生 ReAct 消息和无效果标签的适配独立于阈值决策。真实经验来自原 M2 在历史交互上学得的参数。本轮没有训练或编辑经验内容，也没有运行任务价值、进展预测或联合仲裁模型。
