# ExpeL-5 · 面向当前决策的局部经验提取

固定历史来源和干预时刻，在 48 个已研究游戏上对比静态示例、完整历史和自动提取的连续片段。三组分别成功 **30、28、29 题**。局部经验只恢复了 1 道静态原本就会完成的任务。事前规定须分别净增至少 5 胜，未达到，未扩大到剩余 63 题。

[研究报告](outputs/EXPEL_5_REPORT.md) · [真实缺陷调查](outputs/EXPEL_5_FAILURE_INVESTIGATION.md) · [逐题配对](outputs/task_comparison.csv) · [实际成本](outputs/cost_summary.json)

## 从决策输入追到实际终局

| 阶段 | 核查入口 |
|---|---|
| 研究约束与冻结时间 | [原始协议](PROTOCOL.zh.md) · [事前设计](design.json) · [运行配置](resolved_config.yaml) · [两次 Git 封存](outputs/publication_stages.json) |
| 游戏与原始历史来源 | [128 题资格审计、48 题排序和保留清单](outputs/pilot_manifest.json) · [ExpeL-4 的原始研究](../expel_4/README.md) |
| 第三步后提取器真正能看到什么 | [请求、可见思考和未执行的动作提议](outputs/extraction_requests.jsonl) · [同一个冻结模型的实际回执](outputs/extraction_results.jsonl) |
| 最终提供给执行器的示例 | [逐字正文、范围与原始事件哈希](outputs/local_experiences.jsonl) · [正式续程前冻结的完整请求哈希](outputs/execution_plan.json) |
| 如何验证公平、是否实际改变结果 | [前缀核验](outputs/prefix_verification.jsonl) · [真实续程及复用索引](outputs/local_evaluation_episodes.jsonl) · [逐题经验使用反馈](outputs/local_experience_feedback.jsonl) · [全部配对统计](outputs/metrics_summary.json) |

提取器接收任务、可见执行历史、下一步提议和一份已选的历史轨迹，只返回一个包含起止步骤的判断。程序从原历史中复制内容并标记省略位置。模型的分析理由不进入执行器。若改用另一种 Agent 环境，只需让适配器输出原始轨迹单元、决策前可见消息并恢复相同状态，核心提取、回退和逐字核查不依赖任何物体或动作词表。本轮没有验证跨环境效果。

在仓库根目录运行以下命令可重建输入、核对实际 HTTP 和环境回执并重新计算配对区间。完整核验需要 Python 和 NumPy，无需 GPU 或 Docker。

```powershell
python -E experiments/expel_5/run.py verify --full-stats
```

[分阶段执行、数据隔离与全新 GitHub 检出核验](run_commands.md)。
