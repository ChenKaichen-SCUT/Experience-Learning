# 运行与独立复核

在仓库根目录使用 Python、NumPy 和 threadpoolctl 复算。普通核验无需 GPU、Qwen、Docker 或 ALFWorld。它按内容哈希读取归档中的冻结 MPNet 向量，重新构造检索和 M2 特征。

```powershell
python -E -u experiments/expel_12/run.py verify
python -E -u experiments/expel_12/remote_verify.py --commit HEAD
```

如果工作站已有 GitHub 代理，远端命令可带 `--proxy`。它从 GitHub 建立独立的稀疏检出，核验主分支及两个旧标签，并把核验记录写到 `.local/expel12/github-*/verification.json`。该回执位于检出目录之外，避免在刚核验的版本中添加循环依赖。

## 原工作站的阶段顺序

下列阶段用于解释采集过程。核对已发布结果时不必重复采集。

```powershell
python -E experiments/expel_12/run.py checkpoint
python -E experiments/expel_12/run.py memory
python -E experiments/expel_12/run.py diagnostics
python -E experiments/expel_12/run.py preflight
python -E experiments/expel_12/run.py freeze
python -E experiments/expel_12/run.py generate
python -E experiments/expel_12/run.py collect
python -E experiments/expel_12/run.py analyze
python -E experiments/expel_12/run.py verify
```

原生采集依赖项目此前固定的 Qwen GGUF、llama.cpp、原生 Python、CPU MPNet、Docker 镜像和本地 ALFWorld 游戏。启动器沿用仓库的本地依赖目录。每个候选仅发起一次模型调用。新分支的技术恢复检查原始 reset 和前缀回执。遇到任务失败直接封存。已封存的生成和续程阶段默认跳过。变更实验时请使用独立产物目录，已发布版本保持只读。
