# 运行与核验

以下命令从仓库根目录运行。已发布结果的核验需要 Python 和 NumPy，无须模型、Docker 或 GPU。完整核验会先执行 ExpeL-5 及其前序依赖的原始验证程序，再重建本轮学习证据、模型请求、动作派发、成本和统计。

```powershell
python -E -u experiments/expel_6/run.py verify --full-stats
python -E -u experiments/expel_6/remote_verify.py --commit HEAD --full-stats
```

第二条从 GitHub 取回固定提交，在新的稀疏检出中逐一比对 ExpeL-4、5、6 各冻结阶段的 Git 对象，重跑核验并检查工作区干净。可将 HEAD 换为完整发布提交。只有需要显式本地 Git 代理时才传入 `--proxy http://127.0.0.1:7897`。新检出及核验回执保存在被 Git 忽略的 `.local/expel6/remote-*/`。

## 从历史回执重建离线结果

```powershell
python -E -u experiments/expel_6/run.py prepare
python -E -u experiments/expel_6/run.py analyze
```

前者重建并与注册清单逐字核对，后者从已完成的 32 组配对读取 A/B/C 胜负、模型分析与环境回执。两步均不调用 Qwen，不派发游戏动作。已发布的 83 条经验、64 条新路径和 32 条 A 回执足以重算主要结果。

若已安装[原冻结编码器和本地环境](../expel_0/run_commands.md)，可额外重新分词并逐位核对 83 条索引及全部实际查询的 float32 向量。此核验不调用 Qwen，不进入游戏，耗时独立于实验成本。

```powershell
python -E -u experiments/expel_6/run.py verify-embeddings --runtime .local/fd2/env/Scripts/python.exe
```

## 原生采集和中断恢复

正式采集运行在与 [ExpeL-4](../expel_4/run_commands.md) 相同的 Qwen3-8B-Q4_K_M、本地 llama.cpp、ALFWorld Docker 数据及 CPU MPNet 上。原有六轮的输出应保持只读。下面给出在独立目录重现同一协议的入口。日常核验已发布结果时不需要再次采集。

```powershell
$env:EXPEL6_OUT = "$PWD/.local/expel6-independent/outputs"
$env:EXPEL6_WORK = "$PWD/.local/expel6-independent/work"
$rt = ".local/fd2/env/Scripts/python.exe"
python -E -u experiments/expel_6/run.py prepare
python -E -u experiments/expel_6/run.py learn --runtime $rt
python -E -u experiments/expel_6/run.py execute --runtime $rt
python -E -u experiments/expel_6/run.py analyze
Remove-Item Env:EXPEL6_OUT, Env:EXPEL6_WORK
```

在正式研究目录中，执行器使用 `sequence6.py --runtime … --record-freeze`，先登记经验库、索引、32 题和执行代码的固定提交，再开始 B、C。独立重现目录默认不改 Git 历史。首次运行使用原生 40,960 token 窗口，`max_tokens=-1`。MPNet 按 384 含特殊 token 的实际容量逐段编码全部内容。

中断后沿用相同目录与输入。完成的游戏不重跑；已保存的决策和动作回执用于恢复原路径。只有恢复未完成的同一路径时，才可能从原初态重放已确认的动作并逐步核对回执。日志分别记录正式派发与恢复派发。学习输出不合格时保留原始对照，决策分析无效时保留原提议，两者均不尝试多次生成择优。没有用于挑选成功路线的环境分支。

## 文件约定

* `evaluation_episodes.jsonl` 中 A 的路径相对仓库根目录，B、C 的路径相对本轮 `outputs/`。压缩包解开后是一个 JSON 对象。B、C 的 `actor_calls` 是原 Agent 的请求与回复，`reviews` 是执行前的额外分析，`trajectory` 和 `physical_events` 对应正式环境命令与回执。
* 每一步的分析请求在获得本步环境反馈以前固定。其哈希绑定即将派发的最终动作，后续基础提示可以逐字重建，分析理由不加入历史。引用 ID 是模型自述，验证器不把引用正确视作推断真实。
* 从单条经验的 `contrast_id` 可追到开发集对照、来源文件和回执哈希。向量检索不显式加入终局字段；模型生成的问题和条件文本可能含有模型自己的解释。
* `metrics_summary.json` 中配对差及区间用百分点，单组成功率为 0 到 1。成本中的输入、输出分别来自实际服务端 usage，缓存命中不会从服务器报告的输入量中扣除。
