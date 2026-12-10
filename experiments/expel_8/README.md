# ExpeL-8　基于历史行动效果与后续反馈的任务价值学习

在同一真实游戏、同一已核验前缀下，模型能否区分两个实际执行过的动作，选出归档后续成功比例更高的那个？本实验用历史回执检验这一点。

**主结果。** N 组 172 对可比较候选覆盖 65 个游戏。只按无效果风险排序的 E、直接任务价值 V、联合价值 J 的游戏等权一致率分别为 **63.56%、60.57%、63.26%**。V 和 J 都高于随机，均未可靠超过 E。未启动在线任务验证。本轮没有执行环境、调用 Qwen、重新编码文本或训练 ExpeL-7 模型。

[研究报告](outputs/EXPEL_8_REPORT.md) · [失败调查](outputs/EXPEL_8_FAILURE_INVESTIGATION.md) · [逐对结果](outputs/candidate_value_comparison.csv) · [运行及核验](run_commands.md) · [用户协议](PROTOCOL.zh.md)

## 数据与证据

| 想核查的内容 | 文件 |
|---|---|
| 原始输入、ExpeL-7 标签与九个旧模型哈希 | [checkpoint_manifest.json](outputs/checkpoint_manifest.json) |
| 20,502 个条件、28,008 个条件内不同续程及实际回包 | [value_dataset.jsonl.gz](outputs/value_dataset.jsonl.gz) |
| 2,419 条完整路径、原始回执位置及停止原因 | [continuation_paths.jsonl.gz](outputs/continuation_paths.jsonl.gz) |
| 去重分母、混合结局、同状态候选覆盖 | [数据摘要](outputs/value_dataset_summary.json) |
| 原始回执回读及完整文件哈希 | [核验结果](outputs/raw_receipt_audit.json) · [1,169 个文件](outputs/raw_receipt_files.json) |
| 三个方向的游戏名单、排除名单与训练包 | [划分](outputs/value_split_manifest.json) · [训练包](outputs/training) |
| 三个方向的九个轻量头与条件支持统计 | [模型清单](outputs/value_model_manifest.json) · [模型参数](outputs/models) |
| 训练前、预测前、评价前及评价后的固定证据 | [训练封存](outputs/training_freeze.json) · [模型封存](outputs/value_model_manifest.json) · [预测封存](outputs/prediction_freeze.json) · [评价封存](outputs/evaluation_freeze.json) |
| 所有验证输入的 V、E、两个条件头与 J | [V 预测](outputs/value_predictions.jsonl.gz) · [联合预测及支持](outputs/joint_predictions.jsonl.gz) |
| 所有候选、各游戏、旧分叉与概率校准 | [候选对](outputs/candidate_value_comparison.csv) · [逐游戏](outputs/candidate_game_metrics.csv) · [424 个分叉](outputs/terminal_contrast_results.jsonl.gz) · [校准](outputs/calibration.csv) |
| 统计、实际成本、复现及推进结论 | [指标](outputs/metrics_summary.json) · [成本](outputs/cost_summary.json) · [独立核验](outputs/verification.json) · [从头重放的字节核对](outputs/replay_verification.json) · [冻结配置](resolved_config.yaml) |

### 如何追溯一对动作

从逐对 CSV 选取 `pair_id`，用 `A_condition` 和 `B_condition` 找到条件数据中的两条记录。两者共享 `decision_state_id`、真实游戏、reset 和已核验的回执前缀。每侧含完整的决策前可见历史、实际派发动作、当前实际反馈，以及 `distinct_continuations` 中按顺序列出的后续动作和回包。空续程表示当前动作后没有再执行动作。相同续程的多个历史来源并列放入 `source_episode_hashes`，所有实际终止原因保存在 `termination_reasons`；它们不会扩大分母。

续程的 `observed_path_id` 指向完整路径，后者列明源文件及行号。输入哈希 `input_id` 可在 V 与 J 的预测文件中按 `split` 连接。同一输入在全库中的原始结果类别未被当作重复次数。预报文件没有真实即时反馈和终局标签。

### 如何解释支持范围

`joint_predictions` 中每个条件头都有同一动作文本在其训练集中的条件数、游戏数，以及匹配同类训练地标的最大 RBF 相似度。参考分布以训练样本为查询，并排除本游戏地标。指标只帮助判断覆盖程度，未用于拒绝预测。公开权重每行依次是 V、无效果条件价值、其他反馈条件价值，每行 512 个系数和 1 个截距。

项目继续以 ExpeL 为基线。本轮在已验证的行动效果模块上做离线决策诊断，未新增完整 ExpeL 对比组。[起点标签下的 ExpeL-7](https://github.com/ChenKaichen-SCUT/Experience-Learning/tree/expel-7-action-effect-v1/experiments/expel_7) · [研究原则](../../AGENTS.md)
