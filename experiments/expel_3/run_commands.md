# 运行与核验

以下命令都从仓库根目录运行。发布回执、冻结向量和源代码随 Git 检出提供。核验无需环境游戏、Docker、推理服务或网络。标准库核验建议使用本次实测的 Python 3.13.12。重新生成配对区间和科学图还需要 NumPy 与 Matplotlib，本次版本见[实际配置](resolved_config.yaml)。

## 检查已发布结果

```powershell
python -E experiments/expel_3/run.py verify
python -E experiments/expel_3/run.py verify --full-stats
```

核验会重放 188 份不同的受限输入，检查 204 个预测情形及 192 个跨集合采样配置，随后重算 12,576 条策略逐题记录和全部成本表。时间会随机器变化。

## 在其他目录重新生成

```powershell
python -E experiments/expel_3/run.py replay --run-dir .local/expel3-repeat
```

默认用已发布的 MPNet 向量和平方欧氏距离表。复现会从真实旧回执重新建立反馈并重做所有预测。若需从本地核验过的冻结权重重新编码，可沿用此前实验的环境。下列路径对应原工作站，权重目录和文件校验值见编码脚本与清单。

```powershell
$env:PYTHONPATH='.local/fd2/extras;.local/fd6/deps;.local/expel0/deps'
$encoder=(Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
python -E experiments/expel_3/run.py replay --run-dir .local/expel3-reencoded --reencode-python $encoder
```

独立目录中的封存记录相对该次运行重新生成。计时、平台压缩字节和不同数值库的末位可能随运行变化。公布的无标签预测与学习记录均可在原发布版本上逐项核验。

## 从 GitHub 新克隆并重算

```powershell
python -E experiments/expel_3/remote_verify.py --commit HEAD --full-stats
```

若本机 Git 需要显式代理，可在同一命令加 `--proxy http://127.0.0.1:7897`。工具从 GitHub 建立新的稀疏检出，只取三个基线、本轮实验和 ALF1 封存摘要。它检查预测提交的父提交与设计提交相同、两份封存文件的 Git 对象与发布版相同，随后在克隆内重算。核验回执写在克隆旁的 `verification.json`，包含提交、远端 main、工作区状态与核验日志。
