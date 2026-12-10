# FINDER 公开失败调查

## ExpeL-9 · 从真实成功续程学习任务进展

从 20,892 个历史可见状态中，为 9,060 个重建出最短已见成功距离。在 N 组同游戏、同深度的非终止状态上，观察后的距离模型排序一致率为 79.51%。在 58 个游戏的 86 对候选中，执行前进展排序为 64.80%。两侧均收到其他反馈时，进展模型比即时风险排序高 26.07 个百分点。N 组没有一对候选在两侧各有两条成功见证，不能据此认定进展标签已稳定或在线成功率已提高。本轮未调用 Qwen，未执行环境。[研究报告](experiments/expel_9/outputs/EXPEL_9_REPORT.md) · [失败调查](experiments/expel_9/outputs/EXPEL_9_FAILURE_INVESTIGATION.md) · [分组统计](experiments/expel_9/outputs/STATISTICAL_TABLES.zh.md) · [数据、模型与复现](experiments/expel_9/README.md)

## ExpeL-8 · 真实后续执行与候选动作的任务价值

从 2,419 条不同历史路径重建 28,008 个条件内续程。在 N 组 65 个提供有效对照的游戏、172 对同状态候选中，仅按行动风险、直接任务价值、联合价值的游戏等权排序一致率分别为 63.56%、60.57%、63.26%。联合方法在即时反馈类别相同的 100 对中达到 71.67%，但主验证相对风险排序没有可靠改善。未启动在线任务验证，新增 Qwen 调用和环境执行均为零。[研究报告](experiments/expel_8/outputs/EXPEL_8_REPORT.md) · [失败调查](experiments/expel_8/outputs/EXPEL_8_FAILURE_INVESTIGATION.md) · [逐对数据](experiments/expel_8/outputs/candidate_value_comparison.csv) · [模型与复现](experiments/expel_8/README.md)

## ExpeL-7 · 从真实状态转移预测行动效果

在 390 个旧游戏中核验出 20,502 条规范状态转移。使用当前观察和完整历史后，128 个 N 游戏的游戏等权 Brier 从 0.1080 降至 0.0682。对同一状态下具有不同实际效果的候选动作，M2 排对 152/156，游戏等权一致率为 96.32%，静态情境 M0 为 90.50%。四项离线推进条件均达到。在另外 424 个终局成败不同的历史分叉中，按 M2 较低风险只选对 224 个最终成功分支。本轮未调用 Qwen，未执行环境。[研究报告](experiments/expel_7/outputs/EXPEL_7_REPORT.md) · [失败与适用边界](experiments/expel_7/outputs/EXPEL_7_FAILURE_INVESTIGATION.md) · [工程回归](experiments/expel_7/outputs/engineering_fix_report.md) · [模型、数据与复现](experiments/expel_7/README.md)

## ExpeL-6 · 从真实成败分叉学习决策经验

从旧开发游戏的 424 个不同决策对照中，按事前规则选取 83 个，由冻结模型各学习一次。在 32 题配对诊断中，原静态 P1、每步仅加分析、分析时加入经验分别成功 18、17、15 题。经验组解出了两道前两组均失败的题，但相对仅加分析有 2 题转胜、4 题转败，未达到推进门槛。全部 64 条新路径已留存，未扩大实验。[研究报告](experiments/expel_6/outputs/EXPEL_6_REPORT.md) · [六道胜负变化的原因调查](experiments/expel_6/outputs/EXPEL_6_FAILURE_INVESTIGATION.md) · [逐题胜负](experiments/expel_6/outputs/task_comparison.csv) · [代码与核验](experiments/expel_6/README.md)

## ExpeL-5 · 当前决策所需的局部经验

固定同一历史来源和第三步状态，在 48 个诊断游戏上，静态对照、完整历史、局部历史分别成功 30、28、29 题。20 题收到严格子片段，28 题的示例与完整历史逐字相同。局部方法只恢复了 1 题静态对照原本能完成的游戏，没有解出任何两种对照均失败的游戏。未达到相对两组均净增 5 胜的推进门槛，保留的 63 题未启动。[研究报告](experiments/expel_5/outputs/EXPEL_5_REPORT.md) · [真实缺陷调查](experiments/expel_5/outputs/EXPEL_5_FAILURE_INVESTIGATION.md) · [逐题结果](experiments/expel_5/outputs/task_comparison.csv) · [代码与复现](experiments/expel_5/README.md)

## ExpeL-4 · 第三步的动态经验选择

在 221 次同状态真实干预中，引入历史示例使 13 题转胜、22 题转败。在另外 128 个独立游戏上，动态可拒绝策略与仅用 P1 及原静态示例都为 78 胜，完整 ExpeL-P1 为 69 胜。加入前三步观察后，强制策略在 24 题更换了历史，只有 1 题转胜、1 题转败。动态拒绝比固定同使用率随机名单多 5 胜，相对全部同规模随机名单的期望多 1.57 胜，条件双侧 p = 0.451。尚未证明动态策略能稳定选对经验或提高相对静态对照的成功率。[研究报告](experiments/expel_4/outputs/EXPEL_4_REPORT.md) · [真实缺陷调查](experiments/expel_4/outputs/EXPEL_4_FAILURE_INVESTIGATION.md) · [逐题比较](experiments/expel_4/outputs/task_comparison.csv) · [代码与复现](experiments/expel_4/README.md)

## ExpeL-3 · 基于真实使用反馈的经验选择

在 262 个已有游戏上封存预测后回放真实胜负。固定第一示例位置，允许情境反馈策略拒绝召回，使两个跨集合方向都比强制使用多完成 13 题。合计 156 胜，静态对照为 162 胜，完整 ExpeL-P1 为 133 胜。核验覆盖 1,604 个不同历史干预、两个方向的分组五折及 192 个采样配置。本轮新增环境尝试为零。[研究报告](experiments/expel_3/outputs/EXPEL_3_REPORT.md) · [真实失败调查](experiments/expel_3/outputs/EXPEL_3_FAILURE_INVESTIGATION.md) · [学习与成本曲线](experiments/expel_3/outputs/feedback_collection_cost.png) · [代码与复现](experiments/expel_3/README.md)

## ExpeL-2 · 成功经验的可迁移性与适用条件

固定 17 条 P1 规则，对 1,167 个历史轨迹与目标任务的组合分别实测两个示例位置。保留原召回位置和同伴后，历史替换在 valid_unseen 的 102 题中转胜 6 题、转败 23 题，在 valid_seen 的 103 题中转胜 18 题、转败 15 题。静态示例顺序分别贡献净 −5 和 −10 题。全部 27 条成功轨迹都在不同目标上产生过正迁移和负迁移。[研究报告](experiments/expel_2/outputs/EXPEL_2_REPORT.md) · [真实缺陷调查](experiments/expel_2/outputs/EXPEL_2_FAILURE_INVESTIGATION.md) · [完整矩阵](experiments/expel_2/outputs/transfer_matrix.csv) · [复现与核验](experiments/expel_2/README.md)

## ExpeL-1 · 经验更新协议与任务迁移

在同一份历史数据上明确操作语法后，18 次成败比较中实际写入的提议从 6/62 增至 55/65。仅规则组在已知 134 题诊断集从 60 胜增至 83 胜，在独立 128 题 valid_seen 集从 74 胜变为 79 胜，后者配对区间跨零。完整 ExpeL 在两组游戏分别为 61 → 61 胜和 75 → 72 胜。本轮共新增 908 次正式游戏尝试。[实验报告](experiments/expel_1/outputs/EXPEL_1_REPORT.md) · [真实失败调查](experiments/expel_1/outputs/EXPEL_1_FAILURE_INVESTIGATION.md) · [逐题结果](experiments/expel_1/outputs/task_comparison.csv) · [复现与原始记录](experiments/expel_1/README.md) · [项目研究原则](AGENTS.md)

## ExpeL-0 · 本地冻结 Qwen3-8B 的 ALFWorld 经验学习

用 ALF1 的 90 条历史轨迹提炼 6 条规则，在 134 个独立游戏上完成 536 次首次尝试。无学习、仅召回、仅规则、完整 ExpeL 分别成功 78、64、60、61 题。完整方法相对无学习下降 12.69 个百分点，22 题转胜、39 题转败。恢复官方示例长度筛选后，完整方法成功 66 题。调查追溯了 16 次未能写入规则的成败比较、重复观察导致的提前终止，以及一条环境确认获胜却省去放置步骤的清洗示例。[实验报告](experiments/expel_0/outputs/EXPEL_0_REPORT.md) · [真实缺陷调查](experiments/expel_0/outputs/EXPEL_0_FAILURE_INVESTIGATION.md) · [逐题结果](experiments/expel_0/outputs/task_comparison.csv) · [原始日志与复现入口](experiments/expel_0/README.md)

## FD7 诊断与修复一致性验证

三条历史回复都因过早结束而漏发搜索。人工参考保住正常路径，并在两道封存题的真实续跑中恢复了有据的可见正确答案。针对同一个来源反复改进时，普通方法 B、旧显式诊断 D、新一致性方法 R 各有 0、5、2 个候选恢复了来源分发，通过全部保护检查的均为 0 个。三组都写出了真实可用的阅读工具；D 与 R 在两道阅读迁移题上都答对。按事前条件，新题首次执行未启动。FD7 已封存。[中文报告](reports/fd7/summary.md) · [逐案证据](reports/fd7/qualitative_cases.md) · [费用与用量](reports/fd7/cost_summary.json) · [复核入口](reports/fd7/README.md)

## FD6 从真实失败中选择改经验、写工具、改流程或保持原状

普通自主改进 B 和诊断驱动改进 C 都写出了实际可用的阅读工具，在一道封存的历史迁移题和一道独立新题上各自取得有据救回。四道独立题共 24 次首答，原版 O 和仅允许改文字的 A 各对 3 道，B、C 各对 4 道。B 共用 59 次工具操作，C 用 84 次。人工阅读器和临时 Python 也能救回同一题。两个旧题和一个新题出现了工具请求尚未分发、普通终答为空的故障，模型没有为此产出流程补丁。全程 805 次 DeepSeek 请求，费用 US$1.653882054。[中文研究报告](reports/fd6/summary.md) · [具体成败过程](reports/fd6/qualitative_cases.md) · [模型生成的资产](reports/fd6/asset_manifest.json) · [费用](reports/fd6/cost_summary.json) · [研究取舍](reports/fd6/next_direction.md) · [执行与复核入口](reports/fd6/README.md)

## FD5 新开发题的阅读与经验对照

FD5 已完成 6 道新验证题、18 条首次完整尝试。两项主比较各有 5 对同对、1 对未知，观察到的正确率救回和退化均为 0。B 的两条上游兼容评分缺普通可见终答，严格口径下 C−B 为 3 对同对、3 对未知。另在两个同题真实前缀完成 6 条续跑。总费用 US$0.472469754。 [主实验结果](reports/fd5/summary.md) · [真实成败过程](reports/fd5/qualitative_cases.md) · [研究取舍](reports/fd5/research_candidates.md) · [费用](reports/fd5/cost_summary.json)

## FD4 历史结果

**FD4 已封存。** 调查比例题中，仅能搜索的原版答错；开放阅读后，模型自主读到正确调查的正文并有据答对。电视剧题的替代查询找到了摄影师首作的一个真实例子，但两版都未答对剧名。两道成功保护题均保持正确。共 4 组同前缀配对，0 组未知，DeepSeek 新费用 US$0.061043232。[FD4 中文报告](reports/fd4/summary.md) · [四个真实案例](reports/fd4/qualitative_cases.md) · [研究取舍](reports/fd4/next_direction.md) · [协议与复核](reports/fd4/README.md)

## FD3 历史结果

**FD3 已完成采集并封存。** 原版恢复 50 搜 / 50 轮，在 7 道验证题取得 4 对、2 错、1 次截断。实际从两道错题和一道成功题的同一前缀运行了六条续跑，一组同错、一组同对、一组因终答截断无法判断。两道原版错题均未观察到有据救回。研究中发现一篇被召回 47 次的调查，所求数字始终在模型可见窗口之后。本轮 DeepSeek 费用 US$0.330942714。[FD3 中文报告](reports/fd3/summary.md) · [逐案证据](reports/fd3/qualitative_cases.md) · [研究取舍](reports/fd3/research_candidates.md) · [复核说明](reports/fd3/README.md)

## FD2 历史结果

**FD2 已完成。** 用原版 Qwen3-Embedding-8B 实际执行 FD1 的四条查询。三条点名查询找到了同一篇独立职业报道，四条均未补上指定的亲属任职、童年参演或特定时期的职务。随后在同样三道开发题上从头运行原版 FINDER 与加一条临时查证提醒的版本。两版均答对三题，各搜了 36 次与 33 次。身份有据之后，三题的解释仍各有未查实的细节。六条轨迹及评分已封存，DeepSeek 费用共 US$0.143473092。[FD2 中文报告](reports/fd2/summary.md) · [逐题案例](reports/fd2/qualitative_cases.md) · [复核说明与上游归属](reports/fd2/README.md) · [费用账本](reports/fd2/cost_summary.json)

## FD1 历史结果

**FD1 已完成。** 6 道验证题的 12 条官方外部轨迹，提供了 4 组同题一对一错、1 组双对、1 组双错。另用 DeepSeek 在四个真实前缀各做了一次无手册与完整 FINDER 手册对照。在同一份具名职业资料前，两种条件有一次选了不同的下一步。8 个主体决策尚无新检索回包。按实际 token 回执核算，新增费用 US$0.011083854。[FD1 中文结论](reports/fd1/summary.md) · [六道题的过程对照](reports/fd1/qualitative_cases.md) · [两个研究问题](reports/fd1/research_candidates.md)

FD1 的运行命令、统计分母、逐步证据、费用和完整性核验见 [复核说明](reports/fd1/README.md)。

## FD0 历史结果

FD0 已完成。用作者发布的失败标签核对同一道题在不同方法下的结果，再回到冻结手册，检查哪些建议确实已写在里面。

**DeepSeek FINDER 的 250 道错题中，173 道被标为搜索与检索失败；87 道相同题目在三个模型上都获这个标签。** 作者发布的 4,451 条错题记录均无逐题理由，因此尚无法识别反复出现的具体错误动作或验证任何改法。研究结论、四道脱敏例和证据缺口见 [中文总结](reports/fd0/summary.md)。

| 想核查的内容 | 入口 |
|---|---|
| 630 道题的分母、论文差异、两组 ACE 缺口 | [数据对账](reports/fd0/reconciliation.md) |
| 各类错题占全部题目和占全部失败的比例 | [失败数与两种分母](reports/fd0/failure_counts.csv) |
| 9 组同模型比较、逐类转移及修复比例 | [同题结果](reports/fd0/transitions.csv) · [转移矩阵](reports/fd0/transition_by_family.csv) · [类别流入流出](reports/fd0/family_flows.csv) |
| 三模型共同题、四法共同失败与其他方法判对 | [剩余失败分解](reports/fd0/residual_profile.json) |
| 失败解释可得性、个案、原有建议的适用条件 | [定性审阅](reports/fd0/qualitative_findings.md) · [手册索引](reports/fd0/experience_inventory.redacted.jsonl) |
| 值得取证的问题、最近邻工作、最低成本验证 | [研究问题](reports/fd0/research_candidates.md) · [待批准的下一阶段](reports/fd0/next_step_proposal.md) |
| 协议、来源、费用与发布完整性 | [预先冻结的计划](protocol/fd0/analysis_plan.json) · [版本与哈希](protocol/fd0/sources.lock.json) · [成本](reports/fd0/cost_summary.json) · [发布清单](reports/fd0/manifest.json) |

## 在独立目录复算原版 FD0

需要 Git 和 Python，本文实际使用 CPython 3.13.12。以下命令从空的项目目录开始。若已克隆，跳过第一行。安装依赖只用于公共文件下载、Parquet 列裁剪及画图。所有再计算都在本机完成。

```powershell
git clone https://github.com/ChenKaichen-SCUT/Experience-Learning.git .
git switch --detach 701471632ad9f9a33f3ddeea120051f90f5ee088
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts/download_public.py
.\.venv\Scripts\python.exe scripts/analyze.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe scripts/verify_release.py
```

macOS / Linux 使用 `.venv/bin/python`。若本地到 Hugging Face 主站连接超时，下载命令可加 `--hf-endpoint https://hf-mirror.com`。首次分析从镜像取得固定修订，再向官方主站逐一核对全部 59 个文件的 Git blob 和字节数。六个官方题库分片每次复现只需传输 65,668 字节的页脚和 ID 列数据。手册、标注、原始题号、行哈希映射和上游只读代码全部在被 Git 忽略的 `.local/`。

下载完成后可以离线重跑分析。另一个干净项目副本从 Hugging Face 主站重新下载，在相同 Python 环境中生成的 16 份报告文件逐字节一致。脚本检查上游提交、文件内容和题号指纹，重建归一化表、统计 CSV、图、对账文档及脱敏结果例。中文语义笔记单独保存在 [经验审阅底稿](protocol/fd0/entry_notes.json)，以原条目 ID 连接，输出同时附原文哈希。没有逐题理由，行为案例 JSONL 为合法空文件。只有题号列未取得时，可先下载 `--part artifacts` 和 `--part code`，再执行 `scripts/analyze.py --without-ids`，集合差集会写入 `.local/partial_fd0/`。

`verify_release.py` 对所有发布文件逐字节核对（清单自身除外），同时检查数据输入、敏感路径、密钥特征和受保护原文。图像字节也纳入校验；其他系统的图形库或字体渲染器若生成不同图像，可对照同一份清单单独核验 CSV、JSON 和对账文档。常规复现使用已提交的清单和来源锁。合成测试无需网络或密钥。

## 怎样读数据

- SR 为搜索与检索，EM 为对象对应，EG 为证据支撑，PC 为过程控制，CH 为约束处理，IP 为信息处理。每条判错轨迹最多有一个主要类别。一条分类失败保留为 UNKNOWN。
- `CORRECT` 表示原实验判对，只在对应配置对账通过时使用。`UNLISTED` 表示缺少失败标签。DeepSeek ACE 与 Qwen3.6 ACE 的未列题目，无法逐题确认全部判对。部分矩阵只覆盖两个失败集合的并集。
- `failure_counts.csv` 的 `listed_incidence_pct` 以全部 630 题为分母，`failure_composition_pct` 以该配置的已列失败为分母。`family_flows.csv` 的变化量是 FINDER 减基线；论文图 3(a) 的“失败减少”取相反方向。百分比变化以百分点计。
- 论文每个配置只跑一次；相同题的多个模型和多个方法属于配对观测。测试汇总只用于提出研究动机。后续 FD1 的行为审阅使用了独立验证集。

## 来源与归属

轨迹类别和经验材料来自 Yinxi Li 等人的 FINDER 发布包，许可 CC BY 4.0。本项目新增归一化、配对统计、匿名化描述及中文解释。原作者的经验全文、测试题、答案、标注原文和判分日志均未随仓库分发。[原论文](https://arxiv.org/html/2611.35455v1) · [数据与许可](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts) · [固定源码](https://github.com/larryinx/finder/tree/5ec44da85fc3a98463c8326cd0fd6e82a150b77f) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

题号来自 Tevatron 发布的 BrowseComp-Plus，数据卡标注 MIT。划分遵循 FINDER 的排序、打乱及切分代码。完整任务指引保存在仓库内。[官方题库](https://huggingface.co/datasets/Tevatron/browsecomp-plus) · [基准代码](https://github.com/texttron/BrowseComp-Plus) · [原始指引](docs/FINDER_FAILURE_ANALYSIS_GUIDE.md)
