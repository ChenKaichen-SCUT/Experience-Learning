# ALF1 复核入口

[中文研究报告](summary.md) · [逐游戏成败与分歧](qualitative_cases.md) · [下一轮研究取舍](next_direction.md)

## 公开数据

所有主实验游戏来自官方 train。公开的 B01–B30 是游戏别名。一个游戏的 r1–r4 是相同初始状态下的新模型进程。正文始终保留 90 条核心轨迹的独立统计。第四次队列和诊断的启用依据分别来自两次封存。[抽题与种子](../../protocol/alf1/sample_manifest.json) · [核心门槛](../../protocol/alf1/reserve_gate.json) · [诊断门槛](../../protocol/alf1/diagnostic_gate.json)

每次尝试有一个运行级种子标识，真正传给 llama.cpp 的采样种子按绝对决策步号确定，见逐步事件的 `actual_model_seed`。配对诊断的两个分支在相同绝对步号使用同一整数。复放前缀和研究者指定的那一步没有新的采样种子。

| 文件 | 可核对的内容 |
|---|---|
| [主槽位](planned_slots.jsonl) · [逐次结果](task_results.jsonl) | 120 个预登记主槽位，以及实际运行的主实验和独立诊断。每条记录含 phase、结局、有效命令、回执摘要与计时 |
| [题型](per_family.jsonl) · [游戏](per_game.jsonl) · [轮次](per_repeat.jsonl) | 分别给出核心、累计、实际启用的预备结果。scored 仅含官方胜、真败。未知上下界用可评分胜利数与未知数推算 |
| [同题两两比较](pair_results.jsonl) · [每题证据包](case_packets.jsonl) | 每一对独立尝试的共同命令前缀、首个原文/命令/观察分歧。自然混合游戏另将最短获胜尝试与各次失败对照 |
| [脱敏事件](behavior_events.redacted.jsonl) · [行为计数](behavior_summary.json) | 实际动作类别、稳定实体别名、原文指纹、菜单成员资格、实际回包类别、观察/完整回包哈希、目标推进和前序事件哈希 |
| [菜单对照](menu_pairs.jsonl) · [同前缀干预](prefix_interventions.jsonl) | 诊断终局、首次实际目标推进、即时效果、可比种子和剩余预算。预备和诊断均保留未启用分支的原因 |
| [经验学习机会](learning_opportunities.jsonl) | 各类候选行为的游戏分母、证据等级、反例和替代解释。D0–D3 在这里是证据强度，区别于两个诊断的编号 |
| [初始容器关系复核](goal_audit.json) | 使用封存游戏的初始 PDDL 和自然行动回执，解释唯一一次清洗胜利为何没有显式放置 |
| [环境重放](replay_verification.json) · [工程检查](engineering_checks.json) | 每个新环境的完整确认动作数，以及禁用模型传输后的响应重建数 |
| [运行计时](runtime_metrics.json) · [调用与费用](cost_summary.json) | 分阶段外层墙钟、模型加载、模型 HTTP、预填充/解码、工具与写盘、遥测和零远程账本 |

干净克隆仅需 Python 3.11 或更新版本即可核验发布哈希、每条轨迹的官方结局字段、主预备门槛、同题分歧、诊断预算、回执和成本计数。该命令同时核对 ALF0 公共清单。

```powershell
python scripts/alf1_verify.py verify
```

## 原工作站上的独立重放

私有目录 `.local/alf1/episodes/<run>/` 保存原始 reset、实际普通输出、发送标记、事件和逐轮 HTTP 请求响应。事件的 `before_sha256` 指向派发前的完整环境回包，`after` 是该次实际回包。`previous_event` 指向上一事件的规范化 JSON SHA256，首事件从 reset 哈希开始。公开的 `event_file_sha256` 对应原始回执文件字节，`canonical_event_sha256` 对应规范化事件。两种哈希口径可分别核验。原始游戏、路径、完整观察、菜单、权重及 HTTP 内容留在本机。

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'scripts;.local/fd2/extras;.local/fd6/deps'
& $py -m unittest discover -s tests -p 'test_alf1.py' -v
& $py scripts/alf1_replay.py --fresh
& $py scripts/alf1_analyze.py build
& $py scripts/alf1_cases.py
& $py scripts/alf1_goal_audit.py
& $py scripts/alf1_verify.py verify
```

重放每条轨迹时重新创建断网的官方 worker。检查 reset、操作顺序、返回的原始观察、原顺序菜单、score、done、won、链式指纹。对每份已确认模型回执重建确切消息、采样参数与 seed，模型传输被禁用。菜单组每步只在最新消息的副本中附加当步菜单。单行动干预分支的共同前缀、强制动作、剩余预算和自主续跑单列。重放成本不计入原任务墙钟。

## 冻结与运行顺序

源码和部署以 ALF0 提交 `f1f2fb3` 为基准。四份身份文件使用与 ALF0 完全相同的字节。主提示从已校验的旧提示文件读取。生成函数、动作解析、历史推进、胜负规则与官方容器内 worker 直接导入或挂载旧实现。服务器生命周期沿用原参数和身份检查，工程差异是日志目录与增加 GPU 温度采样。既有模型与游戏文件均从本机读取。[冻结清单](../../protocol/alf1/freeze.json) · [运行计划](../../protocol/alf1/plan.json) · [原始指引](../../docs/alf1/ALFWORLD_ALF1_BEHAVIORAL_DIVERGENCE_LEARNING_OPPORTUNITY_GUIDE.md)

下列为本次各阶段的实际入口。正式结果封存后，日常复核使用上节命令。阶段控制器检查文件哈希、独占写锁与已确认回执。传输已发出但响应不确定时保留技术未知。

```powershell
& $py scripts/alf1_prepare.py preflight
& $py scripts/alf1_prepare.py sample
& $py tests/test_alf1.py
& $py scripts/alf1_run.py freeze
& $py scripts/alf1_run.py core
& $py scripts/alf1_run.py reserve-gate
& $py scripts/alf1_run.py reserve
& $py scripts/alf1_analyze.py baseline-audit
& $py scripts/alf1_run.py diagnostic-gate
& $py scripts/alf1_run.py diagnostics
& $py scripts/alf1_replay.py
& $py scripts/alf1_analyze.py build
& $py scripts/alf1_cases.py
& $py scripts/alf1_goal_audit.py
& $py scripts/alf1_close.py
& $py scripts/alf1_verify.py seal
```

## 怎样解读行为指标

- 表面状态哈希包括原始观察、排序后菜单、won 和数值分数，初始空分数按 0 处理。完整回包哈希保留初始空分数、菜单原顺序、done 和环境提供的游戏身份。任何一种观察代理都不等于隐藏世界的全部事实。
- 拒绝计数要求派发了一条命令且实际回包为 `Nothing happens.`。菜单外被拒是这两项的交集。格式错误和 STOP 各消耗一个决策机会，无环境动作。改变后的命令可执行，只说明下一步得到环境接受。
- 首次到达以官方到达回包计算。“提到目标”只记录公开观察中出现带编号的实体。“拿到、处理、按题意放到目的地”额外核对实际命令和肯定回包的动作与实例。一次成功取物仍可能随后失败。
- 轨迹内连续不变、重复命令、在相同表面状态重发和拒绝后改动分别统计。各类可重叠。同一游戏多次出现同一行为仍只算一个独立游戏。每类五题、部分场景布局相同，全样本是六类等权统计。[曝光与布局核对](../../protocol/alf1/exposure_audit.json)
