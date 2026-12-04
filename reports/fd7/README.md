# FD7 复核入口

[中文结论](summary.md) · [逐案证据](qualitative_cases.md) · [研究取舍](next_direction.md) · [协议与验收条件](../../protocol/fd7/contracts.md)

## 读哪张表

| 想核对的问题 | 原始记录的脱敏投影 |
|---|---|
| 原版和人工参考在相同回复上走了哪条分支 | [固定输入与回包](replay_events.redacted.jsonl)。每个 ID 保留匿名散列。离线 dispatcher 的输出均有测试标记 |
| 每次独立改进是否诊断正确、是否实际修好 | [逐槽 CSV](repair_alignment.csv) 和 [逐次诊断与保护试验](diagnosis_attempts.redacted.jsonl)。空值表示未观察、未适用或未执行，具体原因在同一行 |
| 第一次冷启动实际部署了什么 | [事先冻结的部署记录](../../protocol/fd7/asset_freeze.json)、[部署和其余重复的资产](asset_manifest.json) 与 [所有可公开的已测试候选](../../assets/fd7/tested_manifest.json) |
| 真实检索是否接上原调用，题目是否答对 | [历史逐题逐组配对](transfer_pairs.jsonl)。同一题上的原版 O 是该行的对照。看 `dispatch`、`ordinary_visible`、`correct`、`field` 和 `relations` |
| 新题是否达到启动门槛 | [事前题单及顺序](../../protocol/fd7/sample_manifest.redacted.json)、[门槛与分母](comparison_summary.json) 和 [全部预定题位](new_task_pairs.jsonl) |
| 候选看到的事实最早来自哪里 | [历史字段可见性](historical_field_visibility.redacted.jsonl) 和 [真实任务工具回执](tool_calls.redacted.jsonl)。`p` 开头的见证来自恢复前缀，`u` 开头来自恢复后的操作 |
| 支出和时间是否能对账 | [逐笔 API 用量](calls.redacted.jsonl)、[各阶段费用](cost_summary.json)、[工程核验](engineering_checks.json)、[发布前复核](release_checks.json) 和 [封存时刻](closure.json) |

`first_correct_visible` 在候选表里记录本次来源实跑得到的普通答复是否正确。固定输入重放到下一决策边界就结束，没有评分的普通答复，该列留空。判断同一响应的修复请看 `actual_effect`。预算拒绝、模型隐含的答案、人工参考、历史原件和独立新样本均有各自的来源标记。

## 在普通检出上核对公开结果

使用 Python 3.11 以上标准库，在项目根目录执行下列命令。它核对公开文件、账本加总、候选数、重复数、配对分母、资产字节和封存状态。

```powershell
python scripts/fd7_release.py verify
```

原始执行环境保留在本地 FD2–FD7 的私有目录。已有环境的 PowerShell 入口如下。

```powershell
$py = '.local/fd2/env/Scripts/python.exe'
$env:PYTHONPATH = 'scripts;.local/fd2/extras'
& $py -m unittest discover -s tests -p test_fd7.py -v
& $py scripts/fd7.py verify
```

阶段入口依次为 `freeze`、`replay`、`service`、`preflight`、`diagnose`、`validate`、`transfer`、`evaluate`、`assess`、`report`、`verify`、`seal`。服务在独立进程运行。`assess` 是资产冻结后的隔离盲审。`seal` 关闭本地检索服务并封存付费入口。题面、标准答案、明文工具返回和模型原始 HTTP 均只在私有目录。

## 费用口径

模型每笔回执提供输入、缓存命中与未命中、输出和其中的推理 token。按实际计费时段和官方单价计算。跨费率分界且无法确定结算时段的请求保留上下界。区间为同一批用量的两种价格边界，美元与人民币也不能相加。执行器费用、独立评分、诊断审阅及历史 FD6 已付费用均可分别核查。[美元费率](https://api-docs.deepseek.com/quick_start/pricing/) · [人民币费率](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)
