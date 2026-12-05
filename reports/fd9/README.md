# FD9 强工具基线下的经验可学习性

**当前公开的是来源阶段。** 30 道官方学习题各有 3 条实测轨迹及评分，模型完成 7 份开放式对照、6 份正式反思。最终手册待整理，24 道新题的 96 个验证位置均未启动。[中文研究报告](summary.md) · [详细账本与阶段报告](checkpoints/source90/status.md) · [来源案例](source_cases.md)

## 从干净克隆复核

在仓库根目录执行 `python scripts/fd9_checkpoint.py verify`。只需 Python 标准库。它校验封存文件的 SHA256、来源题与预备题的实际运行、每笔费用及 token 合计，以及 96 个验证位置的真实状态。源文档和完整模型消息保存在实验机，公开事件链保留匿名任务、工具回包、输出和输入前缀的哈希。

| 资料 | 可以复核什么 |
|---|---|
| [事前计划](../../protocol/fd9/plan.json)、[选题与排除](../../protocol/fd9/sample_manifest.redacted.json)、[预备题门槛](../../protocol/fd9/source_reserve_gate.json) | 预先选取的来源和验证题、同题重复次数、四组顺序、预备题启用依据 |
| [来源结果](source_results.jsonl)、[配对清单](source_pair_inventory.jsonl)、[轨迹概要](source_trajectory_profiles.jsonl) | 90 条首答、按题聚合、字段和关系、7 个入选配对 |
| [对照证据](source_contrasts.redacted.jsonl)、[机会计数](source_behavior_counts.csv)、[人工编码](source_opportunity_coding.json) | 同一文档是否真正出现、字段首次可见的位置、成功替代路径及无法判断的题 |
| [实际反思](checkpoints/source90/learning_receipts.redacted.jsonl)、[证据引用核对](checkpoints/source90/citation_audit.redacted.jsonl) | 模型动作原文摘录、决策阶段、来源配对和严格引用检查 |
| [费用](checkpoints/source90/cost_summary.json)、[请求明细](checkpoints/source90/calls.redacted.jsonl)、[工具明细](checkpoints/source90/tool_calls.redacted.jsonl)、[时钟](checkpoints/source90/runtime_metrics.json) | 缓存命中、实际用量、账本是否一致、并发重叠与排队 |
| [验证位置](checkpoints/source90/validation_slots.jsonl)、[工程核验](checkpoints/source90/engineering_checks.json)、[阶段校验清单](checkpoints/source90/manifest.json) | 独立验证 0/96，原始分发修复、消息与工具回包的会话隔离、已封存文件 |

文档与证据位置按哈希对应。工具可见文本和短引文取 UTF-8 字节。跨轨迹文档和结构化事件按项目的规范 JSON 编码后取哈希。

## 在原部署上执行各阶段

原部署通过下列命令运行各阶段。第七份正式反思尚待额度，其后的命令列出恢复顺序。首先校验旧版结果、分发回归和本地资源，再锁定协议，随后核对真实检索和付费接口，最后才启动来源题。研究执行需要实验机上的语料、索引、匿名 ID 对照、历史回执和已授权的供应商凭证。公开复核只需仓库中的材料。每笔付费逻辑请求的编号、请求哈希、送达回执和结算共用一本账。相同输入的确证回包可恢复使用，送达未知的预约保留核对。

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONPATH = 'scripts;.local/fd2/extras'
$env:PYTHONUTF8 = '1'
& $py -m unittest discover -s tests -p 'test_fd9*.py' -v
& $py scripts/fd9.py freeze-plan
& $py scripts/fd9.py preflight
& $py scripts/fd9_admission.py collect-core
& $py scripts/fd9_admission.py grade-source-core
& $py scripts/fd9_admission.py source-reserve
& $py scripts/fd9_admission.py seal-sources
& $py scripts/fd9_admission.py analyze-sources
& $py scripts/fd9_admission.py reflect
& $py scripts/fd9_admission.py curate
& $py scripts/fd9_admission.py freeze-assets
& $py scripts/fd9_admission.py evaluate
& $py scripts/fd9_admission.py grade-new
& $py scripts/fd9_admission.py analyze-new
& $py scripts/fd9_admission.py report
& $py scripts/fd9_admission.py seal
```

来源每题三个独立会话均从 K 开始。验证四组唯一的计划差异是初始系统消息里的手册。演员私有历史与已见文档集合按会话分开。新题的明文输入在 L 冻结后才发给演员，评分参考在对应阶段全部普通终答封存后才解锁。检索使用单一标量服务，每次编码一条查询。遇到预订上限或未知付费状态时，入口保留已完成回执。[执行代码](../../scripts/fd9.py) · [演员适配](../../scripts/fd9_actor.py) · [评分规则](../../protocol/fd9/score_rules.md)

核心采集中有两次并发费用预约在发送前被拒绝。当时已完成 66 条轨迹，1,168 次请求均已结算。恢复入口是 `scripts/fd9_admission.py`，子命令与上表相同。它核实该编号没有预约、已发请求文件或送达回执，然后等待竞争预约释放。下一次准入仍由原子账本重新核定完整额度。原来的四个名额、每题预算及模型消息都保留。跨恢复轨迹的墙钟从原来的第一笔请求算起。[恢复补充记录](../../protocol/fd9/admission_recovery.json) · [费用等待回归](../../tests/test_fd9_admission.py)

FD0 曾分析原作者公开的测试标签。FD9 只为核验划分读取官方 ID 指纹，采样、学习、评分和独立验证均使用指定的 learn 或 validation 题。DeepSeek 的公开接口没有该实验可用的请求级 seed，三个来源会话各有独立请求与回执。

## 与作者学习流程的对应

作者比较同题错误轨迹和正确参考，再把文字经验整理到 FIND、VERIFY、DECIDE 三个阶段。FD9 复用相同的条目类型、编号、解析、渲染、编辑账本和 YAML 容量。来源演员在采集期间固定使用 K。选择参考时要求有实际字段证据，同时考虑关系完整度、工具操作和决策次数。反思器接收真实搜索、读页、普通可见输出和本次来源评分。独立的开放式对照先完成，随后每条合格错答最多提出一条可迁移经验，允许零条。整理器通过同一付费接口返回结构化编辑，按来源顺序每五份一批执行，保留每个版本。此适配不具有作者在线 ReAct 整理器的多轮工具交互。只有本轮已执行且可核验的动作算实际验证。[学习规则](../../protocol/fd9/learning_rules.md) · [实现](../../scripts/fd9_learn.py) · [作者 FINDER 源码](https://github.com/larryinx/finder/tree/5ec44da85fc3a98463c8326cd0fd6e82a150b77f)

人工核对在汇总阶段记录机会、竞争解释和反例，所有人工释义与模型自己生成的手册分文件保存。实验输入沿用官方发布条件，仓库公开匿名摘要和通用经验。作者完整手册由原始资源及其字节哈希标识。[官方 BrowseComp-Plus 数据集](https://huggingface.co/datasets/Tevatron/browsecomp-plus) · [固定配置](../../protocol/fd9/config.redacted.json) · [样本曝光审计](../../protocol/fd9/exposure_audit.json)

F 使用作者原文件的 37,951 字节，SHA256 为 `9a807b3d9f3a0e52d40c28d3f55b7532692df6603e0d2654e0acced848215bc5`。[固定版本的作者手册](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts/blob/a59109512ba3b4fae8673efed9dd8159c4c1ee77/experience/deepseek/finder.md)
