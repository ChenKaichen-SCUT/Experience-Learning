# ExpeL-12　经验驱动的候选行动生成

从 ExpeL-7 的 157 个学习游戏中建立真实行动对照，为冻结 Qwen 在 15 个预先登记的已知失败状态上各生成一个候选。两组只在生成时是否提供历史证据上有别。M2 只做执行前诊断，分叉之后使用原静态 P1。

**普通候选解出 2/15，经验候选解出 5/15。三个独有转胜均在首次高风险诊断层。** 这是已知失败游戏的受控诊断，后续独立新任务收益尚待验证。

| 查阅内容 | 入口 |
|---|---|
| 结论、范围、分层统计和成本 | [实验报告](EXPEL_12_REPORT.md) |
| 三次独有转胜和真实失败案例 | [案例调查](EXPEL_12_FAILURE_INVESTIGATION.md) |
| 判定标准与复核方法 | [事前协议](PROTOCOL.zh.md) · [复核命令](run_commands.md) |
| 经验内容与严格来源 | [经验库](outputs/action_experience_bank.jsonl.gz) · [来源索引](outputs/source_receipt_locators.jsonl.gz) · [召回内容的回执核验](outputs/retrieved_source_audit.json) |
| 当前决策和候选 | [15 个固定状态](outputs/diagnostic_state_manifest.json) · [召回证据](outputs/retrieved_evidence.jsonl.gz) · [生成请求与回复](outputs/candidate_generation_results.jsonl.gz) |
| 受控执行 | [前缀核对](outputs/prefix_verification.jsonl) · [30 个逻辑分支的来源](outputs/controlled_execution_episodes.jsonl) · [新增真实路径](outputs/branches/) |
| 数字与版本 | [逐题胜负](outputs/task_comparison.csv) · [候选比较](outputs/candidate_comparison.csv) · [统计](outputs/metrics_summary.json) · [成本](outputs/cost_summary.json) · [分阶段封存](outputs/release_manifest.json) |
