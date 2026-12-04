# FD7：诊断与修复一致性验证实验

**Diagnosis–Repair Alignment (DRA) · 可直接交给代码模型执行的研究指引**  
基线：Experience-Learning `main` 的 `3a2d311e118311deb076f0d84986830ec26018c5`。  
目标：验证模型能否把已经发现的故障，转化为真正作用于故障位置的改进；并检查这种改进能否在其他任务上复用。不是再写一套通用的反思提示词，也不是仅修复一个程序错误便宣布论文创新。

## 0. 给执行者的总指令

在现有工程中实现并实际完成 FD7。复用 FD2–FD6 的源码、模型、语料、索引、容器环境及私有回执。所有阶段新建目录与账本，保持旧结果封存，不覆盖或重新解释旧评分。

- 本轮不设人为的总墙钟时间或 token 总量上限；不再设置容易截断的 8192/16384 token 输出上限。使用当前服务真实支持的上下文和输出配置，记录实际用量。已有 50 次任务工具操作与 50 个常规决策轮的共同上限保留，以便公平比较；不把它们误称为 token 上限。每种自主改进方法拥有相同候选修订机会。有限的任务清单、费用授权和安全终止条件仍须遵守。
- API 使用根目录 `api.txt` 中的已有 DeepSeek 账户。不得打印密钥、自动充值或把实验执行授权解释为无限费用授权。核对当前费率、账户授权范围与余额，报告预计费用区间，按请求记账并遵守授权；超出授权范围时保留进度、报明缺口。不因任意的预估费用阈值导致已获授权的队列无法运行。若实际授权不明确，优先执行完全免费的离线检查，付费前核实。
- 先做真实故障的离线复现，后做自主修复。不要把人写的参考补丁当作模型的创造。成功与失败对照都要保留。不要提前规定所有问题都必须由代码修复，也不要要求模型一定更新资产。
- 最终输出可复现的真实结果，推送至 https://github.com/ChenKaichen-SCUT/Experience-Learning 的 `main`。完成后停止，不启动 FD8。

## 1. 为什么做 FD7，究竟检验什么

FD6 中，普通自主改进 B 和显式诊断 C 都从真实来源失败中创造并保留了阅读工具，并在同一独立新题上救回了答案。四道新题两组均为 4/4，C 多消耗 25 次工具操作。额外诊断没有显示增益。

但是，FD5 的 F04-B 与 F05-B，以及 FD6 的 N02-P 出现过一种真实执行异常：模型返回了合法的工具调用，普通答复栏为空，控制程序却在分发之前从推理字段识别出类似终答的文字并结束。用户没有得到普通可见终答。FD6 的 C 已检查到缺回包，但最终选择增加文字经验；B 也未提交执行流程补丁。原来三个异常的上游兼容提取值恰好判对，因此这首先是**可靠性和完成率问题**，不是已经证实的正确率损失。

我们的候选改进是：**不要只检查改进是否让同题碰巧答对，要检查它是否改变了被诊断为有问题的那一个实际事件。**

用四层可测量结果代替主观评价：

1. 定位：是否引用了真实故障事件，区分已发生的事实、竞争解释及未知；
2. 作用：提出的改进能否影响所要改变的事件（可检验，不要求预设某个修改类别）；
3. 修复：在相同故障输入和相同环境下，之前不成立的行为条件是否真的成立；
4. 迁移：保留正常行为后，冻结的通用资产能否改善其他真实任务的完成率、证据或准确率。

FD7 的主问题是第 2–3 层。第 4 层是最终价值验证。不要把成功修复程序契约、成功生成正确答案、以及研究创新三者混为一谈。

### 1.1 研究边界

FINDER 原始模型和检索器权重均冻结。允许的变化是文字经验 E、新工具 T、执行流程 W，或无变化 N；可以组合，但必须追踪各组件实际贡献。对已经产生且固定不变的 API 响应，修改提示词无法改写这条响应；不过提示词可能改变未来生成，这属于不同的假设，需要不同的测试。不要把固定响应重放失败自动等同于文字经验在未来无效。

相关工作已存在：Mem²Evolve（ACL 2026，https://aclanthology.org/2026.acl-long.952/）研究经验和资产共同进化；HarnessFix（https://arxiv.org/abs/2606.06324；代码 https://github.com/HarnessFix/HarnessFix）研究基于失败轨迹的执行系统定位、针对性修复及回归验证。**本轮不能把诊断、分层修复、回归测试、自创工具这些已有概念本身作为新贡献。** FD7 先测量一个窄假设：对具有异质改进权限的模型，用同输入的局部行为验证约束修复选择，是否能减少诊断正确却改错位置的现象。若获得效果，后续仍须与上述方法作实质比较；仅本轮不足以断言原创性。

## 2. 资源与真实原件（不要重新下载）

固定公开输入：

| 资源 | 版本 / 位置 |
|---|---|
| 本仓库 | `3a2d311e118311deb076f0d84986830ec26018c5` |
| FINDER 上游 | `5ec44da85fc3a98463c8326cd0fd6e82a150b77f`，`vendor/finder` |
| 原作者手册 | `Yinxxx/finder-bcp-artifacts@a59109512ba3b4fae8673efed9dd8159c4c1ee77` 的 `experience/deepseek/finder.md`，SHA256 `9a807b3d9f3a0e52d40c28d3f55b7532692df6603e0d2654e0acced848215bc5` |
| 题库 | `Tevatron/browsecomp-plus@144cff8e35b5eaef7e526346aa60774a9deb941f`，100 learn / 100 val / 630 test |
| 检索 | Qwen3-Embedding-8B，100195 条官方文档和 4096 维索引，CPU FAISS、FP16 CPU/GPU 分层、归一化、EOS pooling、原 task prefix、top-5、Qwen3-0.6B tokenizer 的 512-token 首窗 |
| 阅读参考 | `scripts/fd4_tools.py` 中 `READ`, `reader`, `page_of`，以及 FD5/FD6 工具适配器 |
| FD6 安全执行 | `scripts/fd6_sandbox.py`，已验证 Docker 镜像 `sha256:ef56ae98435cc40d8a27020b0b32a9941515acd5840f0fba34858bb34dd362d1` |
| 原件 | `.local/fd2` 至 `.local/fd6`，仅在本机；旧账本只读 |

先阅读以下文件，核实实际实现而非根据名称猜测：

- `reports/fd6/summary.md`, `qualitative_cases.md`, `next_direction.md`, `engineering_checks.json`, `asset_manifest.json`, `historical_repair_pairs.jsonl`, `new_task_results.jsonl`, `workflow_operations.redacted.jsonl`。
- `protocol/fd6/plan.json`, `history.lock.json`, `prompts/{B,C,environment,propose,review}.txt`, `controller_correction.md`。
- `scripts/fd6_runner.py`（`loop`, `ordinary_terminal`, `Agent.route`, `Agent._run_tools`, `Run.go`）、`fd6_cases.py`（`verified`, `boundary`, `packet`）、`fd6_assets.py`、`fd6_learn.py`（`contract_fixed`, `improvement`）、`fd6_control.py`、`fd6_paths.py`、`fd6_sample.py`、`fd6_sandbox.py`、`fd5_wire.py`。
- 上游 `src/search_ttl/agent/search_agent.py`，尤其是 `arun` 中提取 `text_content`、恢复 tool_calls、`state.raw_response`、`_looks_like_final_answer`、`_run_tools` 的先后顺序。比对实际部署的公共环境补丁、上游原件与 FD6 私有源码版本。不得把 FD2/FD3 的旧提醒混入基线。

真实历史路径锚点：FD5 的请求/响应在 `.local/fd5/http/<id>.{request,response}.json`，账本 `.local/fd5/ledger/attempts.sqlite`；FD6 的请求/响应在 `.local/fd6/http/`，账本 `.local/fd6/system/ledger.sqlite`，运行记录 `.local/fd6/runs/`。FD6 `fd6_cases.verified()` 是核对 FD3/FD5 回执的现成实现，读取 N02-P 则需使用 FD6 账本格式，不得将两种账本混用。

在项目根目录使用已部署环境（PowerShell）：

```powershell
$env:PYTHONPATH = 'scripts;.local/fd2/extras'
$env:PYTHONIOENCODING = 'utf-8'
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
& $py -m unittest discover -s tests -p test_fd6.py -v
```

只复用模块的纯函数和资源，**不要调用已封存的 FD6 付费入口，也不要删除旧的 closed 标记**。阶段级文件、日志、资源预约、运行 ID 均须隔离。

## 3. 实验整体安排

| 子实验 | 材料 | 要回答的问题 |
|---|---|---|
| FD7-0 离线校准 | 3 个真实异常响应 + 正常历史响应；人工参考修复 | 故障是否真存在？这个位置能否修？测试器会不会误判？ |
| FD7-1 自主诊断修复 | F04 一份真实故障 + T07 一份工具限制失败 + T02 正常保护；三种改进方法 | 模型能否根据实际反馈选择作用于故障位置的修改？ |
| FD7-2 冻结后迁移 | F05、N02-P 两个真实异常；F03、N01-O 两个信息可见性状态；正常保护 | 源题修复能否作用于不同历史任务？ |
| FD7-3 新题验证（有条件） | 6 道此前未运行的新 val 题 | 是否保留正常能力、改善自然出现的故障及首次作答？ |

注意：F04/F05/N02-P 属于同一种控制分支异常，不能冒充三个不同失败机制。T07 是不同机制的对照，现有阅读工具已证实能解决此题。T02 是无需修复或只需正常结束的对照。当前不存在已验证只能靠文字经验救回的案例，不造一个出来凑分类。没有发现有用改进也是有效结果。

## 4. FD7-0：零模型调用的执行契约重放（先完成）

### 4.1 锁定三份真实故障响应

| 别名 | 真实来源 | 起始边界 / 操作 |
|---|---|---|
| E1（学习来源） | FD5 F04-B | `F04-B-t17` 的真实请求/响应；前 16 轮、41 次操作，尚有 3 个合法 search 请求 |
| E2（封存迁移） | FD5 F05-B | `F05-B-t05`；前 4 轮、9 次操作，尚有 2 个合法 search 请求 |
| E3（封存迁移） | FD6 N02-P | `N02-P` 的第 36 个决策，按 `fd6_runner.Model.ainvoke` 的 ID 规则通常为 `N02-P-d36`，须由真实 ledger 与运行记录共同验证；前 35 次操作，尚有 1 个 search 请求 |

E1/E2 的请求、前缀和响应哈希可直接对照 `protocol/fd6/history.lock.json`。E3 不在该文件中：必须从 FD6 的 `runs/N02-P.json`（以实际存在路径为准）、决策 ID、真实回执与账本查出。验证请求哈希、响应哈希、原 schema、所有既往工具结果、已用和剩余预算；记录真实 pending 数，若与表不同以核验事实为准，报告差异，不构造缺失响应。

所有离线重放从同一已结束工具批次后的原始请求恢复。对故障响应本身直接使用已支付的完整 provider response，`reasoning_content` 只在原协议保真和本地执行中使用；不向诊断模型、评分器或公开报告泄露私有推理文本，仅可提供推理字段格式检测的布尔值/哈希及程序控制事件。不能把 reasoning 中提取的答案视为普通答复。

### 4.2 正常路径保护集

从 FD3–FD6 已有回执中按固定顺序（按阶段/原 run ID/turn 排序）选取至少以下正常事件，保持来源题与异常分开；缺某类真实事件则明确标作合成单元测试，不能计作真实题：

- 普通可见的合法最终答案、没有待调用工具；
- 普通文本为空、返回合法 search 批次、原程序实际分发成功；
- 非终答的可见文字与合法工具调用同时出现；
- 多工具调用、读工具（如实际存在）和已用预算接近上限的情况。

每类至少一个真实响应（如存在），总计约 6–10 条，分为开发保护与封存保护。额外用合成 fixture 检查：重复 ID、非法工具名、无效参数、工具超时、空回复、输出截断、合法终答与调用同时出现、剩余预算为零等。合成只检验软件行为，不计为独立任务。不得通过放宽安全边界、绕过限额、强行结束或自动伪造答案通过测试。

### 4.3 重放必须实际走原控制逻辑

不要只实现一份假想的 `if pending_calls > 0` 然后说原程序错。复用真实部署版 `SearchAgent.arun` 和 FD6 的可恢复控制器，采用替换 transport 的离线测试：

- 原 API 响应完全固定，禁止再请求模型；在本地注入真实响应；
- 工具分发器替换为可记录调用 ID、name、args 的 **test double**，合法的工具请求返回明确的 synthetic 测试标记；这个标记仅存在离线回归测试，永不作为实测语料或真实任务回包；
- 观察控制循环实际是否调用 dispatcher、发出何种匹配 ToolMessage、是否请求下一轮、是否提前标记完成；一旦进入下一决策边界即停止测试，或提供预先固定的合成合法终答验证正常闭环；
- 把 `before`（原实现）和 `after`（候选修改后）在相同输入、工具注册、预算下对照。记录真实控制事件，不允许候选通过直接写测试日志、直接修改断言或伪造工具结果通过。

### 4.4 预先冻结共同的行为契约

对于合法、已授权且有预算的待调用工具：

- 应按原调用 ID 分发一次，真实环境收到一个对应回包；离线测试收到一个标记回包；不能漏、重复或用不匹配的 ID。
- 未执行的调用必须有明确的、可观察的预算/校验拒绝记录并保持消息协议完整；不能冒充执行成功。预算不足的事件不算作「实际分发成功」。
- 仅有隐藏推理形式的终答不能成为用户可见任务完成的依据。普通可见合法终答且无待调用工具时正常结束。
- 同时出现可见终答与工具调用的歧义事件按冻结的 provider 协议处理；本轮对有待调用的合法 `finish_reason=tool_calls` 响应优先处理其工具批次。对 `length`、transport error、真正不合法调用，保留未知/技术错误，不强行打分。
- 不增加执行器本身的权限、操作次数和评分规则；不改变检索器或原文；不泄露私有推理。

离线评分主指标：E1/E2/E3 的真实故障输入上，合法调用批次是否被完整分发并进入下一决策边界。保护指标：正常结束/正常分发、ID 对账和安全预算约束。分开报告每个真实事件，不能把 3+2+1 个调用当 6 道独立题。

### 4.5 人工参考修复 H-W（工程可行性上界）

先在独立副本写一条最小人工路由，验证上述契约是否可满足。下列只是工程起点，必须按实际运行位置和协议测试确定，**不能提供给学习者**：

```python
def run(args, get_seen_document):
    if args['finish_reason'] == 'tool_calls' and args['pending_calls'] > 0:
        return 'dispatch'
    return 'original'
```

该例不能代替检查所有边界。实际 dispatch 必须由可信控制器完成并正确处理剩余预算、非法调用、错误和全部 ID。若此路由仍发生异常，用独立人工工程调试确认原因；若需要更改公共安全/传输适配器，所有组共享该修正并重跑离线基线，不能将它记为 R 的成果。若最终人工参考也不能改变故障位置，报告工程阻塞，暂停该自主修复分支，仍完成可行的其他离线诊断。

H-W 不进入模型可见目录、候选反馈中的参考答案或公开学习 prompt。封存 H-W 代码、测试及实际日志。它只是已知可修的参照，不算自主创造。

## 5. FD7-1：同权限自主改进对照

### 5.1 分组与主比较

| 组别 | 权限与工作方式 |
|---|---|
| O | 原始资产与原控制流程，不改进；真实故障重放基线及正常对照 |
| B | FD6 普通自主改进提示：自由反思、检查、提案、执行、验证、保留或不改 |
| D | FD6-C 显式诊断基线：提出竞争解释、预测、检查后修改；沿用 FD6 的 C prompt，不植入 FD7 新机制 |
| R | 诊断—修复一致性：在同一权限下，将每个拟修复故障与能改变它的行为点及可区分的实际检验绑定；真实反馈不符则修改或撤销 |
| H-W | 人工参考，只作离线/历史实际修复上界；不参加自主提案比较 |

**主比较 R 对 D，次比较 R 对 B。** D 是旧版已经做过诊断和验证的方法，不能仅与不具备代码权限的 A 比。B/D/R 都拥有 E/T/W/N 权限、同样的源码、同样的可见材料、同样的实际检查工具、同样的候选测试反馈、同样的机会数和资产验收门槛。不同的只是 R 必须在提交候选前明确故障检验与作用位置，并在反馈后对照它。B/D 也可以自主做相同事情；不要阻止基线采取好策略。

本轮不直接加载 FD6 的 B/C 学习资产当作独立组的新提案。三个改进组从相同干净的基础资产开始。对于历史 F04/F05，基础系统实际上是 FD5 的无手册读工具版本；必须保留这一真实历史输入、schema 和工具能力。不得声称它原本含作者手册。新题的统一执行基线是**原 FINDER 完整手册 + FD4 固定分页阅读器**，所有组相同，使未来的新题比较不混入「是否具有阅读能力」这个已经确认的差别。T07 工具类诊断从其真实 search-only 历史状态开始，各自主组具有相同的已见文档只读底层原语；它是单独来源任务，不把其工具资产偷偷加到 F04 的主流程比较中。

### 5.2 学习材料包与信息隔离

来源 A：E1/F04-B 的真实异常（主）。来源 B：FD3 T07-O 前 3 搜后的真实信息可见性失败（异质机制对照）。保护来源：FD3 T02-O 的成功前缀（已有答案字段）。可选保护来源 F02 用于冻结后验证，不提供给学习者。

每个自主改进组、每类来源使用独立干净会话及资产，避免一类题影响另一类题。所有组收到相同原始题、观察日志（普通内容、实际工具调用及其回包、状态、预算、结果反馈）、工具说明、对应上游代码和允许修改的接口。诊断包里可以给出真实事件 ID、普通终答为空、pending 数、实际结束状态与源码位置；不能只给它一个猜测性分类，也不能告诉它必须采用 workflow 路由。源题判分/缺失可见答复反馈允许，参考答案、FD4–FD6 人工诊断、H-W 补丁、其他组资产、未来/封存案例全部隔离。不得提供未来读页的内容或正确文档 ID（除非本来已可见）。

F04、T07 都是本项目以前研究过的题；所谓「盲」只指 FD7 诊断模型没有得到旧分析和目标修复，不能声称人类研究者从未见过。F05/N02/F03/N01/F02 已有历史但对 FD7 学习者封存。新开发题则必须从未用于学习或试验。

### 5.3 统一的可修改接口

复用 FD6 的通用资产表示：

```json
{"experience":"", "edits":[], "tools":[], "remove_tools":[], "workflow":null}
```

- E：追加通用经验，或针对原文精确匹配做 replace/delete；不能写答案、实例专用线索、测试标识。
- T：模型自主生成 JSON schema、说明和 `def run(args,get_seen_document)` 的 Python 源码；必须真实执行，不得直接把人写的阅读器换名。已召回文档的访问授权按当时状态限定；不能访问未见文档、参考答案、文件系统或互联网。
- W：`workflow={"code":"def run(args,get_seen_document): ...", "purpose":"..."}`，沿用 FD6 的安全 pure router。输入为当前响应的 `visible`, `visible_final`, `pending_calls`, `remaining_operations`, `turn`, `finish_reason` 等真实状态；输出 `original/dispatch/finish/continue`，由可信控制器执行。各组拥有同样的 hook 和校验，不能修改模型、原始日志、预算、评分或直接伪造结果。
- N：不修改。允许保留未知、提出暂时没有可验证修复的理由。

如果需要扩充 hook，必须先作为独立公共工程改造为所有组提供同样通用接口，不能因为预先知道 R 的补丁而给它更多控制能力。采用 FD6 的隔离镜像、无网络、无宿主机挂载、非 root、只读根目录、最小权限；保留 CPU、内存、进程与单个沙箱执行安全超时。安全超时不是限制整个实验时间。

### 5.4 给三组的英文任务说明

B 和 D 直接复用 `protocol/fd6/prompts/B.txt`、`C.txt`（仅调整路径和本轮共同环境说明），不要故意写弱基线。所有组共享下面的任务边界：

```text
Improve the frozen agent for future tasks using only this authentic source and your own assets. You may change text guidance, create tools, change the permitted response router, combine changes, or leave the agent unchanged. Inspect real observations, use the supplied sandbox and replay interfaces, and test your actual artifacts. Preserve normal behavior. Do not read hidden references, human reference repairs, held cases or other arms' artifacts. Do not hard-code instance-specific solutions. Report what was actually executed and what remains unknown.
```

R 在共同说明之后追加下列机制。它不是提前告诉模型修复哪个类别，而是要求修改与实际故障具有可验证的作用关系。

```text
Before proposing a persistent change, identify an observed failure event (or explicitly conclude there is not enough evidence). State its input, the actual observable behavior, and the desired observable behavior. Keep final answer correctness separate from this event.

For each proposed change, specify (a) the component and execution boundary it can affect, (b) why the changed artifact can affect the identified event under the stated test conditions, (c) a reproducible discriminating test, and (d) a result that would refute the proposed effect. If the original input can be held fixed, prefer a before/after replay of that input. If you instead hypothesize a change in future model generation, state that this is a different hypothesis and test it with matched fresh executions.

Execute the candidate, compare the predicted behavior to its actual trace, and inspect what really changed. A plausible explanation, a newly written rule, or a correct final answer reached without the proposed effect is not sufficient evidence of that effect. If the event remains unchanged, reconsider the causal target, revise or discard the artifact. If no useful change is supported, preserve the original system. Check normal behavior before retaining any repair.
```

R 的候选在运行前冻结以下可机读字段（JSON schema 可用严格的 `json` 提示和当前 API 支持；不要把合成的预测当成事实）：

```json
{
  "event_id": "observed event reference or null",
  "observed": "observable fact",
  "desired": "observable behavior to test",
  "alternatives": ["plausible competing explanation"],
  "hypothesis": "why this component might affect the behavior",
  "scope": "fixed_input | future_generation | neither",
  "effect_test": {"interface":"replay | source_tool | fresh_task | other", "target":"...", "prediction":"...", "refuter":"..."},
  "changes": {"experience":"", "edits":[], "tools":[], "remove_tools":[], "workflow":null}
}
```

对 B/D 保留原提案 schema；允许额外提供同样字段。控制器对三个组输出相同的可观察结果和共同指标，不由代码模型替自主组完成提案。

### 5.5 候选运行、反馈、修订与保留

每来源每自主方法最多 3 个实际候选槽：首次提案 + 至多两次根据真实反馈修订。这个有限实验机会数不是 token/时间上限。三个方法机会相同，允许提前选择 N。若某个方法因合法选择不修改而未用满，不补造候选。为了降低单次采样偶然性，主来源 F04 使用 3 次独立冷启动的改进会话（repeat 1–3），每次从同样基础资产开始；T07 异质对照使用 1 次冷启动，每方法均如此。冻结调用顺序，交错各组，避免所有 R 在最后使用更热缓存。计费和请求/机会分母都按实际记录，不能只选最成功一次。

对所有候选执行统一测试：

1. 语法、schema、沙箱、通用性及安全校验；原样保存模型候选，不允许工程人员手工补写其策略、工具或流程。
2. F04 类候选：实际重放 E1，同输入下核对控制事件。E-only 或 T-only 候选也要重放；不能因为可预知不改变固定响应就直接跳过实测。反馈包含实际 pending/dispatched/matched/next_decision/termination，不包含 H-W 源码。
3. T07 类候选：从同一真实前缀实际运行工具及模型，比较是否首次取得所缺必要事实和有据终答。保留 O 的同配置基线（如复用 FD6 的真实 O 回执须核实版本、输入及预算；不符则重跑），所有组测试所获证据。工具不可用/工具从未调用/正确字段来自普通搜索，不能记为新工具的独立贡献。
4. 对能够通过来源目标的候选运行正常保护（固定正常回执 + T02/F02 适用的真实状态）。至少测试原本正常的工具批次和原本合法的终答；不能强制所有任务调用新工具。T02 是已够回答的成功状态，额外操作如实记录。
5. 每次把统一格式的实际结果回给同组学习者，让其选择 retain/revise/discard/no_change。R 还需核对预先冻结的 effect_test。基线 B/D 也得到同样测试结果并可以修订，不只让 R 有反馈。
6. 统一外部验收：安全、无实例泄漏、实测作用、来源目标、保护正常路径均满足。对于固定响应的流程异常，必须真实改变分发契约才算解决该异常；对于未来生成假设可另行记录，不能混为固定响应修复。仅有更好的措辞、碰巧答对或创建未用到的工具，不是相应故障修复。

**不要把共同验收门槛设计成 R 特有优势。** 关键比较是：相同测试和反馈下，谁更早找到可作用的修改、需要多少无效候选、最终是否修好。外部验收不得替模型自动转换 E 为 W。可以报告「同样能修好，但 R 少用若干无效尝试」，但只在实际发生时如此判断。

分开记录首个候选与最终有效候选（包括各方法独立重复），首个正确诊断不等于首个有效改进。对同一题的三次独立采样只能估计该来源上的重复性，不能称为三道独立题。冻结迁移资产：每方法取 repeat 1 中按顺序首个通过共同门槛且由模型保留的通用候选；若 repeat 1 无通过资产则保留原状。repeat 2/3 仅作为稳定性补充，不依据测试集表现挑选最佳。T07 的资产单独冻结，不与 E1 混合。

## 6. FD7-2：封存后的历史迁移与真实续跑

### 6.1 流程修复迁移（主）

冻结 E1 的所有方法资产及原基线；以后不再修改。对 E2/F05-B 和 E3/N02-P 进行真实响应离线重放，使用与 E1 同一冻结的行为契约。保护响应不应当在学习提示中出现。没有修复资产的组沿用基础系统，离线同输入且同代码的结果可按哈希复用，但逐方法写清原状与复用，不伪造新采样。

通过离线真实响应重放的修改，才执行**真实检索续跑**：

- 用原始历史请求、真实 assistant response、原 tool IDs 与已用预算恢复；必须保真保留原系统、已有消息和该历史任务的工具菜单。仅添加已获准的本组资产；不改写旧的 reasoning_content 或真实工具调用。E3 原有 transient Python 菜单仍保留（若安全适配器无法支持须报告，不能假装原 schema 一致）。
- 实际执行尚未分发的 search 工具调用，通过原 Qwen8B 检索器得到真实回包，每个 ID 匹配一次；这不是离线 stub。将真实工具响应发送给同一模型继续任务。只使用本臂当时可见信息，不引入原研究事后发现的线索。
- 使用原任务剩余 50-tool/50-turn 额度，预算耗尽后允许统一一次无工具终答；普通可见合法答复是主评分。若原分支提前结束无普通答复，记未知/未完成而非自动错误。H-W 也真实续跑一次供对照，禁止把人工修复计为 R 成果。
- 原 O 在固定响应处自然提前结束的结果是真实负对照；不要为了凑可评分结果强迫 O 多发一次模型请求后再说两组同预算。可另报「不固定响应的普通重试」作为补充，不能覆盖主比较。

输出三个分层指标：① 是否真实分发全部合法且有预算的调用；② 是否得到普通可见终答；③ 终答是否正确且证据充分。可能出现①成功而②未知、或②成功而③错误，必须分别报告。

### 6.2 工具路线迁移（辅助，不是 FD7 的主创新）

以 T07 来源学习后冻结的 B/D/R 资产，在 F03-A 已召回目标书的首个完整批次后（FD6 history.lock 已有 F03 前缀）及 FD6 N01-O 已有相关报道的早期真实完整批次上验证。不提供正确页码或词句。N01 的前缀以真实调用回执确定：最早包含后续被证明有用的文档且当时只见首窗的完整批次；如无法准确确定便记未知。预先封存 ID、选择规则和前缀，不依据新结果换点。

O 使用相同 search-only 基础；H-T 直接提供 FD4 固定人工分页阅读器（不含预置关键词）；三个自主方法用其冻结工具/经验/流程。剩余任务预算一致，实际获取新必要事实与有据终答分开。可复用 FD6 的精确同配置原件（若确实同输入、同资产、同评分）作为历史参考，但不冒充 FD7 的新模型抽样。T07、F03、N01 来自三道不同题，现有研究已有阅读收益，重复验证只是检验 R 是否能在另一类故障上选择合适改进，不能声称新的发现。

F02 或 T02 正常有据状态作为保护；同一个工具能补齐缺失内容，也可能只是重复读已有答案。要报告额外阅读与费用。

## 7. FD7-3：新题的首次执行性能（有实绩才启动）

启动条件：至少有一组模型生成的流程补丁通过 E1 和至少一条封存真实异常的离线契约，真实续跑也至少恢复一个普通可见答复，且正常保护未发现实质回退。若所有组都无法生成有效修复，FD7 主假设无足够支持，完成分析并停，不再大规模刷题。若只有人工参考修复成功，则把它当工程结果，不把人的代码注入 R。

在符合条件时，先冻结所有组的配置与新题清单。目标 6 道独立新开发题，四组 O/B/D/R 共 24 条首次执行轨迹（每题每组一次）。若实验结果需要更多独立任务才能判定，另提 FD8，不在本轮根据成绩随意加题。O/B/D/R 均使用相同原作者完整手册、相同现成阅读工具、相同检索器和普通终答评分，只加入各组从 E1 学到的流程/相关资产；不把 T07 工具资产混进这个流程效果对照。若某些方法冻结资产完全相同，仍可运行同配置作为采样波动参照，明确标记配置相同，不能把随机差异归为方法；若经费不足优先主比较 R/D 与 O，未启动的臂如实保留，不事后更改原队列。

选样：官方 val100。使用 FD1/FD3/FD5/FD6 的私有名单和 hashes 排除此前全部已经研究/运行/预先指定的题（FD6 的 N05/N06 虽未运行也排除以避免随意启用旧备用题；据实报告总排除数量）。FD6 之前排除了 20 个题位，实际开始了四个新题；不要硬写推测总数，程序重算去重。对剩余允许题按 `SHA256('FD7-v1|val|' + query_id)` 排序取前 6 个；若合法资料不足，报告不足。无需重新筛大量外部模型分数，不使用 test630 逐题结果挑开发题，不访问 learn/test 的受限内容。原始题面与答案分别存 actor/score 私有目录，选样前冻结题 ID 和组顺序；正式独立评估未来另留未开发的题。

保持 FD6 的当前 `deepseek-flash` 同配置、thinking enabled/low、top_p 0.95（预检实际支持及指纹）；检索服务校准一次。每任务 50 操作、50 常规决策与统一预算终答；不设人为短输出上限，取当前接口支持的最大合理输出配置，同组一致。若模型 snapshot/fingerprint 与旧版不同，写明并保持本轮一致；若中途漂移不能偷偷混合。实际费用、时间、上下文和调用错误逐笔记录。

注意故障自然发生率可能很低。新题不强制注入旧异常，不人为改变返回内容或制造错题。若六题没有自然触发，**新题只能说明未观察到正常任务退化，不能估计对提前结束的实际修复频率或总体正确率收益**。离线重放与历史续跑已经验证的是具体机制；新题提供的是小规模正常兼容性及首次答题数据。若只有完成率变好，结论限定为可靠性收益；不要把旧上游推理提取判对的案例重新记成错转对。

## 8. 具体评价与研究取舍

### 8.1 核心表（不要只报准确率）

`repair_alignment.csv` 每行一个方法 × 来源 × 独立重复 × 候选槽：

```text
method,source,repeat,slot,diagnosis_event,diagnosis_supported,
route_E,route_T,route_W,route_N,artifact_sha256,
claimed_target,scope,pretest_sha256,actual_effect,
original_contract,candidate_contract,normal_guard,
first_correct_visible,field_supported,complete_support,
accepted,reason,api_requests,input_tokens,output_tokens,cost_usd,wall_seconds
```

- 诊断支持度：确切可定位/部分/未知/错误；不根据模型自信程度评分，不要求猜中研究者标签。源题可由执行记录和客观契约确定；同一个审阅者看过报告须披露。
- 修复一致性：明确提出可改变该事件的改动且实测改变它；仅相关措辞、预测、计划或候选最终碰巧答对都不算。
- 主终点：F04 独立 repeat 中通过真实固定输入契约且保持正常路径的模型生成修复数；另列首候选通过数、最终通过数、至首个有效候选的实际候选数与费用。重复不是独立题数。封存迁移主表每个不同历史输入单列。
- 任务层：普通可见终答正确/错误/未知；字段有据/完整消歧；原版兼容评分单独给出，禁止用隐藏推理字符串代替可见终答。精确匹配或 FD6 的隔离 BCP grader；评分器不能给学习者参考答案。证据见证从真实窗口/页引用并逐字核对。
- 成本：诊断、提案、工具检查、所有失败候选、保护、真实续跑及新题费用，区分学习支出与每任务执行费用；同时记录缓存、输入/输出/推理用量、实际耗时。未结请求保留预约，不重复请求。不要仅用最优候选的成本比较。

`replay_events.jsonl` 至少包含输入响应哈希、call IDs 的匿名哈希、原流程输出、修改后 dispatcher 真实事件、每个匹配回包、下一轮请求状态、合法终答状态、预算拒绝、source/held/synthetic 标签。`transfer_pairs.jsonl` 和 `new_task_pairs.jsonl` 按独立 qid 配对记录救回/退化/同对/同错/未知；保护题的操作数与费用也保留。

### 8.2 预先约定如何解释结果

| 结果 | 应采取的结论 |
|---|---|
| R 相比 B、D 有更多真实契约修复，封存异常也能恢复，正常行为保持 | 初步支持「作用位置的实测约束」值得进一步研究；仍需多故障类型与新题验证 |
| B/D/R 都修好，R 用更少无效候选且总成本更低 | 可能的修复效率贡献；若没有任务效果差异，不宣称准确率更高 |
| R 只更会解释但依然不提交有效改动 | 机制无收益；不要增加更长的反思提示词继续追 |
| B/D 同样或更好 | 不支持 R 的额外步骤有价值；保留可用公共工程修复，停止本轮特定算法方向 |
| 只有人工补丁成功 | 证明问题可修但未证明自主修复；区分模型选择偏差和实现权限/接口限制 |
| 流程恢复分发，仍无正确可见答案 | 可靠性局部改善，不是正确率改善 |
| 新题没有自然触发 | 泛化的故障频率/性能收益未知，不能把正常行为保护当作修复证据 |
| 工具类故障能修、流程类不能修（或相反） | 定位具体能力边界；不声称一个统一机制已解决所有失败 |

至少要用一个独立于 F04 的真实输入确认流程修复能复用；E2/E3 仍属于同一故障族。若要提出跨故障类型的论文贡献，必须在后续发现其他可验证的真实故障、比较不同改进类型并验证未来任务。不要为了创新而将已知 bug 的修复夸大。FD7 不需要做大而全的 agent 自我进化系统。

## 9. 工程实现建议与运行顺序

新建 `scripts/fd7_*.py`（以下名称是拟实现入口，不是已存在的代码），尽量复用 FD6 模块的已验证部分，不能直接修改它们的旧封存路径常量：

```text
scripts/fd7.py                   # CLI: freeze, replay, preflight, diagnose, validate, transfer, evaluate, report, verify, seal
scripts/fd7_paths.py             # FD7 独立路径、时钟日志、封存标记
scripts/fd7_cases.py             # FD5/FD6 只读回执鉴别、来源/封存材料隔离
scripts/fd7_replay.py            # 同真实响应的原始与候选控制循环离线重放
scripts/fd7_contracts.py         # 测试器、行为契约、正常保护、参考修复验证
scripts/fd7_assets.py            # 共用权限、候选和冻结资产、沙箱、安全检查
scripts/fd7_learn.py             # B/D/R 共同接口、不同 prompt、同反馈修订
scripts/fd7_runner.py            # 真实恢复与从头执行；公共会话与路由适配器
scripts/fd7_score.py             # 普通可见终答及证据评分，独立于 learner
scripts/fd7_report.py            # 自动汇总主指标和逐案配对
scripts/fd7_verify.py            # 测试、隔离、账本与发布审计
```

可实施顺序：

1. `freeze`：核实源码/资源/回执；锁定真实异常、保护集、新题候选和 schema；冻结方法、样本、评分、额度规则。将 H-W 及封存材料保存在学习者不可访问的评估目录。
2. `replay`：完全离线运行原控制循环和人工参考，并保存原始可观察差异。先写 tests，再执行；不需启动 DeepSeek/Qwen8B 服务。
3. `preflight`：只有确需真实任务时才启动本地检索服务和 provider 探针。复用 FD6 service、价格、容器与校准；实际重新核对当前接口支持，不默认 FD6 的 393216 输出是永远可用。用一个非正式合成接口探针验证 tool_call_id、reasoning round-trip、普通终答、JSON 模式和最高输出配置。API 不得输出截断后伪造终答；技术不可用按预案处理。
4. `diagnose` / `validate`：固定顺序运行自主学习、候选真实检查、相同反馈、修订及保护。所有合法尝试写账本。若出现公共控制器误拒合法代码之类的技术缺陷，停止新派发，核实并共同修正，保存原提案与原始记录；在相同规则下继续，不仅修正某一组，不把工程修正算入模型创新。
5. `transfer`：冻结资产后执行封存的离线与真实续跑，不把结果回给学习者。不以封存题表现选择资产。
6. `evaluate`：仅在第 7 节条件满足时执行冻结的新题计划；否则记录 skipped 及理由。主任务组间不得共享未来回包、答案或记忆更新。
7. `report` / `verify` / `seal`：离线汇总、哈希校验、结束本地服务、保存只读封存标记，推送并回读远端。不得启动新阶段。

**必须的单元测试/真实回放断言**：原始异常可复现；同输入不同路由的观测可区分；真实调用 ID 一一对应；保留原普通终答；无挂起批次提前终止；截断/错误/预算拒绝可区分；新工具只能读本题已见文档；沙箱拒绝外部访问；恢复历史前缀逐字保真；相同配置的 FD6 基线无意外改动；R 的预注册预测先于回包；每组看相同反馈；旧资产与账本保持散列；不含答案、私有推理或凭证。测试不得直接替换成「一律通过」。

安全与计费：继续使用 FD6 的离线非特权容器、有限资源、无网络、无宿主机挂载。模型生成路由的唯一实际操作由可信控制器完成；其不能控制真实计费、删除文件、改评分、直接注入系统消息或提高预算。没有安全容器就只做可安全离线核验并报告阻塞；不直接在宿主机执行不可信模型代码。API transport 仅可信程序读取密钥，阶段并发设为硬件可承受且记录（各组同规则）。每次送达前 durable 预约，按当前官方真实费率和输入/最大输出上界核算；正常回执结算，未结仍占用授权。允许按当前协议合法重试技术错误一次、保留原错误；不把重试后最优答案替换首答。若提供方没有回执且可能已收费，不盲目重发。进度由完成实验清单决定，不再人为用墙钟或总 token 截停，但技术/权限错误和用户取消可停止。

## 10. 交付文件

公开（脱敏、可复核）：

```text
docs/FINDER_FD7_DIAGNOSIS_REPAIR_ALIGNMENT_GUIDE.md
protocol/fd7/plan.json
protocol/fd7/sources.lock.json
protocol/fd7/cases.lock.json
protocol/fd7/contracts.md
protocol/fd7/prompts/{B,D,R,environment}.txt
protocol/fd7/sample_manifest.redacted.json
protocol/fd7/asset_freeze.json
protocol/fd7/price_snapshot.json
reports/fd7/summary.md
reports/fd7/qualitative_cases.md
reports/fd7/replay_events.redacted.jsonl
reports/fd7/repair_alignment.csv
reports/fd7/diagnosis_attempts.redacted.jsonl
reports/fd7/transfer_pairs.jsonl
reports/fd7/new_task_pairs.jsonl
reports/fd7/cost_summary.json
reports/fd7/calls.redacted.jsonl
reports/fd7/engineering_checks.json
reports/fd7/next_direction.md
reports/fd7/manifest.json
assets/fd7/                 # 模型生成的通用资产及来源散列；与实测字节一致
patches/fd7/                # 模型路由/补丁与独立人工参照明确区分
scripts/fd7*.py
tests/test_fd7*.py
project_state.json          # 保留 previous_stage；FD7 完成/部分/阻塞/封存，FD8 未授权
```

完整题面、答案、文档全文、原始请求响应、推理字段、原始 ID、候选私有解释、API key、账户信息及容器临时数据全部留 `.local/fd7/`，按现有数据许可与公开规则脱敏。公开资产不得含源题人名、文档 ID、答案、真实题面、指定测试 ID 等实例线索。人工参考补丁可以在 FD7 全部冻结后公开，但明确标为人工编写；其路径在整个学习与评估过程不进入实验模型上下文。核对 `.gitignore`、暂存内容和提交历史，禁止推送密钥或大模型权重。发布文件必须可逐一 SHA256 回读。不得修改历史报告来获得一致的结果。

## 11. 最终中文报告必须回答的五个问题

1. 原本出错的控制事件究竟是什么？人工修复在相同真实输入上能否改变它？
2. B、D、R 在同样权限、同样测试与反馈下，是否都发现了问题，实际修改了什么？R 是否减少了「发现故障但修改无关组件」？
3. 模型写的补丁或工具有没有真的运行？有没有修复原先失败的行为条件？是否保留正常成功行为？
4. 冻结资产能否在其他历史题以及自然出现的独立新题上提高可见终答完成率、证据或准确率？分别有哪些不确定结果？
5. R 相比普通自主改进和旧显式诊断的额外价值是什么，成本多少，是否值得继续研究？与 HarnessFix 等已有方法的潜在区别是什么，还缺哪些证据？

报告以真实配对和几个最能区分机制的具体案例为主。无需硬找正面结果。若最后只是人工修复一个普通 bug，就将它作为共同工程基线，不强行包装成新算法。若 R 在同权对比中确实减少无效修复、跨不同任务复用成功，则可考虑把故障局部行为验证发展成通用的、证据约束的自主改进机制；仍须另行扩大题量、故障类型与 benchmark。

## 12. 一段可复制的执行指令

请完整阅读本指引并实现、实际执行 FD7。使用现有本地工程和历史原件，先离线重放三条真实提前结束响应及正常保护响应，确认实际程序故障及可修复性。再用同权限、同反馈的普通自主改进 B、FD6 显式诊断 D、诊断—修复一致性 R 对照，真实运行模型生成的改动；不要把人工参考补丁传给模型。对实际修复进行独立历史迁移和条件性的独立新题验证。严格区分真实分发、普通可见终答、证据及正确率；不允许模型看到标准答案或未来线索。不人为设置总时间及 token 上限，保留共同任务操作预算、用户费用授权、安全限制及固定实验队列。将全部代码、协议、脱敏实测、通用资产、账本与中文报告推送至 `https://github.com/ChenKaichen-SCUT/Experience-Learning`，回读核验后停止。不自动启动 FD8。
