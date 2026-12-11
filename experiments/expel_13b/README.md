# ExpeL-13B 任务身份隔离下的联合验证

检验冻结 Agent 能否利用历史行动证据，解决项目此前未执行、未学习的 ALFWorld 任务。A 为原静态 P1，B 用普通候选与冻结风险选择，C 用历史经验候选与同一风险选择。三组使用同一批 32 题，各独立执行一次。

- [实验报告](EXPEL_13B_REPORT.md)与[失败调查](EXPEL_13B_FAILURE_INVESTIGATION.md)给出真实终局、配对比较和逐案证据。
- [预注册协议](PROTOCOL.zh.md)、[协议变更](protocol_change.json)、[正式配置](outputs/formal_evaluation_freeze.json)记录入选口径与冻结的决策算法。
- [逐游戏重筛](outputs/revised_screening_inventory.jsonl.gz)、[覆盖诊断](outputs/revised_coverage_diagnostics.json)、[正式名单](outputs/new_game_manifest.json)及[登记 reset](outputs/new_resets.json.gz)说明每题如何入选。
- [逐题结果](outputs/task_comparison.csv)、[决策与真实反馈](outputs/decision_trace.jsonl.gz)、[严格共同状态](outputs/matched_BC_candidates.jsonl.gz)及[历史来源审计](outputs/retrieved_source_audit.json)可追溯到原始回执。
- [复核命令](run_commands.md)和[发布清单](outputs/release_manifest.json)用于从 GitHub 重新检出并复算。
