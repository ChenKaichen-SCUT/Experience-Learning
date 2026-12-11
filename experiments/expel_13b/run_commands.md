# ExpeL-13B 运行与复核

## 从已发布回执复算

在包含历史提交与三个里程碑标签的仓库根目录运行，使用 Python 3.11 或更新版、NumPy、threadpoolctl 和 Git。复核从保存的证据重建名单、96 条真实路径、已执行和已评分的动作、候选、历史来源、共同状态、成败、成本与区间。该命令只读取归档，可在没有本地 Qwen 服务或 Docker 环境的机器上执行。

```sh
python -E -u experiments/expel_13b/run.py verify
```

以下命令从 GitHub 创建新的独立检出。提供三个锁定的官方数据压缩包时，同时复核 3,753 份游戏身份和命中静态开场的全部元数据原文。

```sh
python -E -u experiments/expel_13b/remote_verify.py --commit HEAD
python -E -u experiments/expel_13b/remote_verify.py --commit HEAD --archives "E:/Experience Learning/.local/alf0/archives"
```

发布时可用 `--require-main-tip` 加验远端 main，GitHub 代理可通过 `--proxy` 指定。脚本输出独立检出核验回执的位置。[发布文件](outputs/release_manifest.json)

## 已登记的实验顺序

采集阶段使用本项目已有的冻结模型、原生 Docker 环境和 Windows Python。实验配置位于本目录。正式决策前写盘的请求、模型回复与环境回执位于 `.local/expel13b/`，每条路径封存后的完整记录位于 `outputs/episodes/`。每个阶段的冻结文件和提交可在发布清单中查阅。

```sh
python -E -u experiments/expel_13b/run.py checkpoint
python -E -u experiments/expel_13b/run.py reselect-from-archived-screening
python -E -u experiments/expel_13b/run.py verify-cohort
python -E -u experiments/expel_13b/run.py regression
python -E -u experiments/expel_13b/run.py freeze
python -E -u experiments/expel_13b/run.py execute
python -E -u experiments/expel_13b/run.py seal
python -E -u experiments/expel_13b/run.py score-A
python -E -u experiments/expel_13b/run.py analyze
python -E -u experiments/expel_13b/run.py source-audit
python -E -u experiments/expel_13b/run.py release
python -E -u experiments/expel_13b/run.py verify
```

重筛阶段使用旧筛查回执及锁定的元数据 ZIP，新增筛查 reset 为 0。实验开始前提交了协议、名单和正式冻结文件。`execute` 按已提交的正式配置工作，并按哈希校验已经存在的真实回复和路径。正式结果整体封存后，`score-A` 才计算静态组的事后风险，随后执行统计及来源审计。运行 `checkpoint` 时如需使用 Git 代理，可以设置 `EXPEL_GIT_PROXY`。[设计](design.json) · [名单](outputs/new_game_manifest.json)
