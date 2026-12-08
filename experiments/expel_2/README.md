# ExpeL-2 · 成功经验的可迁移性与适用条件

本轮固定 ExpeL-1 的 17 条 P1 规则和原执行器，对两个诊断集合的 262 个目标游戏进行受控示例替换。每个游戏的静态对照、原始召回、来源轨迹与逐步环境回执可以按身份连接。[正式报告](outputs/EXPEL_2_REPORT.md) · [真实缺陷调查](outputs/EXPEL_2_FAILURE_INVESTIGATION.md)

| 研究问题 | 对照或证据 |
| --- | --- |
| 实际召回历史的贡献 | 205 道历史题保留示例位置和同伴。双历史题测量 SS、HS、SH、HH，纯静态题单列顺序变化。[逐题干预](outputs/intervention_comparison.csv) |
| 相同语义距离的成功尝试能否互换 | 同类候选包含全部来源成功尝试，对 1,167 个历史—目标组合分别做两个位置的真实替换。[完整矩阵](outputs/transfer_matrix.csv) |
| 初始可见信息能否预测收益 | 生成阶段冻结两种盲评请求，字面相同的输入共享回执；可追查引文、推断、未知判断及原文。[来源盲评](outputs/source_experience_analysis.jsonl) · [目标盲评](outputs/target_compatibility_analysis.jsonl) · [游戏配对统计](outputs/predictive_signal_analysis.json) |

核心机制使用可见轨迹、示例顺序和真实反馈。人工得到的案例解释只进入报告。两批任务均用于诊断，本轮保持来源、分区和重复尝试身份。[用户协议](PROTOCOL.zh.md) · [预注册设计](design.json) · [冻结配置](resolved_config.yaml)

## 复核入口

```powershell
python -E experiments/expel_2/run.py verify
```

轻量核验在干净检出中读取相应文件即可运行。完整模型与环境重跑支持独立目录和断点恢复。[运行命令](run_commands.md) · [回执寻址与统计口径](reproduction_notes.md) · [执行回执索引](outputs/intervention_episodes.jsonl)
