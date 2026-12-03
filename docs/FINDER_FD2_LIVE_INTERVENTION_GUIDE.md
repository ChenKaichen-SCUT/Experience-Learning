# FD2 执行指引：真实检索、最小代码改动与成功/失败任务对照

> 项目：FINDER Failure Analysis / Experience-Learning  
> 目标仓库：https://github.com/ChenKaichen-SCUT/Experience-Learning  
> 基础结果：FD1，提交 `714b3cc`  
> 本轮性质：探索性的实际干预实验，不是完整论文复现，也不是自动经验学习实验。

## 0. 给执行本指引的代码大模型

请直接实施本轮实验。用户会在项目目录提供 `api.txt`，其中是 DeepSeek API key。只在本地读取该文件，将密钥传给 DeepSeek 官方 API（或用户明确配置的可信兼容端点），不要在命令行、报告、终端输出、模型上下文或 Git 中显示密钥。不要要求用户额外提供 OpenAI 或其他付费模型的 key。

本轮要回答的问题非常具体：FINDER 已经从搜索结果中获得了可能有用的人名、作品或其他线索时，为什么有时可以继续找到缺失的事实，有时却又回到宽泛搜索？在真实检索环境中，原动作与替代动作究竟能不能带来不同的信息？根据真实结果做一次小修改，比较从头完成任务的原版和修改版是否有差别。

**务必取得实际的检索结果，条件允许时完成真实任务的原版/修改版配对。** 不能只让模型预测搜索词，不能只报告类别、提示词或推测的原因，也不能把局部检索改善等同于完整任务改善。

先执行以下流程，不必每一个内部步骤都等待批准。阶段结束后上传材料并停止；不要自动进入大规模实验、自动经验学习或下一轮算法开发。

1. 恢复 FD1 的真实决策状态和原始查询，下载/部署原版 FINDER 及真实检索服务。
2. 执行 FD1 已产生的四条查询，比较实际回包及新增事实。
3. 冻结一个很小的候选修改；不要根据每一道题的结果不断改提示。
4. 在预先确定的少量开发题上，从头执行原版与修改版，保留完整结果和真实过程。
5. 结合成功和失败案例，解释哪种具体操作有帮助、在什么条件下有帮助，提交可核验报告。

若实际检索不支持所提假设，允许得到负结果；如果出现完全不同的瓶颈，应如实记录，不要为了一定要实现候选改动而硬说假设正确。流程中所有“候选机制”均是待检验的，不是预设结论。

## 1. 范围、预算及完成原则

| 项目 | 默认安排 |
|---|---|
| 旧仓库 | 当前 `main` 上保留 FD0、FD1，基于 `714b3cc` 或其后继提交继续；不重写历史 |
| 真实检索器 | Qwen3-Embedding-8B + 官方固定语料、FAISS 索引 |
| 执行器 | DeepSeek `deepseek-flash`，thinking enabled，`reasoning_effort=low`（与 FD1 一致），核实服务回执 |
| 经验 | 作者公开的 DeepSeek FINDER 完整手册，原版与修改版均冻结，不更新 |
| 局部检索 | 默认 A、B 各两条已生成查询，共 4 次；仅必要时追加至多 4 次预先固定的实际检索 |
| 完整任务 | 默认 3 道开发题 × 2 臂 = 6 条从题目开始到终答的轨迹；资源允许时可在任何正式结果出现前固定第 4 题，最多 8 条 |
| 每臂每题预算 | 默认至多 20 次 search、20 个主体决策轮，另保留至多一次无工具终答；统一缩短的探索性预算，不是原论文的 50/50 |
| 收费请求总数 | 最多 160 次 HTTP 尝试，含预检、主体、评分、重试及必要的重新生成查询 |
| 新增 API 费用 | **US$0.50 硬上限**，包含所有收费环节及未结请求预约 |
| 检索调用总数 | 最多 180 次实际检索尝试（含校准、局部检索、主体；预算或时间可能先触发） |
| 并发 | 模型 HTTP 全局 ≤2；本地检索默认串行，单个持久服务 |
| 时间 | 环境准备最多 30 分钟；检索就绪后的实验与报告最多 45 分钟；总墙钟上限 75 分钟，保留最后至少 5 分钟整理/封存。用户另有更严格要求时以其为准 |
| 测试集 | 630 道官方最终评估题不用于本轮修改或执行；只使用验证集 val100 |

这些是保护上限而非预计消耗。之所以设置独立的准备时间，是因为本地 8B 权重、索引和语料可能很大，不应让模型实验的 45 分钟被下载全部占完；也不应隐瞒总耗时。测量机器和下载速度后如实判断。默认不要切换到小检索器、开放网络搜索或新增阅读工具：这些都会改变研究问题。不可因下载/硬件原因而把模拟搜索伪装成真实搜索。

资源准备时间不足时，保留已验证的下载部分、代码、日志与准确的阻塞原因，提交报告并停止；不自动追加时间。不要在检索器尚未通过实际查询时启动大量付费模型调用。

从已完成的真实案例开始优先取得信息。若局部检索已经完成而剩余预算只够一组完整配对，至少完成这一组（两臂都跑），保留全部计划分母和未开始项目。不要为补齐表格无限重跑、挑选成功结果或超限。若未取得任何成对完整终答，明确写出“完整任务比较未完成”。

## 2. 准备项目与锁定数据

### 2.1 目录和版本

复用现有 FD0/FD1 的项目目录。先检查 `git status`、`git remote -v` 和 `git rev-parse HEAD`；不要覆盖用户未提交的修改。若本地没有仓库，从用户指定仓库克隆。避免把 GitHub token 放入 URL；使用已经配置好的 Git 凭证。

建议新增：

```text
project/
  api.txt                         # 已有，永不提交
  docs/FINDER_FD2_LIVE_INTERVENTION_GUIDE.md
  .local/fd1/                    # FD1 原始私有查询、状态、回执
  .local/fd2/
    data/                         # 题库、语料、模型、索引或其路径
    prefixes/                     # 原始前缀及哈希
    queries/                      # 冻结的实际查询
    retrievals/                  # 原始检索结果、工具调用账本
    runs/                         # 主体逐轮消息、工具回包、终答
    scoring/                      # 私有参考答案与裁判输出
    http_attempts.jsonl           # 逐请求费用预约与结算
  vendor/finder/                  # 固定上游源码（忽略整个目录）
  patches/fd2_environment.patch   # 共同环境适配
  patches/fd2_checkpoint.patch    # 唯一研究性改动
  scripts/fd2_*.py                # 下载、运行、审计与导出
  protocol/fd2/                   # 不含受保护明文的冻结协议
  reports/fd2/                    # 可公开的统计、脱敏案例、报告
```

`.gitignore` 最少排除 `api.txt`、`.env*`、`.local/`、`vendor/`、权重、索引、原始轨迹、解密数据、运行目录和环境目录；公有产物用显式白名单添加。上游代码以 patch 与版本锁公开，遵守 CC BY 4.0 及依赖许可证，不能删除原署名。数据集提供的明文保护规则与代码许可证是两回事。

先检查 FD1 的 `project_state.json`、`protocol/fd1/sources.lock.json`、`protocol/fd1/probe_plan.json`、`reports/fd1/local_probes.redacted.jsonl`、`reports/fd1/qualitative_cases.md` 和 `reports/fd1/research_candidates.md`。这些是实际依据，不必重跑 FD0/FD1 全量分析。

### 2.2 官方来源

| 资源 | 固定版本或下载入口 |
|---|---|
| FINDER 源码 | https://github.com/larryinx/finder ，commit `5ec44da85fc3a98463c8326cd0fd6e82a150b77f` |
| FINDER 论文 | https://arxiv.org/html/2611.35455v1 |
| 经验与分类发布包 | https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts ，revision `a59109512ba3b4fae8673efed9dd8159c4c1ee77` |
| DeepSeek 手册 | 上述 revision 的 `experience/deepseek/finder.md`，37,951 bytes，SHA256 `9a807b3d9f3a0e52d40c28d3f55b7532692df6603e0d2654e0acced848215bc5` |
| BrowseComp-Plus 题库 | https://huggingface.co/datasets/Tevatron/browsecomp-plus ，revision `144cff8e35b5eaef7e526346aa60774a9deb941f` |
| 语料 | https://huggingface.co/datasets/Tevatron/browsecomp-plus-corpus |
| 索引 | https://huggingface.co/datasets/Tevatron/browsecomp-plus-indexes ，只下载 `qwen3-embedding-8b/*` |
| 查询向量模型 | https://huggingface.co/Qwen/Qwen3-Embedding-8B |
| 片段截断 tokenizer | https://huggingface.co/Qwen/Qwen3-0.6B |
| 外部历史运行（仅需时恢复 FD1） | https://huggingface.co/datasets/Tevatron/browsecomp-plus-runs ，revision `3c2b136c6382d2f7d43587bbc0a77f68b024c339` 的 `qwen3-embed-8b/gpt5.jsonl` 与 `qwen3-embed-8b/o3.jsonl` |

对未提供固定 revision 的资源，先用 `HfApi().model_info/dataset_info` 解析实际提交，再下载该提交，保存文件名、字节数、LFS SHA256（若有）、本地哈希。不要直接跟随 main 多次变动。优先复用本机已有且能验证身份的缓存；没有缓存再下载。所有不同数据源的哈希、版本、用途写入 `protocol/fd2/sources.lock.json`。确认 16 条学习经验的原始文本，保留三个固定阶段说明，不翻译、不重新整理、不插入题目特定答案。

下载源码示例（Windows 可用 Git Bash、WSL 或 Python subprocess 调用相同命令；不要求依赖特定 shell）：

```bash
mkdir -p vendor
git clone https://github.com/larryinx/finder.git vendor/finder
git -C vendor/finder checkout --detach 5ec44da85fc3a98463c8326cd0fd6e82a150b77f
git -C vendor/finder rev-parse HEAD
```

对照官方 README 的环境准备命令：

```bash
cd vendor/finder
uv sync
bash scripts/venv_prep/prepare.sh browsecomp-plus
# 只取本研究必要的数据；下文给出定向下载方式。
```

不要盲目运行 `scripts/data_prep/prepare.sh` 的默认 all：它包含其他项目、四种索引及不必要的下载。可以在经过审查后修改下载清单，只为 Qwen8B 准备必要的数据。依赖安装记录版本和安装结果；不用 flash-attn、Java 或 faiss-gpu 并不自动意味着检索不可行（取决于实际配置）。

### 2.3 题库与隔离

复用 `scripts/fd1_metadata.py`、`scripts/fd1_data.py`、`scripts/normalize.py` 及已有私有题库/映射。官方 `scripts/data_prep/ttl/build_split.py` 按字符串 qid 排序、seed 42 打乱后切分 100/100/630；用 FD0 锁的集合哈希核验。只为当前开发 qid 解密题意与参考答案；不要为方便而阅读 630 道最终测试题。若使用官方解密脚本，请读取官方发布的 canary 并遵循其明文保护要求，所有解密内容仅本地保存。

Actor 只能看到题目、固定经验、实际查询/返回片段和自身历史。参考答案、gold/evidence doc IDs、原始失败标签、已知外部成功路径、事后判读、全文中未展示的句子，只能进入独立评分/事后分析。不得把它们作为检索参数、候选名单、提示词、触发条件或恢复前缀的补充。原始检索语料是允许的工具环境，但不能在算法层直接搜索 gold 文档或绕过规定的 512-token 可见窗口。

## 3. 真实检索器：先跑通实际搜索，再投入模型费用

### 3.1 本机资源预检与定向下载

记录 OS、Python、可用 RAM、磁盘空间、GPU/VRAM、CUDA 驱动、网络速率、是否已安装 `torch`/`transformers`/`accelerate`/`faiss`。估算所有必要文件的实际大小及可用空间，先检查是否可利用本机 Hugging Face 缓存。使用官方索引、权重和语料，绝不重新构建全部语料索引。优先按文件断点续传、哈希校验。下载失败保留 partial，不反复下载已完成文件。

定向获取官方索引示例：

```python
from huggingface_hub import snapshot_download
snapshot_download(
    repo_id="Tevatron/browsecomp-plus-indexes", repo_type="dataset",
    revision=LOCKED_INDEX_REV, allow_patterns=["qwen3-embedding-8b/*"],
    local_dir=LOCAL_INDEX_DIR,
)
```

同理固定 revision 下载 `Qwen/Qwen3-Embedding-8B` 权重和 tokenizer、`Qwen/Qwen3-0.6B` tokenizer 必需文件、官方 corpus。语料使用 `datasets.load_dataset(..., revision=..., split="train")` 或已固定的本地 Parquet。记录语料行数、唯一 docid 数与索引映射覆盖情况。只加载可信官方固定文件中的 pickle，不加载来自未知来源的 pickle。磁盘不足或网络速率不足以在准备上限内完成时停止下载，不改用其他检索器冒充原版。

若 GPU 显存有限：可用 `faiss-cpu` 将索引放 CPU；对于 8B encoder，尝试官方兼容的 fp16/bf16 + accelerate `device_map="auto"`、显存/内存限制和 CPU/disk offload。上游 `third_party/BrowseComp-Plus/searcher/searchers/faiss_searcher.py` 的 `_load_model()` 默认将全部模型 `.to("cuda")`，如使用 offload，必须删除/绕过这一步，只做共同环境补丁。必要时使用 SQLite `docid -> text` 只读映射以降低 RAM。保持原版 pooling=eos、normalize、task prefix、tokenizer 和向量模型；不得改变编码语义以提高结果。记录精度及索引运行设备。本地检索服务单进程复用，GPU offload hooks 可能不适合并发 forward，必要时锁定实际推理。

远程备选：官方文档 https://github.com/texttron/BrowseComp-Plus/blob/main/docs/netmind_mcp.md 提供在线检索入口的说明，但需要额外 token。**用户只提供 DeepSeek key，不能拿它尝试第三方服务**，也不能注册付费服务。仅在已有用户授权的可用服务/凭证且可验证相同配置时使用；记录服务与数据访问条件。没有该条件就用本地方案。远程服务未核实等价时不得作为原版替代。

### 3.2 启动服务

上游实际入口：`vendor/finder/third_party/BrowseComp-Plus/searcher/mcp_server.py`。在对应依赖环境执行，示例参数如下（替换绝对本地路径）：

```bash
python searcher/mcp_server.py \
  --searcher-type faiss \
  --index-path '/ABS/indexes/qwen3-embedding-8b/corpus.shard*.pkl' \
  --model-name '/ABS/Qwen3-Embedding-8B' \
  --normalize --pooling eos --torch-dtype float16 \
  --k 5 --snippet-max-tokens 512 \
  --transport sse --port 18080
```

不要加 `--get-document` 或 `--public`。只向本机开放，客户端使用 `http://127.0.0.1:18080/mcp`，transport `sse`（如版本所需按实际核验）。官方工具实现 `searcher/tools.py` 用 Qwen3-0.6B tokenizer 截断原文到 512 tokens；如离线固定 tokenizer 路径，记录补丁。上游 FAISS 编码默认 query task-prefix 和 max-length=8192，勿自行改变。只暴露 `search(query: str)`。用官方 `MCPToolBuilder`（`src/search_ttl/agent/tool_builders.py`）解析实际回包，保存 model 真正可见的 `tool_str`，不仅保存 docid。

准备后进行小规模校准：

- 选 FD1 中 2–3 条真实历史查询作为探针（均来自验证集）；记录真实 top-5 文档 ID、排名、score、可见片段 hash、单次延迟。
- 同一探针重做一次，检查当下配置的可重复性。与 FD1 历史窗口比较；完全相同则很好，不相同则检查数据/截断/编码/索引版本。由于外部历史运行缺少全部配置元数据，不能要求历史结果必然逐字节一致。若证实当前仍是官方 8B 同配置但历史存在差异，可以做当前环境下的公平探索性比较，明确标为 approximate reproduction。若返回结构错误、索引错配、无法稳定检索或根本没有真实结果，先修复；不继续假装可比。
- 保存 `retriever_preflight.json`，包含实际配置、校准差异、语料/索引身份、延迟、下载时间和资源占用。估算本轮 6 个完整轨迹最大查询量；判断是否需要在任何正式结果出现前统一缩短预算（最低建议 12 次 search/决策轮）。一旦正式执行开始，不按成绩调整。不要把延迟外推当作完成承诺。

## 4. FD2-A：执行 FD1 已生成的查询（最关键的真实局部对照）

FD1 的状态 A、B 是同一道验证题 V01 的两个外部历史前缀。A 上，带完整 FINDER 手册的 DeepSeek 重新按宽泛履历找人，而无手册模型选择了可见姓名；B 上，两组都沿姓名核查，是必要的保留对照。**这些前缀来自 o3/GPT-5，不是原作者 FINDER 的完整轨迹。** 只对当前局部比较负责。

### 4.1 找回真实查询和实际前缀

读取 `protocol/fd1/probe_plan.json`（状态 hash、臂顺序）、`reports/fd1/local_probes.redacted.jsonl`（各条 query hash）、`scripts/fd1_probe.py` 及其实际本地文件。FD1 的 `PRIVATE= .local/fd1`，`WORK=PRIVATE/probe`，原始回执保存为类似 `A-finder.receipt.json`。以实际文件结构为准，用代码读取原始 tool call 的 `arguments_raw` 或解析后的 query。不要猜测红acted 描述对应的原始搜索文本。恢复以下四条：

| 状态 | 来源臂 | 选择 | FD1 已公开的 query SHA256 |
|---|---|---|---|
| A | vanilla | 第 1 条 | `93ecfda82a3300e09a7125c0fc2fbc2f95665397c211e8f0fd81995fbe8fc604` |
| A | finder | 第 1 条 | `af7b2890b13442a176ca9aed2df2e46aa54f7d3d991d427e54e501ebce54bc9c` |
| B | finder | 第 1 条 | `ddc233fdeecf4586ccb35d3016b980388292986b1a4f68522345de08bd4ac6e2` |
| B | vanilla | 第 1 条 | `b5f425af8f9398e0a82f4ec0e64e28485a9e40e2c31dfd342f386279439ca90f` |

按 FD1 的原始 SHA256 算法核对（UTF-8 query 本身，不添加换行）。同时核对前缀哈希、可见窗口和行动之前的真实状态。若私有回执缺失，不可用脱敏描述重建后称作原查询。若能恢复同一前缀，可在预算内用同 FD1 设置重新生成 A/B 两臂各一次下一步决定，固定首个 query 后进行实际检索，并明确标记 `new_draw`、单独统计；这最多增加 4 次主体请求，不修改原 FD1 结果。如果连前缀都无法恢复，跳过 FD1 回放部分但可继续本轮完整开发题实验，说明缺少局部验证。重建外部前缀只使用验证集允许的历史日志；不得把未来结果拼入。

### 4.2 冻结观察目标后执行

先依据题面和行动前可见材料，记录每个状态已经支持的事实、仍未确认的具体关系（如身份、职业、亲属关系等；必须是实际题目中的条件），以及当时其他候选是否存在。将两条查询和这些观察目标保存、hash；之后才执行并观察新回包。不要因新结果不理想反复改词直到成功。原始 A/B 的四次检索全部执行；只有必要的复核或 FD1 的 C/D 保留/无候选对照，才能在看新结果前另固定最多四条实际历史查询，不能把更多候选偷偷加入优胜者选择。

保存实际请求和完整响应、5 个排序位置、每个 docid、score、snippet hash、与前缀的重复关系、延迟、查询 hash。以匿名编号乱序审阅真实返回，先比较“相对于各自前缀的新信息”，再揭盲。允许同时判断两条查询都无用或都有效。必要的语义核对要在本地完成；不要凭字符串包含姓名或 gold ID 就算取得有用信息。

每条回包按以下层次记录（可多项）：

1. 是否出现了已知候选的重复资料？是否引入了其他候选？
2. 是否新增有用的身份/作品/关系证据，明确它支持的是哪个未确认条件？
3. 是否**直接补齐**本题所缺关系或必答字段，且能够在可见片段指出出处？
4. 是否只有主题相似、与目标实体不符、错误地合并不同人的属性，或证据不足？
5. 是否存在事实冲突？是否因候选不确定而合理继续广泛搜索？

允许最后使用隔离的官方 qrels 做辅助统计，但 qrels 命中不等于正确事实可见；用未标注但真实支持的来源也算。严格区分新 docid、新片段、新事实。输出 `reports/fd2/local_query_comparison.jsonl` 和简短表格：原状态/查询种类/已见结果比例/新事实/是否补齐缺失关系/不确定原因。

### 4.3 如何选择下一步

- 若 A 的沿名查询获得原宽泛查询没有的新相关关系，说明这个状态的改法有现实依据。若只新增旁证、没有直接补齐答案，仍可作为探索线索，不夸大成已修复完整任务。
- B 若两组都有效或都无效，说明“沿名搜索”不是万能规则。比较不同状态的前提和差异；保留 B/C 等正常策略，不把它们误判为错误。
- 若四条查询都没有新增证据、或者宽泛查询更好，就如实记录。**不要把无优势写成优势。** 仍允许用第 5 节的极小通用检查进行一次短预算探索性对照（条件：确有行动前可见具名线索和未解决关系，且规则允许继续找其他候选）；此时将假设标记为“局部尚未支持”。如真实结果明确反驳此方向（例如具名候选明显错误、定向查询持续误导），不要强制追查该候选，只做原版任务及成败调查；不临时开发一个无依据的替代机制。

**没有要求先证明每条经验正确、每个任务一定能用到再进入实验。** 已有的局部证据只是为了明确研究动机，不是新的复杂准入标准。

## 5. FD2-B：修改 FINDER 一个真实决策环节

### 5.1 两组定义

| 组 | 内容 |
|---|---|
| O（Original） | 固定源码，作者完整 DeepSeek 手册，真实 search 工具；共同的 DeepSeek 适配、预算与日志代码 |
| M（Modified） | O 的全部内容，加一个在观察到实际搜索结果之后、下一次模型决策之前的简短“已见线索检查” |

两臂均用完整作者手册（不是拿无经验与有经验比较）。本轮**不训练模型，不更新手册，不新增阅读工具，不扩大 top-k，不改变检索器，不新增专门的模型调用**。修改直接作用于已有 V-001 指导的执行时机，而不是宣称 FINDER 没有这条经验。研究问题是：通过更贴近实际决策的轻量检查，是否能把已有信息转化为更有效的下一次搜索？

### 5.2 最小实现：Evidence-grounded Next-query Check

修改上游 `src/search_ttl/agent/search_agent.py` 的 `SearchAgent.arun`，在一次真实工具返回全部追加到 `state.messages` 后、下一次 `self._llm.ainvoke(...)` 之前，构造**一次当前决策可见的附加提醒**。使用 `HumanMessage` 或经适配确认合法的等价消息。该提醒只由当前上下文和动作状态触发，不能依赖 qid、正确答案、gold 标记或事后知道的人名。不得直接手写查询代替模型，也不强制所有查询都包含某个候选。不要重写 `search()` 本身。

建议将干预内容冻结为以下英文短提示（两臂原系统提示与经验手册保持字节一致；只有 M 在工具回包之后看到它）。若 FD2-A 显示具体的反例，仅可在正式运行前一次性修改此提示以保留反例，写明修改理由并提交协议，不可逐题调参。

```text
Before the next decision, check the information already visible in the
retrieved passages. If a named candidate or a named work is supported by a
distinctive clue from the question, identify one still-unverified relation
that could distinguish or confirm it. Prefer a targeted search connecting
that observed anchor to the missing relation over repeating the entire
biography. Treat the anchor as a hypothesis, not the answer. If the link is
weak, contradicted, already established, or targeted searches have stalled,
use another candidate or a different search direction. If the required
answer is already supported, answer normally. Do not invent names, dates,
or institutions to fit a query. Use the existing tools and final format.
```

不要额外要求 JSON 或固定思维输出格式；FD1 已有的正常 tool call 和终答格式足够。模型可以自主作答。此提示不要求它披露内部推理；观察实际选的查询与回包即可。推荐做成只附加在本次请求的临时检查消息，不在历史中无限叠加；保留真实发出的请求与干预日志，以便后续准确知道模型看到什么。如果上游消息格式需要改动，先做共同兼容适配和离线测试，保持原始用户题意及所有工具返回不变。

示意伪代码（按实际固定版本的状态类实现）：

```python
# 原始 SearchAgent arun 中，在每轮调用 LLM 前；两臂共用其余代码。
request_messages = list(state.messages)
if config.fd2_checkpoint and last_round_had_successful_search(state):
    request_messages.append(HumanMessage(content=FROZEN_CHECKPOINT))
    record_checkpoint(run_id, turn, visible_prefix_hash, checkpoint_hash)
ai = await self._llm.ainvoke(request_messages)
# 正常处理 ai.tool_calls / tool returns / final answer。
```

`last_round_had_successful_search` 只看正常完成的工具动作与回包；第一次搜索前、没有回包、错误回包、最终无工具作答时不额外触发。不能根据事后知道的哪道题成功来决定是否触发。保留每次实际触发、后续查询、引用的可见线索、是否仍能进行其他方向搜索、是否立即提交等观察。若 M 没有改变行为，报告这一点，不追加越来越强的规则以凑出改善。

这只是一个小型执行干预，不是已经验证的全新学习算法，也不是对 FINDER 论文的完整复现。它可能仅重复手册已有规则，也可能造成干扰；两种情况都是有效负结果。

### 5.3 工程实现与公平性

- 用同一 runner（优先复用上游 `SearchAgent.arun`、`MCPToolBuilder` 及 `render_system_prompt` / `render_user_prompt`），以 flag 切换 O/M。若需要自行写轻量 adapter，保留原 ReAct 工具循环、提示构造、终答抽取和工具 schema；说明与官方实现的偏差。
- 官方入口 `scripts/ttl/eval_experience.py` 默认注入冻结手册并支持 split；如果直接运行它会不受预算控制或运行完整验证/测试集，写 `scripts/fd2_run.py` 仅执行冻结 qid，不得调用整批测试。不要运行 `scripts/experiments/ttl/run_bcp.sh` 中的训练或 630 题评估。
- DeepSeek 使用 Chat Completions，base URL 默认 `https://api.deepseek.com`，通过本地 `api.txt` 初始化。先验证 model list 与一次非真实题的短 tool call。所有主体用同一 `deepseek-flash`、`thinking={"type":"enabled"}`、`reasoning_effort="low"`、`top_p=0.95`（按服务支持情况）、单次 `max_tokens=8192`。FD1 用 low，保持一致是为小规模、低成本研究，不是复刻原论文配置或声称已选最强模型。不得把新旧模型混作同一条件。实际模型名/fingerprint、错误、用量完整记账。
- 工具多轮请求必须保留原助手 `tool_calls` / 对应 `tool_call_id` 及 DeepSeek 要求的 `reasoning_content` 回传，按官方文档 https://api-docs.deepseek.com/guides/thinking_mode/ 。这只是接口连续性要求；不需要发表或分析私有推理文本。可用上游 `ReasoningPreservingChatOpenAI` 的转换接口或显式 HTTP adapter。私有记录仅供复核，公开禁止泄漏私有推理、受保护的题面和片段。
- 两臂同一模型、同样的完整手册、题面、search schema、检索配置、预算、终答提示、超时、抽取与评分。O 不应收到 M 的提醒；M 不应得到任何额外任务事实、工具或更大的预算。关闭所有不必要的 LangSmith/W&B/遥测与外网搜索。共同环境适配和候选修改分成两个 patch。
- 每次实际工具尝试计数，包括同一轮多个 search；不会把并行工具调用当作一次。到共同上限后停止执行搜索，允许所有达到上限且未终答的臂各一次统一的无工具终答调用（给它们已见材料、原有终答格式，告诉它不能再搜索；不得新增事实）。记录这是两臂共同的短预算包装器，与论文 50/50 及原版终止方式的区别。没有有效终答的合法失败不能变成“基础设施未知”；有 API/检索故障或用户中断则另记。

实施前离线测试（不新增模型调用）：O 无研究提示、M 仅在真实回包后增加一次提示、工具/原始片段/系统手册一致；首轮不触发；未知实体不会被硬编码；多 tool_call 预算和对应 id 正确；终止时各组同一无工具终答；Actor payload 不包含 target/qrels；超时/费用停止不产生额外调用。保存测试结果和代码差异。用一个合成请求核对真实 provider 工具格式即可，不再把格式额外加严造成大量无效首答。

## 6. FD2-C：原版与修改版实际完成同一批题目

### 6.1 冻结样本：失败与成功都要看

不要直接把 FD0 原论文 test630 中的 173 道搜索失败当成开发训练材料。FD1 的 V01–V06 都是官方 val100 的允许开发题，其历史结果来自其他模型。它们不是 DeepSeek FINDER 的已确认失败题；必须重新运行 O，才能说当前配置下哪道题失败或成功。

默认队列（在打开 FD2 正式结果之前冻结 qid 映射、顺序和臂顺序）：

| 顺序 | FD1 匿名案例 | 目的 |
|---|---|---|
| 1 | V01（A/B 所属题） | 两条外部轨迹都见过候选，结果不同；本轮设计来源，属开发个案 |
| 2 | V04 | 外部成功侧早见具名线索、失败侧缺该资料；检验是否获得并利用线索，也观察没看到候选时的正常探索 |
| 3 | V03 | 已有外部有据成功路径，用作防止破坏成功能力的对照；不假定当前 O 必然成功 |

如果实际耗时/费用预估明显允许，在正式第一条调用前固定第 4 题：从 val100 中排除 FD1 已精读六题与开发准备时阅读过的其他题，按 `SHA256("FD2-v1|new-val|"+qid)` 排序取首项。不读取其答案或外部终答来选择。若要选择 V05（外部双对但证据不充分）作为第 4 题，须在开始前写明仅是已知开发控制而非未见独立验证；两种第四题方案只择其一。默认不增加第四题。不得因前三题太容易/太难或结果不理想而增删题目。

A、B 是同一题，不能算两道独立题。局部查询和完整任务分别计分。所有正式任务从原始题面开始，不给 FD1 外部前缀、历史成功/失败轨迹、已知人名、已知查询或 gold 文档；禁止把之前局部回包作为新一轮直接观察。已有 exact-query 的真实检索缓存只允许在模型自主提出**字节相同**的 query、检索配置 hash 完全相同时作为真实工具的确定性缓存，并记明命中及原调用 ID；不得主动注入缓存内容。FD2-A 的四条必须先实际执行（如重复 query 也记录是否真调用），而不是用猜测的回包。

### 6.2 执行顺序

每题按配对运行 O 和 M；两臂顺序按预先固定轮换，如 V01 O→M、V04 M→O、V03 O→M。可同时调度一个题的两臂但不得超过全局并发，严禁共享对方历史或终答。优先完成当前配对再开下一题。模型调用和检索真实交互，中间及时写入日志，不用人工替它改搜索词。每题独立 session，不传递上一题经验；模型权重、手册完全冻结。

冻结正式协议后不得根据 O 的终答修改候选方法；O 的失败只用于**事后**判断 M 是否救回，成功用于判断是否破坏原本能力。无需保证预先一定有自然失败，如果全成功/全失败都按实际结果报告。不要换更弱模型、强制错误查询或故意降一组预算创造失败。

同一个 qid 每臂一次。API 技术重试必须同一请求体、保留原请求记录并记账，不能在模型真实回答不理想时重采样。合法格式中的未知额外字段可以被稳定抽取，不因无关格式键差异制造假失败；事先固定抽取规则。输出截断和无法取得终答的情况单列，不能靠事后人工补写答案。

### 6.3 费用与时间门控（必须实现，不是只在报告写）

可复用 `scripts/fd1_probe.py` 的费率账本思想，但新建独立 `FD2` 账本和总限额，避免沿用历史阶段的额度。开始前查询 https://api-docs.deepseek.com/quick_start/pricing/ 并锁定当时费率，按高峰/最大适用单价做保守预约。每个 HTTP 尝试发出前，按照已知输入长度的保守上界和 `max_tokens` 预约最坏费用；总的已结算＋未结预约＋新预约不得超过 $0.50，且全局并发≤2。保留至少 $0.04 用于必要终答/评分（如实际成本上界更高则按真实余额留足）；不要因费用少重复调用。使用逐请求 usage 中 cache hit/miss、completion_tokens（已包括 reasoning tokens）结算，不重复计算推理 tokens。无回执保留完整预约，HTTP 400、网络中断、超时、重试也记录。时间使用单调时钟和 UTC 起止，所有下载、预检、运行、核对、报告分开记录；到截止不再调度，取消/结算在途并保存中断状态。不要在报告称“0成本”仅因为模型免费或本地运行。

预算不足，按冻结队列停止；记录 planned、started、completed、scored、interrupted、unknown、not_started，不补做额外题目。若模型身份改变或工具故障导致配对不可比，停止相关比较并报告，而不是换模型继续。

## 7. 评价：同时解释成功和失败

### 7.1 终答评分

使用上游 `src/hiexp/evaluation/judge.py` 的 BCP grader 模板与答案提取器。终答先持久化，再评分。规范化完全一致可直接判对（事前冻结规范，如去首尾空格、大小写；不要任意修改数字、姓名、单位）；不完全一致用独立 DeepSeek 调用复用 grader，只给题目、参考答案、待评分终答，不给组名或经验，固定评分模型及参数。记录原论文用不同评分器，本轮只是 DeepSeek 适配。输出未知/冲突保留未知；禁止把未评分当作正确。可另核对模型回答的证据支持度，不与答案 exact-match 混淆。

结果主表按题配对，报告原版答对/错、修改版答对/错、两臂都有证据/证据不足/未知，正确转移数（错→对、对→错、同对、同错、未知）。净改善=错→对−对→错；同时报告所有计划 qid，未完成不删分母。少量样本不能估计稳定胜率，更不能解释为 173 道历史错题中的普遍发生率。

### 7.2 实际执行行为

保留所有实际动作、真实工具响应及模型可见前缀；不能用模型自述“遵守经验”代替操作证据。每题至少审阅首次获得具名线索、首次有效推进、后续反复搜索、停止/答错等关键状态（若不存在则记无机会）。当时的可见事实与事后才知道的事实严格分开。

对每个有机会的状态，记录：

- 观察前：候选来自题面、实际返回片段还是模型无证据猜测？哪条可见事实支持这个候选？当前真正缺少哪个关系或必答字段？是否有相互竞争的候选？
- 行动：沿人名/作品定向查找，重新组合履历，尝试其他候选，改变查询属性，继续验证，还是提交答案。只有原文实际 query 支持时才标记为相应类别；不可由终答反推行为。
- 返回：是否新增事实、直接填上所缺关系、只是同一窗口重复、或者使候选更不确定？必要时记录直接证据的内部 docid/片段位置与 hash；公开仅脱敏。
- 结果：本次行为是否推进任务？后续是否成功、答对但无据、失败、弃答、达限额？即使成功也要观察额外无用搜索。若任务全部答对但搜索成本不同，单独记录效率收益，不将其说成成功率提升。
- 对照：相同行为是否也存在于另一条成功/失败轨迹？是否有明确机会却没有使用？如果另一轨迹没获得同一线索，不算它遗漏了线索。若两者状态不同，明确不同之处。不要把不同模型的历史日志混作同配置独立重复。

**特别保留成功案例：** 例如 O 已经沿具名线索取得所需关系，M 是否保持这个行为；O 没有可靠候选时广泛寻找是否合理；O 已经找到足够证据时 M 是否让它继续无用搜索。不要只复核错→对，也要复核同对与对→错。找不到行为差异就说找不到。

推荐主要机制证据为“在相同前缀下真实查询返回了不同的直接关系支持”与“完整任务中的真实行为改变伴随结果变化”；二者分开。局部固定前缀实验更容易隔离动作差异，完整任务允许历史随动作分叉，因此不能严格断言单个差异是唯一原因。单次模型随机采样、短预算、不同评分器、其他状态变化都应列为限制。重复检索、gold 文档数、名字出现次数不是自动的失败/成功判据。

### 7.3 给出具体可复核案例，而不是类别

至少记录每个实际有终答的配对；如果只完成一个，完整展示该一个。使用以下格式（不披露真实题面、原始查询或参考答案）：

```text
案例：FD2-Qxx；开发角色；O/M 终答与支持度；对应真实日志索引
当时已经得到的证据：……（来源窗口、步骤、hash）
仍缺少的事实：……
原版下一次真实操作与返回：……
修改版在相似状态的实际操作与返回：……
其中确实新增/未新增的信息：……
相同策略成功时的前提、失败时的前提：……
原经验 V-001 或其他条目是否已教过：……
其他合理解释及仍未知的部分：……
能否据此确认一个具体可改进的机制：是个案 / 线索 / 否 / 未知
```

对于配对中前缀已经分叉的情况，清楚标明“不同状态下的行为对照”，不能称为同一前缀干预。对“原因”使用有证据的条件化描述，例如“在已经出现有辨识力的具名来源且仍缺某一关系时，定向查找实际增加了该关系的证据；在没有可靠人名时，继续广搜仍合理”，而不是“搜索失败”或“模型没有利用经验”这种抽象标签。

## 8. 报告与 GitHub 上传

不要把受保护的 benchmark 明文、参考答案、完整查询、原始网页片段、完整模型日志或 reasoning_content、API key、下载文件、索引、权重提交到公共仓库。公开匿名案例 ID、docid/哈希（核实发布规则允许；否则使用匿名稳定编号）、步骤、排名、脱敏关系及真实行为摘要。保留本地原件索引供用户复核，确保本地 `.local` 没有被忽略后误删除。发布的手册不必重复上传全文，引用固定官方版本与 SHA256 即可；如有必要发布手册节选，遵守数据与许可证限制。

建议最低产物：

```text
protocol/fd2/sources.lock.json
protocol/fd2/plan.json
protocol/fd2/frozen_checkpoint.txt
protocol/fd2/config.redacted.json
protocol/fd2/sample_manifest.redacted.json
protocol/fd2/price_snapshot.json
patches/fd2_environment.patch
patches/fd2_checkpoint.patch
scripts/fd2_prepare.py
scripts/fd2_retrieve.py
scripts/fd2_run.py
scripts/fd2_score.py
scripts/fd2_report.py
scripts/fd2_verify.py
tests/test_fd2.py
reports/fd2/retriever_preflight.json
reports/fd2/local_query_comparison.jsonl
reports/fd2/paired_results.jsonl
reports/fd2/decision_events.redacted.jsonl
reports/fd2/behavior_counts.csv
reports/fd2/qualitative_cases.md
reports/fd2/calls.redacted.jsonl
reports/fd2/cost_summary.json
reports/fd2/summary.md
reports/fd2/manifest.json
project_state.json
```

可按实际实现调整脚本拆分，不要求机械生成空文件。未执行或未知的表必须明确标记，不填造出来的数字。`paired_results` 包括所有预定题目的两臂状态、终答是否正确、证据支持度、实际 search 数、决策轮、失败/结束原因、耗时、API 用量、费用、触发次数、原始日志 hash 与本地索引；行为表给出“有机会使用该策略”的分母与无机会/未知数，而不是用观察到的几个例子除以全部任务宣称频率。

中文 `summary.md` 开头直接回答：

1. 实际检索是否成功？FD1 A/B 的原查询分别找到了什么，哪种真的增加了缺失信息？
2. 是否进行了代码修改？唯一的修改是什么，为什么由实际数据支持（或局部没有支持）？
3. 实际完成多少原版/修改版完整任务？有几题救回、几题退化、几题不变、几题未知？是否获得了有据的新事实？
4. 相同策略成功与失败的关键区别是什么？哪些成功能力应该保留？用实际步骤说明，不要只报类别。
5. 哪些问题更像工具/检索能力不足、已有经验未发挥作用、候选不可信、证据不足、预算不足、或者其他原因？原经验是否已解决了某部分？不要硬把原因解释为经验学习。
6. 现在是否有一个值得继续研究的实际问题？能否提出一个下一步最小验证，而不是直接宣布新方法有效？如果结果不支持，明确建议停止或降低优先级。

最后列出总费用（已结/预约/上界）、HTTP 请求计数、真实 search 数、完整轨迹数、下载/安装/实验/分析时间、技术阻塞及统计局限。

验收：逐文件 hash、来源锁、查询 hash 对账、工具 schema、实际回包存在、O/M 差异检查、全部计划分母、费用账本、脱敏检查和单元测试。提交前扫描所有 staged 文件与 diff，确认不含 API key 和受保护明文；不要用 `git add .` 无差别添加。保存到 `docs/` 的本指引与新增代码。提交并推送到当前 `main`（如分支策略要求另分支，请报告实际分支），不 force-push、不删除其他文件。使用 `git ls-remote` 或 GitHub API 核验远端 commit，验证报告和 manifest 文件 hash。若无推送权限，保留本地提交并报告阻塞，不假称已上传。

`project_state.json` 保留 FD0/FD1 记录，新增 FD2 状态、实际完成数、费用、停止原因、证据等级与报告路径；`next_stage_authorized=false`。完成后停止检索服务和本轮进程，等待用户确认，不启动 FD3。

## 9. 下一步研究取舍（不要求在本轮实施）

| 实际结果 | 建议 |
|---|---|
| 局部替代查询真正新增所缺关系，M 在其他有机会的完整开发题也取得更多有据正确答案 | 有希望：进一步研究如何从历史轨迹自动学会这种线索推进方式；需要更大独立验证 |
| 局部改善，但 M 不改变查询或完整任务仍失败 | 原因可能是改动力度不足、其他瓶颈或预算问题；只根据已获得的具体轨迹决定是否值得再次修改 |
| O 和 M 都能有效利用具名信息，结果相同 | 暂无证据表明这项检查有必要；不继续打磨提示 |
| M 优先追查了错误候选、破坏原成功或增加无用搜索 | 条件没有把握好，属于实质负结果；报告具体反例，不掩盖退化 |
| 两条实际查询都未取得关键关系 | 本地单步差异不等于瓶颈；查是否来源/片段本身不足，或任务有其他未解关系 |
| 只有外部日志观察、没有实际检索或没有完整配对 | 证据不足；保留已有进度，不能宣称 FINDER 已得到改进 |

本轮的理想成果不是很多分数，也不一定是正结果，而是一个能从真实工具回包和成败对照中解释的实际现象。**先确认什么动作能够带来有用的新信息，再考虑怎样让模型自动从成功和失败中学会这样的动作。**

