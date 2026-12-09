# 运行与核验

在仓库根目录执行。原始发布记录可在没有游戏、模型权重、Docker 或 GPU 的机器上核验。完整统计重算另需 NumPy。

```powershell
python -E experiments/expel_5/run.py verify --full-stats
python -E experiments/expel_5/remote_verify.py --commit HEAD --full-stats
```

第二条命令会从 GitHub 创建全新稀疏检出，核对 ExpeL-4 和本轮每次事前封存的 Git 文件对象，重建模型可见输入、配对、成本和统计量，并检查检出工作区干净。本机若需要显式代理，可传入 `--proxy http://127.0.0.1:7897`。

## 在独立目录重新执行

环境与模型安装见 [ExpeL-0](../expel_0/run_commands.md)，状态恢复和源分支核对见 [ExpeL-4](../expel_4/run_commands.md)。同时需要该轮已发布的轨迹。以下使用原冻结服务，在独立输出及缓存目录重新进行 48 题诊断，不改写现有发布记录。

```powershell
$env:PYTHONUTF8='1'
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:PYTHONPATH='experiments/expel_5;experiments/expel_4;experiments/expel_1;scripts;.local/fd2/extras;.local/fd6/deps;.local/expel0/deps'
$env:EXPEL5_OUT=(Join-Path $PWD '.local/expel5-repeat/outputs')
$env:EXPEL5_WORK=(Join-Path $PWD '.local/expel5-repeat/work')
$actor=(Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
python -E experiments/expel_5/run.py prepare
& $actor experiments/expel_5/run.py extract
python -E experiments/expel_5/run.py plan
& $actor experiments/expel_5/run.py execute
python -E experiments/expel_5/run.py analyze
```

发布实验先提交身份清单、完整提取请求、提示词和算法，在 48 次提取后提交所有片段、回退和 C 请求哈希，然后才开始 C 续程。`sequence5.py pilot --runtime <演员 Python> --record-freeze` 用于在发布工作目录执行这个顺序。普通独立重复执行请使用上面的逐阶段命令，无须写入 Git 提交。

每个提取请求最多一次生成。有效整段、不确定或无效范围均保留原正文。若只写下请求且从未获得回执，恢复时保留原示例并单列未知开销。C 的续程沿用原 ReAct 响应缓存和逐步前缀核验，不替换失败片段。下一批仅在已登记的门槛达到时运行，用 `--batch reserve` 明确指定。不得将原有 128 题称为新的独立测试集。

发布版的汇总报告由 `python -E experiments/expel_5/run.py report` 从本轮结果和事后研究判断生成。回到发布归档核验前，请移除自定义的 `EXPEL5_OUT`、`EXPEL5_WORK`。HTTP 请求的 `max_tokens=-1` 表示使用原生窗口，没有新增输出限额。

## 回到逐题原始记录

`pilot_manifest.json` 的 A、B 文件路径相对 `experiments/expel_4/outputs/`。在 `local_evaluation_episodes.jsonl` 中，`new_local` 的文件路径相对本批次输出目录，`reused_B` 的文件路径相对仓库根目录。压缩文件解开后是单个 JSON 对象，可按模型调用和真实环境动作逐条核验。成功来源的 551 条原始动作记录均没有单独保存的模型思考，提取器保留源轨迹真实动作和反馈，同时接收目标前三步实际存在的思考。正式发布的 20 条新续程各完成一次重置和三步重放，没有中途重启。
