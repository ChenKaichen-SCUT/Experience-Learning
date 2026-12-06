# ALF2-R 复核入口

本轮使用原 ALF2 留出的 C01–C24。演员仅见自己的普通观察、自己的动作以及分配给本组的冻结系统文本。实际处理为 O、G、T。T 是过去游戏的一对真实历史窗口。[中文结果](summary.md) · [模型提案与英文资产](learned_rules.zh.md) · [冻结方案](../../protocol/alf2_r/plan.json)

## 公开复核

```powershell
python -I scripts/alf2r_verify.py verify
python -I scripts/alf2_verify.py verify
python -I scripts/alf1_verify.py verify
```

新脚本使用 `alf2r_` 前缀，使原 ALF2 校验器的 `alf2_*` 文件清单保持原样。公开核验用 Python 标准库计算 SHA256，并重算样本、学习请求、正式行动、配对胜负、反馈触发和费用分母。精确的真实游戏与模型回包核验需要原本机私有工作区。[发布清单](manifest.json) · [逐槽处置](slot_disposition.jsonl) · [游戏级配对](per_game.jsonl)

## 本机已执行入口

原研究环境中的 Python 和依赖可按下列方式定位。

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'scripts;.local/fd2/extras;.local/fd6/deps'
```

| 阶段 | 入口 | 核验对象 |
|---|---|---|
| R0 | `scripts/alf2r_prepare.py` | 原 90 条自然轨迹、旧发布清单、固定镜像和模型、55 个旧烟测动作、24 个原定新游戏的身份 |
| 冻结 | `scripts/alf2r_plan.py`、`tests/test_recovery_alf2r.py` | A/B/C 事实问题、key 指纹、实际模板 token、G/L 两种可能的材料和固定种子 |
| R1/R2 | `scripts/alf2r_stages.py learn` | 18 次诊断，先封存 G 的 8 个候选，再生成 L 的 8 个候选，各一次 |
| R3 | `scripts/alf2r_stages.py freeze-assets` | 读取独立语义审阅，按原文组装，核对本地 token 和最终系统提示 |
| R4 | `scripts/alf2r_run.py` | 先锁活动队列再 reset，原绝对步号配对种子、独立断网 worker 和单槽模型、每次最多 50 决策与 50 步 |
| R5 | `scripts/alf2r_replay.py`、`scripts/alf2r_analyze.py`、`scripts/alf2r_receipts.py` | 逐轨迹新环境重放，禁止模型传输重建请求，封存后比较目标与终局 |
| 行为与结项 | `scripts/alf2r_qualitative.py`、`scripts/alf2r_memory.py`、`scripts/alf2r_probe.py`、`scripts/alf2r_account.py` | 逐案、直接历史使用的描述性分析、单步门槛及本地资源账本 |
| 补充复核 | `scripts/alf2r_goal_detail.py`、`scripts/alf2r_case_report.py`、`scripts/alf2r_close.py` | 封存后核对灯具目标顺序、交付实例及原指令，依证据生成逐案页，执行跨阶段回归与关闭核验 |

原始普通输出、观察、完整合法菜单、私有游戏映射、原模型 HTTP 与 T 的英文原文保留在 `.local/alf2_r/` 或原只读来源目录。发布件中的实体使用每题一致的别名，完整动作、反馈与回包由 SHA256 对应。[工程核验](engineering_checks.json) · [逐轨迹真实重放](replay_verification.json) · [费用账本](cost_summary.json)
