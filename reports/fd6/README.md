# FD6 复核与执行入口

公开材料可以在干净检出中验证。以下命令重算发布文件散列，并复核新题分母、工具回执数、请求数和美元小计。

```powershell
python -I -S scripts/fd6_release.py verify
```

| 要核对的问题 | 对应材料 |
|---|---|
| 模型能看到什么、能动什么、何时冻结 | [事前计划](../../protocol/fd6/plan.json) · [新题选样](../../protocol/fd6/sample_manifest.redacted.json) · [冻结资产](../../protocol/fd6/asset_freeze.json) |
| 从真实失败位置改了什么、有没有运行 | [来源修复配对](historical_repair_pairs.jsonl) · [模型候选](diagnosis_attempts.redacted.jsonl) · [候选与保护实测](candidate_tests.redacted.jsonl) · [通用资产](asset_manifest.json) |
| 在不同旧题和独立新题上能否复用 | [历史迁移](historical_transfer_pairs.jsonl) · [新题逐次首答](new_task_results.jsonl) · [新题最早可追溯引文](new_task_evidence.jsonl) · [同一引文在六组的可见性](new_cross_arm_visibility.jsonl) · [同题配对](comparison_summary.json) |
| 代价和证据能否复算 | [API 逐次费用](calls.redacted.jsonl) · [工具回执](tool_calls.redacted.jsonl) · [分阶段与分组费用](cost_summary.json) · [运行时长](run_times.jsonl) · [完整性检查](engineering_checks.json) |

新题引文索引按证据评分器选取的引文逐字查找，记录同一引文最早在哪次可见操作出现。语义等价的其他措辞可能更早出现。窗口重复数按同一轨迹中实际返回的文本散列计算。读工具返回的文本还要匹配当次获准访问的原文。API 调用时长可能重叠，检索服务实际起止另见封存回执。[评分协议](../../protocol/fd6/review_rules.md) · [封存回执](closure.json)

真实执行使用 FD2–FD5 已部署的本地资源和私有原件。复核安装环境所需的 Python 包版本见依赖清单。只有执行模型、改进者和隔离评分请求会产生 DeepSeek 费用。原题、原文、账户余额、密钥、推理字段及完整模型消息都保存在本机。普通可见终答正确性与证据支持度分两步判定。

```powershell
$env:PYTHONPATH = 'scripts;.local/fd2/extras'
$env:PYTHONIOENCODING = 'utf-8'
$fd6Python = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
& $fd6Python -m pip install --target '.local/fd6/deps' -r protocol/fd6/validator-requirements.txt
& $fd6Python scripts/fd6.py freeze
```

准备全套历史私有回执和本机检索环境后，在单独的本地终端运行 `scripts/fd6.py service`。该服务仅监听回环地址。以下为本阶段的完整入口顺序，已封存的工作区会拒绝新的付费调用。

```powershell
& $fd6Python scripts/fd6.py preflight
& $fd6Python scripts/fd6.py baseline
& $fd6Python scripts/fd6.py diagnose
& $fd6Python scripts/fd6.py validate
& $fd6Python scripts/fd6.py transfer
& $fd6Python scripts/fd6.py evaluate
& $fd6Python scripts/fd6.py report
& $fd6Python scripts/fd6.py verify
& $fd6Python -m unittest discover -s tests -p test_fd6.py -v
& $fd6Python scripts/fd6.py seal
```

历史响应重放只在封存的两个真实契约事件使用。模型提出的新工具在无网络、无宿主挂载的非特权 Docker 容器中逐次执行。相同逻辑请求若有成功回执，续跑会核对请求字节并复用回执。每组资产来源和检验前预测可通过散列与私有原件核对。[实验指引](../../docs/FINDER_FD6_FAILURE_DRIVEN_CAPABILITY_DIAGNOSIS_GUIDE.md) · [事前规则](../../protocol/fd6/review_rules.md) · [来源阶段技术修正](../../protocol/fd6/controller_correction.md)
