# 复核 FD3

本轮基于 FD2 的封存提交 `ce7bc89`。三次新校准、每条首次轨迹和每个局部续跑均使用独立的 FD3 账本。文档号采用匿名摘要，公开表将真实检索调用号、返回位置、窗口哈希、决策前缀和本地原件联系起来。完整题面、答案、检索片段、原始消息和模型推理只保存在本机。

在正常 Git 克隆中可以核对公开报告、八个预定位置、真实调用数、费用、转移和所有文件摘要。命令从仓库根目录运行。

~~~powershell
python -m pip install -r requirements.txt
python scripts/fd3.py verify --public-only
~~~

本机保有原始回执和 FD2 环境时，`.local\fd2\env\Scripts\python.exe scripts/fd3.py verify` 还会比对每一项实际查询及其返回窗口、同一轨迹中的请求/响应、正式时可见的消息、标准答案隔离和评分回执。合成测试使用 `.local\fd2\env\Scripts\python.exe -m unittest discover -s tests -p "test_fd3*.py" -v`。发布前对暂存内容和本轮历史提交一起检查，推送后从 GitHub 下载指定提交的归档复核文件字节。[工程核验](engineering_checks.json) · [发布清单](manifest.json)

## 实际运行路径

1. 新建 FD3 时间表和数据库。重新核对 FD2 已下载的 29 个文件及作者完整手册，校验了 21.43 GB 本地文件。启动脚本读原本的编码器、索引、语料和两个 tokenizer，临时目录、服务日志、端口和关闭标志均属于 FD3。三次搜索直接对照上轮排名、得分及窗口。[锁定来源](../../protocol/fd3/sources.lock.json) · [检索校准](retriever_preflight.json) · [FINDER 官方代码](https://github.com/larryinx/finder/tree/5ec44da85fc3a98463c8326cd0fd6e82a150b77f) · [作者的完整 DeepSeek 手册](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts/blob/a59109512ba3b4fae8673efed9dd8159c4c1ee77/experience/deepseek/finder.md)
2. `fd3_sample.py` 按原 FD1 序号补判，只在验证集分层。新增筛选只解码外部历史的终答。只为新验证题取得固定版本的小型加密问答列投影，列区间与 FD1 原始 SHA256 相符。标准答案保存在评分目录。外部 GPT-5 和 o3 的结果只决定选样分层。[完整固定队列](../../protocol/fd3/sample_manifest.redacted.json) · [官方题库](https://huggingface.co/datasets/Tevatron/browsecomp-plus/tree/144cff8e35b5eaef7e526346aa60774a9deb941f)
3. 使用 FD2 固定的 Python 环境。首次执行通过 `scripts/fd3.py collect` 调用上游 `SearchAgent.arun`。系统原手册、原题格式、search 工具、配置指纹和多轮工具消息均沿用真实原臂，每题最多 50 搜、50 个常规决策轮。每次 API 发送前以最高费率预约，收到 usage 后结算，判断器与执行器隔离。[固定配置](../../protocol/fd3/config.redacted.json) · [DeepSeek 官方价格](https://api-docs.deepseek.com/quick_start/pricing/) · [逐请求凭据](calls.redacted.jsonl)
4. `scripts/fd3.py inspect` 从私有回执建索引。每个决策的所有搜索算作同一生成批次，重复率以该批次生成前已经可见的窗口为基准。首次盲读私有包只含题面、实际查询和工具返回；第二遍再对照终答和参考。若执行局部续跑，在已结束的真实搜索批次后保存原始请求，在私有源码副本中恢复搜索数、轮数、已见文档及完整消息。两臂分别启动，修复指导只在 R1 首次决策短暂出现。首次轨迹不被续跑覆盖。[动作索引](decision_events.redacted.jsonl) · [修复冻结协议](../../protocol/fd3/repair_plan.json)
5. `scripts/fd3.py report` 根据封存原件重新导出计数。每次探针、截断、自然终答、预算终答和未结预约都保留。只读复核使用发布清单。阶段时钟和服务停止后，封存调度器结束本轮实验。[首次结果](baseline_results.jsonl) · [修复配对](repair_pairs.jsonl) · [费用与各阶段时间](cost_summary.json)

FINDER 的控制循环与手册归 Yinxi Li 等作者，来源和许可沿用 FD2 的署名记录。Tevatron BrowseComp-Plus、Qwen 模型和本地依赖维持各自的许可。公开归档只包含本项目代码、冻结协议、脱敏统计和可追溯的证据摘要。[FD2 来源与归属](../fd2/README.md)
