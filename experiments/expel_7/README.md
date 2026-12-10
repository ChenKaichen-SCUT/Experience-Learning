# ExpeL-7 · 基于真实状态转移的行动效果学习

[主要结果](outputs/EXPEL_7_REPORT.md) · [失败与适用边界](outputs/EXPEL_7_FAILURE_INVESTIGATION.md) · [工程修复](outputs/engineering_fix_report.md) · [运行与核验](run_commands.md)

本轮使用旧游戏的已执行动作和环境回执，检验能否从决策前的可见状态预测无效果回包的概率，以及 Agent 将看到的下一条反馈的 MPNet 表示。测试游戏的未来信息不进入特征。Qwen、MPNet 均未更新，环境与 Qwen 的新增调用均为零。

## 数据与模型索引

| 查阅问题 | 归档 |
|---|---|
| 数据来自哪条执行回执、哪一步 | [规范转移](outputs/transition_dataset.jsonl.gz)、[原始回执及所有复用身份](outputs/source_episode_index.jsonl.gz)、[派发命令核对](outputs/archive_checks.json) |
| 覆盖、重复、冲突和游戏隔离 | [数据汇总](outputs/transition_dataset_summary.json)、[按真实身份和开局文本划分](outputs/split_manifest.json) |
| 动作解析和决策前后是否分离 | [566 份解析回放](outputs/review_parser_regression.json)、[时间边界测试](outputs/temporal_boundary_tests.json)、[训练与预测读权限检查](outputs/isolation_tests.json) |
| 算法、容量、冻结参数 | [事前设计](design.json)、[特征配置](outputs/feature_config.json)、[模型参数清单](outputs/trained_predictor_manifest.json)、[可重新加载的模型](outputs/models) |
| 当时对每个可见输入预测了什么 | [冻结预测索引](outputs/effect_predictions.jsonl.gz)、[观察向量分片](outputs/predictions)、[预测封存记录](outputs/prediction_freeze.json) |
| 同一动作换到另一状态后怎样 | [逐游戏同命令配对](outputs/same_action_context_comparison.csv)、[自动选取的真实案例](outputs/diagnostic_cases.json) |
| 同一状态下两个实际候选怎样 | [逐对反馈和预测](outputs/candidate_effect_pairs.jsonl.gz)、[分方向汇总](outputs/candidate_pair_results.csv) |
| 即时效果和终局有何关联 | [424 个历史分叉的跨集合预测](outputs/terminal_contrast_results.jsonl.gz) |
| 所有指标、成本和事前提交 | [统计](outputs/metrics_summary.json)、[成本](outputs/cost_summary.json)、[原编码器核验](outputs/native_encoding_audit.json)、[Git 冻结阶段](outputs/publication_stages.json) |

## 模型能看见什么

M0 使用任务、开局、决策步数和候选命令。M1 再加最新可见反馈。M2 再加完整有序动作与反馈，以及同一命令以前执行的次数、间隔和最近反馈。缺失的文本块编码为零向量。每个文本字段单独编码。长文本分段后按内容 token 数加权、再归一化。分段不会截断文本，但聚合可能丢失顺序细节。

三种表示分别在相同训练转移上拟合固定的 RBF Nyström 映射、逻辑回归和多输出岭回归。模型以每条规范转移为一个训练样本，主要评价使每个游戏权重相同。源游戏身份、状态哈希、回执和向量地址用于拆分与追溯，不输入预测头。两个开发方向及 U/V 学习 → N 验证的所有预测先封存，独立评估器才读取验证真值。

## 更换环境时

核心算法只要求任务目标、决策前的可见历史、实际候选命令和执行后可见反馈。换一个具有这些记录的环境，仍可用相同的特征、训练过程和真实候选对照来预测下一反馈。若该环境有明确的无效果回包，由适配器提供二元标签。若没有这种定义，则不能照搬本轮二元指标，仍可使用下一观察向量目标。基础 Agent 的语法和当前环境的回包映射均未写进行动预测算法。跨环境效果本轮未测。
