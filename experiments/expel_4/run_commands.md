# 运行与核验

命令均在仓库根目录的 PowerShell 中运行。只核验归档或重算统计时不需要游戏安装、GPU、Docker 或推理服务。重新执行环境实验时需要 ExpeL-0 已核验的本地服务、冻结权重、Docker 映像、游戏数据和对应 Python 环境。

## 核验固定发布版

```powershell
python -E experiments/expel_4/run.py verify
python -E experiments/expel_4/run.py verify --full-stats
```

第一条使用 Python 标准库核验基线、游戏筛选、向量距离、预测数据包、每个模型请求的历史、真实环境回执与实际分支复用。第二条另用 NumPy 重算全部配对自助区间。已在原工作站使用 Python 3.13.12 核验。

## 在单独目录重新采集和执行

以下为实际阶段顺序。独立的输出和缓存目录可保护已发布记录。统计与研究图使用分析用 Python，环境执行及 MPNet 用基线运行环境。旧模型和环境的获取与锁定过程见[ExpeL-0 运行说明](../expel_0/run_commands.md)。本机使用的权重、服务、模板与环境映像哈希可在对应基线及本轮归档中核查。

```powershell
$actor=(Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$analysis=(Get-Command python).Source
$env:PYTHONUTF8='1'
$env:PYTHONPATH='experiments/expel_4;experiments/expel_1;scripts;.local/fd2/extras;.local/fd6/deps;.local/expel0/deps'
$env:EXPEL4_WORK=(Join-Path $PWD '.local/expel4-repeat/work')
$env:EXPEL4_OUT=(Join-Path $PWD '.local/expel4-repeat/outputs')
& $analysis -E experiments/expel_4/run.py census
& $analysis -E experiments/expel_4/run.py local
& $analysis -E experiments/expel_4/run.py learning-plan
& $actor experiments/expel_4/run.py cohort
& $analysis -E experiments/expel_4/run.py witness
& $actor experiments/expel_4/run.py retrieval
& $actor experiments/expel_4/run.py encode-learning
& $actor experiments/expel_4/run.py learn
& $analysis -E experiments/expel_4/run.py diagnose
& $actor experiments/expel_4/run.py freeze
& $actor experiments/expel_4/run.py prefix
& $actor experiments/expel_4/run.py encode-test
& $actor experiments/expel_4/run.py predict
& $actor experiments/expel_4/run.py execute
& $analysis -E experiments/expel_4/run.py analyze
```

已完成游戏、原生 HTTP 回复与已封存的正式计划均可从同一缓存目录恢复。每阶段失败时先检查最近的环境和 HTTP 日志。真正的原生容量耗尽由原始后端回包确认，不能当成可缩短后重试的故障。不同运行的墙钟时间、底层响应 ID、压缩文件和 Git 封存提交各自独立。独立重复运行时以重算的结果另行撰写研究判断；发布版报告中的判断和 Git 链接属于原发布实验。

正式阶段也可用 `sequence4.py --runtime <演员用的 Python> --record-freezes` 在原工作目录顺序执行。它等待学习采集完成，先封存正式算法，再封存测试选择，随后才运行正式续程。该助手会写 Git 提交，使用时请在独立的实验检出目录中运行。模型进程与手工顺次运行相同。

## 重建已发布报告

在已发布检出中，保留原有 `discussion.zh.md`，运行以下命令可从真实回执重新生成图和报告。统计结论与初始冻结的 Git 对象分开放置。

```powershell
python -E experiments/expel_4/failure_evidence.py
python -E experiments/expel_4/figure4.py
python -E experiments/expel_4/failure_report.py
python -E experiments/expel_4/final_report.py
```

## 从全新 GitHub 检出核验

核验已发布提交时恢复正常的发布路径，清除前述独立重跑目录设置。

```powershell
Remove-Item Env:EXPEL4_WORK,Env:EXPEL4_OUT -ErrorAction SilentlyContinue
python -E experiments/expel_4/remote_verify.py --commit HEAD --full-stats
```

本机 Git 若需要显式网络代理，可加 `--proxy http://127.0.0.1:7897`。工具从 GitHub 新建稀疏克隆，核对设计、正式算法及决策封存的 Git 文件对象，在指定提交重跑核验。克隆旁的 `verification.json` 记录远端 main、精确提交、工作区状态及核验输出。
