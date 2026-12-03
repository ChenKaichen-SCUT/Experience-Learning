# 复核 FD2

这次实验在 Windows 11、Python 3.13.12、RTX 4060 Ti 8 GB 上运行。本仓库保存代码、上游差异、冻结协议和逐步证据摘要。完整题面、参考答案、原查询、原始工具回包和 DeepSeek 多轮消息存于本机被 Git 忽略的 `.local/fd2/`。公开表中可用调用编号在本机查回原件。[固定来源](../../protocol/fd2/sources.lock.json) · [实测软件版本](../../protocol/fd2/runtime.lock.json)

## 只复核公开材料

从正常的 Git 克隆根目录运行下列命令。它们核对 FD1 基线、文件哈希、所有计划题目、评分转移、费用和有限资源的计数。

```powershell
python -m pip install -r requirements.txt
python scripts/fd2_verify.py --public-only
python -m unittest discover -s tests -p "test_fd2*.py" -v
```

本机有固定源码、私有原件和验证集投影时，去掉 `--public-only` 可逐一核对真实回包、模型所见信息及评分隔离。本机还在实际运行环境中执行 `.local\fd2\env\Scripts\python.exe -m unittest discover -s tests -p "test_fd2*.py" -v`，其中包括使用真实上游消息类和合成工具回包的控制循环测试。运行 `scripts/fd2_verify.py --public-only --remote <完整提交号>` 可以将 GitHub 上的文件与本地清单逐个比较。

## 本次部署与运行路径

1. 以 FD1 提交 `714b3cc` 为基线，复用固定版本的验证题投影、官方完整手册和源码。FINDER 的源码校出到 `vendor/finder/`，Tevatron 取 FINDER 自带 BrowseComp-Plus 锁文件指定的提交，放入 `.local/fd2/tevatron/`。两份差异可以在上游干净检出上分别执行 `git apply --check`。[官方 FINDER 源码](https://github.com/larryinx/finder/tree/5ec44da85fc3a98463c8326cd0fd6e82a150b77f) · [官方 DeepSeek 手册](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts/blob/a59109512ba3b4fae8673efed9dd8159c4c1ee77/experience/deepseek/finder.md) · [Tevatron 编码与检索实现](https://github.com/texttron/tevatron/tree/67eb67604c0e7d1753fefe3b232ddfb84795f5ea)
2. `fd2_prepare.py` 从未改动的 FD1 回执恢复四条查询，仅为三道开发题准备彼此分开的题面与评分输入。`fd2_download.py` 分块下载指定语料、官方向量、8B 权重和两个用途不同的 tokenizer。完整文件与官方摘要匹配后才交给加载器。CUDA wheel 同样核官方 SHA256。[下载清单](download_inventory.json) · [传输来源](../../protocol/fd2/download_transport.json)
3. 使用隔离的 Python 环境和锁定的推理依赖，按官方源码运行 MCP 服务。共同补丁让 FP16 编码器可分放于 GPU/CPU，逐行组读取 Parquet 原文，固定本地截断 tokenizer，并仅在回环地址监听。使用原 `DenseModel.encode_query`、EOS pooling、归一化、原 task prefix、8192 上限、原始内积向量和前 5 个 512-token 窗口。预检用已知文档号核对序列化，随后用两条历史查询及一次重复实际校准排名和内容。两种检查有独立回执。[共同环境补丁](../../patches/fd2_environment.patch) · [实际服务与校准](retriever_preflight.json)
4. 先运行 `fd2_retrieve.py replay`，再用 `fd2_review.py blind` 生成打乱顺序的私有结果包。人工在不知道查询臂的情况下对 20 个位置做记录，冻结后用 `reveal` 恢复对应关系。作者的原版用完整手册，局部的无手册查询只用于同前缀比较。[局部结果](local_query_comparison.jsonl) · [盲审记录](../../protocol/fd2/blind_findings.json)
5. 根据局部实测一次性冻结研究补丁。正式执行命令为 `.local\fd2\env\Scripts\python.exe scripts/fd2_run.py`。O、M 共用固定版本的 `SearchAgent.arun`、系统提示、原题、完整手册、独立消息历史、真实 search 和同一判断器。每题从零开始。接口适配保留原始工具参数、消息 ID 和多轮推理字段。达到共同上限时执行一次无工具终答，评分发生在终答持久化后。已返回的请求只能为同一逻辑步骤恢复，不跨臂注入。开销按 usage 回执、时段及缓存命中结算。[补丁](../../patches/fd2_checkpoint.patch) · [冻结决定](../../protocol/fd2/intervention_decision.json) · [模型接口](https://api-docs.deepseek.com/guides/thinking_mode/) · [计价](https://api-docs.deepseek.com/quick_start/pricing/)
6. `fd2_trace_review.py` 从实际日志逐轮重建行动前可见窗口。人工标注保存于协议，`fd2_report.py` 合并真实排名、评分、调用账本与审阅并生成公开表。公开文件、暂存区及本轮中间提交均纳入发布核验。[人工规则](../../protocol/fd2/review_rules.md) · [逐轮记录](decision_events.redacted.jsonl) · [配对及费用](cost_summary.json)

最初的 30 分钟准备门限曾触发停止传输。用户随后明确要求继续下载并取消墙钟限制。记录保留了暂停、续传、校准、模型调用及报告各自的时间。三道开发题、每臂 12 搜与 12 个主体决策轮、0.50 美元上限在恢复前后相同。[首段记录](first_transfer_snapshot.json) · [时间修订](../../protocol/fd2/timing_amendment.json) · [事前队列](../../protocol/fd2/sample_manifest.redacted.json)
