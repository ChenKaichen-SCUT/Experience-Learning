# 复现与断点续跑

所有命令从本仓库根目录执行。完整实验产物位于 `experiments/expel_0/outputs`。公开复核只需 Python 3.11 或更高版本。

```powershell
python experiments/expel_0/run.py verify
```

报告中的配对区间图直接读取已发布的总体指标。在含 Matplotlib 的 Python 环境中运行 `python experiments/expel_0/figure.py` 即可重绘。

## 原工作站准备

ALF0 的官方数据、Docker 镜像、Qwen3-8B GGUF 和 llama.cpp，以及 ALF1 的封存回执目录沿用原路径。原始 ALF1 重新导入需要本机 `.local/alf1/episodes` 和历史身份映射。公开的经验池保存全部 90 条轨迹及模型可见文本，可直接用于独立分析。[ALF0 环境安装](../../reports/alf0/README.md) · [ALF1 数据来源](../../reports/alf1/README.md) · [版本与文件哈希](outputs/environment_info.json)

```powershell
$py = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONUTF8 = '1'
$env:PYTHONPATH = 'experiments/expel_0;scripts;.local/fd2/extras;.local/fd6/deps;.local/expel0/deps'
$env:TIKTOKEN_CACHE_DIR = (Join-Path (Get-Location) '.local/expel0/tokenizer-cache')
git clone https://github.com/LeapLabTHU/ExpeL.git .local/expel0/upstream
git -C .local/expel0/upstream checkout --detach e41ec9a24823e7b560c561ab191441b56d9bcefc
& $py -m pip install --target .local/expel0/deps --no-deps tiktoken==0.14.0 sentence-transformers==5.1.1 scikit-learn==1.7.2 scipy==1.16.3 joblib==1.6.0 threadpoolctl==3.8.0 cloudpickle==3.1.3 Pillow==13.0.0
& $py -c "import tiktoken; print(tiktoken.get_encoding('cl100k_base').encode('example'))"
```

已有环境含 PyTorch 2.9.1、transformers 4.56.2、faiss-cpu 1.12.0 及 LangChain Core 0.3.86。上述安装只补充本次用到的包。准备固定版本的 MPNet 时可以将下载站点换为提供同一 revision 的镜像。本次模型文件实际 SHA256 为 `78c0197b6159d92658e319bc1d72e4c73a9a03dd03815e70e555c5ef05615658`。[模型版本](https://huggingface.co/sentence-transformers/all-mpnet-base-v2/tree/e8c3b32edf5434bc2275fc9bab85f82640a19130)

```powershell
$dest = '.local/models/all-mpnet-base-v2'
New-Item -ItemType Directory -Force -Path "$dest/1_Pooling" | Out-Null
$url = 'https://huggingface.co/sentence-transformers/all-mpnet-base-v2/resolve/e8c3b32edf5434bc2275fc9bab85f82640a19130'
foreach ($item in @('modules.json','config.json','tokenizer.json','tokenizer_config.json','special_tokens_map.json','vocab.txt','sentence_bert_config.json','1_Pooling/config.json','model.safetensors')) {
    curl.exe --fail --location --silent --show-error --retry 2 "$url/$item" --output "$dest/$item"
    if ($LASTEXITCODE -ne 0) { throw "下载失败 $item" }
}
Get-FileHash -Algorithm SHA256 -LiteralPath "$dest/model.safetensors"
```

## 新运行与恢复

同一条命令负责导入、配对、提炼、建库、预检、四组评估、统计、复核及报告。指定独立目录可以完整保留已发布的主实验。重复指定同一目录时，控制器读取已确认的逐调用、逐步和逐题记录。程序独占该目录的写锁。

```powershell
& $py experiments/expel_0/run.py all --run-dir .local/expel0-repeat
& $py experiments/expel_0/run.py verify --run-dir .local/expel0-repeat
```

若新工作站已安装同版 ALF0 环境、模型和上述依赖，也可以从公开的已核验经验池重新学习及盲测。下面只复制输入与独立语法复核凭据。控制器会在本机逐一重新 reset、提炼规则、重建索引并实测四组。

```powershell
$again = '.local/expel0-from-published'
New-Item -ItemType Directory -Force -Path "$again/outputs" | Out-Null
foreach ($item in @('experience_pool.jsonl','dataset_summary.json','learning_plan.json','test_manifest.json','grammar_smoke.json')) {
    Copy-Item -LiteralPath "experiments/expel_0/outputs/$item" -Destination "$again/outputs/$item"
}
& $py experiments/expel_0/run.py all --run-dir $again
```

分阶段执行的等价命令如下。原工作站主实验以相同 Python 入口函数运行，成果目录为默认的 `outputs`，逐题断点位于 `.local/expel0/evaluation/<组>/<题号>`。

```powershell
& $py experiments/expel_0/run.py prepare --run-dir .local/expel0-repeat
& $py experiments/expel_0/run.py learn --run-dir .local/expel0-repeat
& $py experiments/expel_0/run.py retrieve --run-dir .local/expel0-repeat
& $py experiments/expel_0/run.py evaluate --run-dir .local/expel0-repeat
& $py experiments/expel_0/run.py analyze --run-dir .local/expel0-repeat
& $py experiments/expel_0/run.py diagnose --run-dir .local/expel0-repeat
```

针对已发表的缺陷调查，`& $py experiments/expel_0/review_source.py` 从本机 ALF1 的 B13 初始状态重放游戏文件自带的四步解。它读取原训练游戏的 PDDL 和真实环境回包，把结果写到 `outputs/diagnostics/historical_clean_replay.json`，全程无需模型调用。

## 查看某道题的实际输入与环境反馈

四份 `eval_*.jsonl` 每行含一个完整游戏。`model_calls` 保存按顺序发送的请求及后端原始响应，`trajectory` 保存模型调用序号、实际派发指令、原始环境回包、可见反馈。调用序号从 1 开始。检索日志中的距离越小，任务向量越接近。

```powershell
$tid = 'U001'
$row = Get-Content -Encoding UTF8 'experiments/expel_0/outputs/eval_full_expel.jsonl' | ForEach-Object { $_ | ConvertFrom-Json } | Where-Object task_id -eq $tid
$row.model_calls[0].request.messages[0].content
$row.model_calls[0].response.choices[0].message.content
$row.trajectory | Select-Object step,dispatched,actor_feedback
```
