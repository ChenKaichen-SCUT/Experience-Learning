# ALF2 复核入口

本发布记录一次停在手册准入阶段的真实实验。先读[中文报告](summary.md)。公开文件足以重算行动槽位、生成次数、成败引文归属计数与费用。逐字核对原回包需要本机私有数据。

## 仅用仓库和 Python 验证

```powershell
python -I scripts/alf2_verify.py verify
python -I scripts/alf1_verify.py verify
```

[实验协议](../../protocol/alf2/plan.json) · [用户指引原文](../../docs/alf2/ALFWORLD_ALF2_FEEDBACK_DRIVEN_RECOVERY_EXPERIENCE_LEARNING_GUIDE.md) · [发布清单](manifest.json)

## 在原本机核验实际回执

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'scripts;.local/fd2/extras;.local/fd6/deps'
& $py scripts/alf2_learning_audit.py
& $py -m unittest discover -s tests -p 'test_alf2*.py' -v
& $py scripts/alf2_check.py
```

离线审计禁用所有模型传输，从冻结提示与原始普通历史重建学习请求，核对实际种子、输入、响应、引文、禁止推理通道的配置及用量。来源阶段复用了 ALF1 已确认的 3,701 份响应。本轮在旧烟测游戏上用真实断网 worker 重放了 5 步胜局与 50 步未胜。新游戏的 reset、正式环境重放和局部诊断均没有发生。[工程检查](engineering_checks.json) · [学习回执核验](learning_replay.json)

## 实际执行顺序与文件

| 阶段 | 实际入口或产物 |
|---|---|
| 验证旧结果、导入、预选题单 | `scripts/alf2_prepare.py preflight`、`import-sources`、`sample`。[来源锁](../../protocol/alf2/source_import.lock.json) · [选题锁](../../protocol/alf2/sample_manifest.json) |
| 冻结方法 | `scripts/alf2_plan.py`。[冻结清单](../../protocol/alf2/freeze.json) · [提示模板](../../protocol/alf2/prompts/) |
| G 和 L 独立生成 | 依次以 G、L 运行 `scripts/alf2_learn.py candidates <组>`，逐条审计，随后 `scripts/alf2_learn.py merge <组>`。每组原始整理与唯一一次结构修复均有确认回执，两个整理进程最终均以准入错误退出。[脱敏回执](learning_receipts.redacted.jsonl) |
| 双臂未通过 | `scripts/alf2_learning_audit.py`、`scripts/alf2_stop.py`。[未启动的 72 个槽位](slot_disposition.jsonl) · [空的实际结果表](task_results.jsonl) · [合并失败审计](asset_comparison.json) |
| 结项与发布 | `scripts/alf2_check.py`、`scripts/alf2_verify.py seal`、`scripts/alf2_verify.py verify`。[运行账本](runtime_metrics.json) · [结项状态](closure.json) |

代码保留了预定正式执行、配对统计、真实环境重放与最多 6 次单步诊断的入口。它们分别在 `alf2_run.py`、`alf2_analyze.py`、`alf2_replay.py` 和 `alf2_probe.py`。本次没有有效的双手册冻结文件，正式入口会在新题 reset 前停止。真实候选和原始 HTTP 文本仅保存在本机，公开案例均使用研究别名。
