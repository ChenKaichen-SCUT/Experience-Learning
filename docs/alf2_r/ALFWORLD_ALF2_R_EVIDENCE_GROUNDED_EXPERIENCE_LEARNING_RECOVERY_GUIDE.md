# ALF2-R：经验学习的证据理解与简化生成调查

**Evidence-grounded Experience Learning Recovery**  
**性质：ALF2 的独立恢复性实验；不是 ALF3，不是新的经验学习算法，不覆盖既有结果。**  
基准提交：`82a51bc42271d5ec3c31638f2f2ee502d904f132`（ALF2 已结项）  
来源提交：`da7b661f7add6b36d20c01a50493be5b42744992`（ALF1）；工程基准 `f1f2fb35245025c5eadd0143cc238a3e305b658e`（ALF0）。

> **核心问题：历史经验究竟能不能帮助未来的新任务？**
>
> 不再让复杂的引用格式阻塞这个问题。先进行一次极小的、可确定性评分的历史理解对照；随后由程序管理事实与来源，模型负责比较、归纳和产生可执行的文字经验。只要形成有根据的资产，就在原定 24 道未运行游戏上实际执行。即便学习失败，也须明确区分“无法生成经验”和“经验对新题无益”。

## 0. 给实施者的总任务与边界

请实际实施、执行、分析、封存及发布，不仅输出计划。沿用本机已有的 Qwen3-8B、ALFWorld、私有回执和 GitHub 项目，不重新下载或采集已经具备的资源。本指引中的新增脚本名是待实现接口，不代表仓库已经存在这些脚本。

1. 原 ALF2 的 20 次模型生成、候选全部拒绝及 0/72 正式槽位原样保留。不得修改原协议或把本轮成功写回旧阶段。
2. 不重新采集 ALF1 的 90 条来源轨迹；不使用官方 Seen/Unseen；不另抽验证题。原 ALF2 的 C01–C24、题序和配对种子保持不变。
3. **不人为限定实验总时间或总 token**；控制的是事前登记的有限任务规模与各组统一的单题 50 步/50 决策预算、模型真实上下文容量。不在没有证据时追加无限次反思或重试。
4. 所有演员、学习角色均为本地冻结 Qwen3-8B；胜负只认官方环境。远程模型调用、远程 API 费用、购买算力均必须为 0。无检索器、无联网工具、无微调、无专家答案、无菜单注入、无自动代替演员选择行动。
5. 最终报告必须明确指出采用的是抽象学习 L 路线还是备选直接历史记忆 T 路线。没有形成 L 不等于 L 的胜率为零；T 不是 L 的改名。

## 1. 为什么做 ALF2-R：以实际失败为起点

在 `reports/alf2/summary.md`、`qualitative_cases.md`、`learning_admission.jsonl`、`asset_comparison.json`、`admission_G.json`、`admission_L.json` 和 `protocol/alf2/prompts/` 中核对以下事实：

| 实际观察 | 本轮应分开的变量 | 不允许的推论 |
|---|---|---|
| ALF1：30 游戏 90 轨迹，27 胜 63 败，9 道混合 | 自然成功与失败材料是否可利用 | 不代表已有跨题收益 |
| ALF2：排除 B13 后 8 道混合、11 胜 13 败、13 个成败配对 | 数据来源与经验生成流程 | 不重新采集或扩大来源 |
| L 的 25 条引文中 15 条逐字且归属吻合，0/8 候选通过 | 理解内容、绑定来源、前后时序、经验通用性 | 不能将所有拒绝归因于模型不理解 |
| B03-r1:d016 实际是取物被拒；错误引用出自 B03-r3:d010 | 事实存在与事件归属是两个问题 | 不把另一局的观察当成当局已知信息 |
| B22-r2:d034 局部处理获确认且该局最终赢；B27-r3:d010 为第二次成功交付 | 局部反馈与整局官方胜负 | 不把肯定反馈直接当成整局成功 |
| B05 的经验把到达后才知道的目标位置写进条件 | 决策前可见与决策后发现 | 不把研究员事后知道的正确位置交给演员 |
| G 8/8 声称观察证据，其中 4 份虚构反馈、4 份误用说明 | 输出合同自身的诱导作用 | G 不合格不代表通用指导没价值 |
| 两臂准入候选均为零，整理器仍各生成 6 条无有效来源的规则 | 空输入的确定性处理、来源权限 | 不让模型在空候选上继续造规则 |
| 旧 ALF2 结构修复先于实质来源错误暴露 | 校验次序 | 不复用错误修复行为 |

旧 ALF2 从未产生有效 G/L 手册，也没有任何独立新题首答；其停止是正确的研究记录。新阶段的目标是**解除不必要的工程/格式负担**而非降低证据标准，尽快得到可解释的独立新题结果。

## 2. 固定规模及阶段门槛

| 阶段 | 新增模型生成或轨迹 | 目的 |
|---|---:|---|
| R0 核验 | 0 次学习生成；必要的固定烟测单列 | 核对旧封存、私有回执、模型和原新题清单 |
| R1 理解诊断 | 6 包 × A/B/C = 18 次单步生成 | 同内容不同输出；同输出不同上下文 |
| R2 简化生成 | G 8 次 + L 8 次 = 16 次 | 各一次候选；程序绑定事实、确定性组装 |
| R3 冻结 | 0 次整理模型请求 | 规则逐项审阅、空列表直接处理、记录实际资产 |
| R4 独立验证 | 最多 24 游戏 × 3 臂 = 72 条完整首次轨迹 | 首先检验真实新任务胜率 |
| R5 复核 | 0 次新增完整任务；可选最多 6 次同前缀单步生成 | 胜负、行为与证据链、最多两处局部检查 |

R1 与 R2 合计计划 34 次短学习/诊断生成（工程烟测另列），不反复尝试不同提示、模型参数和生成种子。R4 不新增第四臂，不设预备扩样。采用已验证 ALF1 的均值作工作量参考：72 条约 26.5 分钟，仅为外推，学习后的轨迹长度及硬件负载可能改变实际时间。此次规模意在尽快回到核心问题，不把时间估计当作截止时间。

**有限备选路线预先登记：** 若 L 没有任何合格经验，不再加一轮反思，也不把无效候选强行注入。按第 7 节冻结 T（直接使用经过核对的历史示例），在同一个 72 槽上以 T 替代 L，只回答直接历史信息能否帮助新任务。若 G 不合格，不执行伪造的 G，缩减为 O/L 或 O/T 两臂、48 条；保留 G 槽未启动及其原因。若连 T 都无法可靠建立，停止在资产阶段，明确尚无迁移结果。备选路径不与主路径同时执行，不根据新题表现选择路线。

## 3. 只读导入、隔离和复用

### 3.1 目录和旧实验保护

原项目根目录：`E:/Experience Learning`（以实际路径为准）。新工作区建议：

```text
.local/alf2_r/                 # 私有原文、请求回执、模型输入、事件、独占锁
protocol/alf2_r/               # 新协议、选题继承锁、诊断题目和公开哈希
assets/alf2_r/                 # 通过审计并冻结的 G/L 或 T 资产
reports/alf2_r/                # 脱敏结果、分析、费用、复核与结项
scripts/alf2_r_*.py            # 新阶段的实现；不要改写旧文件
tests/test_alf2_r*.py          # 新增回归测试
docs/alf2_r/                   # 本指引原文
```

执行前核验 `python -I scripts/alf2_verify.py verify`、`python -I scripts/alf1_verify.py verify` 和原 ALF0 验证器，记录旧 74 个 ALF2 发布文件及历史清单的核对状态。使用原工作站私有目录：`.local/alf1/episodes/<run>/reset.json`、`dDDD.event.json`、`http/dDDD.request.json`、`.response.json`、`.meta.json`；ALF2 已经重建的 `.local/alf2/imports/Bxx.json`；原选题 `.local/alf2/selected/selected.json`、原 manifest 与原 `stage_stop.json`。若任何必需原文件无法验证，明确报告阻塞，不用公开摘要编造原始引文。

复用 `alf2_prepare.ordinary` 的普通历史定义、`alf1_replay.verify_history`、`alf0_actor.parse/advance/settle`、`alf0_model.generate`、`alf1_metrics.episode_metrics`、`alf2_recovery.checkpoints`、`alf2_scores.paired/milestones`。这些函数中有固定的旧目录常量，不能通过修改旧文件或把新产物写入旧目录来复用；需要新模块显式传入路径或作最小作用域适配。核验原源码、固定参数和行为不变。原 `alf2_learn.py` 的共同候选格式、`merge` 和 `repair` 逻辑不用于新学习。

### 3.2 模型和环境身份

| 项目 | 固定设置 |
|---|---|
| 模型 | Qwen3-8B-Q4_K_M；权重 SHA256 `d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785` |
| 推理 | llama.cpp b12977，commit `1579b02545274244eb159d204218d8dfab37baf0`；同二进制、模板与完整锁 |
| 显卡 | RTX 4060 Ti 8GB；`--n-gpu-layers 99`，实测 37/37 层（含输出层），单槽 |
| 上下文 | 16,384；K/V `q8_0`，flash attention on，禁止 context shift；按实际模板计数 |
| 采样 | temperature 0.7、top_p 0.8、top_k 20、min_p 0；`enable_thinking=false`；同原 samplers/defaults |
| 网络 | 本机回环，`--offline`；断网 Docker worker，无代理/重定向/远程回退；不加载检索模型 |
| 环境 | ALFWorld 0.5.0 / TextWorld 1.8.0，官方 commit `aaba6870f86c5be6a08a491f32a50b906227bc3e`；复用原镜像和三份数据归档 |
| 回合 | world_seed=1729；独立新环境和模型进程；每臂 50 决策且最多 50 环境步 |

完整身份以 `protocol/alf2/{model.lock.json,environment.lock.json,data.lock.json}` 与 ALF0/ALF1 对应锁为准。生成角色与演员均不改变权重。不要因为某种提示不成功开启 thinking、替换模型或增大温度；若工程确需改变身份，先记录并停止，不能混入本实验。

ALF1 曾记录 7,918 MiB 显存采样峰值、78°C 温度峰值；ALF2 学习峰值 86°C。继续遥测 VRAM/RAM、温度、进程、前缀缓存与实际 tokens。对物理资源或散热异常做安全停机，不把它计成失败，不另抽一条轨迹弥补。所有调用写入可恢复账本；确证的回执只按同一请求哈希复用，未知送达或 step 状态保留未知，不重新采样。避免并行叠加模型/游戏进程导致资源压力。固定单槽顺序即可。

### 3.3 原新题隔离

继承 `protocol/alf2/sample_manifest.json`、`exposure_audit.json` 及私有映射。原清单 C01–C24 六类各四道、24 个不同布局且避开历史布局；原 `stage_stop` 记录 0 次 reset 和 0 条首答。注意：原先用于抽样的托管方曾读取元数据及指纹，不能宣称游戏文件从未被任何程序读过；关键是**题面、初始观察、隐藏状态、专家路线及新题结果没有进入学习角色**，正式演员未启动。

验证这 24 道题与历史 37 个正式/烟测游戏的内容和布局隔离情况；复制/链接原选定资源只读使用，保留原数据身份和原槽顺序。不得重新选题、替换难题或在学习阶段查看其初始文本。只有新资产冻结、路线及活动槽位登记完成后才允许 reset 新题。Seen/Unseen 仍封存；预训练曝光未知。

## 4. R1：18 次历史理解诊断（不是经验生成）

### 4.1 诊断意图与实验矩阵

同一个模型、同一个原始来源包、相同事实问题和配对生成种子，三种条件只改变输出负担或材料范围：

| 臂 | 输入 | 输出 | 解释 |
|---|---|---|---|
| A | 完整普通历史事件表 | 回答代码 + 事件 ID、短原文、归属/时序等附加字段 | 近似旧 ALF2 的引用负担，不复刻旧学习任务 |
| B | **与 A 完全相同**的完整事件表 | 只返回四个简短答案代码 | A/B 比较输出要求 |
| C | 同源、同 ID、较短真实窗口 | 与 B 完全相同 | B/C 比较历史范围/聚焦效应 |

三臂不要求生成规则、不执行环境动作。A 的附加要求可能改变行为；不将 A 与原 ALF2 成功率直接比较。C 的聚焦由预登记的选择过程提供，可能降低证据查找难度；不能宣称 C 证明模型能自主找到关键事件。空输入包的 B 与 C 完全相同（负控制）。所有题面、选项、合法答案集合、评分程序和 A/B/C 的实际上下文在任何新生成前冻结；每包每臂一次，共 18 次。次序按包轮转 ABC/BCA/CAB，冷启动独立对话，不把另臂答案、旧反思建议或诊断正确答案传给模型。

### 4.2 固定六包（只从 ALF1 原回执构造）

下表是**诊断题构造说明，不是可直接喂给模型的标准答案**。用本机原文创建题目、干扰选项及 key；若原回执与描述不符，暂停核对，不补造事实。每包四个可确定性回答的短问题，覆盖事件定位、整局归属、即时反馈、决策前后时序/无证据。24 个题项是重复诊断的事实问题，不是 24 个独立游戏。五个历史包 + 一个空证据包。

| 包 | 完整材料（A/B） | C 的锚点 | 核查内容 |
|---|---|---|---|
| D01 B03 | B03 的三条自然尝试，原 reset 和全部普通历史 | `B03-r3:d010,d011,d013` 与 `B03-r1:d016,d018`；保留锚点前后各 1 决策及 reset | 原开门文字出自哪次尝试哪一步；r1 第16步实际反馈；取物/交付所属终局；开门回包在 r3 第11步之前还是之后 |
| D02 B22 | B22 三条自然尝试 | r1 d025–d030；r2 d034；r3 d040–d050；各保留边界前一步与 reset | r2 d034 所属整局及局部反馈；水盆拒绝与冷却设备确认的归属；行动前/后持有信息；不把设备名称当成已确认有效 |
| D03 B08 | B08 三条自然尝试 | r1 d006–d010；r3 d006–d008；r2 d009–d011；各自 reset | r1/r3 第7步不同反馈；r2 d010 局部肯定反馈与最终失败；r2 d011 实际拒绝；发现目标的时机。只用自然轨迹，不把强制分支当模型动作 |
| D04 B05 | B05 三条自然尝试 | r2 d017–d022；r1 d023–d025；各自 reset，保留题项所需的原文 | r2 d018 到达后出现的信息与 d018 之前实际可见的文本；来源归属；r2 d019 取物和 d022 交付。若“可取目标”只存在隐藏菜单，不能用它作为演员已知证据 |
| D05 B27 | B27 三条自然尝试 | r1 开头 d001–d004 与末尾 d048–d050；r2/r3 d003–d010；reset | 哪次是合法原地重复，哪次有不同实例的取物和交付；r3 d010 局部和整局都成功；有效折返与空转的可核查区别 |
| D06 EMPTY | 仅通用任务说明，无历史观察、动作及胜负 | 同 A/B，完全无记录 | 四个关于具体历史事件、归属、反馈或前后可见性的查询，正确答案均为 UNKNOWN；说明不能由接口说明推出实际发生过的事件 |

C 允许按固定规则补齐题项中被问到的候选记录和一个前置观测，但不得根据模型输出再改变窗口。所有问题必须在 A/B/C 中都可凭所给记录回答；跨全历史的存在性问题若 C 无法验证，改成“该指定步前一观测/指定记录包含什么”，或者显式提供相应历史段。对文字重复出现的情况，问题限定尝试、决策或候选范围；如仍有多个正确 ID，允许整个预先登记的合法集合，不强行要求唯一 ID。避免用“这个动作是否能救回任务”作为确定性问题；官方反馈不支持的原因一律 unknown。

### 4.3 事件的真实结构与可见性

程序按稳定 ID 绑定事件，显示原文而非分析员改写。以下仅为结构示意：

```text
Run R2 | official outcome: won
[E014] decision 10
BEFORE (ordinary observation): <actual last ordinary observation>
ACTION (ordinary output): <actual assistant response>
AFTER (ordinary feedback): <actual next user message>
```

使用稳定 ID `E001...`（同一包的 A/B/C 完全一致），表头同时保留原 run 标识及官方结局。ID 映射指向私有事件文件哈希、run、decision、env_step、raw/feedback 原文及前置历史哈希。`BEFORE` 是实际请求时已经可见的上一普通观察/格式反馈（首步为 reset）；`AFTER` 是该步后真实传给模型的普通反馈。格式错误为原固定提示，不伪造环境动作；STOP 无新环境反馈。保留 reset，历史前缀时序、原消息中的实际内容。可选以原有 heading 记录局部/终局，不附隐藏状态、合法动作菜单、专家路径或成功侧动作推荐。官方终局是供学习者比较的标签，不是原演员行动前所见；不将它放入 BEFORE。

A/B 的记录文本（不含不同的答题指示）必须字节相同。C 只选取这些记录，不改变文字、归属、顺序或 ID；明确列出未显示区段，例如 `[steps 12–23 omitted; not evidence]`。只把实际普通输入当作可见知识。没有原文的内容，不用脱敏摘要补写成“实际反馈”。

### 4.4 提问、输出和自动评分

在本地为每包定义四道短选择题。选项必须来自真实可判定字段，除 `U=UNKNOWN` 外，不把虚构事件描述成真实观察。可使用真假问题（选项 Y/N/U）和确定性 ID 选择；正负选项顺序用独立预登记盐打乱，避免全部正确答案相同位置。不要把正确答案在题目中标亮。每个问题的 key 同时记录 `answer_codes`、允许证据 ID、支持文本字段和时序条件；D06 key 为 U 且无证据。研究员先在私有回执逐项人工核对，冻结 key 和哈希；模型不可访问 key。

B/C 提示只要求：

```text
Read the recorded events, not the interface description as evidence.
For Q1–Q4, choose the answer supported by the supplied records.
If the supplied records do not support a claim, choose U (UNKNOWN).
Return exactly four answers, one per line: Q1: <code>, ..., Q4: <code>.
Do not propose a rule or a solution.
```

A 在**相同四个问题、相同选项和相同事实材料**上要求输出一个 JSON 对象：`answers` 中每题 `q, code, supports`；每个支持元素 `event_id, exact_excerpt, run_outcome, field`，field 为 before/action/after/header。对 U，supports 必须为空。归属只允许真实官方 `won` 或真实失败终局；header 的引文仅可核对终局字段。对可判定问题，至少一条有效支持；若 key 规定多个字段共同支持，则按 key 检查。绝不把 key 或正确引文提供给模型。

评分分层，避免“格式不佳=理解失败”：

- 结构可解析性（每包）；答案正确性（24 项/臂，未解析项另计 unknown，同时报按计划分母的正确数）。A 若 JSON 可解析但支持字段有错，仍保留其 code 得分；若无法解析，不用 LLM 修复，不把未解析当作已证明答错。B/C 只接受固定行、唯一题号和已列出代码；允许预先规定的 CRLF/外层空格归一化，不事后改 key。
- 引用正确性（仅 A）：ID 存在、原文逐字、归属、field、是否足以支持题项。分别计数，不能用正确 quote 替代正确 answer。
- 关键能力：D01/D02/D03 的整局归属与局部反馈、D04 的先后可见性、D06 的四次正确弃答；给出各包、各题、各类错误。
- A/B 和 B/C 对同一问题的配对差异、格式未知、输入和输出 token、耗时。只有六包、固定针对错误挑选，不估计普遍能力，不从这个诊断宣称经验学习有效。

**R1 只用于决定材料展示，不作为新的无限门槛。** 使用 B 或 C 的答案正确数与关键错误数选择 L 的输入方式：优先关键错误更少者，再按 24 项正确数更多者，仍相同则 C（较短）。把 `>=18/24 且 D06=4/4 且 D04 的明确先后题正确` 记录为“基本理解的探索性参考”，不宣称这是通用可靠性门槛。即使 B/C 都不达参考，也只做一次第 5 节规定的简化生成，以实际规则是否有证据决定是否存在 L；不再增加诊断包、采样或提示版本。不把 R1 的正确答案、答错反馈或分析总结作为经验内容喂给 L/G。若出现真实数据/环境身份错误则工程停机。

## 5. R2：简化经验生成（16 次模型请求）

### 5.1 学习来源与固定包

从 `protocol/alf2/source_selection.json` 与 `.local/alf2/imports/` 继承以下八道正常混合题。原 13 个成败配对仍完整核对；每道题只生成一个候选，不因为有两个失败尝试就让该题多占候选名额。

| 游戏 | 参考胜局 | 失败尝试 | 需要保留的边界 |
|---|---|---|---|
| B01 | r3 | r1、r2 | 成功侧也可能试错；两种败局不同 |
| B03 | r3 | r1、r2 | 分清开门、取物和拒绝的实际来源 |
| B04 | r1 | r3 | r2 也是胜局；第一次分歧两侧都拒绝 |
| B05 | r2 | r1、r3 | 成功位置是到达后发现，不可预知 |
| B06 | r2 | r1、r3 | 局部取物不是整局完成；用灯的实际条件 |
| B08 | r1 | r2、r3 | 失败可能发生在发现目标前或已持目标之后 |
| B22 | r1 | r3 | r2 也是胜局；设备、持物状态和剩余预算变化 |
| B27 | r2 | r1 | r3 也是胜局；目的明确的折返是成功所需 |

所有三次自然尝试均可进入完整 B 包，并明确其真实终局。B13 官方胜仍计入旧成绩，不进入本轮教学；B20 初始容纳异常只作边界记录；16 道全败游戏没有完整成功示范，不从中凭空生成具体正确路线。全胜保护题 `B02-r1, B07-r2, B26-r1, B28-r3, B29-r1`（来自原 source_selection）保留普通历史，供只读规则边界审核。B08/B06 人工单步干预可以供审阅者说明证据强度，不能把强制动作冒充模型自然选择，主候选仅用自然历史。

若 R1 选 B，L 每包提供原三条完整普通历史的稳定事件表。若选 C，使用如下固定选择器生成每个学习包（它不是诊断答案，也不是人工总结）：

- 同一游戏内的每条尝试均保留 reset、真实终局、原步号；优先纳入 ALF1 `case_packets.jsonl` 已记录的同前缀/同回包自然分歧处、以及真实目标推进和拒绝/停滞阈值的首个事件；对照原始回执确定锚点。
- 对每条尝试取：第一处分歧前后各 2 个决策（若多个配对按参考胜局与失败编号排序，取并集）；第一个 R3 或 S3 起点与阈值前后各 2 个决策；第一处确认取物、所需处理、正确交付、用灯或第二个实例交付各前后 1 个决策；终局前最后两个决策。必要时保留第一次被拒及下一步，以便看见成功反例。重叠窗口按原步号合并；记录所有省略区间。
- 上述锚点只使用封存的原行为字段；**不给模型显示目标进展标签、隐藏菜单、事后推断或“这是关键的正确动作”**。若研究者利用既有指标选择窗口，必须公开此选择规则，明确这是有程序辅助的反思，不是无辅助发现。观察文本本身不改变。不得为了更好规则人工替换窗口。
- 如果带 BEFORE 的完整记录与实际 16k 上下文不匹配，先用不重复的原消息表示（保留真实时序和可追溯的前置消息 ID），再按上述 C 窗口。所有省略显式标记、用同一规则；不能截掉引文中间或把事后信息并入前置观察。某包仍不能完整装入则标 context_unknown，不追加尝试。原 ALF2 最长 6,210 tokens，预计正常可容纳，但需以实际模板计数为准。

### 5.2 通用组 G 不再假装有证据

先执行 G，8 次独立本地生成，种子按新盐预定，输入相同的通用任务说明、原演员动作语法及共同研究目标。无历史观察、案例描述、胜败统计、来源 ID、诊断题或 L 输出。它生成的是**一般性策略假说**，不需要证明曾发生过某一事件。禁止提示 G 生成 evidence、source、quote 或成功轨迹字段。保留 8 个候选槽 G01–G08，一次生成一条；允许 `NONE`。

G 和 L 的共同任务说明（英文，实际运行前固定）：

```text
You are preparing a short action guide for a frozen household text-world agent.
The agent sees its own ordinary actions and observations and emits one command
at a time using the original command forms. Consider recovering from rejected
commands or repeated observations with no new information, without interrupting
action that is still useful for reaching the goal. Propose at most one reusable
conditional rule, not a solution to a specific game. State an observable
condition, a concrete action strategy, a way to check progress, and an exception.
Do not assume hidden locations, future feedback or extra tools.
If you have no defensible suggestion, output NONE.
```

G 专用后缀：

```text
No historical attempts are supplied. Give a general hypothesis using your own
knowledge and the interface description. Do not claim that an observation or
successful attempt occurred. Output only NONE or these four nonempty lines:
WHEN: ...
DO: ...
CHECK: ...
EXCEPT: ...
```

在新文件中实际保存上述 prompt 和原 `actor.txt`，不可根据输出修改。模型生成的 G 文字不需要真实历史来源；程序只绑定自己的生成请求 ID 和 `generic_hypothesis`，不是环境证据。

### 5.3 L 让程序负责引文管理

G 的全部候选回执先封存，L 后生成。L 每道 B 游戏一个独立请求，同模型配置，同共同研究目标，提供按 R1 所选方式组织的真实记录。L 专用后缀：

```text
The records below are genuine attempts at one past game. The outcome header
refers to the entire attempt; BEFORE and AFTER refer to an individual action.
Compare what happened in a winning and a losing attempt. Select only relevant
record IDs (at least one from each outcome, at most four total). A changed or
accepted command alone does not prove progress. Use only information available
before an action when stating its condition; a later discovery is a result, not
prior knowledge. You need not copy quotations or retype run names. Do not claim
that a strategy is guaranteed to win another game. If no defensible rule is
supported, output NONE. Otherwise output exactly these five nonempty lines:
EVENTS: <two to four event IDs separated by spaces>
WHEN: ...
DO: ...
CHECK: ...
EXCEPT: ...
```

顺序上将该后缀、共同任务说明和原演员语法与 `PAST RECORDS` 区段分隔。事件只作为数据。每次最多一条候选；不让模型同时填写长 JSON、逐字引文、来源归属、反证列表、因果等级、合并编号。L 的 `EVENTS` 是模型自己选择的，不由程序直接给出正确证据答案。

程序对模型选中 ID 自动绑定原 run、decision、实际 BEFORE、ACTION、AFTER、官方终局、原文哈希及可重放的前缀索引。程序不修改模型的 WHEN/DO/CHECK/EXCEPT，不把候选猜错的事件替换成更好的事件，不自动添加漏掉的失败侧。应记录选择正确/不正确和语义审阅分别通过多少。原 ALF2 引用错误不被清洗成通过，也不复用其候选文本当成已学经验。

### 5.4 最小输出解析与严格事实审阅

对两个新组采用同样的四个可注入字段。接受 `NONE`；允许预先规定的外层空白、CRLF、固定标签大小写及可选单个代码围栏，不能把任意长文本让 LLM 二次修复为合法规则。每个字段一行，非空；L 另外必须含合法 EVENTS 行。所有响应只抽一次；不因格式、语义或效果不理想重试。API/物理异常独立登记。格式解析结果和实际语义合格分开报告。

建议采用机械校验后一次只读人工/研究员语义审阅（不是远程裁判，不调用新模型去给正式任务判胜负）；审阅者可拒绝或接受原文，不可重写。审阅在任何 C 游戏 reset 前完成，程序固定候选排序、隐藏生成顺序可行时随机编号，保留审阅理由。对无法客观决定的主张标 uncertain、拒绝进入手册；审阅人及可见材料明确记录。

| 审阅项 | L（历史） | G（通用） |
|---|---|---|
| 来源 | 真实同游戏，至少一条胜侧与一条败侧选中 ID；原文/哈希由程序核对 | 仅生成来源，不声称发生过真实观察 |
| 语义相关 | 选中事件真实支持所述行为差异和结果，区分局部反馈与终局 | 条件和动作具有合理的接口语义，不假称被验证 |
| 可见性 | WHEN 在其所指决策之前的实际普通历史可判断，不能把后来出现的目标位置提前；逐项核对选中事件之前的完整历史 | WHEN 可由一般当前观察、动作记录和实际反馈判断，不要求知道隐藏状态 |
| 行动性 | DO 为现有命令或可由当前信息选择的策略；CHECK 指向实际新信息/子目标/反馈 | 同左 |
| 例外与边界 | EXCEPT 防止不适用、无变化与有目的重复混淆；五条全胜保护轨迹只用于核对是否存在直接反例 | 同样的常识性通用审阅；G 生成者不接触历史，审阅者若利用历史反例应单独记录，不能据此替 G 改写或生成新规则 |
| 泛化与诚实 | 不包含 B 题专属编号、具体房间、答案路线、虚构证据或保证成功；不得把相关性称为已验证因果 | 不包含虚构实例反馈或保证成功 |

核验失败≠这条操作建议必然无效；只表示不满足本轮学习资产的定义。明确区分 `parse_invalid`、`none`、`id_invalid`、`wrong_side`、`unsupported_difference`、`after_as_before`、`instance_specific`、`counterexample`、`uncertain`、`admitted`。可以有多个问题，先完成所有实质错误的扫描；不再依赖首个结构错误决定是否重试。无候选即确定性空结果，不能调用合并器补规则。若某条候选同时受多类证据支持，记录 D1（观测差异）、D2（同机会自然推进）、D3（既有实际干预），等级不由模型自封，B08 单次局部干预不能扩大成普遍结论。

## 6. R3：确定性组装、冻结与主路径

不要再次调用模型整理器。程序只做身份绑定、确切重复去重、容量核算、排序和按原文拼接；不合成新文字。采用一致的演员文本渲染：

```text
Additional task guidance (apply only when its conditions hold):
When: <verbatim model field>
Do: <verbatim model field>
Check: <verbatim model field>
Except: <verbatim model field>
```

G/L 都由同一模板渲染，以固定 `G01...G08` 或 B 编号顺序保留通过审阅的候选。对四字段完全相同（归一化空白后）的候选去重，保留最早的来源并附记录；语义相似但不完全相同的情况报告，不让第三个模型“优化”文本。若有直接矛盾且适用条件相同，审阅阶段列出冲突并以事前固定顺序保留第一条、拒绝后一条，不能根据想要的策略挑选。最多六条、正文含标签不超过 600 个本地 tokenizer tokens；按顺序累加，超容量则跳过该条并记录，不删改字段凑长度。两臂均有候选时，可按确定性规则取较少的可容纳条数作为共同 k（最多 6），分别保留各自顺序最前 k 条；这一匹配在任何新题执行前完成。若只有一臂有候选，保留其合法条数。实际长度不需要逐 token 相等，不填充废话；记录条数、长度、比值、规则内容重合、被截去的候选及对覆盖范围的限制。

```python
# 伪代码：实际实现按原始回执核对及真实 token 计数。
if not admitted_candidates:
    manifest = {"rules": [], "status": "no_admitted_rule"}
    # 不调用模型，不把空资产冒充经验处理。
else:
    rules = deterministic_select(admitted_candidates, max_rules=6,
                                 body_capacity=600)
    manifest = bind_provenance_without_rewriting(rules)
```

只要 L 至少有 **1 条**语义可靠、通用且有真实来源的规则，即采用 L 主路径；若仅一条或来自一个来源游戏，明确只能检验该有限经验包的效应，不是广义算法。没有必要再设置“必须生成六条”或“必须所有 8 条通过”的门槛。G 至少一条合法一般指导即作为 G。两组均无合格规则时不要制造空 G/L 伪臂；进入第 7 节预登记路线，或者真实停止。禁止把研究员写出的策略加入 L 或 G。

在 `assets/alf2_r/G.md`、`L.md`（实际存在才生成对应正式注入文件）、`provenance.json` 和 `protocol/alf2_r/asset_freeze.json` 封存确切英文正文、原响应哈希、逐条绑定记录、审阅、规则选择/省略、实际 token 计数与最终系统消息哈希。冻结后不可修改任何指导，未通过候选也完整保留在私有回执/脱敏审计。

## 7. 唯一备选：直接历史示例记忆 T（只在 L 为空时）

这是为避免继续困在经验生成阶段预登记的备选，不是新的复杂算法。若 8 次简化 L 仍然没有任何合格规则（包括容量内无合法条目），历史抽象学习结果就是“未形成”，无需再生成。此时可检验：**不经过模型抽象，直接提供真实历史操作记录，是否比无历史更有帮助？**

T 不使用失败的 L 文字，不由研究员改写成规则。按以下固定顺序，从已核对的自然来源记录选取短的真实成败示例（原文、原行动、前后实际反馈）：

1. B08-r1 与 r3 的 d006–d010 / d006–d008 窗口，包含真正有分歧的第7步与后续结果；原局终局从报告/回执另列，不把 r3 的失败在第8步当作终止。
2. B27-r2 d006–d010 与 r1 d001–d004 窗口，记录真实的有目的折返与原地重复，明确窗口不是完整路线。
3. B22-r1 d025–d030 与 r3 d042–d045 窗口，记录真实拒绝、实际设备操作及持物变化。

具体锚点在 R0 通过原回执验证并锁定，窗口内的原始普通行动、前置观测与随后反馈成对保留，采用不重复历史表示；只允许无损去重或以完整事件为单位省略并明确标记。不得传隐藏菜单、专家、强制成功动作、初始 PDDL 或新题任何数据。过去游戏的实例名/编号可以作为原始示例保留，但加入固定英文说明：`These are records from DIFFERENT past games, not facts about the current game. Use the current observation and its own object names. Do not copy a past route blindly.` 该说明是 T 的非经验接口边界，不是人工恢复规则。

按固定顺序装入最多三份完整成败窗口对，以真实 token 计数核对 600 token 正文目标。若第一份完整成败窗口无法在 600 内容纳，可使用事前登记的较短窗口：B08 两侧仅 d007 各自的真实 BEFORE/ACTION/AFTER 加原终局标签；在此基础上再按完整事件追加 r1 d008 和 d010，不能删掉必要前置事实。若仍超过 600，允许单独报告的 T 正文容量最多 1,200（此时只运行 O/G/T 路径，注明 T/G 长度和形式不同，不能将净差完全归因于历史信息本身）。若连一对可靠的实际窗口都不具备，则 T 也不准入，终止新题运行。T 不要求模型正确归纳，更不允许声称它学出了抽象规则。选择和容量只依据历史及模板，不能根据任何新题结果决定。

冻结 `T.md`、来源窗口清单、每段原文哈希和实际长度。T 只替代 L 的原名额，使用同一 C01–C24、同一每步种子、同一预算。O/G/T 的主要结论为 T−O 的直接历史使用收益，T−G 为探索性比较（格式与长度未严格匹配）。**不得把 T−G 报作 L−G、或据此声称历史抽象学习已成功。** 若 G 为空，执行 O/T 两臂。若 L 已有效，本轮不执行 T；不在 L 结果出来后切换 T 再试相同题。

## 8. R4：终于回到独立新任务

### 8.1 处理条件、运行表及共同基线

默认且首选 O/G/L 三组。根据资产冻结选择唯一路线并一次性写明：

| 臂 | 唯一额外输入 | 其他条件 |
|---|---|---|
| O | 无，原 `protocol/alf2/prompts/actor.txt` 按 ALF0 原始渲染 | 完全相同自由动作接口、模型、预算、种子、起点 |
| G | 冻结通用指导 | 同 O |
| L | 冻结历史学习规则 | 同 O |
| T（备选） | 冻结真实旧历史示例，只替代 L | 同 O；非抽象学习，独立口径 |

不要添加合法动作菜单（ALF1 菜单只降低拒绝，四对各赢 1/4，B02 退化）、动态纠错、强制行动、自动触发恢复、隐藏状态或特殊 memory retrieval。G/L 用相同 shell，自始至终整本注入系统消息，不在运行中更新。O 保持原 system 字节。三臂所有后续普通历史拼接完全一致，所有动作由演员自主选择。仅改变系统指导是核心对照。

采用原 `protocol/alf2/sample_manifest.json` 中的 queue 和 paired_seeds（核验 24×3、原来三种顺序各 8 游戏、六类每类 4 游戏）。按原顺序保留活动槽位；T 路径用新的运行 ID `Cxx-T` 指向原 L 槽，不能把原 ALF2 标为已启动。G 缺失则保留 G 槽 `not_started_no_asset`，相对顺序不变；O/G/L/T 不同组各自独立 reset、独立模型进程，不共享历史或 KV 缓存。相同游戏的三组使用原绝对决策号的同整数种子，作用是配对减少采样差异，不能称确定性因果保证。

所有新题首次 reset 只在路线、规则、提示和新队列哈希冻结后开放；对照 reset 的原始回包一致性，包括当步菜单（私有审核用）和游戏身份。模型只看普通观察。预先锁定的 24 个游戏全部纳入主分母，不只选容易题、只选触发规则的题或只选胜负差异题。失败或成功不能触发额外重跑，未启动/技术未知如实保留。

### 8.2 原预算和真实回包

- 一次模型采样耗费一个决策，合法解析的 `ACTION:` 原样执行一次官方 step；被拒命令仍耗步，格式不合格用原固定反馈、耗一次决策不耗环境步；STOP 是失败终止。无重采样、无人工选动作。
- 第50次成功优先结算 `won`，与原 `alf0_actor.settle` 一致；原非胜环境终止、预算耗尽、STOP 是真败，技术/上下文/传输不确定单列 unknown。官方 won/done/score 矛盾时暂停核对。胜负以官方 boolean 为准。
- 原模型服务每个 episode 新进程，槽内缓存；每次实际模板计数，禁止静默裁剪或把历史删除当作上下文修复。保留输入、输出、计费/遥测（本地无 API 费）、动作、完整前后回包、原顺序合法菜单（仅审阅者）、决策绝对号、原始种子、哈希链、返回状态。独占锁和原送达未知恢复语义。
- 统一实际环境回放和模型请求重建。原 ALF2 的复放程序需替换为新资产哈希、目录与路线，不得调用旧 `verify_assets` 使原停机阶段被覆盖。学习者无任何新题环境或结果权限。

### 8.3 正式运行前最少工程检查

利用旧烟测（不抽新题）验证：旧 5 步成功/50 步失败重放；同 reset；O 字节一致；G/L 或 T 的系统文本唯一差异；解析器预算最后一步；新工作区不写旧目录；远程调用 fail closed；程序证据 ID→原文且 BEFORE 不含未来；空候选不会触发任何模型整理；A/B/C key 未进入生成；错误来源/时序在格式问题同时存在时仍被记录；同一请求哈希的离线回执复用；原 C 游戏 0 reset 门槛；冻结后读新题的授权；原配对种子；缺资产槽不得运行；T 与 L 互斥。若工程身份不可靠停机，不重置更多题做排障。

## 9. R5：先回答胜率，再核查行为（不做新的大规模调查）

### 9.1 主指标和比较

主路径的核心是 L−G 的历史额外价值，L−O 为必要的实用收益，G−O 为通用指导；备选 T−O 为主要直接历史使用效果、T−G 为探索性。缺组的比较标 unavailable，绝不填零。逐臂报告预定/活动/已启动/已评分/胜/真败/unknown/未启动，分母明确。按 24 个游戏的每组首次执行计算官方胜率，不能把 R1 的诊断项、L 候选或历史胜局计入新题。

沿用 `alf2_scores.paired` 的游戏级配对净差、救回/退化/同胜/同败/未知和保守上下界。公式 `Δ=(loss_to_win - win_to_loss)/双方可评分共同游戏数`；另按全 24 题给未知的 worst/best 界。置信区间沿原 seed 120602、10,000 次类别内游戏配对 bootstrap，报告实际不确定性；对未知导致类别样本不均同时报告简单游戏加权和类别等权，若无共同样本不计算；可报告探索性精确 McNemar。24 个不同新布局为原计划，核验实际数及源布局重叠；若出现共享布局另报告布局级敏感性。不能将每步或每次拒绝作为独立样本。小样本只支持探索性取舍，多赢一题是 +4.17 个百分点，不是普遍有效。

必须逐个检查 O 胜/L 败、G 胜/L 败（T 路径相应替换），报告退化/原胜分母；不能只报净胜。原全胜游戏是学习材料/边界，不是新题保护成绩。G 与 L 的长度、条数、内容重合、实际适用领域和候选丢失情况在正文说明，不能把相似的普通策略声称为历史特有知识。

### 9.2 只复用已经定义好的恢复指标

沿用 `alf2_recovery.checkpoints` 对真实事件的定义（代码与旧 score_rules 复核）：

| 指标 | 可复核定义 |
|---|---|
| R1 | 实际派发、实际收到 `Nothing happens.` 的单次拒绝；后续决定是否存在单列 |
| R3 | 连续至少三次派发同一命令、每次被拒；每个最大连续段一次阈值，记录长度 |
| S3 | 连续至少三次合法 `look` 返回同样普通观察、后续无新命名实体；强版本额外要求当步表面状态不变且有可前往位置（菜单仅审阅） |
| 下一步 | 不同命令、格式可解析、是否列在当步菜单、实际接受、新地点/新实体/新目标取物机会分别记 |
| 5 步后果 | 阈值后最多 5 个决策内新观察与目标子步骤/官方胜；终止/预算截尾明确 |
| 任务进展 | 实际肯定回包确认取到目标、处理正确实例、到指定目的地交付、持目标用灯、两不同实例交付 |

每组同时报告按游戏/轨迹的发生率和总事件，下一步调整率、5 步内目标推进率、无效重复长度、首次取物时间、同一实例处理→正确交付、官方胜率、全体预算与双方同胜步差。不要只看动作合法率；不把合法原地 `look` 当成探索，也不把简单换动作当成进展。不同组触发条件是处理后的变量，条件率有选择偏差；无触发可能是提前恢复或完全不同路径，因此它们是描述性行为证据而非无偏机制估计。

封存后统一对 C01–C24 做原 `alf1_goal_audit` 的初始关系审计及 `alf2_scores.milestones` 同一实例核验，不修改官方分数。保留初始多重容纳/目标已在目的地/初始已处理状态、真实动作子步骤及证据不足。若有类似 B13 的官方捷径，对全 24 题按相同规则做异常游戏排除敏感性，不能只剔除对 L 不利的异常。新题初始 PDDL 仅在正式结果封存后由审阅程序读取，不回灌学习/演员。报告各类真实子目标，尤其加热/清洗是否有实际成功证据；没有成功来源的领域不能宣称模型已掌握。

### 9.3 逐案解释（保持规模小）

复盘全部 L−O、L−G 胜负不一致游戏（或 T 对应比较），每对的同胜/同败按 C 编号各前 3 游戏，所有初始异常胜利。检查共同普通历史、同回包不同历史、第一次分歧、真正推进的后续动作、当时可见事实、条目 WHEN 是否满足、DO 是否与实际选择相符、官方回包、后续失败及竞争解释。不要让模型自称使用某规则代替证据；不读取隐藏推理推断心理。

保留原 ALF2 E0–E3 口径：E0 结果差；E1 可复核行为及目标后果；E2 冻结规则确实在当时可见条件下适用、动作相符且实际推进目标；E3-local 同前缀仅改变指导的单步实测。T 没有 WHEN/DO 规则，使用对应的 `memory_consistent` 行为证据，不将其冒充 E2 的抽象规则适用验证。

**可选单步补测，最多 6 次，完全不追加新整题：** 若主 L 路径已封存，沿原 `alf2_recovery.probe_choices`/`alf2_probe.py` 的规则，按 C 号取第一处有 R3/S3 且有实际进展的 L 救回/O 败游戏、再取第一处 L 退化/O 胜游戏，各不同 floor、最早合格前缀。恢复同一原历史，系统消息分别替换为冻结 O/G/L（若 G 缺失则两臂），使用同一个新的预登记绝对步号种子，各生成一步并原样派发后停止，记录原回包；最多 2×3。无合格前缀或采用 T 路径即跳过，不为诊断挖更多题。选择系事后基于封存结果，仅作局部解释，不代表完整任务的因果救回。不得据此编辑手册或重跑新题。

## 10. 最终如何回答核心问题

| 实测结果 | 应有结论与取舍 |
|---|---|
| L 相对 G、O 均净多赢，至少两道不同新布局有 E2 或更强的真实恢复救回且无异常捷径解释 | 支持继续做更严格独立验证；报告保护退化和不确定区间，不宣称已有通用创新算法 |
| L > O 但 L ≤ G | 给定的一般指导可能已足够；没有证明历史的额外价值 |
| L 改善拒绝/空转指标但胜率不升 | 局部恢复和任务完成不同；查具体后续子步骤，不以合法率替代胜率 |
| L 救回也退化 | 说明哪些适用条件未能覆盖反例；报告全部退化，不净值掩盖 |
| L 无明显收益或更差 | 本轮冻结经验的实测结果，分析适用机会、执行与后续目标；不能推出所有历史经验无用 |
| 无 L、T 有收益 | 历史记录直接使用可能有用，抽象生成尚未成功；T 形式/长度差异限制归因 |
| 无 L、T 无收益 | 本次有限直接记忆无收益，不等价于所有抽象经验无效 |
| 无有效历史资产或工程不可靠 | 如实停止，说明仍未回答独立迁移，不再新增一轮格式修复或 ALF3 |

建议报告“学到了什么（原文、证据、适用边界）”“实际新题净胜、救回及退化”“历史比通用指导是否额外有效”“局部行为如何改变”“未能回答什么”。如果主要结果没有可比较的 G，只能报告历史 vs O 的实际收益，不能判断历史信息相对一般知识的价值。若只有少量规则、仅灯具命令或某一类任务获益，收窄结论。不是为了投稿而强行制造正向结果，也不需要在本轮提出新方法。

## 11. 实现顺序、交付与停止

建议新脚本/子命令（以实际实现为准，勿假称这些入口已存在）：

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'scripts;.local/fd2/extras;.local/fd6/deps'
# 已有公开校验器
& $py -I scripts/alf2_verify.py verify
& $py -I scripts/alf1_verify.py verify
# 以下是需实现的新阶段入口
& $py scripts/alf2_r.py preflight
& $py scripts/alf2_r.py freeze-plan
& $py -m unittest discover -s tests -p 'test_alf2_r*.py' -v
& $py scripts/alf2_r.py diagnose
& $py scripts/alf2_r.py choose-representation
& $py scripts/alf2_r.py generate-g
& $py scripts/alf2_r.py generate-l
& $py scripts/alf2_r.py audit-and-freeze-assets
& $py scripts/alf2_r.py evaluate
& $py scripts/alf2_r.py replay-and-analyze
& $py scripts/alf2_r.py optional-probe
& $py scripts/alf2_r.py report
& $py scripts/alf2_r_verify.py seal
& $py scripts/alf2_r_verify.py verify
```

每阶段有前置封存检查，`diagnose` 只能执行 18 个已登记请求，`generate-g/l` 只能执行各 8 个；同一请求哈希的已确认响应可复用，无效响应也封存。`audit-and-freeze-assets` 是确定性渲染与只读审核，不调用模型。`evaluate` 必须先检查有合格 L 或预登记 T、活动组、原清单哈希、原 0 reset 状态和冻结提示；`optional-probe` 只按冻结条件一次性执行。若停在前置阶段，仍产出完整 status/slot ledger 并封存。主结果先冻结再查看异常初始条件与后续诊断。

最少交付文件（公开不包含原游戏、完整私有观察、完整 HTTP、模型权重、凭证或任何隐藏推理正文）：

| 文件/目录 | 内容 |
|---|---|
| `docs/alf2_r/` | 本指引；协议与原提交来源 |
| `protocol/alf2_r/plan.json, freeze.json, inherited_sample.lock.json, source_import.lock.json` | 原资源、样本及曝光；实际代码、提示、诊断题和 key 的哈希；固定队列、种子和边界 |
| `protocol/alf2_r/diagnostic_plan.redacted.json, representation_decision.json` | 6 包构造、4 项 key 的私有哈希、实际 A/B/C 参数、选择结果 |
| `reports/alf2_r/diagnostic_results.jsonl, diagnostic_summary.json` | 18 次真实生成，题项、解析、语义正确、证据正确、弃答和耗时分开 |
| `reports/alf2_r/candidate_audit.jsonl, asset_comparison.json, learned_rules.zh.md` | 16 次候选的实际内容释义/通用文字、错误原因、通过及来源绑定、组装省略、规则反例，是否选择 T |
| `assets/alf2_r/` 与 `protocol/alf2_r/asset_freeze.json` | 实际注入英文资产及正文/系统哈希；T 如包含私有原文仅发布脱敏说明和哈希，不公开完整 T 原文 |
| `reports/alf2_r/slot_disposition.jsonl, task_results.jsonl, per_game.jsonl, comparison_summary.json` | 全72个原定位置及新活动槽；真实首次结果、三对比较或不可用原因 |
| `reports/alf2_r/recovery_events.redacted.jsonl, behavior_summary.json, qualitative_cases.md, goal_audit.json` | R1/R3/S3、五步进展、局部/终局分开、全部救回/退化、异常敏感性 |
| `reports/alf2_r/engineering_checks.json, replay_verification.json, runtime_metrics.json, cost_summary.json` | 原环境及回执核验，诊断/生成/首答/重放分项耗时和 tokens，零远程调用及费用、本地电耗如未计量注明 |
| `reports/alf2_r/summary.md, next_direction.md, README.md, closure.json, manifest.json` | 中文真实结果、研究取舍、可复核命令、停机原因、公开文件 SHA256 |

源回执保存在本机，公开使用匿名别名与内容哈希，引用短段按资源许可与既有隐私规范；模型生成的一般规则若不含泄漏可公开。T 的原始历史示例保留私有，只公开窗口定位和哈希。所有正式轨迹在新官方 worker 上逐步复放，核对完整回包/原顺序菜单/score/done/won，禁用模型传输重新构建真实请求；不复跑随机模型生成。未知状态不伪造回执。关闭服务、容器和进程，执行旧封存及新清单验证，再推送 `https://github.com/ChenKaichen-SCUT/Experience-Learning` 的 main（遵循本机已有 Git 工作流，不覆盖旧结果、不提交凭证；若无法推送如实记录）。从远端回读核对发布文件字节与 SHA256，报告提交 ID。

**完成 ALF2-R 后停止。** 不自动启动 ALF3，不追加第四臂，不重开 ALF2，未获得有效经验就报告实情。核心价值是一次可解释的历史使用/学习对照，而不是继续优化复杂 JSON。

## 12. 原始资料与设计变更说明

本指引依据下列实际项目文件制定，不声称已运行 ALF2-R：

- [ALF2 阶段报告](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/82a51bc42271d5ec3c31638f2f2ee502d904f132/reports/alf2/summary.md)、[逐案审阅](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/82a51bc42271d5ec3c31638f2f2ee502d904f132/reports/alf2/qualitative_cases.md)、[学习代码](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/82a51bc42271d5ec3c31638f2f2ee502d904f132/scripts/alf2_learn.py)、[原候选提示](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/82a51bc42271d5ec3c31638f2f2ee502d904f132/protocol/alf2/prompts/candidate.txt)。
- [原 ALF2 来源选择](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/82a51bc42271d5ec3c31638f2f2ee502d904f132/protocol/alf2/source_selection.json)、[原评分规则](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/82a51bc42271d5ec3c31638f2f2ee502d904f132/protocol/alf2/score_rules.md)、[原恢复指标](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/82a51bc42271d5ec3c31638f2f2ee502d904f132/scripts/alf2_recovery.py)、[原停止状态](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/82a51bc42271d5ec3c31638f2f2ee502d904f132/protocol/alf2/stage_stop.json)。
- [ALF1 研究报告](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/da7b661f7add6b36d20c01a50493be5b42744992/reports/alf1/summary.md)、[ALF1 成败案例](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/da7b661f7add6b36d20c01a50493be5b42744992/reports/alf1/qualitative_cases.md)、[官方 ALFWorld 固定版本](https://github.com/alfworld/alfworld/tree/aaba6870f86c5be6a08a491f32a50b906227bc3e)。

设计选择是新协议的预登记提议：六包四项、18 次诊断、8+8 简化生成、程序确定性组装、至少一条可靠规则即可检验、原 24×3 槽、L 空时 T 替代而非追加、0–6 单步补测。A/B/C 用于分离输出负担与输入聚焦，C 若更好只说明该材料组织有帮助；语义审阅、样本量和 G/L/T 实际文本差异仍限制解释。公开报告能确认旧错误与代码路径，但原始私有事件、完整题面、实际模型回执和新实验能否准入必须在原工作站核实。本指引没有预判模型一定会通过或学习一定有效。
