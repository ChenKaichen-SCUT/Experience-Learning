# ExpeL-2 运行与核验

## 从发布检出核验

在仓库根目录使用 Python 3.11 或更高版本。核验读取两轮基线、原 ALF1 封存摘要、本轮原始请求、环境回执及统计。所需稀疏目录为 `experiments/expel_0`、`experiments/expel_1`、`experiments/expel_2` 和 `protocol/alf1`。

```powershell
python -E experiments/expel_2/run.py verify
```

核验入口只依赖 Python 标准库。执行回执与矩阵覆盖、盲评入参、请求复用、原始 token 用量和终止结果都可在离线检出中还原。

对已推送的固定版本做一次从远端开始的独立核验，可在现有仓库运行下列命令。它建立新的稀疏克隆、检出该提交、运行同一标准库核验并记录 Git 工作区状态。默认核验当前 HEAD，`--commit` 可指定历史提交。

```powershell
python -E experiments/expel_2/remote_verify.py
```

## 在原工作站独立重跑

从仓库根目录运行，沿用 ExpeL-0 / ExpeL-1 本地模型、Docker 环境、游戏数据和固定版官方执行器。渲染科学图可使用项目的 Matplotlib 环境。先前的安装与权重来源记在基线运行说明中。[ExpeL-0](../expel_0/run_commands.md) · [ExpeL-1](../expel_1/run_commands.md)

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'experiments/expel_2;experiments/expel_1;scripts;.local/fd2/extras;.local/fd6/deps'
$repeatDir = '.local/expel2-repeat'
& $py -u experiments/expel_2/run.py run --run-dir $repeatDir
```

同一目录支持按阶段恢复。按以下顺序运行，与单一 `run` 入口使用相同函数。

```powershell
& $py -u experiments/expel_2/run.py prepare --run-dir $repeatDir
& $py -u experiments/expel_2/run.py blind --run-dir $repeatDir
& $py -u experiments/expel_2/run.py intervene --run-dir $repeatDir
& $py -u experiments/expel_2/run.py analyze --run-dir $repeatDir
python -E experiments/expel_2/run.py verify --run-dir $repeatDir
```

独立目录下的 `outputs` 保存此次复现的产物。回执索引中的新增分片按同名 `outputs/episodes` 寻址，既有公开回执从仓库内的前两轮目录读取。首次发布运行采用默认 `.local/expel2` 保存逐调用检查点，发布目录为 `experiments/expel_2/outputs`。端口 18082 由原模型服务独占。中断后复用已有回复，并重置同一个游戏、逐步核对已有环境回执。
