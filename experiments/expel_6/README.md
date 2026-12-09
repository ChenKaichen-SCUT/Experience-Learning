# ExpeL-6 · 从真实成败分叉学习决策经验

[实际成功率与配对比较](outputs/EXPEL_6_REPORT.md) · [首次不同动作与失败调查](outputs/EXPEL_6_FAILURE_INVESTIGATION.md) · [逐题结果](outputs/task_comparison.csv) · [复现和核验](run_commands.md)

本轮检验一个可直接与额外推理分开的作用。每个实际动作派发前，B 和 C 各进行一次同协议的模型分析。B 的历史区为空，C 在同一位置看到三条由旧开发游戏学得的经验及其原始成败证据。是否有额外收益，以同一批游戏中 C 相对 B 的配对成功数为主，同时核对原静态 P1 的 A 组。

## 从原始执行追到最终决策

| 要查的内容 | 发布文件 |
|---|---|
| 事前任务与边界 | [用户协议](PROTOCOL.zh.md)、[注册设计](design.json)、[解析配置](resolved_config.yaml) |
| 哪些 U/V 游戏在同一可见状态分叉，重复来源如何归并 | [完整对照库](outputs/decision_contrast_catalog.jsonl)、[学习名单](outputs/learning_manifest.json) |
| Qwen 实际收到了什么，哪些字段是模型推断 | [学习请求与完整回执](outputs/decision_learning_trace.jsonl)、[决策经验库](outputs/decision_experience_bank.jsonl)、[学习协议](learn_prompt.txt) |
| 检索向量与冻结点 | [索引及全部向量](outputs/decision_index.json.gz)、[原编码器逐位复核](outputs/embedding_replay.json)、[正式冻结校验值](outputs/formal_freeze.json)、[两个冻结提交](outputs/publication_stages.json) |
| 如何选择 32 题，哪些没有执行 | [身份清单](outputs/pilot_manifest.json) |
| 每步原提议、实际召回、引用、替换、真实反馈 | [决策索引](outputs/decision_review_trace.jsonl)、[统一分析提示](review_prompt.txt)、[原生适配器](outputs/native_adapter_witness.json) |
| A/B/C 的终局与完整 HTTP 和环境记录 | [执行文件索引](outputs/evaluation_episodes.jsonl)、[B 组](outputs/episodes/B)、[C 组](outputs/episodes/C) |
| 同一游戏的首次实际不同动作 | [分叉记录](outputs/first_divergences.jsonl)、[失败调查](outputs/EXPEL_6_FAILURE_INVESTIGATION.md) |
| 配对统计、成本与发布文件校验和 | [指标](outputs/metrics_summary.json)、[成本](outputs/cost_summary.json)、[发布清单](outputs/release_manifest.json) |

用同一游戏身份、原始重置和所有先前实际动作、环境回执、可见反馈定位分叉。保留两侧后续过程。ExpeL-2 两侧可能从不同的模型提示开始。即使可见环境前缀相同，最终胜负也不能证明第一项不同操作单独导致结果。学习程序只读 U/V，对测试阶段保持冻结。目标游戏来自此前研究过的 N 组，属于诊断验证。

## 更换环境时

学习、检索、分析与回退机制只要求任务目标、可见的执行历史和具有真实反馈的备选路径。若换到另一种环境，仍可按可核验的共同前缀收集对照，使用同一套字段提炼并检索经验，再让同一分析协议检查候选动作。新环境需能提供可靠的任务身份、可见状态、实际动作、回执和终止标志；使用其原有基础 Agent、动作解析和适配器。没有可比对照的任务不贡献新的成败分叉。此处验证了接口层面的可移植性，跨环境和跨模型的效果仍待实测。
