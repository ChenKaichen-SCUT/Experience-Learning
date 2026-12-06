# FD9-Qwen 本地实验与复核

本目录记录历史 DeepSeek 经验向本地 Qwen3-8B 的迁移。来源题、验证题位、强工具和操作预算继承 FD9。旧 DeepSeek 检查点保留 90 条来源轨迹、7 份开放对照、6 份已准入反思和 0 条验证首答。学习与验证的私有文件分别位于 `.local/parallel_runs/fd9` 与 `.local/parallel_runs/fd9_qwen`。

## 文件入口

- [迁移指引](../../docs/FINDER_FD9_QWEN3_8B_LOCAL_MIGRATION_GUIDE.md) 给出实验条件和交付范围。[预登记协议](../../protocol/fd9_qwen/plan.json) 固定了 24 个题位、每题原有组序、五个配对比较和执行代码哈希。
- [来源核验](../../protocol/fd9_qwen/source_import.lock.json) 记录学习集的 90 份原评分、原轨迹和 13 份对照与反思的散列。[原费用与中断检查点](../fd9/checkpoints/source90/milestone.json) 由原 FD9 单独保存。
- [部署配置](../../protocol/fd9_qwen/model.lock.json) 给出公开下载来源、权重及程序 SHA-256、实际模板和物理配置。[上下文规则](../../protocol/fd9_qwen/context_policy.json) 说明何时投影旧回包、如何分块及如何处理上下文耗尽。
- 阶段快照保存在 `checkpoints` 子目录，带有当时的已封存题位数。正式首答、评分和案例复核全部完成后，主报告及校验清单写入本目录。快照里的“未运行”和“待评分”均为当时的实际状态。
- [部署完成时的预检与题位状态](checkpoints/da13534bb8be3963/summary.md) 保留了短输入、长输入、模型和检索共存、工具分发及恢复的真实结果。当时第一个本地反思分块正在执行，验证题面和参考答案仍封闭。

- 本地整理器已冻结六个条目，来源为四道旧学习题。逐条条件、动作及来源见[六条经验的中文释义](learned_rules.zh.md)。另有一份未获准入的本地意见，见 [S21 成败反思](S21_source_review.zh.md)。

- [手册冻结时的真实回执、成本和题位快照](checkpoints/6275ae0a72613c74/summary.md) 已包含本地末次反思、两批整理及六条来源。该时刻首答和新题评分均为 0/96。

- [历史回执的本地评分校准](historical_calibration.zh.md) 给出八条预选回执和同题两条补查的成对结果，区分答案抽取、字段引文和关系完整度。[可机器核对的逐条记录](historical_calibration.json)

所有题的首答与评分都封存后，成败报告逐句核对本地裁判选出的字段引文。它依次查另一组是否搜到同一文档、打开该文档、实际看到相同原句，以及终答时原句是否仍在上下文。跨组核对只写入研究报告。

## 复核公开发行

有完整发布清单时，在仓库根目录运行以下命令。两条校验均可使用标准 Python，公开复核不需要取得模型或私有研究数据。

```powershell
python scripts/fd9_checkpoint.py verify
python scripts/fd9_qwen_release.py verify-checkpoint da13534bb8be3963
python scripts/fd9_qwen_release.py verify-checkpoint 6275ae0a72613c74
python scripts/fd9_qwen_release.py verify
```

## 在已部署的研究机恢复

这套实验使用原有 FD2–FD9 仓库、检索文件、Python 环境及未公开的历史回执。新模型首次安装仅从官方发布下载 GGUF 和本地可执行程序。后续研究进程的推理端口为 127.0.0.1:18082，检索端口为 127.0.0.1:18081。宿主及检索子进程禁止外部连接，旧付费请求、余额查询与凭证文件访问均被禁用。生成权重、向量、完整文档、题面、参考答案、原始请求及原始生成保存在本机。

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONPATH = 'scripts;.local/fd2/extras;.local/fd6/deps'
$env:PYTHONUTF8 = '1'
& $py scripts/fd9_qwen.py inspect-hardware
& $py scripts/fd9_qwen.py install-local
& $py scripts/fd9_qwen_deployment_checks.py
& $py scripts/fd9_qwen.py import-source90
& $py scripts/fd9_qwen.py retrieve-original
& $py scripts/fd9_qwen.py retrieve-cpu
& $py scripts/fd9_qwen.py retrieve-host-weights
& $py scripts/fd9_qwen.py measure-placements
& $py scripts/fd9_qwen.py select-profile
& $py scripts/fd9_qwen.py preflight
& $py -m unittest discover -s tests -p 'test_fd9_qwen*.py' -v
& $py scripts/fd9_qwen.py freeze-plan
& $py scripts/fd9_qwen_calibration_supplement.py register
& $py scripts/fd9_qwen_release.py verify-deployment
```

本研究机已做完上述配置和预检。一个协调器按固定顺序完成剩余反思、经验整理、资产冻结、旧回执评分校准、新题首答、独立评分和配对复核。原八条旧回执缺少“答对但字段没有证据”的样本。独立题面尚未释放时，补充登记了原 90 条中全部两条符合该条件的旧回执，两条均来自 S28。补查仍使用同一评分程序，单列于原八条之外。[补充登记](../../protocol/fd9_qwen/calibration_supplement.json)

S21 的原始反思输入实测为 272,321 个本地 token，按原顺序分为六块。第五块用尽上下文剩余的全部 5,430 个生成 token，主流程以未知封存了该反思。整理器启动前，协调器在所有请求已落盘的边界接管，补交原循环尚未提交的第六块。末次综合保留缺失块标记，本对的文字不进入手册。此项处理与原主流程分别留有回执。[补全登记](../../protocol/fd9_qwen/source_coverage_followthrough.json)

带全索引的首次综合输入实测 36,350 token。来源题仍在封存阶段时，又校验了等价的无损表示。它只为重复调用和重复位置建立编号，能还原全部 148 个事件和 437 个观察位置。该表示可用于获取一次本地末次意见，主反思资格仍为未知。协调器使用已部署的 FD6 依赖目录加载 JSON Schema 校验器。[无损表示登记](../../protocol/fd9_qwen/source_index_encoding.json)

首答全部封存后才解密验证答案。每个本地逻辑 ID 与输入字节绑定，已持久化的应答直接复用。传输中断且没有持久化结果时，只允许相同 ID 和相同输入重算一次。日常恢复使用以下命令。

```powershell
& $py scripts/fd9_qwen_local_study.py
& $py scripts/fd9_qwen.py report
& $py scripts/fd9_qwen.py seal
& $py scripts/fd9_qwen_release.py verify
```

完整发布可运行 `scripts/fd9_qwen_publish.py`。它核对 96 个首答、96 份评分和成败配对封存，运行脱敏检查，仅提交发布清单内的文件，并从 GitHub 新建的本地对象库回读验证。研究进程只连接回环服务，上传步骤单独使用 Git。

需要逐阶段复核时使用 `reflect-remaining`、`curate`、`freeze-assets`、`grade-calibration`、`evaluate`、`grade-new` 和 `analyze`。若原 S21 循环因某块输出不完整而提前结束，在整理前依次运行 `fd9_qwen_history_coverage.py` 和 `fd9_qwen_source_closing.py`。第四阶段后先运行 `fd9_qwen_calibration_supplement.py run` 再进入第五阶段。在全部评分前运行 `report` 只会在独立子目录产生阶段快照。完整发布才可运行 `seal`。同一研究工作区同时运行一个协调器。安装文件校验、进程启动及同机复现仍需要相应的硬件、磁盘和原有私有数据。
