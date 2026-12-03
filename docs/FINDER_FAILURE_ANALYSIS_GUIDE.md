# FINDER 真实失败调查：从公开实验结果发现值得解决的问题

**执行指引 · FD0（公开标签分析）与 FD1（待批准的真实轨迹验证）**  
目标仓库：<https://github.com/ChenKaichen-SCUT/Experience-Learning>  
上游论文：Li et al., *FINDER: Studying and Repairing What Test-Time Learning Changes in Deep-Research Agents*，arXiv:2611.35455v1，2026-11-26。

> 给代码大模型：请从当前目录开始，建立一个独立的研究项目，下载公开资源并完成 FD0。这里不是要求提出新算法、完整复现论文，或者证明一个事先指定的假设。先根据 FINDER 实际失败的统计和作者提供的失败解释，找到反复出现的具体困难，判断哪些还需要实际轨迹证据。完成 FD0 后将结果推送到指定仓库，并停止。FD1 是后续可执行的验证计划，必须根据 FD0 结果取得用户批准后才能运行。

---

## 0. 研究目标与边界

我们希望回答四个问题：

1. FINDER 已经提高了整体准确率，但仍然在哪些题目、哪些类型的决策上失败？
2. 哪些失败是原始 ReAct 就存在、FINDER 未修复的？哪些是加入经验后才出现的？哪些错误类型在不同模型上反复出现？
3. 对这些失败，作者的经验手册已经说了什么？目前的材料能否区分“没有相应经验”“经验写得不够具体”“已有经验没有被落实”“工具本身无能为力”“其他原因”？
4. 是否存在一个有真实证据、出现不止一次、可以通过小范围干预改善，并且有机会泛化到其他任务的研究问题？

**研究原则：先观察事实，后解释原因，再检验可修复性，最后才设计方法。** 不预设根因是经验抽象、经验更新、检索、工具、提示词、推理或预算中的任何一个。没有证据就标记不确定。高频标签不等于高频可修复机制；有合理修正建议也不等于已验证有效。

FD0 的新增模型 API 费用硬上限为 **US$0**，目标约 30 分钟（不必用满；若下载或分析异常，至 45 分钟保存并交付已完成结果）。代码大模型可直接阅读材料、写分析程序、核对标签和做必要的语义判读，不得另外发起 DeepSeek 请求。FD0 不安装 GPU 检索环境，不下载大模型权重、全文语料或索引，不运行整题，不重新学习经验。

FD1 只有在用户确认后才执行：默认新增 API 费用提案 US$0.50，运行时间提案 45 分钟（含预检；大型资源准备要单独报告并取得批准）。它不是 FD0 必须完成的项目。不要因为 FD1 的资源不齐而阻塞 FD0。

## 1. 从空目录建立项目

当前目录提供 `api.txt` 和本指引。`api.txt` 是之后可能需要的 DeepSeek 密钥文件；FD0 不需要读取它。不要展示、提交或传送密钥，不要把密钥放进模型提示、日志、命令行参数或 Git URL。不要执行目录清空、历史重写、强制推送、删除远程分支等破坏性操作。

建议目录：

```text
.
  api.txt                        # 本地保密，不进入 Git
  .gitignore
  README.md
  docs/FINDER_FAILURE_ANALYSIS_GUIDE.md
  scripts/
    download_public.py
    normalize_labels.py
    verify_counts.py
    analyze_transitions.py
    analyze_coverage.py
    sample_reasons.py
    export_reports.py
    verify_release.py
  protocol/fd0/
    sources.lock.json
    analysis_plan.json
    schema_mapping.json
    reason_codebook.md
  reports/fd0/
  tests/
  .local/                        # 所有下载数据、原文和私有分析材料
    upstream/finder/
    public_artifacts/
    normalized/
    private_review/
```

先建立 `.gitignore`，至少排除 `api.txt`、`api*.txt`、`.env*`（只允许明确的无密钥模板）、`.local/`、`.venv/`、`__pycache__/`、`*.log`、模型权重/索引、原始题库、答案和轨迹。检查 Git 状态与 `git check-ignore api.txt`。用 Python 3.10+ 的独立虚拟环境即可做 FD0；推荐 Python 3.11/3.12。优先标准库，按需要安装 `huggingface_hub`、`pandas`、`matplotlib`；只有需要读取官方 Parquet ID 时才装 `datasets`/`pyarrow`。保存实际依赖版本。

## 2. 下载什么资源（轻量优先）

### 2.1 FINDER 官方发布包：必须下载

- 数据卡及目录：<https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts>
- 文件目录：<https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts/tree/main>
- 论文 HTML：<https://arxiv.org/html/2611.35455v1>（重点看 §3、§4、§5、§6、Appendix A/C 和 Limitations）。
- 代码：<https://github.com/larryinx/finder>

截至编写指引时，数据卡列出以下内容，发布包约 1.92 MB：

| 内容 | 路径 | 数据卡声明 |
|---|---|---|
| 错误轨迹分类 | `taxonomy/BCP_trajectory_failure/{method}/{model}/details.json`、`summary.json` | 4,451 条 |
| 经验分类 | `taxonomy/BCP_experience_failure/{method}/{model}/details.json`、`summary.json` | 747 条 |
| 经验原文 | `experience/{model}/finder.md`、`ace.txt`、`e1.jsonl`、`e2.jsonl` | 4 个模型 |

轨迹标签覆盖 `vanilla`、`ace`、`hiexp`、`finder` 四个方法，模型目录预期为 `deepseek`、`gptoss`、`qwen36_35b` 三个；`qwen35_9b` 有经验文件但不在论文三个模型的失败分析范围。不能把没有标签的第四个模型计为没有失败。以上数量都是待实测核对的数据卡声明，不得为了匹配声明而删行、填标签或补造数据。注意 Hugging Face Dataset Viewer 的总行数可能包含不同配置或重复映射，优先按原始目录逐文件核算。

数据卡所列的仓库修订短哈希为 `a591095`。优先尝试解析该修订，若不可用则解析当前主分支，记录不同版本和理由。使用 `HfApi.dataset_info(...).sha` 固定完整 revision，`snapshot_download` 只下载需要的小文件：

```python
from huggingface_hub import HfApi, snapshot_download

repo = 'Yinxxx/finder-bcp-artifacts'
api = HfApi()
# 先尝试数据卡公布的修订；失败时明确记录原因，再使用当前 revision。
info = api.dataset_info(repo, revision='a591095')
revision = info.sha
snapshot_download(
    repo_id=repo, repo_type='dataset', revision=revision,
    local_dir='.local/public_artifacts',
    allow_patterns=['README.md', 'taxonomy/**', 'experience/**'],
)
```

若 HF CLI 或 Python 方法遇到暂时网络错误，用有限重试或数据卡中的 `hf download` 方式。不要因网页预览的错误就认定资源不存在。检查每个 `details.json` 能解析、每个经验文件非空、记录文件字节数和 SHA-256、完整 revision、下载时间及许可。实际路径或结构若有变化，先自动列出文件树再适配，不能猜测原始字段的含义。禁止抓取不可访问的私人资料。

备选：用 `datasets.load_dataset('Yinxxx/finder-bcp-artifacts', 'trajectory_labels_finder', split='deepseek', revision=revision)` 等数据卡明确列出的配置读取相同数据。需核对与原始 JSON 的一致性，不能把两套读取渠道当成额外样本叠加。

### 2.2 下载 FINDER 源码：只读分析即可

把源码下载到 `.local/upstream/finder`，优先使用可定位的提交 `5ec44da85fc3a98463c8326cd0fd6e82a150b77f`（如不可得，固定实际获取的完整 commit 并报告差异）。例如 `git clone https://github.com/larryinx/finder.git .local/upstream/finder`，然后在该上游副本 checkout 固定提交。不得把上游仓库当成目标结果仓库或向上游推送。

阅读 README 以及实际存在的以下文件：

- `scripts/data_prep/ttl/build_split.py`：划分依据；
- `src/search_ttl/agent/prompts.py`：经验何时进入执行模型；
- `src/search_ttl/experience/staged_playbook.py`：固定的策略说明和经验条目如何渲染；
- `src/search_ttl/reflector/querychain_staged.py`：什么轨迹可以产生经验；
- `src/search_ttl/curator/react_staged.py`：经验如何修改；
- `config/ttl/base.yaml`、`scripts/experiments/ttl/run_bcp.sh`、`scripts/ttl/eval_experience.py`：实际预算、环境和冻结评估流程。

仅需核查当前分析所依据的机制，不运行 `uv sync` 或官方全量下载脚本。不要修改上游代码，不实现新算法。

### 2.3 官方题目 ID 集合：用于统计分母核验（不需要题目明文）

BrowseComp-Plus：<https://github.com/texttron/BrowseComp-Plus>，数据 <https://huggingface.co/datasets/Tevatron/browsecomp-plus>。

论文及数据卡说明：830 道题划分为学习 100、验证 100、最终评估 630。固定的 `build_split.py` 预期先按 `str(query_id)` 排序，再用 `random.Random(42).shuffle`，前 100、接下来 100、剩余 630 分别为三组。**必须先读取实际固定提交的划分脚本核对，不要仅凭此段描述假设其正确。**

只读取官方加密题库的 `query_id` 列（例如 `load_dataset(..., split='test').select_columns(['query_id'])`，或 Parquet 列裁剪），生成 ID 集合，不需要解密题意和答案。核对 ID 唯一、数量 830、三个划分互斥；检查每个发布失败标签的 ID 是否属于 630 题评估集。记录题库 revision、ID 划分哈希和可核对的分母。如果不能恢复官方评估 ID 集，仍可做失败标签之间的交集/差集和计数，但必须降低对成功集合及转移的结论强度，不能把观察到的失败 ID 并集冒充全部 630 题。

### 2.4 公开数据的范围限制（重要）

作者明确未公开原始 FINDER 执行轨迹及评分器输出。`details.json` 中的标签、原因说明（若存在）是作者的事后标注，不是完整真实执行日志，也不能当作模型当时可见的证据。不能从原因描述补造查询序列、页面内容、失败位置、模型内心想法或成功修复。

数据卡要求勿将经验手册用于学习题的评价，勿将发布包加入训练数据集，且保护 benchmark 内容。FD0 只做作者公开结果的描述性统计和诊断阅读。**不使用具体测试题及其标签来学习、编辑手册、选择未来评价题或调试执行器。** 作者的经验手册可能含学习题答案，保持原文私有副本并标注来源；不要将题目、答案、个人标识、语料、完整标注解释等敏感或受限制内容复制到公开仓库。后续方法开发使用与学习题和最终评估题分离的验证集，未来论文须说明曾利用公开的测试汇总产生研究动机，另留真正独立评估样本。作者公开包许可为 CC BY 4.0，注明归属。

## 3. FD0-A：先把数据对账，再分析失败

### 3.1 标准化数据

读取原始 JSON 结构（可能是数组、包装对象或按 ID 存储的映射，先检查后写适配器）。保留原行哈希和字段名称；将 ID 统一为字符串，保留前导零。标准化为两个表（本地私有）：

```text
trajectory_labels.jsonl:
  model, method, query_id, abbreviation, reason_if_present,
  error_if_present, source_path, source_row, row_sha256

experience_labels.jsonl:
  model, method, entry_id, stage_or_section_if_present, level_if_present,
  abbreviation, reason_if_present, entry_text_if_present,
  error_if_present, source_path, source_row, row_sha256
```

列名以实际数据为准；原始 `query_id`、`abbreviation`、`reason`、`error` 等要先验证。作者分类是**每条判错轨迹一个主要失败家族**，不是多标签根因。论文 §3 的六种分类：

| 缩写 | 论文名称 | 通俗解释（非进一步的根因断言） |
|---|---|---|
| SR | Search and retrieval | 搜索与检索问题 |
| EM | Entity mapping | 对象识别、对应关系或实体消歧问题 |
| EG | Evidence grounding | 答案没有获得充分证据支持 |
| PC | Process control | 执行过程、搜索推进、结束控制问题 |
| CH | Constraint handling | 未处理题目中的限制条件 |
| IP | Information processing | 信息提取、组合、理解或计算问题 |

任何不在六类中的真实代码单列，不擅自归入其他类别。若分类失败、缺失或存在多个冲突标签，保留 `UNKNOWN`，但如果能够确定该行原本是判错轨迹，仍计入失败数。重复完全相同的记录只在证实是同一题同一配置后去重；冲突重复不得投票硬定。经验标签键以真实 entry/bullet ID、层级和方法组合为准，防止将 HiExp 的 E1/E2 同名条目混淆。

### 3.2 验收与停止条件

生成 `inventory.json` 和 `reconciliation.md`，至少核对：

- 各模型×方法目录、文件数量、有效/无效记录、重复与冲突；
- 原始 `details` 与同目录 `summary` 的计数；数据卡声明与实测总数；
- 失败 ID 是否属于同一测试集，各配置是否确实为每题一次；
- 各方法的失败数与论文 Table 1/Figure 1、类别变化和 Figure 3 的转移是否相符；四个模型经验清单的数量与 Table 3 是否一致（DeepSeek FINDER 预期 16 条）；
- 若论文百分比存在四舍五入或数据版本差异，原值和差值都报告，不调整原始数据。

重要：失败标签包没有显式成功轨迹。**只有在 ID 宇宙、失败列表的完整性和论文判错数等已对账的情况下，才允许将“未出现在某方法失败列表”解释为该论文配置的判对结果。** 这不是对答案正确性的重新独立认证。否则标为“未列为失败/结果未知”，不计算完整成功率。只因没有有效分类代码并不意味着该题成功。

可用的外部校验点：论文报告 DeepSeek Vanilla 50.95%、FINDER 60.32%，以及 Vanilla→FINDER 85 个错转对、26 个对转错；若完整对账，预计分别对应 309、250 道失败。只用于核验，不能用它们补造行、修正计数或选样。其他模型和方法从实测数据重新计算。

## 4. FD0-B：全量统计，判断失败集中在哪里

所有正式数字用 Python 计算，不能由 LLM 凭阅读印象生成。三个模型分别计算，DeepSeek 是主研究对象；其他两个模型作为横向参照，不能把不同模型的相同题当成独立题目。

### 4.1 残余失败与方法比较

输出每个模型和方法的六类失败数、未分类数、总失败数。提供两个不同的分母：

- **类别发生率** = 该类判错题数 / 630（仅在评估集合核实时使用完整分母）；
- **失败组成比例** = 该类判错题数 / 全部判错题数（另列未分类比例）。

同一图中不要混用这两个百分比。将 FINDER 与 Vanilla、ACE、HiExp 分别比较，报告绝对数量和百分点变化。按 FINDER 剩余数量排序，同时显示该类别是否已大幅改善、是否出现新失败。类别数减少不代表原有错误都解决：同一题可以改变类别。按模型分别呈现，不用混合总数掩盖模型差异。

### 4.2 同题配对：哪些问题仍在、哪些是新出现的

定义 `F_m` 为某模型某方法明确被判错的 query_id 集合；`U` 为已核对的共同评估 ID 集。对每个 baseline X 与 FINDER 计算：

```python
# 仅在完整性已核对时，允许将非失败解释为判对
fixed = F_X - F_finder
regressed = F_finder - F_X
persistent = F_X & F_finder
both_correct = U - (F_X | F_finder)
assert len(fixed) + len(regressed) + len(persistent) + len(both_correct) == len(U)
assert len(F_X) - len(F_finder) == len(fixed) - len(regressed)
```

若 `U` 或完整性不可靠，改用“基线独有失败标签”“FINDER 独有失败标签”“共同失败标签”，不称错转对/对转错；不报告 both_correct。为类别相同与类别变化生成 6×6 或带 `UNKNOWN` 的交叉表。若完整性已核对，也可扩展为含 `CORRECT` 的转移矩阵。

重点报告：

- FINDER 的残余失败中，有多少是各方法都失败的，有多少至少有一个其他方法答对；
- 对 Vanilla→FINDER：未修复的相同类别、从别的类别变成的新类别、对转错的类别分布；
- 对 ACE 和 HiExp：哪些类别/题型 FINDER 仍然弱于替代方法，哪些仅是单次采样不同；
- 每种原始类别的修复比例 = `基线该类别失败且 FINDER 判对 / 基线该类别失败总数`，并与该类别剩余、转类及新产生的失败区分。

**“其他方法曾答对”是存在成功替代的线索，不是已经知道如何修复。** 可能来自随机性、不同提示、评分器差异或原有信息。不同 backbone 之间更不能当作同模型因果对照。论文每种配置只有一次运行，不能把单题的配对变化直接当成因果影响或可稳定复现的失败概率。若计算区间，只能明确标为对任务抽样的不确定性（按 qid bootstrap，不把重复方法当独立样本）；本轮不要求显著性检验。

建议产出：`failure_counts.csv`、`transitions.csv`、`transition_by_family.csv`、`residual_profile.json`、两张简单图（按模型的失败类别数量、DeepSeek 的配对结果）。

### 4.3 经验覆盖与实际失败的差异

同样统计每个模型的 FINDER/ACE/HiExp 经验条目按六类分类的数量和比例。对 FINDER 额外统计 Find/Verify/Decide 段落及其文字内容，分开记录：固定骨架、自动学习条目（不要把骨架计为学到的条目）。用实际原文及代码验证骨架和条目是否确实进入模型上下文。将每类经验条目占比和残余失败占比并列展示。

但**不能把“该类有经验”直接等同于某一道题拥有适用经验，更不能证明模型采用了它**。也不能从条目数推断信息量或认为某类占比低就应该增加更多条目。后续语义阅读要检查具体操作、前提、适用例外与工具约束。

为每条 DeepSeek FINDER 经验建立索引（ID、阶段、作者分类、脱敏策略摘要、适用前提、建议动作、可用工具、例外、原文哈希）；其他模型在需要对照时按相同方式处理。不要把经验正文中的训练题答案带入测试分析或公开报告。

## 5. FD0-C：从作者的失败解释中寻找反复出现的具体行为

这是本轮的重点。只有六类标签和柱状图，还不能提出一个值得研究的新问题。

### 5.1 阅读原始标签的解释字段（若存在）

先检查 `details.json` 是否真的包含逐题 `reason` 或等价文本、是否存在占位、模型拒绝或仅复述标签。统计可读解释数、缺失数。**如果没有可用解释，直接报告限制，停止在可信的类别与配对层面，不根据标签杜撰错误行为。** 若存在解释，可以由执行本指引的代码大模型在本地阅读；不要把明文测试材料上传至其他 API 或提交到 Git。

选样不靠猜想：以实测 DeepSeek FINDER 残余失败最多的三个类别为主，并覆盖对转错（若可判定）及至少一个其他方法成功的线索。样本数量有限时允许减少，保留已审阅样本的分母。

建议固定 seed `20261202`（或由代码固定的其他种子，先提交再查看解释），用 `SHA256(seed|model|method|query_id)` 排序。计划：

- 每个前三类别随机抽取至多 10 条（30 条）；
- 另外抽取至多 6 个 FINDER 独有/对转错样本、至多 6 个共同失败或其他方法判对的样本，补足覆盖而不重复 ID；
- 另外在其他两个模型的主要残余类别各抽至多 4 条（8 条），用于横向核对，不混入 DeepSeek 主样本统计。

总上限 50 条。先用主样本的前 10–12 条开放式归纳现象，再冻结细分类 codebook，对剩余样本使用同一套规则验证；不要只找支持想法的题。若标签理由长度极长，缩小样本量而不是自动购买大量 LLM 调用。分别标注随机主样本和刻意补充样本，**补充样本不用于估计全体失败比例**。必要时按类别随机分层的样本比例做描述性加权，但不要把小样本频率写成精确总体频率。所有未判断的案例保留。

### 5.2 如何归纳细粒度问题：先记现象，再分类

从 `reason` 的实际文字中提取它声称观察到的具体行为，例如它是否明确说到某个已知对象没有被进一步验证、某段证据被误读、某种查询重复失败、过早或过晚作答等。**这些仅是可能出现的例子，不是预设的研究结论或必须出现的类别。** 以开放编码开始，允许意外问题、多个竞争解释和 UNKNOWN。

每个样本的脱敏记录至少包括：

```json
{
  "case_id": "D-001",
  "model": "deepseek",
  "method": "finder",
  "author_family": "SR",
  "pair_outcome_status": "verified_persistent_or_regressed_or_unknown",
  "observed_claim": "作者标注声称的具体行为；不写题目、答案、真实人名",
  "reported_available_information": "解释明确提及的当时信息；不明确则 unknown",
  "candidate_subtype": "开放编码后冻结的类别",
  "alternative_explanations": [],
  "matching_entry_ids": [],
  "coverage_status": "explicit|partial|none_found|not_applicable|unknown",
  "feasibility_with_original_tools": "yes|no|unknown",
  "evidence_level": "L1_annotation_only",
  "missing_evidence": [],
  "source_row_hash": "..."
}
```

不要让示例 JSON 中的 `SR` 或其他值变成默认结论。若无法确定行为和状态，使用未知。对于每种候选子类，要有能区分它与相邻问题的可操作定义、至少一个支持例、一个反例或边界例，并记录没有覆盖到的样本。允许同一失败有多个线索，但对“主要子类”的频率必须唯一编码或显式未知；不要把多标签计数相加冒充失败题数。

特别区分以下问题，不需要所有样本都归入这些桶：

| 要辨别的问题 | 需要什么证据 | 不能怎样下结论 |
|---|---|---|
| 原有经验缺少修正办法 | 解释中有足够的失败行为/场景细节；查阅完整骨架与手册，确实找不到相关行动 | 只因类别没有对应条目就认定经验缺失 |
| 已有经验涉及此问题，但适用性不明确 | 找到具体条目和条件，明确可观察状态有何歧义 | 用笼统主题相似性代替操作匹配 |
| 已有经验可能没有落实 | 实际轨迹证明当时满足条件、建议动作可执行，却采取其他动作 | 只有作者标签就断言模型违反经验；或只凭模型自述 |
| 工具、信息或预算限制 | 原始工具能力、实际返回、失败位置或预算记录支持该解释 | 将所有检索失败都归为模型知识不足 |
| 证据理解、对象匹配、最终答案形式、评分 | 可见材料与实际答案/评分分别核对 | 将判错等同于推理错误，或将格式改善冒充研究能力提升 |
| 不确定/多原因 | 证据不足或存在多种竞争解释 | 为追求好看的归因图强制决定 |

**在 FD0 中，通常最多能判断前两项的文本层面，其他项只标为候选。** 特别是没有原始轨迹就无法验证“经验被看见但没有执行”“工具实际上返回了什么”“增加某个工具一定会救回此题”。不要把作者用事后答案做出的解释，当成执行器当时可获得的先验信息。

### 5.3 交叉核对与反例

完成第一轮语义分类后，按固定顺序重新审阅至少 8 条（含支持、相邻和未知例），尽量隐藏此前的标签与结论，记录分歧。若由同一代码模型完成，这只是自检，不是独立人工复核。若两种解释都有依据，保留分歧。不要为了分类一致率删掉争议例。

对有希望的子类检查：

- 是否在不同 query_id 重复出现（不是同一题四方法或多个模型重复计数）；
- 是否包含原来就有的未修复失败，以及可能的新退化；
- 经验已有类似建议时，标签中的行为是否真的与其条件/动作对应，还是作者标签只说到了同一大类；
- 是否存在同样做法却有成功可能的反例（仅在有可信证据时报告）。如果成功轨迹未公开，则写明无法观察正例，不能编造。

最终输出 `reason_review.redacted.jsonl`、`subtype_counts.csv`、`experience_inventory.redacted.jsonl`、`coverage_review.csv` 以及 `qualitative_findings.md`。文本以可解释的失败机制为主，不是把作者理由简单重新分类成另一组抽象术语。

## 6. FD0-D：形成研究问题清单，而不是发明算法

综合全量配对统计、逐题原因解释、手册和代码。最多提出 3 个候选问题（可以为 0），按实际证据排序。每个问题用一页左右的自然语言说明：

1. **发生了什么？** 用通俗描述明确状态、动作和失败后果；不写泛泛的“推理能力不足”。
2. **发生得多吗？** 写明对应大类的全量数量、可审阅样本中具体行为的数量/分母、独立题目数、是否跨模型、抽样与未知限制。不能用大类数充当细类发生数。
3. **为什么值得研究？** 是否已有其他方法在同题判对的线索？原有经验写了什么？是否可能是工具、预算或评分等替代解释？当前已确认什么、什么还没有确认？
4. **怎样最低成本验证？** 给出一个能证伪该解释的具体测试、同一模型和输入下的最小修正、必要对照、预期观测与停止条件。不写完整算法。若现有机制已解决该问题或问题只是环境限制，明确标出。
5. **如果验证成功，可能属于哪类研究？** 经验构造、经验使用、环境/工具、决策控制、评价或其他。不要强行向经验学习归因。

使用以下证据分级（不要以级别伪装因果识别）：

| 级别 | 实际拥有的证据 | 可说的结论 |
|---|---|---|
| L0 | 只有六类标签计数 | 某类判错现象普遍或突出 |
| L1 | 标签原因解释和原经验/代码 | 作者标注中重复出现的候选具体行为；文本上可能未覆盖/已覆盖 |
| L2 | 真实执行轨迹与实际工具返回 | 在具体状态观察到的失败行为；有竞争解释 |
| L3 | 同状态下原做法与最小替代做法实测 | 某个局部动作在该开发案例可改善，仍需独立泛化验证 |
| L4 | 预先固定的独立任务与合理对照 | 初步的跨任务性能/成本证据 |

FD0 不会凭空达到 L2/L3。一个高频 L1 问题可以值得验证，但不是已经确认可修复。优先考虑至少 3 个不同题目出现同类具体描述、至少有一个合理反例检查、能明确用小干预区分竞争解释的问题。这个数量只是选择下一步验证的参考，**不是入场门槛**；若只有 1–2 个清楚案例，仍交付并称个案，不因样本不足而停在数据准备阶段。若没有任何可明确的具体行为，也如实交付。

在推荐任何方向前，对该具体行为补做小范围文献/上游代码检索：它是否已被 FINDER 自己处理？原始 BrowseComp-Plus 是否已有相同工具或验证方案？是否有其他针对该实际问题的现成方法？仅需寻找最近邻工作，记录标题、链接和差别。不要提前为了声称创新而罗列几十篇论文，也不保证绝对新颖性。

## 7. FD1：怎样进一步取得真正的失败轨迹（只提交计划，待用户批准）

FD0 结束时写一份与实测结果相关的 `next_step_proposal.md`。不要自行执行此节。优先选择证据最强的 1–2 个候选问题，不要先确定要修改哪种经验。以下是可按证据选择的验证路线。

### 7.1 首选：使用真实 FINDER 轨迹

检查作者是否后来发布了原始轨迹或可匿名核查的执行日志；如无，明确“原论文真实轨迹未公开”，不能把其他数据集轨迹称为 FINDER 原始轨迹。可以建议向作者申请研究访问，但本项目不假设已经取得。

如用户批准少量实际运行，使用官方 100 道验证题（不是 100 道学习题，更不是根据测试失败 ID 精选的题），固定一批 3–4 道起始题，按照哈希顺序随机选择；不根据运行结果更换样本。允许在预先声明的类别相关、只依赖题面特征的开发子集开展机制观察，但不能用隐藏答案或论文测试失败 ID 筛题。先运行冻结的 DeepSeek FINDER 原经验（不额外加建议、不打开隐藏信息、不在评估中更新手册），每题最多一次完整首次尝试；必要的少量独立重复需另计预算。没有失败就如实报告，并提出是否应继续，而不是故意削弱模型。原论文评估配置由已固定的代码和论文核对：单 search 工具、Qwen3-Embedding-8B、top-5、512-token 片段、50 次搜索和 50 轮上限。若为快速探索降低预算，需要明确标为不同配置，预算耗尽与行为失败分开，不能把缩短预算制造的失败解释为原论文瓶颈。

真正运行前才下载大资源（先列清单和体积，检查磁盘/RAM/GPU、环境、估计时间）：

- <https://github.com/larryinx/finder> 的 README、`uv sync`、`scripts/venv_prep/prepare.sh`、`scripts/data_prep/prepare.sh`、`scripts/ttl/eval_experience.py`；
- 官方 corpus `Tevatron/browsecomp-plus-corpus`、官方 Qwen8B embedding 权重和对应 FAISS 索引（以固定上游脚本中的实际下载源和 revision 为准），核验官方 tokenizer 与切片配置；
- 检索服务示例是上游 `third_party/BrowseComp-Plus/searcher/mcp_server.py`，先做小规模 smoke 和返回结果一致性检查。不要默认所有机器都能轻松运行完整 8B，也不要静默换为 BM25/其他小型 embedding/在线网页搜索却声称复现 FINDER。

若本机不足以运行，提出可接受的替代环境及实际限制，由用户决定；此时 FD0 已有成果，不因部署问题强行重试或占用大量时间。

### 7.2 备选：官方 BrowseComp-Plus 真实轨迹只用于机制的旁证

官方项目 README 的 `Downloading Trajectory Data` 和 <https://huggingface.co/datasets/Tevatron/browsecomp-plus-runs> 提供其他搜索模型的执行轨迹。这不是 FINDER 的轨迹。先核对实际文件列表、许可、revision、体积、可用标签。若有低成本必要，可仅下载与同一检索器相关的一个官方文件，使用官方解密脚本在本地提取未用于学习的验证题轨迹；不要为了读少量轨迹默认下载全部巨型文件，不要在 Git 提交解密内容。依据官方划分选样，不以 FINDER 测试失败 ID 为选择条件。原始题目答案只供隔离的事后诊断和评分。它可提供同一类搜索困难是否真实发生的旁证，但不能证明 FINDER 在某道题失败的机制，也不能把不同模型的轨迹当成 FINDER 成败对比。

### 7.3 得到轨迹后怎么诊断

在每条首次轨迹封存后再进行离线诊断。保存题目 ID、真实消息、搜索查询、工具返回、可见文档 ID、截断位置、模型最终答案、工具/轮数/费用以及评分；原文仅本地保存。逐步核对：

- 该步之前模型知道什么？哪些事实当时并不可见？
- 做了哪个具体动作？工具返回什么？问题出在哪一步或哪几步？
- 原有经验是否适用于这个状态？动作能否执行？是否有替代解释？
- 在不利用标准答案、未来轨迹、gold docid 的情况下，是否可以根据当时状态提出一个可执行的替代动作？

对最多 2–3 个有清楚依据的失败状态，先冻结共同前缀、替代动作及评价标准，再尝试有限的真实局部对照：同样的信息/工具/预算下原方法继续 vs 最小修正，最多 1–3 次新增工具动作；若要增加工具，须额外比较“只加工具”与“同工具加提示/策略”，不能混为经验收益。若只是提示修正，直接使用最小自然语言修改，暂不实现自动学习算法。比较真实新增事实、正确性、无据作答、是否减少无效动作、成本，并保留已经有充分证据的正常停止对照以检查退化。先不必做严谨因果实验，只要有真实行动反馈和明确的限制。

只有局部行为可改善时，才讨论是否有机会从历史经验自动学习此类修正。若原方法本来就能处理或修正不改变结果，停止对应假设。不得为了证明某一方法不断改写同一案例。

### 7.4 DeepSeek 使用规则（FD1 获批准后才适用）

用户提供 `api.txt`，仅本地程序读取。使用 <https://api.deepseek.com> 官方 OpenAI-compatible 接口（若文件明确提供不同官方兼容 endpoint，验证后使用），通过 `/models` 和官方文档核实可用型号、功能和价格；优先可访问的高能力模型（若 `deepseek-flash` 是与论文较接近且可访问的模型，优先此配置）。不要凭名字假定与论文模型版本完全一致；记录返回 `model` 与 fingerprint、thinking 设置和输出上限。原论文由其他模型评分时，本地可以统一替换为 DeepSeek，标明评分器变化，不声称精确复现。所有 actor、诊断/评分、重试计费同一预算。

DeepSeek 官方资料：<https://api-docs.deepseek.com/quick_start/pricing/>、<https://api-docs.deepseek.com/guides/thinking_mode>。使用同一模型与工具能力，不随实验组切换；工具调用保留完整历史消息及官方要求的 `reasoning_content`，但不公开推理内容。模型响应只需简单可靠格式，先用工程样本验证解析；如采用 JSON mode，提示明确包含 JSON 并校验官方限制；别让生成格式失败和输出截断成为主要“研究失败”。遇到截断、网络、评分异常要独立计数，绝不算成普通错误机制。

每次请求前依据实际官方计价、输入 token 上界和最大输出预留预算；全局并发 ≤2；请求发出前持久化费用预约、完成后按 usage 结算，未知回执保留预约。记录 cache hit/miss、输入、输出（含推理，不重复计费）、时间、角色、请求/响应 ID、finish_reason、估算费用。API 密钥绝不记录。设置总 deadline、每调用超时和重试上限，达到任一上限停止新请求。把完整已完成与中断状态都保留。不要自动启动下一阶段。

## 8. FD0 的必须交付物

按下面清单创建文件，任何因资料缺失无法生成的统计应输出带明确状态的文件而非伪造结果。

| 文件 | 内容 |
|---|---|
| `README.md` | 项目目的、安装、复现命令、数据来源、当前阶段、结果入口 |
| `docs/FINDER_FAILURE_ANALYSIS_GUIDE.md` | 本指引 |
| `protocol/fd0/sources.lock.json` | 上游 commit、数据 revision、文件 SHA-256、版本、许可与链接 |
| `protocol/fd0/analysis_plan.json` | 研究问题、配对规则、样本顺序、种子、分母、未知处理、费用/时间上限（分析前冻结） |
| `protocol/fd0/schema_mapping.json` | 实际数据字段及归一化规则 |
| `protocol/fd0/reason_codebook.md` | 开放编码过程、冻结子类定义、反例、限制 |
| `reports/fd0/inventory.json`、`reconciliation.md` | 全量数据盘点与对账 |
| `reports/fd0/failure_counts.csv`、`transitions.csv`、`transition_by_family.csv` | 全量失败类别与同题配对统计 |
| `reports/fd0/residual_profile.json` | 剩余失败、共同失败、替代方法可能成功、对转错等概要 |
| `reports/fd0/experience_inventory.redacted.jsonl`、`coverage_review.csv` | 经验及骨架与实际问题的对应证据 |
| `reports/fd0/reason_review.redacted.jsonl`、`subtype_counts.csv` | 原作者解释的脱敏案例、细类统计、抽样分母与未知项 |
| `reports/fd0/qualitative_findings.md` | 具体候选问题、支持例和反例、证据等级与未验证事项 |
| `reports/fd0/research_candidates.md` | 0–3 个值得验证的问题、理由、竞争解释、最小试验、最近邻工作 |
| `reports/fd0/next_step_proposal.md` | 是否建议 FD1、资源、任务/调用上限、预期可验证的现象、费用建议；待用户确认 |
| `reports/fd0/summary.md` | 中文通俗总结：真实统计、代表现象、当前不确定性、明确下一步判断 |
| `reports/fd0/cost_summary.json` | 本阶段 0 模型调用、0 tokens、US$0；下载体积、分析时间、CPU/内存等 |
| `reports/fd0/manifest.json` | 可发布文件哈希及复现脚本版本 |
| `project_state.json` | `completed_stage: FD0`（如部分完成则如实标注）、`next_stage: FD1` 或 null、`next_stage_authorized: false` |

报告中的案例要脱敏但有内容：至少能看懂发生的状态、行为与后果、为什么可能有其他解释，不要只剩下“SR 错误”“模型没做好”。公开案例 ID 用自定义 `D-001` 等，具体 qid 映射和原文哈希本地保存；汇总表可公开。如果担心来源难核验，发布复现脚本及上游文件/行哈希，不复制题意、答案或原始理由。数据卡许可允许引用已发布的公开标签，但本项目为减少 benchmark 内容暴露，默认不复制完整明文材料。

## 9. 实现、测试与 GitHub 发布

建议用 Python CLI 实现：`download_public.py` → `normalize_labels.py` → `verify_counts.py` → `analyze_transitions.py` → `analyze_coverage.py` → `sample_reasons.py` → 本地语义阅读及保存 → `export_reports.py` → `verify_release.py`。实际脚本可合并，但要在 README 提供从空目录运行的准确命令；不要把本指引的示意文件当成已经存在的程序。所有自动生成统计可离线从冻结数据重建，语义判读单独保存并明确人/模型来源。

必须至少写下列小测试（合成 ID 即可，不调用 LLM）：

- 完整、缺失、重复、冲突与未知标签；缺失标签不自动变成成功；
- 4 类同题结果转移分母和净变化恒等式；同题类别变化；
- 不同模型/方法/层级不混淆；无标签模型不计 0 失败；
- 经验类别分母、抽样确定性、主样本和补充样本的区别；
- 受保护内容和密钥不会出现在发布文件中；
- 在相同输入下重新运行汇总得到相同统计及哈希（时间戳字段另处理）。

目标仓库为 `https://github.com/ChenKaichen-SCUT/Experience-Learning`。检查当前 remote 和 Git 状态；若目标是空仓库，可初始化并正常推送 `main`，若已有内容则基于当前远端正常提交，不强制覆盖。用户提供的 GitHub 凭据仅通过现有登录机制使用；不将凭据写入文件或提交。提交分析计划与代码，再提交结果，保留可核验的 commit。只显式暂存允许公开的代码、协议、图表和脱敏报告；运行密钥/明文检查及 `git diff --cached`。推送后验证远端 commit 和报告哈希（若没有权限则如实告知，不声称上传成功）。

本阶段不运行外部 API。不自动训练、更新作者手册或尝试新算法。FD0 结束立即停在用户确认点。

## 10. 交给用户的最终总结：只回答真正重要的问题

用易懂的中文，不要先给出一堆专业缩写。最终回答应该包含：

- 公开标签实际能分析多少？论文成绩和失败数是否对上？
- FINDER 最常见的剩余失败是什么？相比不用经验以及其他方法，哪些确实变少、哪些仍在或新增？
- 作者解释中有哪些具体行为重复出现？展示 2–4 个脱敏代表例（若没有可信例子则明确没有），不要只展示支持一个方向的例子。
- 哪些属于“手册没说”，哪些是“手册已有但原因未知”，哪些可能是工具、推理、预算或评分问题？
- 哪一个问题最值得下一步用实际轨迹验证？为什么？最便宜的实测是什么？如果证据不足，明确说明缺什么。
- 当前能否认定某个问题确实可以解决？没有实际干预证据，就不要回答“已解决”。
- 完成与缺失的材料、实际时间/费用、远端提交与报告链接。建议后续 API/资源预算，等待批准。

**验收标准不是必须找到一个创新点，而是得到一份可复核的真实失败图谱和清楚的研究取舍。** 如果最终主要发现是工具或信息瓶颈、已有经验已经覆盖、标签不足以确认具体原因、或者找不到值得继续的重复问题，这些也是有效的研究结果。请不要为了给出正面结论而制造新的假设、修改实验条件、偷看封存题或选择性呈现结果。

---

## 参考资源

- Li et al. (2026), [FINDER 论文](https://arxiv.org/html/2611.35455v1)，尤其 §3 的失败分析、§6 的残余类别和配对分析、Appendix C 的标注方法、Limitations。
- [FINDER 官方代码](https://github.com/larryinx/finder)。
- [FINDER 经验和失败标签发布包](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts)。
- [BrowseComp-Plus 官方代码与文档](https://github.com/texttron/BrowseComp-Plus)。
- [BrowseComp-Plus 题库](https://huggingface.co/datasets/Tevatron/browsecomp-plus)（FD0 只需 ID）。
- [BrowseComp-Plus 官方历史轨迹](https://huggingface.co/datasets/Tevatron/browsecomp-plus-runs)（待批准的旁证来源，非 FINDER 轨迹）。

