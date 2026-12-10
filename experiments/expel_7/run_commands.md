# 运行与核验

在仓库根目录执行。核验原发布版使用 Python、NumPy 与 threadpoolctl，无需游戏、Docker、Qwen、MPNet 权重或网络推理。远端检出仅需 GitHub 下载仓库内容。

```powershell
python -E -u experiments/expel_7/run.py verify --full
python -E -u experiments/expel_7/remote_verify.py --commit HEAD --full
```

固定复现时，将 HEAD 换为完整提交。若 Git 需要本机的显式代理，可以传入 `--proxy http://127.0.0.1:7897`。新检出会核对工程修复、数据注册、特征、模型、预测五个阶段的 Git 对象，以及 ExpeL-0 至 6 相对实验起点没有变动。核验回执位于被 Git 忽略的 `.local/expel7/remote-*/verification.json`。

## 只用已发表的归档

```powershell
python -E -u experiments/expel_7/run.py engineering
python -E -u experiments/expel_7/run.py analyze
python -E -u experiments/expel_7/run.py report
```

工程回归复用旧 566 份回复，检查合法执行与引用审计独立。分析重读已封存的预测并关联真值，重算风险预测、下一观察余弦与误差、同动作异状态、同状态异动作和 424 个旧终局分叉。正式核验是只读的。完整核验同时从训练转移重建数值归一化、核带宽、地标及核归一化，核对两个监督头的训练目标最优性条件，再将重新加载的参数应用于全部验证输入。

每条 `effect_predictions.jsonl.gz` 记录指向一个 `outputs/` 相对的 `vector_file` 和从零开始的 `vector_row`。分片解压后是按行存储、每行 768 个小端 float32 的矩阵。预测概率、状态－动作特征指纹、模型哈希和反馈向量哈希保存在同一行。用 `input_id` 连接 `inputs/<cohort>.jsonl.gz`，可还原完整可见前缀和实际候选。原始回执的位置位于 `source_episode_index.jsonl.gz`，带行号的文本使用从 1 开始的行号。一个规范转移可以有多种已观察到的后续终局，归档保留每个来源的真实结果。

正式运行遇到两处发布问题。仓库原先忽略 `.npz`，本轮只允许跟踪九个已训练的参数文件。冻结后的评估器已经算完统计，原标准库 JSON 写入器无法直接保存 NumPy 布尔标量。公开入口使用 `write_evaluation.py` 将数值标量转换为等值的 Python 类型后写入。两处均未重训模型、改写预测、调整阈值或更换评价指标。

## 在独立目录重建全部离线实验

拟合需要 NumPy、SciPy、scikit-learn 和 threadpoolctl。MPNet 使用[原锁定的 CPU 环境与本地权重](../expel_0/run_commands.md)。不需要重新下载或运行 ALFWorld。下列命令在新输出目录写入，以免覆盖发布结果。

```powershell
$env:EXPEL7_OUT = "$PWD/.local/expel7-repeat/outputs"
$env:EXPEL7_WORK = "$PWD/.local/expel7-repeat/work"
$rt = ".local/fd2/env/Scripts/python.exe"
python -E -u experiments/expel_7/run.py engineering
python -E -u experiments/expel_7/run.py build
python -E -u experiments/expel_7/run.py sequence --runtime $rt
python -E -u experiments/expel_7/run.py encoder-audit --runtime $rt --record
python -E -u experiments/expel_7/costs7.py
python -E -u experiments/expel_7/run.py report
Remove-Item Env:EXPEL7_OUT, Env:EXPEL7_WORK
```

完整编码按固定文本哈希排序后每 256 个文本形成一个可恢复的归档分片，原生模型每批 16 段。正式采集额外用两个 CPU 进程预先计算输入分片 30–57 和 58–84，分片内文本次序和编码方式一致，序号从零起。串行命令使用完全相同的批次。缓存完成后依次提交特征、训练参数和盲预测的校验清单，最后才编码 N 组的下一条观察用于评价。模型参数文件含地标向量、核变换、数值缩放及两个预测头，载入时不需要重新拟合。Git 登记仅用于正式研究目录。独立重现默认不修改 Git 历史。

原编码器核验会对每个文本重做完整分词，并对各个向量库中按种子抽到的整批和含最长文本的整批重新编码，要求 float32 按位一致。加 `--full` 可以重算所有分片。数值耗时、软件版本和发布时的核验范围见[成本](outputs/cost_summary.json)、[核验记录](outputs/native_encoding_audit.json)与[拟合清单](outputs/trained_predictor_manifest.json)。

## 加载预测器处理给定候选

```python
import sys
sys.path.insert(0, "experiments/expel_7")
from common7 import OUT, lines
from predict_effect import ActionEffectPredictor

row = lines(OUT / "inputs" / "N.jsonl.gz")[0]
model = ActionEffectPredictor(split="UV_N", mode="M2")
result = model.predict(row["before"], row["action"])
print(result["p_no_effect"], result["predicted_observation_vector"].shape)
```

对于未出现在本次特征库中的新文本，在原 MPNet 环境中用 `native_new_text=True` 重新编码可见字段。返回值只是一项预测，不意味着该命令已被派发。
