# FD5 复核入口

[A、B、C 首答及配对结果](summary.md) · [决策和证据](qualitative_cases.md) · [研究取舍](research_candidates.md) · [费用与阶段用时](cost_summary.json)

主实验使用 FINDER、BrowseComp-Plus 和 Tevatron 的既有实现。在作者的三阶段框架中，FIND 用线索定位实体，VERIFY 核对候选属性，DECIDE 判断证据能否作答。A 和 C 注入同一份作者手册，包含这三段指导和 16 条学习经验。B 使用上游的空经验提示。同题三臂只有系统经验、工具菜单按方案变化，每条从原始题面独立开始。官方实现、模型与数据各自保留上游署名。作者手册和 FINDER 源码的许可为 CC BY 4.0。公开分析使用中文释义，原文及版本见原作者发布页。[FINDER 官方源码](https://github.com/larryinx/finder/tree/5ec44da85fc3a98463c8326cd0fd6e82a150b77f) · [作者经验](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts/tree/a59109512ba3b4fae8673efed9dd8159c4c1ee77) · [BrowseComp-Plus](https://huggingface.co/datasets/Tevatron/browsecomp-plus/tree/144cff8e35b5eaef7e526346aa60774a9deb941f)

| 复核内容 | 文件 |
|---|---|
| 事前预算、分层、版本、必答字段 | [协议](../../protocol/fd5/plan.json) · [匿名队列](../../protocol/fd5/sample_manifest.redacted.json) · [字段](../../protocol/fd5/required_fields.json) · [资源哈希](../../protocol/fd5/sources.lock.json) |
| 首答与精读题的选择 | [首答封存](primary_seal.json) · [精读规则](../../protocol/fd5/review_rules.md) · [人工核验封存](main_review_seal.json) |
| 逐题可见证据与成本 | [全部计划臂](arm_results.jsonl) · [12 个预定配对](paired_results.jsonl) · [汇总](comparison_summary.json) · [逐臂工具数及费用](tool_usage.csv) |
| 轨迹与具体机制 | [状态和工具](decision_events.redacted.jsonl) · [全文抽查](visibility_audit.redacted.jsonl) · [经验覆盖](memory_alignment.jsonl) · [独立题分母](behavior_counts.csv) |
| 局部实验证据 | [初始状态与判据](../../protocol/fd5/diagnostic_plan.json) · [较早前缀](../../protocol/fd5/diagnostic_amendment.json) · [金额授权](../../protocol/fd5/financial_authorization.json) · [作者固定骨架](../../protocol/fd5/diagnostic_skeleton.md) · [真实配对](diagnostic_pairs.jsonl) |
| 费用、请求和部署审计 | [费用](cost_summary.json) · [模型](calls.redacted.jsonl) · [操作](tool_calls.redacted.jsonl) · [校准](retriever_preflight.json) · [核验](engineering_checks.json) · [发布清单](manifest.json) |

### 如何读证据

一条检索返回五个文首窗口。每个引用标明真实执行臂、操作序号与排名或页码，同时给出文本哈希和原返回文本内的字符区间（左闭右开，Unicode 字符）。一个模型决策可以一次发出多条查询。对于同批结果，只有下一次决策才有机会利用新信息。后续工具数从下个决策批次开始计。单页最多 4,096 个原检索片段分词器 token。工具次数包括被读页上限拒绝的提议，超过总上限、没有执行的额外提议另列。运行费用与独立评分费用分别可查，提供方缓存的 hit/miss 和所有返回 usage 均计入。[逐臂表](arm_results.jsonl)

`supported_correct` 表示有据正确。`correct_partial_disambiguation` 表示所求字段有据、部分辨别线索仍欠核实。`correct_unsupported` 表示评分正确但当前可见材料未证实。其余分别表示错误且有相关材料但关系错接、错误且缺依据、无法判断。计数里的“有据救回”从严采用第一类，字段有据但消歧不足的救回另列。阅读新带入字段、换查询后首次取得字段、最终得分属于不同观察。具体样本为富集的开发题，每臂一次。随机生成与不同搜索路径可能同时影响结果。

### 本地复核

仅凭 Git 仓库即可核对发布哈希及两个配对分母。在仓库根目录执行下行，使用 Python 3.11 或更高版本。

```powershell
python scripts/fd5.py verify
```

原机保留可复核的私有请求、工具返回和独立评分。下列操作仅做本地检查。每份入口都绑定原 FD5 时钟与停机标志。公开包以题别名和哈希标识原材料。人审仅一人，也知道分组结果。精选状态另有同批可见性的核对。

```powershell
$env:PYTHONPATH='scripts;.local/fd2/extras'
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
& $py -m unittest discover -s tests -p test_fd5.py
& $py scripts/fd5.py audit
& $py scripts/fd5.py verify
```

运行顺序及现场环境见[完整指引](../../docs/FINDER_FD5_READING_ENHANCED_EVALUATION_GUIDE.md)。首次正式请求在协议冻结之后。主调度器只依时间、费用、次数与技术状态准入。私有分析恢复可见工具窗口，全消息比对另核验模型与工具调用 ID，通过已见文档和真实页边界绑定每个回执。发布扫描核对原始题面、查询、标准答案、长篇原文、私有推理和凭证。仓库保留匿名统计与必要的人工释义。

主表保留上游返回给调用者的 `Trajectory.final_answer`。在 F04-B 与 F05-B，这个字段由上游从推理字段提取。两个普通答复栏均为空。可见终答复核列为未知，对应区间见 `visible_only_sensitivity`。局部实验中编号 L1 和 L2 指已封存的 B 历史及 C 历史，尾字母 B、K、C 表示无手册、作者固定骨架、完整手册。原 B 历史的三次初始金额拒绝单列在 `initial_admission` 中，真实模型采样每种条件各一次。
