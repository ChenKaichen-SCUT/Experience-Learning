# FD9 强工具基线下的经验可学习性

[中文研究报告](summary.md) · [来源成败对照](source_cases.md) · [新题成败对照](qualitative_cases.md) · [研究取舍](next_direction.md)

## 在干净的克隆中复核

在仓库根目录运行 `python scripts/fd9_release.py verify`。这个入口只使用 Python 标准库。它重新核对公开文件的 SHA256、选样排除、预备题门槛、冻结顺序、实际组别和预算、经验来源、按题配对结果、token 与费用加总。公开材料保留匿名事件编号，完整回执留在实验机。

文件哈希直接取文件字节。工具可见文本及短引文哈希取 UTF-8 字节。跨轨迹文档标识和结构化事件哈希沿用项目的规范 JSON 序列化，保留键排序和字符串引号。[逐题可读对照表](task_matrix.md)

| 数据 | 可复核内容 |
|---|---|
| [事前计划](../../protocol/fd9/plan.json)及[选样清单](../../protocol/fd9/sample_manifest.redacted.json) | 官方划分、历史排除、固定队列、三个来源尝试和四组新题顺序 |
| [来源统计](source_results.jsonl)及[配对选择](source_pair_inventory.jsonl) | 所有来源槽位、逐题成败、有据成功、参考轨迹选择、未开放槽位 |
| [来源行为](source_behavior_counts.csv)及[逐对回包](source_contrasts.redacted.jsonl) | 独立来源、可比较机会、成功反例、字段第一次可见的位置 |
| [反思凭据](reflections.redacted.jsonl)、[编辑历史](curator_edits.redacted.jsonl)及[最终溯源](experience_provenance.jsonl) | 两边真实回包哈希、反思纳入或拒绝、作者编辑账本、最终条目来源 |
| [新题结果](new_task_results.jsonl)、[题级差](paired_results.jsonl)及[统计](comparison_summary.json) | 首答评分、字段和辨别关系、工具数、费用和配对区间 |
| [新题行为](new_behavior_evidence.redacted.jsonl)及[所有新轨迹摘要](new_trajectory_profiles.jsonl) | 字段所在页或搜索排名、另一组是否实际见过同一来源、同一批次的可见性 |
| [按次计费](calls.redacted.jsonl)、[工具操作](tool_calls.redacted.jsonl)及[运行时间](runtime_metrics.json) | 单次请求和各组总量、真实排队、API 与检索的时间交集 |
| [资源锁](../../protocol/fd9/sources.lock.json)、[工程预检](engineering_checks.json)及[发布清单](manifest.json) | 对应的源码、权重、语料、索引、分页和公共分发回归 |

## 在原部署上执行各阶段

以下命令对应实验实际入口。研究执行需要在原工作区单独保管的语料、索引、匿名 ID 对照、历史回执和已授权的供应商凭证。公开验证无需这些材料。每付费逻辑请求的编号、请求哈希、送达回执和结算共享同一本账。相同输入的确证回包可恢复使用，送达未知的预约保留核对。

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONPATH = 'scripts;.local/fd2/extras'
$env:PYTHONUTF8 = '1'
& $py -m unittest discover -s tests -p test_fd9.py -v
& $py scripts/fd9.py freeze-plan
& $py scripts/fd9.py preflight
& $py scripts/fd9.py collect-core
& $py scripts/fd9.py grade-source-core
& $py scripts/fd9.py source-reserve
& $py scripts/fd9.py seal-sources
& $py scripts/fd9.py analyze-sources
& $py scripts/fd9.py reflect
& $py scripts/fd9.py curate
& $py scripts/fd9.py freeze-assets
& $py scripts/fd9.py evaluate
& $py scripts/fd9.py grade-new
& $py scripts/fd9.py analyze-new
& $py scripts/fd9.py report
& $py scripts/fd9.py seal
```

来源每题三个独立会话均从 K 开始。验证四组唯一的计划差异是初始系统消息里的手册。演员私有历史与已见文档集合按会话分开。新题的明文输入在 L 冻结后才发给演员，评分参考在对应阶段全部普通终答封存后才解锁。检索使用单一标量服务，每次编码一条查询。遇到预订上限或未知付费状态时，入口保留已完成回执。[执行代码](../../scripts/fd9.py) · [演员适配](../../scripts/fd9_actor.py) · [评分规则](../../protocol/fd9/score_rules.md)

核心采集中有两次并发费用预约在发送前被拒绝。当时已完成 66 条轨迹，1,168 次请求均已结算。恢复入口是 `scripts/fd9_admission.py`，子命令与上表相同。它核实该编号没有预约、已发请求文件或送达回执，然后等待竞争预约释放。下一次准入仍由原子账本重新核定完整额度。原来的四个名额、每题预算及模型消息都保留。跨恢复轨迹的墙钟从原来的第一笔请求算起。[恢复补充记录](../../protocol/fd9/admission_recovery.json) · [费用等待回归](../../tests/test_fd9_admission.py)

FD0 曾分析原作者公开的测试标签。FD9 只为核验划分读取官方 ID 指纹，采样、学习、评分和独立验证均使用指定的 learn 或 validation 题。DeepSeek 的公开接口没有该实验可用的请求级 seed，三个来源会话各有独立请求与回执。

## 与作者学习流程的对应

作者比较同题错误轨迹和正确参考，再把文字经验整理到 FIND、VERIFY、DECIDE 三个阶段。FD9 复用相同的条目类型、编号、解析、渲染、编辑账本和 YAML 容量。来源演员在采集期间固定使用 K。选择参考时要求有实际字段证据，同时考虑关系完整度、工具操作和决策次数。反思器接收真实搜索、读页、普通可见输出和本次来源评分。独立的开放式对照先完成，随后每条合格错答最多提出一条可迁移经验，允许零条。整理器通过同一付费接口返回结构化编辑，按来源顺序每五份一批执行，保留每个版本。此适配不具有作者在线 ReAct 整理器的多轮工具交互。只有本轮已执行且可核验的动作算实际验证。[学习规则](../../protocol/fd9/learning_rules.md) · [实现](../../scripts/fd9_learn.py) · [作者 FINDER 源码](https://github.com/larryinx/finder/tree/5ec44da85fc3a98463c8326cd0fd6e82a150b77f)

人工核对在汇总阶段记录机会、竞争解释和反例，所有人工释义与模型自己生成的手册分文件保存。实验输入沿用官方发布条件，仓库公开匿名摘要和通用经验。作者完整手册由原始资源及其字节哈希标识。[官方 BrowseComp-Plus 数据集](https://huggingface.co/datasets/Tevatron/browsecomp-plus) · [固定配置](../../protocol/fd9/config.redacted.json) · [样本曝光审计](../../protocol/fd9/exposure_audit.json)

F 使用作者原文件的 37,951 字节，SHA256 为 `9a807b3d9f3a0e52d40c28d3f55b7532692df6603e0d2654e0acced848215bc5`。[固定版本的作者手册](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts/blob/a59109512ba3b4fae8673efed9dd8159c4c1ee77/experience/deepseek/finder.md)
