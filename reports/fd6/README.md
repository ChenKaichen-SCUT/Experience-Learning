# FD6 复核与执行入口

公开材料可以在干净检出中验证。以下命令重算发布文件散列，并复核新题分母、工具回执数、请求数和美元小计。

```powershell
python -I -S scripts/fd6_release.py verify
```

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
