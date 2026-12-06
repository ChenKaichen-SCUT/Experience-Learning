# ALF0 本地实验环境准入

六道官方训练游戏各运行两次，官方环境判定 4 胜、8 败，全部轨迹已封存。完整首跑耗时 194.46 秒。同一游戏两次胜负相同，因此本轮支持采用 ALFWorld 继续做低成本行为调查，主平台选型等待更有区分度的来源样本。[中文报告](summary.md) · [逐案动作](qualitative_cases.md) · [研究取舍](next_direction.md)

### 核对公开结果

在仓库根目录执行下列命令。公开校验只需要 Python 3.11 或更新版本和仓库内的已发布文件。

```powershell
python scripts/verify_alf0_release.py verify
```

清单包含公开代码、协议、回执摘要、逐步脱敏事件和报告的 SHA256。校验还逐题重算决策数、步数、菜单命中和官方胜负，并核对阶段账本。[发布清单](manifest.json) · [逐题结果](task_results.jsonl) · [费用](cost_summary.json) · [结项记录](closure.json)

### 在原机器复核私有回执

在仓库根目录执行以下命令。独立重放会新建断网的临时环境，读入已经实际执行的命令；它会逐步核对完整回包，结束时关闭容器。读取模型回执的复核在本地禁用模型传输。[12 条重放凭据](replay_verification.json)

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'scripts;.local/fd2/extras;.local/fd6/deps'
& '.local/fd2/env/Scripts/python.exe' -m unittest discover -s tests -p 'test_alf0.py' -v
& '.local/fd2/env/Scripts/python.exe' scripts/verify_alf0_release.py fresh-replay
& '.local/fd2/env/Scripts/python.exe' scripts/analyze_alf0.py build
& '.local/fd2/env/Scripts/python.exe' scripts/inspect_alf0_cases.py
```

原始资料保存在本机 `.local/alf0/`。其中 `episodes/Axx-rN/reset.json` 是该次开局的完整官方回包，`dDDD.event.json` 保存当轮普通输出、实际派发的命令和完整环境回包，`http/dDDD.request.json` 与 `.response.json` 是实际模型请求和回复。按事件内的前置状态哈希定位前一回包，即可检查当时的合法命令。环境评分取官方 `won`，接口返回的累计分数保存在 `score`。此版本的 batch step 没有另外一列独立即时奖励。公开的实体别名在同一游戏的 r1、r2 内保持一致。[脱敏事件](behavior_events.redacted.jsonl) · [选取的当步证据](case_evidence.redacted.json)

### 安装与冻结记录

实际基础镜像为本机已有的 Python 3.11 Debian 镜像，镜像摘要及依赖版本已锁定。游戏数据、模型权重和完整游戏观察留在本机。官方发布页这三个历史附件未提供上游 SHA256，本项目记录了本机校验值及附件字节数。已有环境通过源码、数据、逻辑、模型、程序与 Docker 镜像摘要验证。[环境锁](../../protocol/alf0/environment.lock.json) · [数据锁](../../protocol/alf0/data.lock.json) · [模型锁](../../protocol/alf0/model.lock.json) · [完整准入指引](../../docs/alf0/ALFWORLD_ALF0_LOCAL_ENVIRONMENT_ADMISSION_GUIDE.md)

下面列出此次在独立工作区使用的工程入口，供重建时复核。源码目录须先检出 `aaba6870f86c5be6a08a491f32a50b906227bc3e`。安装阶段可以下载官方数据和软件依赖。已有研究机器可以直接使用保存的镜像及数据；重建产生不同镜像摘要时，应保留并区分不同环境身份。

```powershell
git clone --no-checkout https://github.com/alfworld/alfworld.git .local/alf0/upstream
git -C .local/alf0/upstream checkout --detach aaba6870f86c5be6a08a491f32a50b906227bc3e
& '.local/fd2/env/Scripts/python.exe' scripts/prepare_alf0_host.py
docker build -f scripts/alf0.Dockerfile -t local/alf0-text:aaba687 .local/alf0/upstream
& '.local/fd2/env/Scripts/python.exe' scripts/alf0_setup.py
& '.local/fd2/env/Scripts/python.exe' scripts/alf0_env.py
& '.local/fd2/env/Scripts/python.exe' scripts/alf0_preflight.py environment
& '.local/fd2/env/Scripts/python.exe' scripts/alf0_preflight.py model
& '.local/fd2/env/Scripts/python.exe' tests/test_alf0.py
```

安装器可选 `--https-proxy` 用于下载公开归档。生成服务使用固定回环端口，并关闭代理、重定向和远程回退。每一条轨迹采用独立 Docker worker 和新 llama.cpp 进程。工作进程启用无网络、只读挂载、无额外 Linux 能力；合法清单和专家示范从未进入正式模型消息。前置部署快照记录于 `.local/alf0/install/host-preflight.json`，公开副本在硬件预检的 `baseline` 字段。正式执行前以 `alf0_run.py freeze` 写入冻结清单，随后 `alf0_run.py run` 按队列完成全部 12 条，`analyze_alf0.py replay` 使用新环境复放每条已确认的命令，最后发布校验。[10 项工程检查](engineering_checks.json) · [官方胜负对照](environment_checks.json) · [任务前冻结清单](../../protocol/alf0/freeze.json) · [运行指标](runtime_metrics.json)

一个已确认的模型响应只能按原请求哈希复用。恢复时在新环境 reset 并重放已确认步骤，核对观察、合法集合、won、done 和分数；存在发送标志却缺少完整回执时按技术未知处置。本次正式轨迹全部自然完成或用尽预先登记的步数。原 FINDER、FD9-Qwen 和 BrowseComp-Plus 结果保留封存。
