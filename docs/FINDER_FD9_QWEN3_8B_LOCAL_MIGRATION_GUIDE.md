# FD9-Qwen：本地 Qwen3-8B 迁移与经验可学习性验证
## Qwen3-8B Local Migration & Experience Learnability under a Strong Tool Baseline

**执行指引（交给代码大模型）｜后续所有模型推理均在本机完成｜新增远程模型请求必须为 0**

基于 GitHub `main` 的 FD9 来源阶段检查点 `7978d0cb28e6b543c4e4fa1bf50aac6d0f487772`，保留 FD2–FD9 已完成结果，使用官方 Qwen3-8B 生成模型，继续完成 FD9 尚未执行的学习与独立验证工作。本文是对原 `FINDER_FD9_EXPERIENCE_LEARNABILITY_GUIDE.md` 的**本地迁移补充协议**；未改变的实验要求沿用原协议。若两个文件冲突，本文件关于本地推理、独立工作区、物理上下文及跨模型归因的规定优先。

> 用户决定不再使用远程模型。不得调用 DeepSeek、DashScope、OpenAI、Hugging Face Inference Providers、云 GPU 或任何其他收费/免费远程推理服务，连评分、反思、格式修复、预检也不得调用。允许从官方来源下载公开权重和本地软件、推送脱敏 GitHub 结果；这些不是远程模型推理。无需充值、不需要 API key，不购买软硬件。不得为达到所谓完整原 FD9 而恢复远程调用。
>
> 完成的是 **FD9 的本地迁移验证**，不是把 Qwen 的后半段冒充 DeepSeek 的原始后半段。不重跑 90 条已完成的来源轨迹。用同一 Qwen3-8B 比较新题上的 N/K/F/L-T，回答已有经验能否迁移到本地模型。原 FD9 的同模型（DeepSeek→DeepSeek）效应保留为未知。

## 0. 当前证据与本轮交付范围

### 0.1 必须保留的检查点

| 已完成项目 | 状态 |
|---|---|
| 官方学习集 30 题 × 3 | 90 条真实 DeepSeek 首答，67 对、23 错 |
| 有据混合题 | 5 道独立题、7 个合格成败配对 |
| 开放对照 compare | 7/7 已完成 |
| 正式反思 reflect | 6/7 已完成且通过当时的反思检查；未最终入册 |
| 尚未发送的反思 | `reflect-S21-r1`；原费用预留不足，不应再发送远程请求 |
| Curator、最终 L | 尚未执行/冻结 |
| 24 道验证题的四组首次执行 | 0/96；原题单已封存，不能重抽 |
| 已结算远程费用 | 1,658 笔、90,539,998 token、US$3.35603517；未结 0 |

权威材料（先本地验证，再继续）：

- [FD9 检查点报告](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/7978d0cb28e6b543c4e4fa1bf50aac6d0f487772/reports/fd9/checkpoints/source90/status.md)
- [逐题成败](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/7978d0cb28e6b543c4e4fa1bf50aac6d0f487772/reports/fd9/source_cases.md)
- [复核与原执行入口](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/7978d0cb28e6b543c4e4fa1bf50aac6d0f487772/reports/fd9/README.md)
- [原实验协议](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/7978d0cb28e6b543c4e4fa1bf50aac6d0f487772/protocol/fd9/plan.json)
- [并行框架](https://github.com/ChenKaichen-SCUT/Experience-Learning/blob/9bbf19e/reports/parallel_runtime/README.md)

### 0.2 为什么必须拆分 FD9 与 FD9-Qwen

更换演员、量化权重、生成协议与上下文能力会改变任务表现。已发生的 DeepSeek 来源轨迹与真实反思仍是合法、珍贵的学习材料，不需要重做。接下来的新实验明确为**跨模型经验迁移**：DeepSeek 的历史成败及六份反思，由 Qwen 补完最后一份反思并整理成手册，再用 Qwen 从零完成全部四组验证。四组演员和评分器完全本地运行。

| 研究项目 | 处理方式 |
|---|---|
| 原 FD9/DeepSeek | 只读保留来源检查点；原 0/96 状态不改，不伪造最后一笔远程回执 |
| FD9-Qwen（本轮主实验） | 六份已有反思 + 一份 Qwen 反思，Qwen 整理；四组本地 Qwen 验证 |
| Qwen 从自身成败中学习 | 本轮不额外重跑 90 条；如果今后需要回答该问题，另立全本地学习实验 |

**主问题仍然是历史经验是否改善独立新任务，而不是 Qwen 是否超过 DeepSeek。** 不把跨模型效果和原模型自我学习效果混为一谈。无需再增设第五组，也不另发明学习算法。

## 1. 新工作区、旧数据锁和零远程推理政策

### 1.1 实验目录

在仓库根目录运行 `python scripts/fd9_checkpoint.py verify`，核验原检查点清单、90 条轨迹、7 个配对、已完成 6 份反思、96 个未运行题位、费用与原协议哈希。核查本机私有 `.local/parallel_runs/fd9` 中的原始请求、响应、工具回包、配对、评分、来源封存、反思 JSON 及 `custodian/selected.enc.json`，不要只用公开报告中截断后的摘录代替原件。原始数据缺失则先从本机已有备份恢复；仍缺失就明确阻塞哪些任务，不编造轨迹、分数、经验。

建立以下**独立**目录（不移动、删除或覆盖旧目录）：

```text
.local/models/qwen3-8b/                  # 本地权重、下载校验和
.local/tools/llama.cpp/<pinned-build>/    # 本地推理程序和依赖
.local/parallel_runs/fd9_qwen/             # 新实验唯一私有工作区
protocol/fd9_qwen/                       # 迁移协议、模型/环境/输入锁、上下文规则
assets/fd9_qwen/                         # N/K/F 引用及实际新手册 L-T
reports/fd9_qwen/                        # 新实验脱敏报告
scripts/fd9_qwen*.py                     # 新入口和适配代码
tests/test_fd9_qwen*.py                   # 工程测试
```

新工作区可用只读路径引用或核验后复制旧来源材料。原 FD9 的 1,658 条已结算记录是历史引用，不导入为新本地请求。原 FD9 的反思 ID、评分、source seal、样本清单、F/K 以及原始文件哈希不变。新逻辑 ID 加 `qwen-` 或新 study namespace。新的缺失反思例如 `qwen-reflect-S21-r1`；不能登记成原远程 `reflect-S21-r1` 已结算。最终发布时再次验证原 FD2–FD9 已封存清单，原 FD9 checkpoint 仍应通过。

### 1.2 所有推理角色必须统一走本地后端

新建 `LocalModelTransport`/`QwenLocalBackend`，统一 `generate(role, request_id, messages, tools, response_schema, seed, ...)`，实现本地 JSON 请求、原始回执、计数、校验、异常分类和断点恢复。不得只把 actor 的 base_url 改成 localhost，遗漏 judge 或 curator。

需要排查的实际代码入口（从固定提交读取；禁止改写历史文件）：

- `scripts/fd9_actor.py`（普通决策和预算终答；其上游 `fd7_runner.Model` 也可能直接导入 `fd7_control.call`）。
- `scripts/fd9_learn.py:request/review_one/curate/freeze_assets`（来源反思、整理器）；`scripts/fd9_score.py:evidence/grade` 与其引用的官方评价函数（答案判分和字段/关系支持审阅）。
- `scripts/fd9.py:provider/engineering/collection/grades/phase`（旧 provider preflight 与账本准入）；`scripts/fd9_admission.py` 仅旧付费恢复，不进入本地入口。
- `scripts/experiment_runtime/{scheduler,payment,dispatch,search,service}.py`：复用调度、互斥、原子写盘、单实例检索、公共分发；本地账本无需余额预约、费率、远程账户查询，**不要伪造 0 美元 DeepSeek 回执或余额**。
- 检查 JSON 修复、格式探针、异常恢复、评分、盲审、LangSmith/W&B/其他遥测等所有间接网络出口。禁用外部 tracing/telemetry、自动 API fallback、远程 judge、模型路由、代理环境变量；不读取或转发 `api.txt`。本地推理 HTTP client 仅允许预先锁定的 `http://127.0.0.1:<port>`，`trust_env=False`，禁止重定向到外部地址。检索也只能访问原本地 MCP。

安装和下载阶段结束后，本地模型服务/研究执行阶段只允许必要 loopback 通信。优先用可审计的进程级网络限制、HTTP transport allowlist 及负向测试确保非本地地址不被访问；不要擅自改变整台电脑的防火墙。检查全部角色的调用记录与网络目的地。下载公共数据/程序及研究完成后的 GitHub 推送在独立阶段，不把私有题面、完整回包、推理内容或密钥上传。若本地服务不可用，停止或按本地恢复协议重试，永不回退远程模型。

## 2. 下载和部署官方 Qwen3-8B

### 2.1 先检查真实资源，不要把 180GB 存储当作 RAM

用户此前报告 i7-13700F、RTX 4060 Ti 8GB、Windows、ASUS B760M-P，带载 PCIe Gen4 ×1。180GB 的描述可能指硬盘余量，也可能指 RAM。实测当前配置而不猜测：

```powershell
Get-CimInstance Win32_ComputerSystem | Select-Object TotalPhysicalMemory
Get-CimInstance Win32_OperatingSystem | Select-Object TotalVisibleMemorySize,FreePhysicalMemory
Get-PSDrive -PSProvider FileSystem | Select-Object Name,Used,Free
nvidia-smi --query-gpu=name,memory.total,memory.used,memory.free,pcie.link.gen.current,pcie.link.width.current --format=csv
```

记录实际物理 RAM、可用 RAM、pagefile、SSD 空间、显存、驱动、CPU、GPU 以及已有 Qwen3-Embedding-8B 检索占用。仅为说明：Q4_K_M 文件约 5.03 GB（十进制），远小于 180GB 磁盘空间，但 8GB 显存是否够用取决于模型权重、KV cache、计算缓冲和另一件检索模型。不要把文件大小等同于运行内存。若硬件更换则报告实测。禁止擅自换硬件、拆机、修改 BIOS、购入云服务。

### 2.2 首选官方 GGUF + llama.cpp（Windows CUDA）

这里选 llama.cpp 而不是把完整 BF16 权重再下载一份，也不是依赖一个未固定的 Ollama tag。原因是 8GB 显存和双模型资源约束下，GGUF 可控制 CPU/GPU 分层、KV cache、上下文和并发；OpenAI 兼容接口便于适配现有执行器。

- 官方生成模型：[Qwen/Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B)，8.2B 参数，Apache-2.0，支持 thinking / non-thinking 和 agent tool use；**不是**已经下载的 `Qwen3-Embedding-8B`。
- 官方量化仓库：[Qwen/Qwen3-8B-GGUF](https://huggingface.co/Qwen/Qwen3-8B-GGUF)。只下载 `Qwen3-8B-Q4_K_M.gguf`，约 5.03 GB。官方文件页面核对的 SHA256：`d98cdcbd03e17ce47681435b5150e34c1417f50b5c0019dd560e4882c5745785`。该值对应核对时的文件，不保证未来 main 不变。
- [官方 GGUF 文件页](https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/main/Qwen3-8B-Q4_K_M.gguf)，[llama.cpp 官方发布](https://github.com/ggml-org/llama.cpp/releases)，[Qwen llama.cpp 指南](https://github.com/QwenLM/Qwen3/blob/main/docs/source/run_locally/llama.cpp.md)，[llama-server 参数和接口](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)。

先检查本机有无同一官方权重和 llama-server，匹配则复用；无则下载。用 Hugging Face 官方仓库 API 解析并记录**实际完整 commit revision**，查该 revision 文件 LFS SHA256、大小，再指定 revision 下载；可先核验已观察到的仓库 revision `f243bfcebb71bba87369ff6ebca3858ce2614f0f` 是否确有上述文件和散列。若文件不存在或 hash 不同，不盲目继续，报告并解析正确官方 revision。下载示例（在项目根目录，变量由下载脚本用真实结果赋值）：

```powershell
$rev = '<核验过的官方完整 commit SHA>'
$dir = '.local/models/qwen3-8b'
New-Item -ItemType Directory -Force $dir | Out-Null
hf download Qwen/Qwen3-8B-GGUF Qwen3-8B-Q4_K_M.gguf --revision $rev --local-dir $dir
Get-FileHash "$dir/Qwen3-8B-Q4_K_M.gguf" -Algorithm SHA256
```

如无 `hf` 命令，用独立 Python 工具环境安装官方 `huggingface_hub`，或在脚本中调用 `hf_hub_download(repo_id=..., filename=..., revision=..., local_dir=...)`；不要破坏原 FD2 的 torch/transformers 环境。也可以用固定 revision 的官方文件 URL 断点下载再核验 SHA256。不要下载整个 repo、重复缓存两份权重或其他不必要的模型文件。权重不进 Git。保留官方许可证与源信息。

从官方 llama.cpp release 选择与本机 Windows x64、NVIDIA 驱动相容、明确支持 Qwen3 Jinja 工具解析的稳定 CUDA build，连同其所需匹配 CUDA DLL。记录完整 release tag/commit、下载 URL、二进制 hash、依赖、`--version` 与 `--help`；不指定未经验证的历史 build 文件名。可以使用官方包或 WinGet，但最终必须验证实际本地可执行程序、CUDA backend 和版本。若 CUDA 版本失败，允许官方 CPU build 诊断，不能因此回退远程推理。正式量化保持 Q4_K_M；不为追求好结果选择另一个模型。

### 2.3 首次启动（示例，不是已经实测的最优参数）

先关闭本项目拥有的检索实例，验证生成模型独立启动。下面给出 llama-server 兼容版本的参考命令；先按实装 `--help` 检查每项选项和语义，有差异只做等价版本适配，并记入锁文件。使用本机绝对路径，不从服务端自动下载权重。

```powershell
$server = '<核验过的 llama-server.exe 绝对路径>'
$model = (Resolve-Path '.local/models/qwen3-8b/Qwen3-8B-Q4_K_M.gguf').Path
& $server -m $model --host 127.0.0.1 --port 18082 --alias qwen3-8b-local `
  --jinja --reasoning-format deepseek --parallel 1 --ctx-size 32768 `
  --n-gpu-layers 0 --no-context-shift `
  --temp 0.6 --top-p 0.95 --top-k 20 --min-p 0
```

这里 `--reasoning-format deepseek` 只是 llama.cpp 本地拆分思考字段的格式名称，**不连接 DeepSeek**。初次 `--n-gpu-layers 0` 是为建立可运行的 CPU 诊断配置，不是正式性能配置；根据显存、RAM 和与检索器并存试验调整。不要长期用低效 CPU 运行却不测 GPU 配置。若支持 `--offline` 则在本地权重已经就绪后启用。先核对 `/health`、`/v1/models`，再用本地 `/v1/chat/completions` 发一个普通问答，核对返回的实际模型、原始响应、结束字段、使用量和耗时。服务只绑定 loopback，不对公网开放。

测试示例：

```powershell
$req = @{model='qwen3-8b-local';messages=@(@{role='user';content='Answer exactly: 4'});stream=$false;temperature=0.6;top_p=0.95;top_k=20;min_p=0;max_tokens=2048;chat_template_kwargs=@{enable_thinking=$true}} | ConvertTo-Json -Depth 16
Invoke-RestMethod -Uri 'http://127.0.0.1:18082/v1/chat/completions' -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($req))
```

2048 仅是短预检请求的输出容量示例，不是正式实验的上限。实际 endpoint 参数需由当前 server 验证；不得让无效配置悄悄降级。正式 Qwen 推理使用同一模板、thinking 开关、采样参数与权重 hash。Qwen 官方 thinking 推荐 temperature=0.6、top_p=0.95、top_k=20、min_p=0；不要直接传 DeepSeek 专有 `reasoning_effort=low`、API max_tokens=393216 等旧字段，也不要把“本地 OpenAI 接口格式”误当成向 OpenAI 发请求。

## 3. 双模型共享硬件：先做真实性能与兼容性测试

### 3.1 保留原始检索器，不把 Qwen3-8B 用于替换 embedding

研究任务仍用原 Qwen3-Embedding-8B FP16、原查询前缀、EOS pooling、归一化、100,195 篇语料及 4096 维 CPU FAISS、top-5 与首 512 token；读取原文使用 FD8 人工分页 `read_document`，每页 4096 原分词器 token（page 从 0 起）。原生检索 `batch=1`，不重建/量化 embedding、不换 index、窗口、分数格式或排序。模型权重均冻结。

先核验原有资源（FD8/FD9 sources.lock、原五个校准查询和两页阅读回包）。选择实际能保持完整检索回包等价的部署。旧测量 PCIe ×1、单次检索约 7.47 秒仅作背景，不是新配置保证。若改变检索器设备放置，必须在旧查询和边界查询上校验 ID、排序、窗口、分数、序列化全文哈希；有差异就不纳入正式配置。不得借机用新检索器或将新旧结果混算。

### 3.2 分别测试以下资源方案

| 方案 | 检索 | 生成 | 决策 |
|---|---|---|---|
| A：保守参考 | 原来的单实例分层卸载 | CPU/适量 GPU offload | 最优先保证旧检索回包一致 |
| B：共享 GPU | 原等价检索分层 | GPU 层数随剩余显存实测 | 观察峰值显存、交换和是否 OOM |
| C：检索尽量在 CPU | 只在输出严格等价时采用 | 给生成更多显存 | 比较真实总耗时，不能因速度放宽检索一致性 |

不启动两个完整检索模型或两个完整生成权重副本。不要把 Q4_K_M 约 5GB 当作可全 GPU、长上下文、四路并发同时运行的保证；KV cache 还会随层数/上下文增长。由模型实际 metadata 和启动日志核算 KV/weight/work buffers。允许锁定经验证的 KV 精度（先 F16；必要时测试 Q8_0 KV、适当 flash attention/CPU KV placement，具体参数由 build 支持决定），但这些是迁移设置，正式四组完全相同。若 180GB 只是硬盘，物理 RAM 不足，可能需要减少 GPU/CPU 共驻内存、调整卸载或以较短上下文运行；不得将频繁磁盘换页当成成功的高性能部署。不得擅自下载不同权重替代 Qwen3-8B。

初始本地 `inference_slots=1`、`retriever_slots=1`，可有最多 2–4 个独立任务处于调度中，等待模型/检索。共享 GPU 时用互斥资源闸门，除非实测 GPU 同时活动安全且更快。检索执行结束后释放执行权，其他分支可以推进。评分、反思、actor 同样占本地模型名额。用短/长真实但**非验证题**的固定测试请求比较 1/2 个任务流水线（若资源足够再试 2 模型 slots），记录生成 tokens/s、prefill、墙钟、RAM/VRAM 峰值、检索时延、队列、上下文实际每 slot 容量及正确分发。多 slot 可能将总 context 分摊到每 slot，不能假设每条都有全部标称容量。正式默认 1 slot；仅在真实测试支持时统一变更并冻结。不是延用旧远程 API 并发 4 就能加速本地模型。

用上述结果选择固定量化、GPU 层数、上下文、KV 类型、线程、batch/ubatch、slot 和流水线方案。不可按题、按组、按正确率选硬件配置。若不可行，报告实际失败/OOM 和阻塞原因，不承诺一轮在特定时间内完成。

## 4. 必须解决上下文容量差异（本地迁移的关键）

Qwen3-8B 原生支持 32,768 token，上限可借助 YaRN 扩展至 131,072，后者并非当前机器必能承载。原 FD9 的 DeepSeek 正式反思平均输入约 232,810 个 DeepSeek tokenizer token（不同分词器不可直接等量换算），两条完整轨迹常超出本地模型上下文。原 393216 输出上限也不适用于本地。

### 4.1 在预检阶段冻结统一可行上下文

先 32,768；若实际资源允许且确有长任务需求，使用官方 YaRN 配置测试 65,536（factor 2）或 131,072（factor 4），参数示例 `--ctx-size 65536 --rope-scaling yarn --rope-scale 2 --yarn-orig-ctx 32768`；必须实测并锁定，不能把扩展宣称成原生能力。用 Qwen 官方模板/分词器或服务端实际 prompt tokenize 接口统计输入（含 system、tool schemas、模板特殊符号、普通历史及工具回包），不是用字符/4 或 DeepSeek token 估计。报告 server 实际上下文和每 slot 可用量、输入 token、实际生成 token、prefill 速度、缓存命中（如可测）。保留物理容量足够的方案，不随样本结果扩张/缩短。

**不设置整个研究总时间和总 token 硬上限。** 正式每个请求的输出容量由本地实际上下文余量和模型/运行器合法上限决定，给当前角色留够生成空间；不沿用原 API 的 `max_tokens=393216`，也不为提速统一强行压成 1k/2k。Qwen 官方建议多数复杂任务可用 32,768 输出；硬件实际窗口可能小于这种理想配置。记录真实 `max_tokens` 和停止原因。关闭自动 context shift/静默 truncation。对于 `length`、未闭合 tool call、没有普通终答，按未知/技术失败记录，不从思考字段抽出答案。

### 4.2 正式演员的共同历史规则（迁移中的新约束）

原始完整事件日志永久保留，先按 Qwen 官方多轮模板只保留历史普通输出和真实工具调用/结果，不把上一轮私有思考当普通历史回灌。对所有 N/K/F/L-T 使用同一套预先冻结的物理上下文策略：

1. 优先保留完整普通可见历史，系统提示/手册、题面、工具 schema、合法已见 docid 集合不可删改。用实际 token 计算剩余空间。确保下一次能生成合法决策或预算终答，最低安全余量在预检时锁定（可从 2048 token 起测试，这只是最小剩余空间，不是输出上限）。
2. 如果预检显示绝大多数真实长任务不能完整保留，不要硬跑 96 条直到溢出。允许一个**共同的确定性历史投影**作为本地运行配置：完整保留最近工具批次；只在达到实际容量时从最旧的已完成批次开始缩减其回包，把正文替换为明确标记的真实工具名、原参数、原 docid/排名/页码（原有信息）和短的逐字文本前缀。不得编造总结或关键词提示、挑出正确文档、删掉系统/题目、改变已见集合或偷偷增加读页权限。保留 assistant tool_call 与每个 tool_call_id 成对关系、批次顺序。记录每次压缩的原始/实际可见 bytes/hash、移除范围、token 数、首次发生位置。必要时按事前顺序处理旧的普通过程文本；不得把不存在的内容当作原回包。若实现无法可靠保持工具协议，使用完整历史并报告容量限制，而不是静默剪裁。
3. 该策略、阈值、每批缩减格式和停止路径必须在任何新验证作答前用旧题/合成协议输入校验，写入 `context_policy.json`。所有组用同一策略，不为某组保留额外上下文；因为手册长度不同，各组被投影的历史量仍可能不同，需逐组记录，属于迁移条件的真实影响。若一旦投影仍无法提供安全输出空间，或收到不可恢复的实际上下文错误，尝试原协议的统一无工具终答一次（仅使用可合法装入的真实观察）；否则标 `unknown/context_limit`。容量引起的终答与正常预算终答分列，不当作真实策略失败。

不能把被省略的文本算作演员在某一步仍实际可见的证据。证据审阅同时记录“曾经接收”和“作出终答时仍在上下文”，若历史信息在后来投影消失要明确报告。原始日志与发送给 Qwen 的投影分别保存。此改变只是为了本地物理可运行，不宣传为新经验算法或原 FD9 的严格复刻。若预检可保持全历史，优先不投影。

### 4.3 历史反思与证据评审的长输入处理

对未完成的 S21 配对，先尝试 `fd9_learn.bundle(pair)` 原有内容（严格普通可见事件、成功/失败真实工具回包、来源分数、原 compare JSON、训练题参考）是否在本地上下文可装入。原请求不发送给 DeepSeek。超长时使用下面固定、可追踪的证据包，而不是只从研究者已知正确的材料摘一句，让模型根据答案反向编故事：

- 对两条真实轨迹按决策顺序构造逐批事件表；保留查询、读页 docid/page、原名次、调用号、已见文档来源、可见普通输出、终答和原评分。重复的完全相同正文用本配对内哈希引用去重，保留每次出现的位置。对原文本使用真实 Qwen token 计数，不作语义裁剪。
- 若仍超限，按时间顺序整批切块（每块含题面、侧别、事件范围和完整原文；单块长度给输出留空间）。同一配对的全部块都处理，不只选最成功的末尾。局部 Qwen 审阅返回“本块出现的事实、可核验引文/事件、尚缺证据、不确定项”，严禁生成训练题专用手册。宿主逐字核对引文、丢弃无来源断言；最后由 Qwen 接收全事件索引、各块校验后的短记录、原 compare（只作候选观察）、真实成败反馈，形成最多一条最终反思。如果全事件覆盖/准确引用不可能，记 `unknown/no_insight`，允许无新条目。
- 记录原请求未送达的事实、原完整输入 hash、Qwen 实际输入 hash、去重表、块覆盖率、每块引用及丢弃记录。该本地化证据包是协议改变，不冒称使用了原 DeepSeek 全量输入。
- 评分也按真实可见观察构造输入：完整能装入则用原 `support.txt`；否则分块独立查找字段与辨别关系的证据，再将校验后的逐字引文及来源范围交给本地 Qwen 汇总。每个支持声明必须对应本臂曾收到的原文。绝不能把其他臂或完整未读正文交给判分模型作为演员已见信息。评审仅允许看自己的评分输入与参考，输出不回灌演员/学习器。

## 5. 本地接口适配与验收（先于正式实验）

### 5.1 真实模型调用规范

适配 `llama-server /v1/chat/completions`（实际版本支持的 Jinja template 和 tool parsing）；不要只用手写正则从 `<think>` 中猜测 tool calls 或答案。严格区分普通 `message.content`、原生解析出的 `tool_calls`、独立私有思考字段和 `finish_reason`。模型历史按官方 Qwen Jinja 规则构造，禁止在普通 content 重复拼入隐藏字段。Qwen3 支持 function calling，但必须实测本实现、量化和服务模板是否正确工作。

保持 FD7 人工公共分发修复：正式待执行且合法的工具批次先分发，恰好一次匹配回包；正常可见终答且无待调用时自然结束。若本地 server 的结束字段与正式工具数组不一致，按照预先锁定的本地协议规则处理：仅对真实、可验证、完整的解析结果分发，保留原始结束字段和规范化原因；不能人工捏造函数名、参数、调用、结果或答案。非法/重复 ID、未闭合 JSON、超预算、错误工具单列。无工具预算终答不允许继续调用工具。保留批次开始时的已见权限，禁止读取尚未被本臂搜到的文档。所有原 50 次工具操作、50 次常规决策、1 次无工具预算终答的公平预算维持。

每次请求记录 study/role/qid alias/arm/turn、逻辑 ID、模型/模板/配置哈希、实际发送 bytes/hash、原始响应/hash、输入输出实际使用量、结束状态、耗时和 token/s（可测时）、本地资源/上下文投影。设独立本地 SQLite 账本，字段 `backend=local_llama_cpp`, `remote_requests=0`, `remote_api_cost=0`，本地电费不测则为 null。使用 API 兼容 JSON 格式不等于远程付费请求。保留原始生成回包用于恢复，不发布私有思考文本。

### 5.2 强制工程预检

依次完成下列验收，预检只使用公开合成小任务、原已使用旧题及旧回执，**不看本轮 24 道验证题或答案**。

- 原 FD9 checkpoint 核验、原 K/F hash、原题单及 split fingerprint 核验；源私有资产完整且可读。
- 官方 GGUF 与 llama.cpp hash、身份、实际上下文、CUDA/CPU backend、模型本地端口确认；全部角色试用同一模型。
- 普通答复；本地英文 JSON 输出；原生 search 单调用；真实 search→匹配回包→下一轮；真实已见 docid→read_document(page=0/1)→终答。模型自己产生工具调用，不能由程序直接代写答案冒充模型成功。多工具批次按 ID 核对；若模型只能逐个调用，可统一使用每轮合法单调用，公开标注协议适配（不硬造多调用）；未见 docid 必须拒绝。
- FD7 三条提前结束故障、10 条正常回执、11 条合成保护事件离线回归；原模型回复仅用于公共分发逻辑回归，不能送给本地演员充当新生成结果。
- JSON 结构校验（原 reflect/curate/support schema），非空可见终答格式，截断/无普通答案、错误 ID、工具异常、容量不足的行为。可使用 llama.cpp JSON schema/response_format 约束，若启用需核实版本支持并锁定；角色间允许不同输出 schema，但演员四组相同。
- 旧检索原五个校准查询、分页原两个回包逐字核对；双模型同时加载的 RAM/VRAM、上下文、吞吐、安全测试；长输入分块和历史投影（若启用）无串组、无丢 ID。
- 费用隔离：主动尝试非 loopback 测试地址（在发网络之前由策略拒绝），远程 provider 调用入口应在测试中抛错；不得真的探测远程推理服务。故障无远程 fallback。
- 中断恢复：在模型回包落盘前后、工具回包落盘后模拟中断；已完成请求不会重复计算/覆盖；局部模型尚未落盘的中断可按预先规定的同 ID 未完成重算或未知，保留失败记录，不挑最好的结果。一个研究协调器独占 workspace；同一逻辑请求不同输入 hash 必须拒绝。

预检能通过，则开始后续任务。若 Qwen 无法可靠调用工具、输出 JSON 或共驻运行，先做限定的工程排查并记录，不以改提示词教它已知答案或更换模型解决。完成不了时报告阻塞并保留未运行题位。不能把接口失败当作经验学习的负结果。

## 6. 继续 FD9 的学习工作（不重跑来源题）

### 6.1 复用真实七对和六份正式反思

- 复用原 `source_seal`、`.local/parallel_runs/fd9/learning/pairs.json`、全部 7 个 `compare-*.json`、6 个 `reflect-*.json`、对应已验证原始回执与评分。不要只根据公开摘要手写经验。用原 `check_quotes`、`instance_risk`、反思准入规则复核（不因为后验研究员喜好改变既定纳入规则）。已有六份反思保留其原始字节、真实出处、被原检查接受的状态、是否需要 curator 合并/拒绝；不得称它们已经部署。
- 只用本地 Qwen 完成第七份 `qwen-reflect-S21-r1`。沿用 `protocol/fd9/prompts/reflect.txt`，实际七对中它的原成功参考为 S21-r3，错误 r1；使用原 `compare-S21-r1` 与真实事件。不得把前面报告里已总结的研究结论当作额外提示。按第 4.3 节处理长度。Qwen 可以返回 `ok/no_insight/unknown`；若格式错误，只按预先定义的最多一次本地结构纠正流程（原请求/输出保留）或记录失败，禁止反复生成挑一条好经验。训练题参考允许反思者看，演员和后续验证学习者不看验证答案。
- 检查最终反思的原始 JSON schema、所引双方真实事件/短原文、适用条件、动作、例外、反证、是否有训练题专属内容。用已发生动作支持 `observed_only`，没有新工具检查就不写 `executed_check`。不得额外生成候选工具或修改程序来提高某一组成绩。
- 六份 DeepSeek 反思不重新向任何远程模型验证；Qwen 产生的最终反思有独立 local lineage。若缺失原六份 JSON，先报告，按可获得的真实反思和本地补做方案作为偏离协议独立记录，不根据摘要伪造原资产。不得用未知题目的金标准或报告作为替代。

本轮学习器的训练来源全部是已完成的 DeepSeek 来源，开放对照也为历史 DeepSeek；只是把尚未做完的步骤换成本地 Qwen。这正是跨模型迁移的含义。没有独立 Qwen 来源集学习，不能声称模型已经从自己历史失败中自我改进。

### 6.2 本地 Curator 生成 L-T

复用原 `fd9_learn.py:curate` 的调用逻辑和上游 `StagedPlaybook`、`_Ledger/_Conserv`，原 `protocol/fd9/prompts/curate.txt` 和 `learning_rules.md`。从 K 空条目骨架开始，不给 F 的 16 条经验或已知验证题。按原来源题/失败 ID 顺序，每 5 份合格反思为一批；保留每批原编辑顺序、实际 Qwen 请求和返回、拒绝原因和版本。现有协议约束：每批 ADD≤5、MODIFY≤5、DELETE≤5、合计≤12，每阶段≤16，软字符 32,000、硬比例 1.2。不要人为写入补足条数，不因第一批效果看似不好而重新采样。

所有编辑来自真实本地 Qwen curator，引用来源反思 ID，保留条件和例外。宿主仅按原规则拒绝不合格编辑，不代写、不事后按验证题选择或删除规则。没有合法条目时允许 L-T=K，并仍按原定四组比较，说明该组是 K 的独立重复，不是经验学习成功。

冻结 `L-T.md`、K、F、N（无手册）及其实际 `render_system_prompt` hash、实际 Qwen token 长度、每条来源与出处；输出 `asset_freeze.json`。写明 `source_actor=DeepSeek历史`, `source_compare=DeepSeek历史`, `reflection_authorship=6 historical DeepSeek + <=1 local Qwen eligible`, `curator=local Qwen3-8B-Q4_K_M`。原 FD9 `asset_freeze.json` 不创建，旧检查点继续表示未完成。冻结新资产后才由独立 custodian 释放验证题给新演员。

## 7. 完成原来选定的 24 道独立新题验证

### 7.1 四组统一使用本地 Qwen，只有手册内容不同

| 新组名 | 初始经验内容 | 备注 |
|---|---|---|
| N | `render_system_prompt(None)` | 无经验与固定骨架 |
| K | 原 FD9 K 固定 FIND/VERIFY/DECIDE 骨架 | 主基线 |
| F | 作者原始完整手册 37,951 字节、16 条经验 | 旧作者经验迁移到 Qwen |
| L-T | 同一 K 骨架 + 本轮完成的来源经验手册 | 主实验；旧 DeepSeek 轨迹与 Qwen 整理产物 |

四组从零开始，使用同一冻结 Qwen3-8B 权重、量化、推理 build、系统模板、thinking/采样、统一上下文配置、原 BCP user prompt、search、分页器、公共分发与 50 操作/50 决策/1 预算终答。除原手册内容外不加组别专属说明、更多算力、额外工具或正确候选。新题四组保持原 `protocol/fd9/sample_manifest.redacted.json` 的 24 道固定题位及组顺序；L 对应的新迁移组名 L-T。不得重抽、按表现挑题、从正式 test630 凑数、增加验证题进学习集、针对错误修正已冻结手册。可行时按原组序跨题流水线，单本地模型资源调度独立于臂别。记录实际随机 seed（可用时事前锁定不同逻辑请求的 seed；不假称不同软硬件完全确定）。

所有 **96 条本地首答** 是计划目标，不因原先使用 DeepSeek 或预检某题困难就删掉部分组。可逐题/小批原子落盘并断点恢复，但不依据中间得分提前结束、改变抽样或提示词。先封存首次答案，再独立评分和跨组比较。真正物理、数据、安全等阻塞需如实保留全部题位状态；不承诺在某个墙钟时间内完成，也不无穷重试。保持所有已完成结果，实验继续位置明确。

### 7.2 全本地评分

复用原 `score_rules.md` 及归一化精确匹配代码：能确定性归一化判定的正确答案无需模型；其余语义等价、歧义答案交给同一 Qwen 本地评分角色。答案裁判看题面、参考、该臂普通终答，不看组名、手册和其他臂；证据审阅独立看题面、参考、该臂实际已接收观察（不先看演员最终答案），必要时按第 4.3 节分块，最后逐字校验引文到工具回包原文及授权来源。原判分标签一致：正确/错/未知，字段有据、关系完整分别统计。正式终答只认普通可见内容；绝不从 `<think>`/reasoning_content 取正确答案。对歧义、币种、数值、格式、原文无法确认的情况记 `uncertain`，保留原因，不为了提高正确率改 gold。

本地小模型评分可能与 DeepSeek 裁判不同；在正式评测前用固定旧学习集的已评分样本（建议 8 个，含有据正确、无据正确、明确错误、歧义/有据错误）检查本地评分与旧标签一致度，**旧评分是对照不是绝对真值**。只检验评分路径和报告分歧，不用新题答案调 judge prompt。可由隔离研究员/用户人工核对真正有歧义的少量公开合规结果，但不是要求用户逐条人工评分；在预注册中写清判分冲突的处理与不确定标签，不能只复查有利于 L-T 的样本。全程禁止调用远程裁判。原 90 条历史评分不重新改写为本地评分。

## 8. 分析：只根据实际证据评价跨任务经验

主要比较 L-T−K；同时 L-T−F、F−K、K−N、L-T−N。正确率、字段支持、辨别关系分别比较；按独立题统计 wrong→right/right→wrong/both correct/both wrong/unknown，给分母、保守配对区间（沿用 FD9 的 bootstrap seed/draws 和其他预登记统计；小样本不夸大）。不能将同题四组当作四道独立题。报告全部 24 个题位，不排除技术未知后只给最有利的可评分率；提供 unknown 上下界。

重点精读所有 L-T/K 成败不一致和 L-T/F 成败不一致，按原规则对共同成功/失败取固定样本。追踪：首次召回关键文档、首次关键字段出现、读页选择、后续动作、是否被上下文投影丢掉。区分：手册条目可能适用、观察到对应行为改变、实际取得字段、正确答案；没有同前缀干预不声称已证明某条经验的独立因果贡献。S10 的阅读动作与 S14/S15/S18/S21 的搜索路径只作为来源事实；不要强行把新题归到这些预设类别。

必须报告所有上下文容量和投影效应：每组发生数、首次发生步骤、被丢观察、正常/预算/上下文终答、缺少普通终答、JSON/工具错误、恢复情况。模型能力下降、截断或评分能力有限时，不把负结果归因于经验机制本身。F 与 L-T 来源数据量不同，不能比较生成算法优劣。L-T−K 是相同本地环境下已有来源经验**包**的增量价值，不等于证明轨迹学习比等量手写指导强。

若 L-T 出现至少两道独立有据的救回，且行为与冻结条目有可核对对应，作为继续研究的探索信号，不自动开发新算法。若无收益或有害、样本严重受容量影响、手册为空，或基线都饱和，均如实说明。不要追加 FD10 或新的数据集试验。若用户以后想研究 Qwen 自己的经验学习，再另立来源全为本地 Qwen 的新研究（不能借本轮已曝光验证题充作未见题）。

## 9. 实际运行、恢复、性能与交付

### 9.1 建议实现入口

以下为**需要由代码大模型实际实现并测试的新 CLI**，不是目前仓库已存在的命令。可按现有代码调整文件名，但在 README 写出真实可运行的顺序，不能把示例当完成证明。

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONPATH = 'scripts;.local/fd2/extras'
$env:PYTHONUTF8 = '1'
python scripts/fd9_checkpoint.py verify
& $py scripts/fd9_qwen.py inspect-hardware
& $py scripts/fd9_qwen.py install-local
& $py scripts/fd9_qwen.py import-source90
& $py scripts/fd9_qwen.py preflight
& $py scripts/fd9_qwen.py freeze-plan
& $py scripts/fd9_qwen.py reflect-remaining
& $py scripts/fd9_qwen.py curate
& $py scripts/fd9_qwen.py freeze-assets
& $py scripts/fd9_qwen.py evaluate
& $py scripts/fd9_qwen.py grade-new
& $py scripts/fd9_qwen.py analyze
& $py scripts/fd9_qwen.py report
& $py -m unittest discover -s tests -p 'test_fd9_qwen*.py' -v
& $py scripts/fd9_qwen.py verify
& $py scripts/fd9_qwen.py seal
```

`install-local` 仅权重/本地程序下载，检查空间、hash、版本、许可；`preflight` 进行本地模型/检索实际测试并可固定配置。服务由新协调器启动/复用，确认身份和资源，不杀用户其他程序。完成配置与样本/协议冻结后才调用正式反思。旧验证题面从原 custodian 原样释放（只由独立数据管理层读取；已冻结的选择与 gold release 时序保持）。`evaluate` 消费独立 96 题位，`grade-new` 检查完整首答封存，禁止泄露参考。可把阶段进一步按确定队列拆分用于断点恢复，但不根据成绩改实验。新增研究执行不可触发 `fd9_admission.py`、`fd7_control.account()` 或旧远程 `provider()`。

### 9.2 性能和成本

旧 1,658 笔/US$3.35603517 单列为已发生历史成本；本次新增远程请求必须为 0，新增远程 API 成本 0。下载、运行和本地电费不是 API 成本；不声称整台电脑计算零成本。记录实际加载时长、下载大小、模型权重常驻和峰值 RAM/VRAM、prefill 与 decode tokens/s（分角色）、每题工具操作/真实上下文 token、生成 token、检索时延/等待、两类 GPU 工作时间与重叠、wall time、恢复重算等。此前本地检索慢，新的生成也可能慢，不能把远程并发模拟的 1.5x 当本地速度。无需人为总时间/token 上限；通过已锁定的小规模工程预检确保机器稳定，长任务可持久化续跑。若资源确实无法支撑，明确未启动/中断/已完成状态；不自动购买计算资源。

### 9.3 发布清单（最低交付）

| 文件 | 必须包含的内容 |
|---|---|
| `protocol/fd9_qwen/plan.json` | 原 FD9 checkpoint/hash、迁移决定、旧题单映射、主比较、资源限制、实际偏离 |
| `protocol/fd9_qwen/model.lock.json` | 官方 model repo/revision/GGUF hash、量化、许可证、llama.cpp build/二进制 hash、模板、生成/上下文/KV/并发配置 |
| `protocol/fd9_qwen/context_policy.json` | 真实 tokenizer、每 slot 容量、历史投影/分块/终答规则和实际开关 |
| `protocol/fd9_qwen/source_import.lock.json` | 90 条来源引用、7 compare、6 reflect、旧评分、原费用只读证明 |
| `assets/fd9_qwen/L-T.md` 与 `asset_freeze.json` | 实际本地 curator 手册，来源反思作者标记和版本；仅通用条目 |
| `reports/fd9_qwen/summary.md` | 中文主报告，原实验与本地迁移分开，逐题正确率与实际证据 |
| `reports/fd9_qwen/hardware_preflight.json`, `runtime_metrics.json` | 实际部署与并存测试、吞吐、内存、上下文和并行配置 |
| `reports/fd9_qwen/learning_receipts.redacted.jsonl` | 已有六份反思引用、本地第七份、curator 编辑、原始输入输出散列 |
| `reports/fd9_qwen/new_task_results.jsonl`, `comparison_summary.json`, `validation_slots.jsonl` | 全部 96 个计划槽位，首答、未知、评分、配对差、证据与上下文限制 |
| `reports/fd9_qwen/qualitative_cases.md` | 成败差异、实际条目/动作/证据、反例与不确定性 |
| `reports/fd9_qwen/calls.redacted.jsonl`, `cost_summary.json` | 本地真实请求与回执、token、时间；旧账单引用；新增远程请求/费用均 0 |
| `reports/fd9_qwen/engineering_checks.json`, `manifest.json`, `README.md` | 复核命令、代码/资产/数据隔离、原封存完整性、本地无远程 fallback、复现与继续位置 |

生成模型权重、可执行文件、全语料、索引、原题答案、完整工具回包、密钥、私有推理字段、账号余额禁止提交 Git。保留在 `.local`；检查 gitignore、发布内容扫描和 hash。新代码、通用经验和脱敏报告上传 `https://github.com/ChenKaichen-SCUT/Experience-Learning` 的 `main`（先核对现有变动，不覆盖用户修改），远端回读核验发布文件。若授权或网络阻碍推送，保留本地验证结果并说明。关闭本次拥有的检索及本地模型服务，保留权重用于以后复用；不删除已安装资源。原 FD9 的阶段快照不更新成“DeepSeek 完成”。

## 10. 最终必须用中文回答的六个问题

1. Qwen3-8B 是否在用户实际机器上稳定运行？用了什么量化、上下文、CPU/GPU 放置、速度，能否与原 Qwen8B 检索共存？
2. 后续 actor、反思、整理、裁判、证据审阅是否全部本地执行？新增远程模型调用是否为 0？有什么未验证或受限的角色？
3. 已有六份反思保留了哪些？最后一份本地反思实际提出什么？L-T 最终保留多少条，分别来自哪份真实反思？
4. 在原 24 道独立新题上，N/K/F/L-T 各实际完成多少，正确/错误/未知多少，有据救回与退化分别是什么？有无上下文或裁判因素？
5. 历史成败学习得到的经验是否能**迁移到本地 Qwen**？L-T 比 K/F 是否更好，具体哪条真实行动及证据支持这种解释？不能从结果声称 DeepSeek 自学习已完成验证。
6. 后续研究能否以本地模型为主？保留现有真实成本、时间与能力边界。若不可行，给出准确的阻塞和恢复位置，而不是要求充值或暗中调用远程模型。

**本轮不启动 FD10，不另外重跑来源 90 条，不引入新算法。优先真实完成本地部署、现有经验整理和原定独立验证。尊重用户经费约束，允许正面、负面或未知结果。**
