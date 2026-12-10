# ExpeL-9　基于历史状态变化的任务进展学习

研究目标是检验两种不同时间点上的能力。D̂ 从已观察到的状态估计剩余成功距离。P 在动作尚未执行时给候选评分。两者都使用原始回执提供的监督。P 的目标从真实子状态的距离计算。

主验证中，D̂ 的同深度非终止排序为 79.51%。执行前 P 在 86 对候选上为 64.80%。两侧均为其他反馈的 58 对中，P 为 72.65%，E 为 46.58%。N 中没有候选对在两侧各有两条成功见证，未启动在线决策实验。

[研究报告](outputs/EXPEL_9_REPORT.md) · [失败调查](outputs/EXPEL_9_FAILURE_INVESTIGATION.md) · [复现步骤](run_commands.md) · [原始协议](PROTOCOL.zh.md) · [事前设计](design.json)

## 数据与核验入口

| 内容 | 发布文件 |
|---|---|
| 固定的 ExpeL-7、ExpeL-8 起点和输入哈希 | [起点清单](outputs/checkpoint_manifest.json) |
| 精确前缀树及真实完整路径 | [前缀树](outputs/progress_graph.jsonl.gz) · [路径与来源](outputs/witness_paths.jsonl.gz) |
| 节点距离、转移差值、所有已执行候选对 | [状态标签](outputs/state_distance_labels.jsonl.gz) · [动作标签](outputs/transition_progress_labels.jsonl.gz) · [候选](outputs/progress_candidate_pairs.jsonl.gz) |
| 每游戏覆盖、删除见证和拆分见证的检验 | [覆盖结果](outputs/progress_dataset_summary.json) · [稳定性](outputs/progress_label_stability.json) · [逐对敏感性](outputs/witness_sensitivity.jsonl.gz) |
| 受限训练数据、冻结编码及算法 | [游戏划分](outputs/progress_split_manifest.json) · [训练包](outputs/training) · [编码清单](outputs/embedding/manifest.json) · [算法封存](outputs/algorithm_freeze.json) |
| 状态与动作预测器的参数和全部预测 | [状态模型](outputs/state_distance_model_manifest.json) · [动作模型](outputs/relative_progress_model_manifest.json) · [参数](outputs/models) · [D̂](outputs/state_distance_predictions.jsonl.gz) · [P](outputs/action_progress_predictions.jsonl.gz) |
| 比较表、额外终局关联和全部指标 | [逐候选比较](outputs/candidate_progress_comparison.csv) · [同深度状态](outputs/state_depth_comparisons.jsonl.gz) · [终局关联](outputs/terminal_association.jsonl.gz) · [指标](outputs/metrics_summary.json) |
| 核验、成本与配置 | [原始回执](outputs/raw_witness_verification.json) · [原生向量](outputs/native_verification.json) · [完整核验](outputs/verification.json) · [成本](outputs/cost_summary.json) · [配置](resolved_config.yaml) |

## 如何追溯一个进展标签

1. 从逐候选 CSV 的 `pair_id` 查到候选文件。两侧共享同一个 `parent`，各有实际派发动作及不同的 `child`。
2. 在状态标签文件中按子节点 ID 查找 `success_witnesses`。每个见证带有确切的剩余动作数、成功终点和原始执行记录哈希。没有成功见证时，距离是 JSON 的 `null`。
3. 用 `path_id` 在路径文件中找到全部节点、原始文件及行号。沿前缀树的边可读取实际环境回包、Agent 当时可见的反馈以及完整环境回执哈希。
4. 对照 A、B 的最短剩余长度。相对标签等于 B 子节点距离减 A 子节点距离。两距离相同时会保留训练样本和数据记录，排序评价仅使用确实不同的对。

哈希用于识别记录，不作为预测特征。不同游戏或仅文本相似的状态不会合并。原始策略终止时若环境未确认成功，则不能新增成功锚点。不同源文件对同一条实际动作和回包路径的引用只提供一次独立路径见证。
