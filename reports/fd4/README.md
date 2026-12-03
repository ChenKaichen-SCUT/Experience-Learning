# FD4 实验协议与复核

[中文结果](summary.md) · [四个案例](qualitative_cases.md) · [研究取舍](next_direction.md) · [原始指引](../../docs/FINDER_FD4_TWO_DIAGNOSTICS_GUIDE.md)

## 数据和运行条件

基线提交为 `100abda21181d2b0bf63d16f61368309cec31f8a`。29 个 FD2 文件共 21,432,452,418 字节逐一复验了 SHA-256。服务只注册官方 search，原 Qwen3-Embedding-8B FP16、CPU/GPU 分层、CPU FAISS、100,195 × 4,096 索引、原查询前缀、eos pooling、归一化、top-5 和 Qwen3-0.6B 分词器的 512-token 开头窗口均沿用。对同一条 FD3 查询重搜，五个文档顺序、片段及所有分数完全相同。[来源与哈希](../../protocol/fd4/sources.lock.json) · [实际校准回执](retriever_preflight.json)

执行器是原 FINDER 控制循环，FD4 包装仅恢复已有决策状态、挂接对应工具、管理本地限额和回执。关闭 FD2、FD3 提醒，保留原题和含 16 条经验的完整手册。执行器的 target 为空。历史 assistant 消息及其工具 ID 按原始 wire 保真回传。局部预算耗尽统一允许一次无工具终答。正常和末次终答的输出上限均为 16,384，FD3 同一上限为 8,192。本轮首次付费前重新核验接口、上线版本和费率，单个格式探针取得实际指纹，八臂均匹配 FD3。实验实行单检索服务、单模型请求并发，未重装环境或下载大文件。[模型与配置](../../protocol/fd4/config.redacted.json) · [接口核验](../../protocol/fd4/api_schema.json) · [费用快照](../../protocol/fd4/price_snapshot.json)

D1 每臂最多 6 次工具和 6 个常规决策，R 最多读 2 页，含在 6 次工具内。文档必须已在本臂前缀或其新增搜索中出现；从原文开头按序分页，每页最多 4,096 个原片段分词器的 token。S 只看 search。T07 顺序 S、R，T02 顺序 R、S。达到了自主阅读的证据条件，按协议跳过受控选页。每次读页的哈希、原文字符和 token 范围见工具账本。[冻结状态与判据](../../protocol/fd4/visibility_plan.json) · [读页回执](tool_calls.redacted.jsonl)

D2 逐批扫描 FD2 的 3 条 O、3 条同题 M 及 FD3 的 7 条 O。每题最多精读 3 个状态，分类只依据实际查询、可见材料与通常的终答文字。公开报告不引用私有推理。T03 比较原第 11 搜和 FD3 在未知终答及参考时已经冻结的替代查询。V01 是既定审查顺序中第一个有明确关系变化的原版成功题，新替代查询只用原题表述。D2 的首搜都重新执行，控制器用相同格式明确给出本臂查询和全部五段，计入限额；之后原模型自由搜索。每臂最多 8 搜、8 个常规决策，两题均先 Q0 后 Q1。已知成功题控制在本轮八搜局部预算内。所有固定主配对评分封存后才开始这一个附加对照。[关系表](../../protocol/fd4/relation_fields.json) · [审查规则](../../protocol/fd4/relation_review_rules.md) · [主干预](../../protocol/fd4/relation_plan.json) · [成功对照](../../protocol/fd4/relation_control.json)

每个新臂的真实回包先单独评是否足以支持所问事实，冻结支持判断后才打开新终答并独立评分。优先使用 FD3 的提取和规范化精确匹配，不相同时另发官方 BCP 评分模板；错误、技术未知和明确弃答按原评分规范处理。D2 的“候选人的摄影首作”与“证明所求剧名”是不同层级。旧结论对审阅者已公开，本轮不是双盲实验。所有执行器请求均可离线逐条重建，以证实其中只有自身前缀和工具材料。[评分前的证据判断](../../protocol/fd4/evidence_review.json) · [配对封存顺序](../../protocol/fd4/fixed_completion.json)

## 费用和计数

每次模型调用前单独登记不可重复的请求 ID，按请求字节的保守输入上界、无缓存峰价和最大输出预约美元，保留终答和评分余量。SQLite 中的未知费用继续占用预约。实际 USD 按每个请求的缓存命中、缓存未命中、输出用量及生效时段结算。模型 43 个请求含 1 次格式检查、34 次常规决策、5 次预算终答、3 次独立评分。45 次实验工具操作，另有 1 次校准。阅读文本按 Qwen 分词器单列首次返回与后续送入模型的累计 token；服务端只给整个请求计费，不能将缓存和生成费用精确拆给某一页。[费用账本](cost_summary.json) · [逐 HTTP 回执](calls.redacted.jsonl)

## 实际入口

以下命令在项目根目录下使用既有 FD2 环境。原运行由 `fd4_service.py` 启动受期限监管的本地 search 服务，随后依次完成预检、冻结、续跑、证据审读、评分和封存。历史账本以只读方式打开。当前阶段已经封存，复核无需再次调用模型。

```powershell
$fd4python = (Resolve-Path '.local/fd2/env/Scripts/python.exe').Path
$env:PYTHONPATH = 'scripts;.local/fd2/extras'
& $fd4python scripts/fd4.py verify
& $fd4python -m unittest discover -s tests -p 'test_fd[34]*.py' -v
```

原实验步骤对应的 CLI 子命令为 `serve`、`preflight`、`diagnose-visibility`、`audit-relations`、`diagnose-relations`、`score`、`diagnose-relations --control`、`score`、`report`、`seal`。运行入口复用已完成的本臂记录，封存标志和原时钟阻止新增付费调用。公开文件可用 `python scripts/fd4.py verify --public-only` 校验。完整本地验收还会重建 39 个执行或预算终答请求，按页对照原语料，复算隔离评分、授权范围、成本、逐文件哈希及脱敏边界。审阅摘要、私有全文与发布清单之间以哈希对应。[工程验收](engineering_checks.json) · [发布清单](manifest.json)

上游工具、经验、数据与接口的公开出处为 [FINDER 源码](https://github.com/larryinx/finder/tree/5ec44da85fc3a98463c8326cd0fd6e82a150b77f)、[作者经验](https://huggingface.co/datasets/Yinxxx/finder-bcp-artifacts/tree/a59109512ba3b4fae8673efed9dd8159c4c1ee77/experience/deepseek)、[BrowseComp-Plus](https://huggingface.co/datasets/Tevatron/browsecomp-plus/tree/144cff8e35b5eaef7e526346aa60774a9deb941f) 和 [DeepSeek 费率](https://api-docs.deepseek.com/quick_start/pricing/)。
