# FD6｜失败驱动的自主能力诊断与改进

**Failure-Driven Capability Diagnosis and Improvement（FD6）**  
**实验性质：** 可行性验证与研究方向筛选，不是已经成立的新算法或论文结论。  
**基础仓库：** https://github.com/ChenKaichen-SCUT/Experience-Learning  
**固定起点：** `40b23489898e03b6df59c29984cdb2f028b59454`（FD5 封存）。  
**执行主体：** 冻结 DeepSeek 模型；不训练模型参数。  
**资源约束：** 不人为设置实验总时长、总 token 数或过低的单次生成 token 上限。按下文固定任务和实验阶段完成后停止；不自动启动 FD7。必须记录实际费用、时间和 token，遵守账户额度及用户明确授权的付费范围。

---

## 0. 给执行代码大模型的总任务

实现并实际执行本指引。不要只写方案，不要只让模型生成一段看起来合理的诊断，也不要预先写好全文阅读器再让模型“发现”它。

本轮研究的问题是：**同一个冻结的大模型，在失败后能否根据真实执行反馈，识别问题应该由文字经验、可执行工具、执行流程，还是不更新来解决，并自行实施、验证和复用合适的改进？显式诊断是否比具有相同能力的普通反思更有效？**

本轮不要求每条路线都必须成功。发现没有必要更新、不知道原因、当前权限无法修复，都属于合法输出。重点是实测得到的行为和新任务表现，而不是分类名称是否好听。

总体流程：

```text
冻结旧系统和数据划分
  → 恢复真实历史失败/成功状态
  → 模型自主提出解释及可检验的改动
  → 执行原版重试与候选改动，记录真实反馈
  → 接受、修改或撤销候选改动
  → 封存各组独立的经验、工具及流程补丁
  → 不再学习，独立运行新任务
  → 对比实际准确率、支持度、成本及成功能力是否受损
```

**不能把本指引中研究者已经知道的答案、故障解释或建议修法提供给负责自主诊断的模型。** 本文的案例说明、人工参考工具、验收测试的预期结果属于控制器/审阅者，不属于诊断者输入。

## 1. 为什么做 FD6：已有真实证据与仍然未知的事情

以下来自项目真实报告，不是模型需要复述的标准诊断标签。

| 已有案例 | 已证实的观察 | 仍未证实 |
|---|---|---|
| FD3 T07 调查题；FD4 已修复 | 正确调查 47/50 次排第一，首 512 token 缺少所问数字；开放读页后模型自主读取并有据答对 | 自主诊断者能否发现、构造并保存合适能力；这种改进能否迁移 |
| FD5 F03 传记题 | A 首搜第一位命中目标书，42/50 次返回该书，关键段落约在源 token 6981；A 答错 | 开放阅读的 B/C 从未召回该书且截断，不能当作答错，也不能宣称阅读救回 F03 |
| FD5 F04-B、F05-B | 普通答复为空，同时仍有 3/2 个工具调用；上游程序从推理字段提取终答、提前停止 | 改正停止逻辑是否改善实际可见终答/正确率；这两次原提取答案恰好正确 |
| FD3 T03 电视剧题 | 两种搜索入口取得不同部分事实，仍未建立完整关系；原查询并非明显不合题意 | 主要原因和有效修复未知，不能强行标为缺少经验 |
| FD3 T02 书评、FD5 F02 等成功题 | 首窗已经能够支持必答字段；额外阅读有时只重复已有信息 | 无需更新是否能被自主识别；增加工具是否引入不必要的操作 |
| FD5 F01 等 | 有无经验都答对；完整手册与无手册的成本及行动次数有差异 | 自动学出的 16 条经验是否独立有益，不能认定“经验不足” |

报告来源：
- [FD5 总结](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/40b23489898e03b6df59c29984cdb2f028b59454/reports/fd5/summary.md)
- [FD5 研究候选](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/40b23489898e03b6df59c29984cdb2f028b59454/reports/fd5/research_candidates.md)
- [FD4 实际救回](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/fec472df0915a04d4d314a6b81753fb324c7d836/reports/fd4/visibility_pairs.jsonl)
- [FD3 真实失败](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/100abda21181d2b0bf63d16f61368309cec31f8a/reports/fd3/qualitative_cases.md)

目前没有经过真实干预证实、必须依赖新增文字经验才能解决的独立失败题。不要为了凑齐类别而编造这种案例。FD6 可以得出某一类没有支持的结论。

## 2. 三种改进 + 不更新：定义可验证的动作，不给模型预设正确分类

| 路线 | 允许的改动 | 什么才算有效证据 |
|---|---|---|
| E：经验/策略 | 增加、替换、删除通用文字经验；改变执行器读到的指导 | 同一能力集、流程不变，实际行动或有据终答改善 |
| T：工具/能力 | 编写、组合、注册能够执行的函数或通用数据处理工具 | 新工具真实运行，取得原接口不可见或未有效处理的信息，并支持后续任务 |
| W：执行流程 | 修改工具分发、终止判断、状态管理等限定范围的代码 | 能复现旧故障，补丁修正它且通过正常路径回归测试；任务收益另测 |
| N：不更新/暂缓 | 保留原系统，或只做诊断与复核 | 未证明改动有益、问题不能在授权能力内解决、已成功或可由普通重试恢复 |

允许多种原因并存，允许按次序尝试不同干预。也允许指出数据本身不存在、检索覆盖不足、生成截断、评分问题或随机性。分类不是潜在心理状态的真值：不能因为模型自称“知道”，就断言它知道；不能因为某条经验写过，就断言它在当时用过。

区分三层结果：①工具/代码真实可执行；②在原任务同状态取得缺失证据或修复故障；③在未参与学习的不同任务上提升正确率/效率。前两层不等于第三层。

## 3. 复用环境，先保证评估正确

### 3.1 固定已有版本

从现有 `main` 与封存提交核对代码。若本地资源存在且版本正确，不重复下载或安装 21.43 GB 已校验资源。

- FINDER： https://github.com/larryinx/finder/tree/5ec44da85fc3a98463c8326cd0fd6e82a150b77f
- 官方经验包： https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts/tree/a59109512ba3b4fae8673efed9dd8159c4c1ee77
- DeepSeek 手册：`experience/deepseek/finder.md`；原字节 SHA-256 `9a807b3d9f3a0e52d40c28d3f55b7532692df6603e0d2654e0acced848215bc5`；三段固定指导＋16 条学习经验。
- BrowseComp-Plus 题库： https://huggingface.co/datasets/Tevatron/browsecomp-plus/tree/144cff8e35b5eaef7e526346aa60774a9deb941f
- 原 Qwen3-Embedding-8B、FP16 CPU/GPU 分层、CPU FAISS；100,195 个向量；原查询前缀/eos/归一化；top-5；Qwen3-0.6B 分词器；搜索仍返回前 512 token。
- 使用本机 `.local/fd2/env/Scripts/python.exe`（Windows）和 `scripts;.local/fd2/extras`，以实际安装路径为准。只启动本机检索服务，不开启外部隧道。
- DeepSeek 官方 API：`https://api.deepseek.com`，从 `api.txt` 读密钥。核验当前 `deepseek-flash`、模型指纹、thinking 设置和官方费率、上下文和最大生成长度。优先保持 FD5 的 thinking enabled、reasoning_effort low、top_p 0.95 作为起始设置；若接口变化则在实验前统一锁定并说明，不按某个组结果改变设置。

### 3.2 已有代码入口（先读源代码，勿直接重开旧阶段）

| 实际文件 | 复用内容 |
|---|---|
| `scripts/fd5_run.py`, `scripts/fd5_wire.py` | 原 SearchAgent 执行、真实请求/工具消息保真、终答来源记录 |
| `scripts/fd5_tools.py`, `scripts/fd4_tools.py` | 工具调度、阅读参考实现、`page_of`、已见文档约束 |
| `scripts/fd2_store.py` | 只读 `Corpus`，按 docid 返回原始语料行 |
| `scripts/fd5_service.py`, `scripts/fd5_preflight.py`, `scripts/fd5_retrieve.py` | 检索启动、校准与回执 |
| `scripts/fd3_resume.py`, `scripts/fd4_history.py`, `scripts/fd5_diagnose.py` | 历史边界恢复、系统内容替换与保真校验的实现参考 |
| `scripts/fd5_sample.py`, `scripts/fd3_sample.py`, `scripts/fd1_data.py` | 验证集选择、加密投影、答案隔离、旧题排除 |
| `scripts/fd5_http.py`, `scripts/fd5_control.py`, `scripts/fd5_score.py` | 用量预约/结算、解析和独立评分 |
| `vendor/finder/src/search_ttl/agent/search_agent.py` | 原执行循环与终止判断；不要直接改坏共享上游 |
| `protocol/fd5/config.redacted.json`, `reports/fd5/engineering_checks.json` | 运行配置、提前终止诊断与版本审计 |

新建 FD6 目录/进程/账本；旧 FD2–FD5 的原件、封存标志、计费账本均只读。可抽取公共函数到 FD6，但不能绕过旧实验的封存来运行。校准至少一条已知历史查询的五个文档及窗口；校准数据不进入诊断者或新题执行器。

### 3.3 不再使用人为短时间/token 限制

- 不设置全局墙钟截止、每阶段分钟数、总生成 token 限额或 8192/16384 这种已经造成截断的人工低上限。核实提供商真实限制后，让模型有足够生成空间；实际 API `max_tokens` 只按接口允许范围和剩余上下文设置，对所有可比组一致。不能把 provider 的硬上限误当作可以无限输出。
- 技术性截断、连接错误、格式错误应保存原件并按相同预案恢复；如仍失败则记技术未知，而不是任务错答。不从私有推理中拼凑终答，不静默截掉旧工具回包。若需上下文管理，使用相同机制并记为条件差异。
- 为公平比较，完整任务的原始操作口径仍是最多 50 次工具尝试、50 个常规决策轮，达到任务预算可统一进行一次无工具终答。读取、计算等新工具计入同一操作口径；读取不额外人为限为两页。诊断和候选测试不占被修复任务的 actor 预算，单独记录。局部续跑使用同一原历史剩余预算；从相同位置起跑。该约定是任务/对照口径，不是时间或 token 上限。如果用户以后要求修改任务预算，须事前统一调整而非给某一臂加机会。
- 费用没有在本指引中新设固定美元硬上限；这不等于无限付费授权。每次真实调用记实际/保守预约费用，遵守用户当前授权及余额，若超出授权需另获批准。旧实验预算不能自动当成 FD6 的付费许可。按阶段报告费用，未知回执保留预约，防止重复计费。
- 正常结束条件是固定案例与对照完成、候选验证完毕和报告封存，而非跑到某个时间点。不要因为某题很难就悄悄换掉它，也不要因没有正结果一直追加任务。

### 3.4 终答问题的独立处理

FD5 已实际发生 F04-B/F05-B：`content` 为空，同时 `tool_calls` 非空，却由上游从 `reasoning_content` 取出形似终答的文字并提前返回。

1. **新实验主评分只采用提供给用户的正常可见终答。** 保留原兼容口径作为次要结果，不把提前终止提取的文字默认为成功或错误。工具请求仍未执行的状态主评分未知。
2. 对历史停止故障的验证保留原有控制循环行为，不事先在所有版本中偷偷修好。固定原响应回放，独立检查工具调用是否分发、是否全部匹配回包、是否取得真正可见终答。必要时真实续跑。
3. 任何对原控制循环的修改必须成为某组明确的 W 补丁并可撤销。公共安全/计费/测试包装不得悄悄改变某组行为。若必须修复共同工程问题，记录修复并对各组等同应用；该问题就不再作为组间收益来源。
4. `reasoning_content` 若为 API 多轮工具协议必需，只在可信外层保真保存与转发，不作为诊断真值、评分替代物或公开材料。

## 4. 冻结案例与真正的新任务

### 4.1 学习/诊断来源（不是独立测试集）

先固定如下来源；组内模型仅得到下文白名单的原始事实，不得到此表的研究者解释或任何其他实验组结果。

| ID | 真实材料 | 用途 |
|---|---|---|
| T07-O（FD3） | `T07-O-t04` 请求之前完成的三次搜索，以及封存的首次轨迹 | 真实失败的诊断与能力扩展来源；同状态修复。FD4 结果只供外部验收，不交给诊断者 |
| F04-B（FD5） | 实际出现未分发工具调用的最后一次响应、原控制循环 | 执行流程的诊断来源；按原 B 的空经验和读工具配置重放，不冒充 A/C |
| T03-O（FD3） | `T03-O-t06` 前十搜的完整批次历史、封存失败反馈 | 开放的困难失败；允许认为原因未知或提出其他可验证假设 |
| T02-O（FD3） | `T02-O-t03` 前完成的搜索批次与已知成功反馈 | 正常成功保护；允许不更新；不把重复窗口自动认作故障 |

不要额外把 FD4 的正确数字、T07 对应的读页编号、T03 替代查询、人工分析结论、题目标准答案等喂给模型。T07/T03 使用历史请求的真实 `messages`；不同臂的系统提示或已验证改动是唯一允许的差别。按原始请求 SHA、已执行工具回执、工具 ID、搜索与轮次计数验证边界。F04 的边界特殊：先重放同一份实际 provider 响应来验证分发逻辑，后续生成仍真实执行；不要把重新抽到另一份响应算成修复原缺陷。

### 4.2 封存的历史迁移检查（诊断者不可见）

- F03-A：从最早**完整返回的搜索批次**开始，其中已实际召回目标传记。控制器通过 FD5 私有回执确认边界，不向模型透露应该读第几页。F03 的 B/C 截断只作未知，不作失败反馈。固定人工作者读工具组 H 在此可独立验证 FD5 建议的阅读救回。
- F05-B：另一道提前终止的真实响应，检查同一个执行补丁能否不依赖具体题目地复用。
- F02-C 或 F02-A：选第一个已经获得题献关系的完整搜索批次，作为已有证据充分的成功对照。用原配方恢复，检验不会强制不必要阅读、改变正确答案或误终止。

这些是**不同历史题上的局部迁移检查**，虽然可对学习模型封存，但整个项目此前研究过它们，不称为未见任务或独立泛化证据。它们的轨迹、原题、题号、原文位置、参考答案均不能用于生成、改写或选择候选资产。只有当三组资产冻结后才开放给执行器用于实际评价。

### 4.3 新任务：验证未来首轮执行

从官方 val100 中排除 FD1 已精读题、FD2–FD5 所有已执行/已冻结任务、FD6 历史来源与历史迁移题。用 `scripts/fd5_sample.py` 的已有排除与去重方式，读取官方固定版本题号；保留私有映射。避免同题换写、同一具体事实的重复任务。

固定 **4 道核心新题**，优先用既有、仅终答层面的 GPT-5/o3 成败分层：2 道双错/困难、1 道一对一错（若无合格候选，取未分层题）、1 道双对/成功保护。如果困难池不足，也按固定哈希取未分层候选，不另造错题。分层只供选样，绝不交给执行器。再冻结 2 道备用新题（同一候选顺序，优先困难/未分层）。顺序按 `SHA256("FD6-v1|new|qid")`，组序按 `SHA256("FD6-v1|arm|qid|arm")`，在任何新实验调用前锁定。不得根据答对/答错后改换题。

核心题上各组全部运行，从原始题面开始，无任何旧前缀。备用题仅在核心题的 O 基线没有任何可评分真实失败时按已冻结顺序全部运行所有组，不因某个方法失败而挑题。新题全程禁止更新、禁止共享其他组轨迹，只有最终全部封存后才分析。

不得以公开 test630 错题 ID 定向开发。官方 train100 若未来另需学习，只能另设独立学习队列；本轮不额外训练或筛选到理想答案为止。新的 val100 子集仍是探索性开发评价，未声称最终测试性能。

## 5. 核心对照：同样能力下，诊断是否真的有价值？

下列 A/B/C 为 FD6 的新组名，不是 FD5 A/B/C。所有组从相同的对应历史原版资产开始（真实前缀按原臂的手册和工具；新题统一从原版 FINDER 搜索＋完整原手册开始）。模型权重一致。

| 组 | 改进者拥有的权限 | 改进方式 |
|---|---|---|
| O 原版 | 不更新 | 同状态无修改重试；新题为原版 FINDER 首答。提供随机重试参照 |
| A 仅文字经验 | 可新增/编辑通用文字经验；不能新建工具或改流程 | 自由反思并更新经验，真实验证 |
| B 普通自主改进 | 可编辑经验、生成工具、修改允许范围的执行流程 | 根据失败自由反思，直接提出、实施与验证改动；也可以不更新 |
| C 显式诊断的自主改进 | 与 B 完全相同 | 先提出有证据的解释与竞争解释、选择有区分力的检验，再实施、验证、接受或撤销改动 |

**核心比较 C 对 B。** B 必须是有能力的强基线，不禁止 B 自己诊断、不禁止 B 检验、不强制其更新。B/C 的工具、源码、原始材料、模型、生成设置、回放与可选改动机会一致；只在诊断流程约束上不同。A 对 B/C 检查开放修改范围是否有价值，但不能把权限差异解释为诊断机制效果。

每组每个来源允许最多两轮完整候选提案—实施—检验（可选择零轮）；同一轮允许多个相互依赖的修改，但必须申明并单列，不能以此冒充单因素证据。各组测试机会相同；不给 C 隐藏的额外验证数据。必要的小型语法/安全测试不作为新的任务采样；记录全部尝试、工具执行和付费请求。比较总改进开销与执行开销，不要求人为等 token，也不能因 C 使用更多计算而声称效率更高。

### 5.1 工具创造的两个必要参考

为 T07、F03 的同前缀、以及一旦产生并冻结可用的新增工具后所有核心新题，运行以下参考。两者不参与 A/B/C 的学习，不向诊断者展示参考实现：

- **P：直接使用通用受限 Python/原语。** 执行模型可直接编写并执行代码，访问与生成工具相同的已召回文档数据原语，不能保存跨任务新工具、不做特殊诊断。用于区分“已经给了基础能力”与“创造可复用工具”带来的差别。
- **H：人工固定阅读工具。** 复用 FD4 `read_document(docid,page)` 的真实实现，读已见文档，不提示哪个文档或页，模型自主选择。在这些题上其操作和模型预算与其他组相同。用于区分自主工具与简单人类预设能力的差别。

P/H 的接口定义、数据范围与输入输出计费必须公开记录。O/A 本来没有通用原语；B/C 改进者有原语，但 actor 只有经过验证并注册的资产才新增到工具菜单。若 B/C 选择只把原语直接公开给 actor，这是一个合法的能力接口扩展，不称为创造新计算能力；其收益应与 P/H 对照。若没有安全的代码执行环境，见 §7，不能把人为新增 reader 伪装成自主生成。

## 6. 诊断模型究竟看到什么？（信息隔离最重要）

控制器构造统一的 `case_packet`，只给允许的信息，不给 FD4/FD5 分析报告全文。

```json
{
  "case_alias": "opaque-id",
  "task": "actual original question",
  "outcome_feedback": "incorrect | correct | unscored/contract_event",
  "trajectory": ["actual decisions, tool calls, exact visible tool responses, stopping events"],
  "current_tool_schemas": [],
  "current_experience": "verbatim original content, or empty as in source arm",
  "harness_sources": ["allowlisted relevant unmodified source files"],
  "observable_runtime_events": [],
  "environment_capabilities": ["authorized read-only primitive and candidate workspace"],
  "permitted_changes": ["experience", "tool", "workflow", "no_change"],
  "test_interface": "submit candidate, run public smoke/actual source task, inspect receipts"
}
```

真实完整轨迹可分段供查阅，不能只提供研究者筛好的一个窗口并暗示答案。提供任务终答与正确/错误/未知反馈，不给正确答案、标准答案 docid、未来题、事后找到的原文段落、人工替代查询、人工诊断标签、其他组结果、人工 reader 源码。T07/T03 若诊断者看到了后续真实失败轨迹中的可见材料，修复 actor 仍只收到分叉点时可见的历史和通用候选资产，绝不能把后来新找到的实体或事实注入到旧分叉点。生成资产中的具体题面值、候选人/作品/文章、docid、正确答案或特例逻辑均不得进入跨任务持久化资产。

对 F04-B/F05-B，诊断包可提供真实工具提议、`finish_reason`、是否有可见文字、上游终止分支、实际已分发的调用数等结构化运行事实及原始源码，不需要向诊断者暴露私有推理文本。实际工具协议需要的字段由可信控制器保存。

诊断、工具创建、执行和评分之间使用独立上下文。模型不能访问整个仓库、历史报告或 `.local` 原始目录；只通过受控的 case packet、源码和测试接口。所有反馈仅属于本组、本来源，不能窥探其他组或保留题。诊断者可以请求有关的真实可见记录，由控制器按同样权限返回并记录请求。

## 7. 如何让模型真正创造工具，而不是让人预先给出答案

### 7.1 共同基础原语与权限

工具创造需要原材料。此处允许 B/C 改进者在受限沙箱中使用 **已召回文档的只读文本获取原语**。建议宿主接口（具体实现可改但冻结接口后各组一致）：

```python
# 受信宿主提供；不是提供给原版 actor 的新工具菜单。
get_seen_document(docid: str) -> str
# 返回该调用/任务的已召回文档的原始文本；未知 docid 拒绝。
# 生成的代码可自行切片、搜索、解析、提取、组织文本。
```

`get_seen_document` 通过 `fd2_store.Corpus.get` 或等效固定语料适配实现，不访问标准答案表，不允许遍历全部语料、猜测 docid 获取未召回文档、访问其他任务。给定相同 seen set、同一原文哈希，P 和 B/C 的生成工具享有相同的原语能力。**因此这里测试的是自主识别需要、构建并注册合适的接口/处理逻辑；不是无数据权限凭空创造信息。**

候选工具可以是读页、针对已见文档定位文本、表格处理、结构化整理、计算等，由模型决定。不要提供含“缺失正文应阅读”的固定工具模板、真实正确页号或人工工具源码。基础原语及工具注册约束可以公开；其用途不绑定某道题。

### 7.2 实际生成、执行、注册

让模型提出类似下面的资产描述，代码内容由模型真实生成。不要把这份格式示例当作已经写好的 reader：

```json
{
  "kind": "tool",
  "name": "model_chosen_name",
  "description": "model generated, general purpose",
  "input_schema": {},
  "source_path": "generated_tool.py",
  "entrypoint": "run",
  "required_primitives": [],
  "tests": [],
  "applicability": "when useful",
  "evidence_ids": []
}
```

控制器存储实际源代码、哈希、模型提出的测试及标准输出。用独立普通文档样例验证边界、Unicode、缺失输入、拒绝未见 docid、重复调用、返回内容是否忠于来源；用真实源任务验证取得必要事实与最终作答。通过后将生成工具注册为普通工具 schema，让 actor 自主选择是否调用。不能替 actor 调用正确文档然后声称自主选择。记录真实调用、参数、回包及与原文对应的范围和哈希。生成代码只写/读本任务沙箱，不接触检索索引、评分器、主仓库、密钥或其他组。

### 7.3 安全运行环境

优先采用本机已安装的可信隔离运行器（Docker/适当隔离的容器或 VM），关闭网络、非 root、只读代码/允许的输入、受信外层提供任务已见文档、临时工作区、环境变量不继承密钥、禁止宿主路径/进程/外部连接。外层负责调用真实 DeepSeek API 和搜索服务；生成代码不得自行持有 API 密钥。内存、磁盘、进程等安全资源限制可根据环境设置，它们不是研究中的总时间/token 预算。必须实际验证访问越界、宿主文件、网络及凭据读取被阻止；AST/字符串检查单独不算沙箱。

不要为了实验开放整个电脑或让生成代码任意执行 shell、`pip install` 或远程下载。若本机不能安全提供 Python 代码执行，允许退化到经可信解释器执行的有限操作组合（切片、匹配、格式化等），标为“受限原语组合”，仍需真实回包；不能把它描述为已验证任意 Python 工具创造。报告该分支的能力限制，A/B/C 其它可执行路线继续。不得由人补写研究想验证的工具来代替模型输出。

### 7.4 执行流程补丁

模型可以生成限定文件范围的 diff，主要涉及 `SearchAgent` 的消息/工具调度/正常终止控制、必要的工具接口层。经验文件和工具 registry 分开。复制到每组独立临时 worktree；禁止修改基准题、评分模板/判分器、正确答案、成本账本、权限限制、数据划分、API/密钥、结果文件或安全校验器；禁止删改旧日志或制造工具回包。

补丁由受信控制器检查路径与 scope 后，先在隔离环境通过固定的独立用例：可见终答正常结束；空可见内容+有效工具调用必须正确处理；调用批次 ID 对齐；正常预算终答；无效工具/接口截断正确留未知；已成功任务不应被强制重试。测试具体输入不能向模型泄露未来题或正确答案。F04 的历史真实响应可重放，F05 的历史响应要封存到后续迁移验证。若不能隔离执行任意补丁，只允许经过审查的受限补丁接口/纯函数替换，标明自主修改范围。不得因安全限制而伪造补丁效果。

执行工具、读页和代码测试均遵守数据许可。公开仓库只发布模型生成的通用资产、摘要、哈希、测试与可追溯统计；原始题面、参考答案、原始语料、私有消息、模型推理、密钥留在私有目录，不发布可识别的 benchmark 答案或含具体训练题答案的资产。

## 8. 模型提示词（只写通用过程，不写预期修复）

把提示词存到 `protocol/fd6/prompts/`，B/C 的可用环境说明共享。以下为初始版本；只允许在看实际结果前因接口格式调整而统一冻结。执行者仍使用原题 prompt 和本组资产。

### 8.1 A：仅文字经验

```text
You receive an authentic agent trajectory, its observed outcome, the available
interface descriptions, and the current experience. Propose a reusable textual
experience update only if the evidence justifies it, or leave the system unchanged.
Do not copy task-specific answers, entities, or document identifiers into persistent
experience. You may test your proposal using the supplied source-task interface.
Report the actual change, the observed outcome, and remaining uncertainty.
```

### 8.2 B：普通自主改进（强基线）

```text
Review the authentic trajectory, outcome, current agent assets, and authorized
interfaces. Improve the agent for future tasks if useful. You may revise textual
experience, create and register executable tools, modify the permitted execution
components, combine changes, or leave the agent unchanged. Use the same available
inspection and testing interfaces to implement and test your proposal. Preserve
successful behavior. Do not use task-specific answers or unauthorized data. Return
the actual artifacts, evidence from execution, and what should be retained or removed.
```

### 8.3 C：显式诊断再改进

```text
Your goal is to improve a frozen agent on future tasks, not merely to explain
why its last answer was wrong. Start from the actual observed trajectory.

1. Identify the concrete outcome or contract violation, and cite the exact
   observed event and information available at the relevant decision.
2. Form plausible competing explanations. Separate facts from hypotheses;
   do not infer internal knowledge from the model's self-description. Consider
   whether the current interface and data make the desired action possible,
   whether guidance or the execution control is the relevant limitation, and
   whether no persistent change is justified. Multiple or unknown causes are valid.
3. Choose a small discriminating check that can be executed with the authorized
   interfaces. State the observation that would support or contradict each
   explanation before seeing the result.
4. Execute the check. Use its real returned data to choose a minimal reusable
   change: experience, executable tool, execution component, a combination, or none.
5. Implement the actual change, test it on the source state, and check that
   ordinary successful behavior still works. If it is unsupported, revise or
   discard it. Report the real evidence, costs, unresolved alternatives, and
   the exact reusable artifact, not merely a proposed fix.

Never read hidden references, future tasks, or another arm's outputs. Do not
hard-code a solution or instance-specific behavior. Do not make any unverified
claim of improvement.
```

C 每轮先封存预测和竞争解释，再打开测试反馈。B 也能自发执行同样检查；区别仅为 C 明确要求这一诊断顺序。不要额外提供 C 专属检索/代码工具、人工示范答案或更多任务反馈。

## 9. 阶段执行顺序及真实检验

### 9.1 FD6-0：建立可复核基线

- 读取版本与私有历史原件、写冻结计划、构造统一案例包，确认源题与保留题隔离。
- 搜索校准、工具协议测试、代码运行权限检查；记录是否具备真正的代码创造环境。
- 在 T07、T03、T02 各恢复同一实际边界，用 O 做无修改真实续跑；F04 用真实响应验证原终止逻辑，记录正常可见结果或未知。不能拿不同预算/不同起点的 FD3 原错答直接当本轮 O。
- 评估对照 P/H 可以独立准备，原实现不能进入 B/C 的可见源码。真实历史阅读结果不直接替代当前模型新调用。

### 9.2 FD6-1：模型自主诊断并真正修改

按固定 T07、F04、T03、T02 顺序，A/B/C 独立处理。每组维护自己的初始资产和候选工作区。为了可解释性，每个案例都保留改动前的资产快照；组内允许把已验证的通用资产传给下一来源，记录来源和顺序，不能串用其他组的东西。

**每个候选至少记录：** 诊断原句、实际引用事件、竞争解释（若提出）、改动类别、具体代码/文字、测试预期、真实返回、首次出现必要证据的位置、终答来源/得分、是否接受及理由。失败尝试也必须留存。

对照 O 与候选的同状态实测：相同原题、已见事实、模型、剩余任务操作预算；只有候选授权的改动不同。对于工具创建，保留模型自己的新工具调用及原文定位；对于 W 先看真实故障是否不再发生，再看终答；对于 E 检验在同工具/流程下是否带来新的行动与证据。T03 若没有可证实解释，不要求一定修复。

候选可在来源题真实测试，评分器只给对/错/未知及必要的普通任务反馈，不提供隐藏正确答案。通用测试可给出公开普通输入输出。诊断者不得直接执行真实测试之外的任意 API 请求；真实检索、读文档、评分都走可信外层。不要靠答题时重复抽样直到某一臂正确；每个预先冻结的候选和 O 首次有效采样保留，技术恢复另计。

### 9.3 FD6-2：决定什么可以保存

一个候选只有通过安全/功能测试、源任务实际反馈和已有成功状态/正常行为保护，才可保留为“来源验证过的候选资产”。对于仅修复可见终答契约的 W，允许按明确工程收益接收，但不得称为已提高正确率。没有可证实收益的候选仍在报告中，默认不进入持久资产。无法判断的结果可保留为待验证而不激活。

- 主动不更新与更新失败分开；组合资产逐项列出，不混称某一单因收益。
- B/C 使用同样的功能与回归测试规则、相同验收口径。不要给 C 人工选择更好的结果。
- 对 T02 既有充分证据的状态验证能否仍然正确作答，是否增加不必要工具；对于通用终止流程验证已有合法工具批次及正常终答。
- 将每组最终资产清单、源文件、prompt、工具 schema、补丁、激活条件、基线和候选结果的哈希封存为 `asset_freeze.json`。封存后不再依保留题或新题改资产。

### 9.4 FD6-3：历史迁移检查，随后新题性能测试

用冻结的各组资产实际执行 F03-A、F05-B、F02 的预定边界。每组不允许再诊断/修改。T07 来源的工具若能自行在 F03 被选用、读到关键事实、得到正确可见终答，才表明它在另一道历史题有实际复用能力；F05 的补丁测试同样如此。没有工具资产的臂不能偷偷继承别组能力。P/H 用于判断该收益是否只是通用访问能力或人工阅读器就能获得。

**最后在 4 道新开发题上从头运行 O/A/B/C**，每组一个首次完整轨迹。若本轮产生新的工具能力，则同四题也运行 P/H，确保比较不是只挑某一个救回题。所有测试臂都只看到当前题面、该组冻结资产与自己实际获得的工具结果。测试时不能自动更新资产；严格禁止用当前失败后反思救回同一道题来冒充未来首答改善。先封存全部首答和工具回执，再打开分组统计。若有冻结备用题且满足 §4.3 条件，运行所有相同组后统一报告。

如果新题 O 全答对，即使保护良好也没有可估的救回空间；报告无准确率改善机会，而不是为证明算法有效临时找失败题。若 C/B 都不产生有效改动，也照样使用各自冻结的原系统/无更新完成这些预定测试（或按用户指示终止，明确不做泛化结论）。

## 10. 评价指标：不要将诊断正确与任务成功混为一谈

### 10.1 主结果

逐独立题报告 O/A/B/C，以及适用的 P/H：

- 正常可见首答正确、错误、弃答、技术未知；上游兼容得分单列。
- 必答字段和关键辨别关系是否在真实可见片段/页面/生成工具结果中；引用文档和范围真实存在。正确但支撑不全单列。
- 改动取得的是原先不存在的必要事实，还是重复事实/无关旁证；实际使用新资产、是否成功执行、是否得到有据终答。
- 配对：错→有据对、对→错、同对、同错、未知。使用全部计划独立题作分母并列可评分分母；不能把同题多轮/多个候选当独立样本。未知不填成错或对。
- 搜索、读页、代码/计算调用、模型请求、有效和失败工具操作、总 input/output/reasoning tokens、cache hit/miss、时间、API USD；分开学习/诊断/测试/部署与实际新题运行。报告准确率—成本的实际取舍，不将更高成本的改善说成免费。计算一次性开发/验证费用和每个新任务边际费用，说明可能的摊销条件。

### 10.2 自主诊断与改进的过程指标（次要）

区分：提出合理假设；有真实证据支持；工具/补丁已执行；来源任务实测修复；不同题复用；新题改善。记录选择 E/T/W/N 与混合路线、无更新、拒绝无效更新、未支持的因果解释、权限无法修复等。T07 是一个经过工具干预证实的例子，F04 是接口故障，T03 是未知；不根据旧人为类别硬算四分类准确率。独立审阅员可在封存后核对实际事件与诊断理由，保留争议。

建议逐题报告如下（空格只由真实结果填充）：

| 题号 | 原状态/证据 | O | A | B | C | P/H | 所选改动与真实回包 | 首答是否有据、费用 | 结论 |
|---|---|---|---|---|---|---|---|---|---|
| … | … | … | … | … | … | … | … | … | … |

### 10.3 研究取舍（事前约定，不是显著性检验）

| 实测情况 | 能得出的结论/后续建议 |
|---|---|
| C 在来源诊断、实际验证和新题表现上比 B 更好，未明显增加退化 | 显式诊断与检验值得进一步研究；目前仍是小规模 pilot |
| B/C 都能创造工具并改善，C 无额外优势 | 自主扩展能力可行，不能证明诊断流程是创新贡献 |
| P/H 同样好或更好 | 收益主要可能来自基础原语/人工提供接口；尚未证明自主工具生成的额外价值 |
| C 救回来源但新题无收益 | 同题修复有效，不足以支持跨任务自我改进 |
| 仅 W 修复真实提前终止 | 证明工程修复价值；若未提升实际正确率，不能冒充经验学习提升 |
| 只新增文字经验但没有实测改善 | 不保留未经验证的经验，不要求为每种类别凑出正结果 |
| 所有组表现近似、成功题受损或样本/技术状态不足 | 如实报告不确定或负结果，不继续无限追加实验 |

## 11. 工程交付与可执行入口

在现有项目内增加 `docs/FINDER_FD6_FAILURE_DRIVEN_CAPABILITY_DIAGNOSIS_GUIDE.md`（本指引）及 FD6 独立模块。推荐目录（文件名可以依工程实际小幅调整，README 必须提供对应命令）：

```text
scripts/fd6.py                 # preflight / freeze / diagnose / validate / transfer / evaluate / report / verify / seal
scripts/fd6_cases.py           # 私有案例包与完整边界校验、选样和隔离
scripts/fd6_runner.py          # 原执行器及独立 arm，真实调用、恢复、可见终答
scripts/fd6_assets.py          # 资产 manifest、候选注册、撤回与版本
scripts/fd6_sandbox.py         # 受信控制器及隔离执行接口
scripts/fd6_control.py         # 持久请求/工具账本、费用、操作口径、授权
protocol/fd6/                  # 冻结配置、提示词、候选/新题/控制队列、评分规则
assets/fd6/<arm>/              # 只发布通过安全审计的通用模型生成资产（可空）
patches/fd6/<arm>/             # 可复核的通用补丁与哈希
.local/fd6/                    # 全部私有轨迹、诊断包、原文、原始请求及账本，gitignore
reports/fd6/                   # 中文报告及脱敏统计
 tests/test_fd6*.py            # 工具权限、正常终答/停止、边界、候选、账本测试
```

实际实现 CLI 后，在 README 写出从现有环境执行的命令。例如（这是期望新增的入口，不代表仓库现在已有）：

```powershell
$env:PYTHONPATH = 'scripts;.local/fd2/extras'
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
& $py scripts/fd6.py preflight
& $py scripts/fd6.py freeze
& $py scripts/fd6.py diagnose
& $py scripts/fd6.py validate
& $py scripts/fd6.py transfer
& $py scripts/fd6.py evaluate
& $py scripts/fd6.py report
& $py scripts/fd6.py verify
& $py scripts/fd6.py seal
```

至少输出：`summary.md`、`qualitative_cases.md`、`diagnosis_attempts.redacted.jsonl`、`candidate_tests.redacted.jsonl`、`asset_manifest.json`、`historical_repair_pairs.jsonl`、`historical_transfer_pairs.jsonl`、`new_task_results.jsonl`、`comparison_summary.json`、`tool_calls.redacted.jsonl`、`calls.redacted.jsonl`、`cost_summary.json`、`engineering_checks.json`、`next_direction.md`、`manifest.json`。另保留明确未启动/未知的每个计划臂。模型请求 ID 和工具 ID 幂等记录，断点续跑复用已封存回执、不重复抽样；关闭实验后不再收费调用。

单元测试至少覆盖：旧日志只读、真实前缀一致、未见文档被拒、生成工具确实执行、禁止越权读取、所有组评分器/参考隔离、tool_calls 非空不能伪装可见终答、正常终答不被破坏、候选资产不会含具体题目答案、失败与未知分开、预算及费用可对账、冻结新题不进入诊断者材料。合成测试只算工程测试，不能计为真实题性能。

完成后将代码、协议、安全可公开的通用资产、脱敏成败分析与账本上传 `main`。不要删除旧目录或改写历史。核对所有交付文件哈希及远端提交。密钥、benchmark 原始问答、私有文档全文、私有模型消息/推理和候选中泄漏的实例事实不得发布。最后停止检索服务并封存 FD6，报告具体未完成项。**不自动运行 FD7。**

## 12. 相关研究和创新边界（给研究者，不给诊断者作答）

- [FINDER](https://arxiv.org/abs/2611.35455)：从成败对比学习阶段化经验；本项目的执行基础。
- [DynaSaur](https://arxiv.org/abs/2411.01747)：动态生成、组合并复用可执行动作。因此自主造工具本身并不新。
- [Mem²Evolve, ACL 2026](https://aclanthology.org/2026.acl-long.952/)：经验记忆与可执行资产的共同进化。不能把经验＋工具共同更新当作未经研究的新点。
- [HarnessFix, 2026](https://arxiv.org/abs/2606.06324)；[官方代码](https://github.com/HarnessFix/HarnessFix)：已经研究轨迹驱动的失败定位和有范围的执行系统修复、回归验证。

本轮可研究的具体问题是：**在一个能改经验、工具和执行流程的系统里，先做区分性实际检验再选择改进，是否比拥有相同权限的普通反思更能产生可复用、低退化的改动？** 这不是声称该机制已经新颖。若实测有信号，再系统对比上述工作完整方法与实测基线，明确差别和更大规模验证。不要把 B 的普通反思称为复现 Mem²Evolve、DynaSaur 或 HarnessFix。后续若要作为论文贡献，必须在真正保留的独立任务上证明价值，并排除仅增加数据权限、额外计算、普通重试或修复评估程序造成的收益。

## 13. 最终中文报告必须回答的六个问题

1. 模型没有被告知原因时，实际上发现了哪些真实问题？哪些解释被真实测试推翻了？
2. 它选择学习经验、创造工具、修复流程还是不更新？具体实际做了什么？
3. 它生成的工具/代码有没有真实运行？是直接开放已有原语，还是实现了可复用的新功能？
4. 相同原状态上，哪些修改取得新证据并有据救回，哪些只是修改形式或让解释更漂亮？是否破坏成功行为？
5. 冻结改动之后，在其他历史状态和新题首次执行上分别有什么收益、成本及退化？普通反思和人工/通用工具是否已经能做到？
6. 是否有足够理由继续开发这条路线，还是应当先解决其他实际瓶颈？没有正面信号时明确说没有。

**研究原则：不要根据一个失败就自动更新，不要根据一条自称正确的诊断就接受改动，不要根据一道旧题被重试答对就宣布经验学习成功。让真实反馈决定改什么，并用独立任务判断是否值得保留。**
