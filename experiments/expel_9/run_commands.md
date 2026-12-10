# ExpeL-9 复现与核验

从仓库根目录执行。数值阶段依赖 NumPy、SciPy、scikit-learn 和 threadpoolctl。原始 CPU MPNet 权重只在重新编码或原生编码核验时需要。常规复现使用已提交的向量，无需 Qwen、游戏环境或网络推理。GitHub 检出本身需要网络。

## 完整只读核验

```powershell
python -E -u experiments/expel_9/run.py verify --full
```

程序检查封存的 Git 阶段与旧目录树，主动尝试被禁止的数据读取，并从原始回执独立展开所有前缀和真实成功见证。它复核加权 Ridge 的正规方程、无截距模型交换动作后的符号、所有主要排序的游戏级重采样，并在临时空目录重建数据、训练六个新模型、预测和评分。核验不会重训 ExpeL-7，也不运行 ExpeL-8 实验。

## 在空目录重放本次实验

```powershell
python -E -u experiments/expel_9/run.py replay
```

默认创建独立的 `.local/expel9/replay-*` 目录，可用 `--out` 指定其他空目录。该命令复用归档的冻结 MPNet 向量。模型参数、预测、数值评价及逐例证据在原数值环境中进行逐字节核对。性能计时不参与字节比较。不同 BLAS 或库版本可能存在浮点差异。

## 单独运行各阶段

```powershell
$env:EXPEL9_OUT = Join-Path ([IO.Path]::GetTempPath()) ("expel9-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path $env:EXPEL9_OUT | Out-Null
Copy-Item experiments/expel_9/outputs/checkpoint_manifest.json $env:EXPEL9_OUT
python -E -u experiments/expel_9/run.py data
if ($LASTEXITCODE -ne 0) { throw "Data preparation failed" }
$audit = Get-Content -Raw (Join-Path $env:EXPEL9_OUT 'progress_dataset_summary.json') | ConvertFrom-Json
if ($audit.phase_C.training_permitted) {
    Copy-Item experiments/expel_9/outputs/embedding/part-* (Join-Path $env:EXPEL9_OUT 'embedding')
    python -E -u experiments/expel_9/state_texts.py seal
    foreach ($step in @('freeze','fit','models','predict','seal','evaluate')) {
        python -E -u experiments/expel_9/run.py $step
        if ($LASTEXITCODE -ne 0) { throw "ExpeL-9 failed at $step" }
    }
}
Remove-Item Env:EXPEL9_OUT
```

训练和预测可以用 `--split UV_N`、`--split U_V` 或 `--split V_U` 选择方向，用 `--kind state` 或 `--kind progress` 选择模型。状态与动作进展预测由不同的受限进程执行。评价才会连接测试标签、即时反馈类别、旧终局结果与旧静态对照。

若需用项目原生运行时重新编码，在上述空目录执行完 `data` 后，将复制向量和 `state_texts.py seal` 两步替换为以下命令。权重目录应符合 `experiments/expel_0/outputs/environment_info.json` 中的文件哈希。

```powershell
python -E -u experiments/expel_9/run.py encode --runtime .local/fd2/env/Scripts/python.exe
```

若需对发布的原生编码单独核验，可在未设置 `EXPEL9_OUT` 的情况下运行下列命令。它重新分词每个新增文本，检查每个内容 token 的哈希和切片，然后逐位比较固定抽样分片及含最长文本的分片。

```powershell
python -E -u experiments/expel_9/run.py native-audit --runtime .local/fd2/env/Scripts/python.exe
```

## 从全新 GitHub 检出核验

```powershell
python -E -u experiments/expel_9/remote_verify.py --commit HEAD --full
```

在独立对象库检出指定提交及全部验证所需文件，包括 1,169 个更早的原始回执文件。运行完整核验后，输出远端 main、里程碑标签、检出状态和 JSON 回执。需要代理时可通过 `--proxy` 指定。冻结模型、向量与所有源回执在新检出中重新校验。原生 MPNet 的单独复核记录随发布保存。

各阶段的确切提交和受保护文件记录在[发布历史](outputs/publication_stages.json)。各方向的游戏及训练包见[原始划分](outputs/progress_split_manifest.json)。
