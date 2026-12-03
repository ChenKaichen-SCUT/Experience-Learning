# FD1 数据与复核

结论在[中文报告](summary.md)，完整的同题对照在[六道脱敏案例](qualitative_cases.md)，两个待研究的问题和可推翻它们的验证在[研究候选](research_candidates.md)。项目基于 FD0 已发布提交 `701471632ad9f9a33f3ddeea120051f90f5ee088`。FD0 的原有报告和来源锁可单独核验。

## 证据与抽样

| 来源 | 本轮使用 | 用途 |
|---|---:|---|
| `BCP_EXTERNAL` | GPT-5、o3 各 6 条完整历史 | 同题跨模型看实际动作、五条原始返回及终答。两份固定版本文件各含 830 行、830 个不同题号。 |
| `FINDER_ORIGINAL_VAL` | 0 条 | 作者公开包提供标签和手册，未取得作者原始验证执行日志。 |
| 本轮同前缀对照 | 4 个状态，各 1 次 FINDER 和 1 次 Vanilla | `FINDER_NEW_LOCAL` 为带手册条件，`VANILLA_NEW_LOCAL` 为其对照。均为 `foreign_prefix=true`，每次只测下一步。 |

沿用作者的随机种子、排序和 FD0 的划分指纹，训练、验证和最终评估题号互斥。在 val100 内按固定哈希顺序筛查前 30 题。评分侧只解密所筛记录的终答和官方参考。公开的排行榜只有汇总分；31 份终答规范化完全匹配，5 份可以自动判错，其余 24 份经本地语义核阅，最后 38 对、19 错、3 未知。筛出的 30 题有 4 道一对一错、17 道双对、7 道双错、2 道至少一侧未知。每层按原顺序取 4、1、1 题，共 12 条；只为这六题解密题面、历史工具输出及标注文档号。[抽样计划](../../protocol/fd1/plan.json) · [隔离评分底稿](../../protocol/fd1/grade_review.json) · [来源、SHA-256 与投影列](../../protocol/fd1/sources.lock.json)

先冻结抽样，再记录只含问题线索和首批返回的首遍笔记，之后复核后续搜索、终答与支持关系。首遍为缩略视图；V01 第 2 位窗口的漏读在二遍明确更正。两遍和待定终答核阅来自同一名 Codex，不能视为独立人工复评。后期关键点系根据已发生的过程选择。用于外部对照的两个模型提示、实际最大预算和版本快照都不能从逐行记录确认。原始返回中的五段文本才算可见；题库的 gold/evidence 只用于定位和事后核对。本文的“标注文档”专指 gold，evidence 的覆盖另列。以实际窗口字节校验重复，保留所有原始事件序号及空输出位置；未读取或重放历史模型的推理文字。[首遍原注](../../protocol/fd1/first_pass.json) · [二遍语义底稿](../../protocol/fd1/case_review.json) · [官方运行说明](https://github.com/texttron/BrowseComp-Plus#-downloading-trajectory-data)

## 表的读法

| 文件 | 独立单位与字段 |
|---|---|
| [案例](cases.redacted.jsonl) | 每行一条外部轨迹，共 12 行。记录标签来源、终答支持度、官方加密行的行号及哈希。 |
| [决策点](decision_events.redacted.jsonl) | 27 个历史状态，含首遍和重点复核。搜索次序从 1 开始，原始事件下标从 0 开始。窗口代号仅在同一道题内跨模型共用。 |
| [成败配对](success_failure_pairs.jsonl) | 每题一行。双对、双错组在缺失的一侧使用空数组。可按 `event_id` 回到实际排名、动作及反馈。 |
| [行为计数](behavior_counts.csv) | 每列明确按不同题 `qids` 或轨迹 `runs` 计数。没有观察机会单列，成败两侧可含同一题。两侧均有机会时才计入该行的同题混合对数。 |
| [经验核对](memory_coverage.jsonl) | 6 类实际状态分别核对作者 16 条原经验及 3 段固定骨架。适用前提、具体动作、工具能力和真实行为分列。 |
| [局部调用](local_probes.redacted.jsonl) · [HTTP 账本](calls.redacted.jsonl) | 2 行技术探针、8 行正式决策。保留同一次输出中全部动作的顺序、查询哈希、配置、用量与费率，不发布查询原文或凭据。 |
| [成本与耗时](cost_summary.json) · [完整性清单](manifest.json) | token 按当时段计费，推理已含在输出；文件有 SHA-256、字节数，JSONL/CSV 另有行数。 |

A/B 的共同职业资料从原始工具输出逐字相同，两条完整历史前缀仍各不相同。C/D 故意保留“有个人简介”和“只有机构背景”的差异。每个状态中两臂使用相同问题、按原顺序序列化的搜索及原样可见回包、工具定义、当前模型与思考设置，系统提示由固定 FINDER 源码渲染，只改变手册。异构工具历史放在相同的中性文字段中，没有伪造 DeepSeek 的旧消息或推理。先提交状态哈希和读法，调用后隐去臂别给实际动作编码，再对回请求账本。没有开通需单独凭据的远程检索服务，本地没有对应索引。返回的 18 项动作均无新工具反馈。[局部预注册](../../protocol/fd1/probe_plan.json) · [动作盲评底稿](../../protocol/fd1/probe_review_blind.json)

## 可运行的命令

原运行环境为 Windows、CPython 3.13.12、requests 2.34.2、pyarrow 26.0.1。在仓库根目录执行。以下公开结果验算不需要 API 密钥、原始轨迹或网络。

```powershell
python scripts/fd1_verify.py --public-only
```

若要复算外部轨迹统计，需要 Git、Python 及官方加密下载。已有 FD0 环境可直接使用原虚拟环境；首次检出先运行以下准备命令。FD1 可从原始官方 ID 清单重建同一份划分，无需重新运行 FD0 报告分析。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/download_public.py
```

随后执行以下步骤。macOS / Linux 将 Python 路径换成 `.venv/bin/python`。正式核阅的人工判断已入库，复算保留这些判断；程序从固定版本的真实记录重建数值与索引。全部明文只写入被 Git 忽略的 `.local/fd1/`。

```powershell
.\.venv\Scripts\python.exe scripts/fd1_sources.py
.\.venv\Scripts\python.exe scripts/fd1_data.py questions
.\.venv\Scripts\python.exe scripts/fd1_data.py screen
.\.venv\Scripts\python.exe scripts/fd1_data.py select
.\.venv\Scripts\python.exe scripts/fd1_data.py trace
.\.venv\Scripts\python.exe scripts/fd1_review.py
.\.venv\Scripts\python.exe scripts/fd1_report.py
.\.venv\Scripts\python.exe scripts/fd1_memory.py
.\.venv\Scripts\python.exe scripts/fd1_verify.py
```

`fd1_metadata.py snapshot` 留存小型官方网页和费率回执，`fd1_metadata.py lock` 校验上游 Git 对象、手册、论文、加密运行文件与投影字节后重建来源锁。费率网页会随时间更新，复核历史账单时应使用已提交的原始快照哈希和计价表。私有 HTTP 回执仅在原机保留，原机可运行 `python scripts/fd1_receipts.py` 重新脱敏。历史实测脚本为 `scripts/fd1_probe.py`，它需要显式执行参数，并检查原授权时间、已发请求和预留余额。离线复算不会重新发模型请求。[费率](https://api-docs.deepseek.com/quick_start/pricing/) · [思考设置](https://api-docs.deepseek.com/guides/thinking_mode/)

研究数据来自 Tevatron 的 BrowseComp-Plus 官方发布；运行记录仓库公开且未标示独立许可证，本仓库只发布衍生、脱敏的统计与关系描述。FINDER 手册和代码遵循所引固定版本的许可，原始材料在对应上游获取。[官方题库](https://huggingface.co/datasets/Tevatron/browsecomp-plus) · [官方轨迹](https://huggingface.co/datasets/Tevatron/browsecomp-plus-runs) · [FINDER 发布包](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts) · [固定源码](https://github.com/larryinx/finder/tree/5ec44da85fc3a98463c8326cd0fd6e82a150b77f)
