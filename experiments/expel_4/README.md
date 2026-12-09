# ExpeL-4 · 根据当前观察与历史反馈选择经验

在冻结 Qwen3-8B、17 条 P1 规则和历史示例的条件下，本轮检验三个问题。执行到第三步时能否找到更相关的旧反馈，能否从合格历史中选到更有用的内容，以及能否在相同经验使用率下识别应当拒绝的任务。

- [主报告](outputs/EXPEL_4_REPORT.md)给出全部正式组的任务成功率、配对差值、随机拒绝对照、计算成本及十项研究判断。
- [真实缺陷调查](outputs/EXPEL_4_FAILURE_INVESTIGATION.md)回到具体游戏的原始分支，区分预测时可见的信息、终局后的行为解释和未实际运行的候选。
- [原始研究协议](PROTOCOL.zh.md)、[事前设计](design.json)、[解析后的配置](resolved_config.yaml)和[三次 Git 封存](outputs/publication_stages.json)记录从研究设计到正式分支的先后顺序。

## 怎么读这些结果

| 数据 | 回答的问题 | 记录 |
|---|---|---|
| 原有 262 个游戏在任务开始时的使用结果 | 正负迁移有何共性，局部匹配能否比全局或原距离核更准 | [逐案调查](outputs/positive_negative_transfer_analysis.md) · [局部匹配比较](outputs/local_matching_results.csv) |
| 开发游戏中第三个动作后的一次随机均衡探索 | 从同一个执行状态引入一份历史，会怎样改变胜负 | [状态清单](outputs/decision_state_manifest.json) · [分支核验](outputs/prefix_verification.jsonl) · [实际配对](outputs/state_feedback.jsonl) · [交叉验证](outputs/state_diagnostics.json) |
| 独立筛选的 128 个 valid_train 游戏 | 冻结策略能否提高新任务成功率，能否超过等使用率随机拒绝 | [独立清单](outputs/independent_test_manifest.json) · [逐候选预测](outputs/dynamic_selection_predictions.jsonl) · [逐题比较](outputs/task_comparison.csv) · [配对统计](outputs/metrics_summary.json) |

每次历史分支只替换第一份静态示例。静态对照与历史干预使用相同的演员历史、环境回执和剩余步数。开发游戏每题最多探索一份内容，其他候选的中途干预收益保持未知。独立测试的所有决定与随机拒绝名单均在正式续程前封存。完整执行索引见 [dynamic_evaluation_episodes.jsonl](outputs/dynamic_evaluation_episodes.jsonl)。

## 核验与重新运行

在仓库根目录运行以下命令可核验真实回执、重建预测、随机拒绝名单和配对置信区间。

```powershell
python -E experiments/expel_4/run.py verify --full-stats
```

核验归档不需要 GPU 或运行游戏。重新执行推理需要对应冻结模型与原版环境，参见[运行命令](run_commands.md)和[复现说明](reproduction_notes.md)。上一轮的结果保留在 [ExpeL-3](../expel_3/README.md)。
