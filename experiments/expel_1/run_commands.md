# ExpeL-1 运行与复核

从仓库根目录运行。只核验已发布的数据时，Python 3.11 或更高版本即可。

```powershell
python experiments/expel_1/run.py verify
```

## 原工作站上从空实验目录重跑

完整运行的 Git 检出需要包含 ExpeL-0 的固定提交。执行冻结会从该提交直接读取原始源码并按字节比对。默认分支的完整克隆含有相应历史。单纯核验发布结果时，浅克隆中保留两个实验目录以及 protocol/alf1 即可。

完整实测复用 ExpeL-0 的官方源码克隆、冻结模型与同版 embedding、Docker 镜像、ALFWorld 数据、旧实验的游戏清单及 reset。旧实验身份用于独立集合的暴露审计。官方源码必须可以在本地读取固定提交。环境及依赖的准备步骤见上一轮。[ExpeL-0 准备命令](../expel_0/run_commands.md) · [本轮固定依赖](../expel_0/outputs/environment_info.json)

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'experiments/expel_1;scripts;.local/fd2/extras;.local/fd6/deps;.local/expel0/deps'
$run = '.local/expel1-repeat'
& $py experiments/expel_1/run.py all --run-dir $run
& $py experiments/expel_1/run.py verify --run-dir $run
```

同一独立目录可断点续跑。原工作站首次执行采用相同入口函数，分开运行提炼和候选清查，然后在执行冻结后运行全部组。每个工作目录有独占写锁。默认发布文件位于 `experiments/expel_1/outputs`，本机断点位于 `.local/expel1`。可用下列等价的分阶段命令。

```powershell
& $py experiments/expel_1/run.py replay --run-dir $run
& $py experiments/expel_1/run.py prepare --run-dir $run
& $py experiments/expel_1/run.py learn --run-dir $run
& $py experiments/expel_1/run.py evaluate --run-dir $run
& $py experiments/expel_1/run.py analyze --run-dir $run
```

在另一台已装好模型、官方源码、Docker 镜像和环境数据的工作站上，可以直接使用发布的冻结清单重跑。这条路径也适用于缺少 ALF0–ALF3 本机早期 reset 日志的情况。将下列已发布的五个输入放入新的实验目录后执行 all。程序会复核 140 个候选的取舍，重新提炼规则并重新执行游戏。

```powershell
$run = '.local/expel1-repeat-published-cohort'
$outDir = Join-Path $run 'outputs'
New-Item -Path $outDir -ItemType Directory -Force | Out-Null
$inputs = 'independent_manifest.json','independent_resets.json','independent_retrieval.jsonl','retrieval_check.json','cohort_audit_inputs.json'
foreach ($name in $inputs) {
    Copy-Item -LiteralPath (Join-Path 'experiments/expel_1/outputs' $name) -Destination $outDir
}
& $py experiments/expel_1/run.py all --run-dir $run
```

在含 Matplotlib 的环境中运行 `python experiments/expel_1/figure1.py` 可以从已发布指标重绘配对区间图。每个正式 JSONL 文件均为一行一题。`model_calls` 保存完整对话请求与后端回执，`trajectory` 保存原始动作、实际派发指令、原始环境反馈和 Agent 收到的文本。筛选版明确列出复用的主实验记录。

```powershell
$game = 'U001'
Get-Content -Encoding UTF8 experiments/expel_1/outputs/eval_full_p1.jsonl |
    ForEach-Object { $_ | ConvertFrom-Json } |
    Where-Object task_id -eq $game |
    ForEach-Object { $_.trajectory | Select-Object step,dispatched,actor_feedback }
```
