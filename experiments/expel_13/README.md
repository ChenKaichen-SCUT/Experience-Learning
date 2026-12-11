# ExpeL-13 经验驱动行动生成与风险选择的联合验证

本轮将 ExpeL-12 的候选生成与 ExpeL-7 的行动风险预测接入同一冻结 Agent，并设置原静态 P1 和普通候选生成两组对照。指定的 3,753 个游戏经完整筛查后，严格合格的独立新任务为 **0 个**。三组均无正式终局，成功率不可估计。[实验报告](EXPEL_13_REPORT.md) · [入选不足调查](EXPEL_13_FAILURE_INVESTIGATION.md)

| 要核对的内容 | 仓库入口 |
|---|---|
| 固定条件、抽样与推进标准 | [协议](PROTOCOL.zh.md) · [设计](design.json) · [配置](resolved_config.yaml) |
| 三个里程碑与原始文件 | [检查点](outputs/checkpoint_manifest.json) · [完整哈希](outputs/milestone_source_hashes.json) |
| 指定划分中的全部游戏 | [逐游戏筛查](outputs/screened_inventory.jsonl.gz) · [官方文件核验](outputs/official_catalog_audit.json) |
| 105 种开场的历史对应原文 | [逐开场证据](outputs/opening_overlap_witnesses.jsonl.gz) · [筛查结果](outputs/coverage_diagnostics.json) |
| 名单、回执与正式结果冻结 | [名单](outputs/new_game_manifest.json) · [正式 reset](outputs/new_resets.json.gz) · [正式配置](outputs/formal_evaluation_freeze.json) · [终局冻结](outputs/outcome_freeze.json) |
| 历史工程回归 | [风险预测](outputs/predictor_regression.json) · [检索与请求](outputs/retrieval_regression.json) · [原生接口](outputs/integration_protocol_tests.json) · [八状态回放](outputs/historical_joint_replay.json) |
| 正式配对、候选、动作和实际开销 | [主要统计](outputs/metrics_summary.json) · [候选漏斗](outputs/candidate_statistics.json) · [风险校准](outputs/risk_calibration.json) · [成本](outputs/cost_summary.json) |
| 从 GitHub 重新核验 | [运行命令](run_commands.md) · [发布清单](outputs/release_manifest.json) |

在含历史提交及三个里程碑标签的仓库根目录运行以下命令，可从已保存的回执和冻结参数独立复算。

```sh
python -E -u experiments/expel_13/run.py verify
```
