# FD8 复核说明

[中文研究报告](summary.md) · [逐题首答](new_task_results.jsonl) · [F03 六次真实读取](f03_trace.md) · [研究取舍](next_direction.md) · [费用账本](cost_summary.json)

本阶段沿用工程基线 `9bbf19e`。每个研究对象是一个冻结工具，G-B、G-D、G-R 各来自 T07 的一次保留。辅助的 FD6 阅读、检查和打开文档工具单列。所有正式主臂均用同一作者手册。读取原文的权限按题、实验组、工具批次隔离。每题每组只取首次执行。

## 公开复核

从本阶段提交检出后，Python 标准库即可核对发布清单、源代码与 schema 哈希、历史对照分母、局部预算、预备触发、逐题成对结果、费用和 token 总数。

```powershell
python scripts/fd8_release.py verify
```

[实验协议](../../protocol/fd8/plan.json)锁定了[盲参数规则](../../protocol/fd8/argument_policy.md)、[审阅规则](../../protocol/fd8/review_rules.md)、[6 个局部状态](../../protocol/fd8/local_plan.json)与[新题队列](../../protocol/fd8/new_queue.json)。[来源清单](../../protocol/fd8/sources.lock.json)核对本地权重、索引、语料、手册及 FINDER 版本。[官方模型与费率说明](https://api-docs.deepseek.com/quick_start/pricing/)

## 有历史私有回执的工作站

FD8 的实际私有目录是 `.local/parallel_runs/fd8`。这是指引中 `.local/fd8` 所指的唯一工作区，只有一份 SQLite 账本。题面在 cases，评分材料在 scoring 和 reviewer，原生回包在 receipts 和 offline，模型请求与响应在 http。工具容器看不到这些目录，只能通过当前臂的已见文档接口读原文。

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONPATH = 'scripts;.local/fd2/extras'
$env:PYTHONIOENCODING = 'utf-8'
& $py scripts/fd8_engineering.py baseline
& $py scripts/fd8_engineering.py archives
& $py scripts/fd8_engineering.py validation
& $py scripts/fd8_sourcecheck.py
& $py scripts/fd8.py report
& $py scripts/fd8_privacy.py
```

发布端核对完整交付后，用 `scripts/fd8_release.py seal` 生成公开清单，用 `scripts/fd8_privacy.py close` 写入私有停机标记。复核已经发布的版本只需 `verify`。

重新分析全部首答时，若发现“O 错、同来源阅读组对”的候选，`report` 会列出需独立核对的题臂。审阅其阅读前窗口及 O 的全部窗口，把逐臂判断保存在私有 `reviewer/reading-rescue-adjudication.json` 后再运行 `report`。已发布的[12 条审阅记录](reading_rescue_review.jsonl)包含每条判断、来源哈希、回包位置与字段支持度，可逐项核对严格救回计数。

历史调查的实际步骤为 integrity、sample、history、review-candidates、freeze、offline。研究员在独立私有目录中先记录来自原题的线索和位置，再审阅原文并裁定必要字段。线索可通过公开字符范围与题面在本地重建，审阅原文的哈希和三种坐标记录在[证据清单](witness_inventory.redacted.jsonl)。在验证公网检索或重放之前，运行工程测试。原始在线队列依次经过 local、grade-local、bundle、grade-bundle、core、gate、reserve、grade-core、grade-reserve；reserve 和 bundle 由各自事前条件决定是否派发。重新分析既有结果使用上面的只读回执路径。新的付费执行需要独立的研究授权。

## 数据口径

- [历史清单](historical_inventory.csv)按独立题去重。[各臂历史轨迹](historical_runs.redacted.jsonl)保留各自的已见集合哈希。FD1 其他模型历史和合成程序测试均不进入任务分母。
- 新题来自官方 100 道验证题。此前 FD7 的 6 个预留题位都按题号排除，其中 5 个只有题号可比。与其他可用旧题面及本轮已选题位还比较了文本近似度。[选样核查](../../protocol/fd8/exposure_audit.json)
- 3 个 FD2 离线案例当年的操作上限是 12；早期历史清单中的剩余量统一用本轮 50 次作参照。分阶段的实际预算与余量见[原阶段预算复核](../../protocol/fd8/historical_budget_audit.json)。6 个付费局部状态均来自 FD3 及之后。
- [盲读、等量输出与 oracle](offline_calls.redacted.jsonl)中的输出量包含实际序列化元数据。1/2/4 次调用结果按题配对，4096/1024 token 裁切只用于研究者侧比较，所有演员均收取原生回包。[来源与序列化位置核查](source_content_audit.json)排除了参数回显、元数据和错误提示冒充原文证据的可能。
- 局部只注册一件阅读工具。未注册的搜索提议也会消耗操作，收到明确拒绝。表中的成功搜索数、已注册阅读尝试、未注册操作与超预算拒绝分列。新题 O 仅能搜索，其余四臂各有同一搜索工具和自己的一件阅读工具。
- 首答判分只认普通可见终答。证据审阅先看原题、参考和该臂的真实观察，不接收演员答案或组名；逐字引文经本地原文定位后再合并独立答案分数。字段支持与完整辨别关系分别统计。按相同来源、相同引文计算的首次出现对同义表达可能漏记。
- 新题配对的净差除以双方可评分题数，得到正确率差。其保守 95% 区间由救回和退化各自的 97.5% Clopper–Pearson 区间相减得到。精确 McNemar 的双侧 p 值仅作描述，每一对单独计算。小样本、多个比较及开发集选样都限制推广。
- 费用按服务商真实缓存命中、未命中输入及输出结算。逐题成对成本含本臂作答与独立评分，触发判定在费用分项中另记。Qwen 计算的回包 token、反复进入上下文的回包 token 和提供商计费 token 分列。运行耗时以实际区间及其重叠衡量。[运行指标](runtime_metrics.json)
