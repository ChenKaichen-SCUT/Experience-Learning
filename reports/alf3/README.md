# ALF3 复核入口

ALF3 用同一批官方训练集新游戏交叉比较原始历史片段 T 与本局可见事实辅助 S。结果按每游戏四臂配对。原始 HTTP、模型权重、Token 序列、完整普通观察、真实初始状态及 T 英文原文都只在原工作站留存。[中文报告](summary.md) · [逐题四臂首答](per_game.jsonl) · [冻结协议](../../protocol/alf3/plan.json)

公开机器复核使用 Python 标准库，在仓库根目录执行。

```powershell
python -I scripts/alf3_verify.py verify
python -I scripts/alf2r_verify.py verify
```

在具备相同私有回执、Docker 镜像与已锁 Qwen 部署的工作站，使用原仓库 Python 环境。状态规则在 A1 前冻结，工程重建仅复用已确认回执。

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'scripts;.local/fd2/extras;.local/fd6/deps'
```

| 阶段 | 实际入口 | 核验重点 |
|---|---|---|
| A0 身份与选样 | `scripts/alf3_prepare.py attest`、`sample` | 旧封存、镜像、模型和 T 字节。3553 个合格游戏的排除表、最大流可行性、按房间重复数的最小费用分配 |
| A0 状态 | `scripts/alf3_state_audit.py`、`tests/test_alf3_public.py` | 原始预检依赖私有独立标注答案。6,791 个旧前缀的事实绑定和覆盖、容量与信息隔离 |
| 冻结与 A1 | `scripts/alf3_run.py freeze`、`scripts/alf3_probe.py`、`scripts/alf3_probe_analysis.py` | 冻结 S/T、样本、种子、旧前缀后只生成各一条命令 |
| A2 首答 | `scripts/alf3_run.py run` | 96 个独立模型进程与独立断网环境。50 决策/50 动作。官方胜负、已确认请求与状态哈希 |
| A3 重放 | `scripts/alf3_replay.py` | 在新的官方 worker 上重放动作，禁用模型传输重建动态输入、完整回包、原菜单顺序和终局 |
| A3 分析 | `scripts/alf3_analyze.py`、`scripts/alf3_transfer_checks.py`、`scripts/alf3_cases.py`、`scripts/alf3_case_report.py`、`scripts/alf3_account.py` | 游戏内四臂比较、交互项、布局聚类、独立物体/状态/恢复审计、案例与账本 |
| 发布 | `scripts/alf3_close.py`、`scripts/alf3_verify.py seal`、`verify` | 公共分母、指纹、费用与历史保护。封存前本机另做私有对照 |

冻结时的预检有一句合成目标与历史任务原句相同。公开测试使用虚构物名，保留相同断言。在有原始回执的新检出目录中，`scripts/alf3_fixture.py --restore` 可从公开合成版和旧回执重建精确测试字节，并核对冻结哈希。公开清单复核无须私有原句。[两份测试指纹](../../protocol/alf3/public_fixture.lock.json)

[原始任务指引](../../docs/alf3/ALFWORLD_ALF3_TASK_GROUNDED_EXPERIENCE_TRANSFER_GUIDE.md) · [S 与 T](../../assets/alf3/README.md) · [真实旧案例与 16 次局部对照](state_cases.md) · [运行资源](runtime_metrics.json) · [逐局重放](replay_verification.json) · [完整发布清单](manifest.json)
