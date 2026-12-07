# ExpeL-0 方法复现记录

本实验检验同一台机器上的冻结 Qwen3-8B 能否从 ALF1 的成功与失败中获益。比较单位是一道独立的 ALFWorld 游戏。四组共用初始环境、提示模板、动作解析、模型、贪心解码和停止条件。模型角色从论文中的 GPT-4 提炼、GPT-3.5 执行，改为同一个本地模型。论文的绝对成功率与本轮不能直接换算。[论文](https://arxiv.org/html/2308.10144) · [项目介绍](https://andrewzh112.github.io/expel/)

## 锁定的实现

上游提交为 `e41ec9a24823e7b560c561ab191441b56d9bcefc`，本仓库起点为 `2c560ae5341a4cb84f9009960082388e27c89fe0`。独立模块用 Python AST 从固定 Git 对象读取所需定义，改接本地模型和已安装的 LangChain 消息类。规则解析、计数更新、提示模板、示例字符串、分组函数、ReAct 单步、动作解析和 ALFWorld 环境包装的函数体来自上游原文件。冻结清单还记录了实际运行模块的字节哈希。[上游版本](https://github.com/LeapLabTHU/ExpeL/tree/e41ec9a24823e7b560c561ab191441b56d9bcefc) · [源文件及环境身份](outputs/environment_info.json) · [运行前冻结](outputs/evaluation_freeze.json)

| 上游入口 | 本机执行行为与必要适配 |
|---|---|
| `train.py`、`agent/reflect.py`、`memory/episode.py` | 上游按任务记录尝试，获胜和失败轨迹分别保存。本轮 Stage 1 由 ALF1 核心集替代。逐条校验结果文件、事件、响应字节哈希及环境回执链。ALF1 的动作输出没有独立思考字段。保留 98 次无法解析的原文和当时的格式反馈，这些决定没有环境动作。 |
| `insight_extraction.py`、`ExpelAgent.create_rules` | 原交叉验证训练索引改成固定的 30 个 ALF1 游戏。按游戏别名及轮次稳定排序，使用同一 reset 的全部成败组合。比较阶段结束后，取每题首条成功，照源码为每个训练 ID 重新打乱副本，采用最后一次分组。`random_divide_list` 均衡组长，14 条得到 7 和 7，参数为 8。 |
| `_build_critique_prompt`、`prompts/templates/` | 初始规则列表为空，比较和跨题成功调用都传入当前整套规则。每次模型回复后立即应用更新。历史动作以官方示例的 `> 动作` 形式呈现，保留实际观察，包括失败反复和长轨迹。原始逐步输出、累计 score 和 done 另存在经验池。 |
| `parse_rules`、`update_rules` | 原 parser 识别英文操作，拒绝空文本、含指定大写操作词的正文或未以句号结束的正文。更新先按旧集合做子串匹配、去重与 EDIT 转 AGREE，再按 REMOVE、AGREE、EDIT、ADD 执行。匹配已有文本的 REMOVE/AGREE 可忽略模型写错的编号。ADD 为 2 票，EDIT/AGREE 加 1，REMOVE 减 1，旧表长达到 15 时减 3，清零后删除并稳定排序。长度达到 10 时切换提示后缀，保留全部最终规则。 |
| `agent/react.py`、`prompts/alfworld.py`、`models/llm.py` | 保留 alfred、每类两个基础示例、规则插在当前题之前，以及相邻 HumanMessage 合并的原行为。实际发送给 Qwen 的是一条 user 消息。环境动作前可连续生成 think；第三次仍在思考就派发官方 N/A。执行调用沿用换行停止符。独立地关闭 Qwen 原生 thinking。 |
| `setup_vectorstore`、`update_dynamic_prompt_components` | 学习索引仅含 ALF1 的真实成功和官方静态示例。每个成功游戏一份任务向量，候选保留全部成功轨迹。静态示例沿用前三行构成检索键的切法，部分键因此含首条 think。历史键沿用官方文本启发式分型，查询按实际游戏类型筛选。采用本地 CPU SentenceTransformer、FAISS IndexFlatL2、8 个缓冲候选和前 2 个不同任务键。选择同题字符数最短的成功轨迹，平局取先出现者，候选不足时使用实际数量。 |
| `eval.py`、`envs/alfworld/alfworld.py` | 固定规则和索引后，对官方顺序的 134 个 valid_unseen 游戏各运行一次。每次 reset 在独立环境进程中完成，实际观察均与官方任务表一致。保留动作小写处理、put 语法标准化、连续相同动作提前终止、成功反馈和 20 步上限。以 ALFWorld 的 won 判定成功。 |

## 本机接口及公平性

ALFWorld 0.5.0 的普通放置命令为 `move OBJECT to RECEPTACLE`。在独立的 ALF0 训练 smoke 中，两次重置后执行相同取物前缀，官方 ExpeL 的 `put alarmclock 1 in/on shelf 1` 收到 `Nothing happens.`，本机等义命令得到 won。四组对已解析成 `put 编号物品 in/on 编号容器` 的命令使用相同的纯语法映射。映射不读取菜单、位置或其他状态。每步同时保存上游动作、本机动作、原始环境回包与 Agent 可见反馈。[语法实测](outputs/grammar_smoke.json)

生成服务复用 ALF0 使用的 GGUF 权重、聊天模板、llama.cpp 构建和回环接口。Qwen3-8B 使用 Q4_K_M 权重，K/V 缓存采用 q4_0。主实验每个游戏第一调用冷启动提示缓存，后续仅复用相同前缀。四组均设 temperature 0、seed 42，环境种子 1729。ALF1 采集使用 temperature 0.7、16,384 上下文、50 个决策机会及另一套动作协议，故其 27/90 仅描述经验来源。[模型运行参数](outputs/model_runtime.json) · [四组配置](outputs/resolved_config.yaml)

固定 GGUF 文件头中的 `qwen3.context_length` 实测为 40,960，llama.cpp 的实际 slot 也是 40,960。`model_runtime.json` 的 `native_context` 字段表示这个本机 GGUF 配置。官方模型卡把 Qwen3 的原生支持长度列为 32,768，另列出启用 YaRN 后的 131,072。本实验使用模型卡所示的 40,960 大小的 llama.cpp 窗口，四组均未额外启用 YaRN。[固定版本模型卡](https://huggingface.co/Qwen/Qwen3-8B-GGUF/blob/7c41481f57cb95916b40956ab2f0b139b296d974/README.md) · [文件头与实际配置](outputs/environment_info.json)

任务相似度模式在每一步使用同一个原始任务文本。一次性冻结各题的检索结果与同一查询逐步重复检索等价。分型索引的实际字节和所有候选、分数、短轨迹选择、排除理由均已保存。当前任务身份和重复身份按带后缀的任务键判断。所有独立测试使用此前未进入规则或索引的游戏；协议检查路径、文件内容、初始事实及目标、旧实验题目与基础示例的可见布局和目标。[测试清单及排除记录](outputs/test_manifest.json) · [真实 reset 记录](outputs/test_resets.json) · [检索日志](outputs/retrieval_trace.jsonl)

## 上下文与原固定阈值

| 路径 | 本机处理 |
|---|---|
| `max_fewshot_tokens=auto` | 上游用 GPT tokenizer 衡量 12 条完整静态示例，最大值为 953。主实验不按此长度排除成功轨迹。用同一 FAISS 排名和 cl100k_base 离线重算，有 16/134 个查询的选择发生变化。每题同时保存两个选择结果。本实验属于无额外 token 预算的本地适配。 |
| `BaseAgent.is_truncated` | 移除旧 GPT 的 15,800 历史阈值。统计文件按原 GPT 编码事后检查实际提示。上游的 20 个环境步与重复动作停止仍生效。 |
| `critique_truncate_strategy` | 源码 13,000 token 筛选用于单独的全失败提炼函数。正式 `create_rules` 调用同题比较及跨成功组，这条筛选路径没有参与。 |
| `long_context_llm` | 本次只使用本地 40,960 窗口，关闭 context shift，输出由自然结束或后端真实容量决定。没有手册或提炼输出长度预算。HTTP 错误、完整原请求和实际 token 会保存在对应调用目录。 |

每次规则更新写入独立 checkpoint，恢复时核对计划、输入、旧规则的组合哈希。逐题评估保存每次请求、响应及环境步骤，重启时在新环境复放已确认的模型输出，逐步对照环境回执，再继续尚未完成的调用。内部工程 smoke、主实验、同题新进程复核和换序提炼分别记账。下游可以从正式记录重算成功率和配对统计。[复现命令](run_commands.md) · [官方核心源码](https://github.com/LeapLabTHU/ExpeL/blob/e41ec9a24823e7b560c561ab191441b56d9bcefc/agent/expel.py)

四组适用相同的容量处理。有后端真实容量回执时保留原请求、已生成文本、用量与终止原因，按最后一次实际环境回包计分。复核时从相同开局重放已经派发的命令，逐条核对原回包，终止处额外模型调用数为零。对这类轨迹，首个请求至容量回执的时间可恢复，重启前每一步环境处理耗时记为缺失。[容量处理实现](capacity.py)

长度筛选的执行对照在四组全部封存后进行。对恢复官方 953-token 筛选会改变有序示例的每个游戏，用相同 E3 设置、同一份规则和相同初始状态重跑一次。示例顺序和内容都未变的游戏沿用已记录的 E3 输出。原始四组和这次单因素对照分别保存。[原设置下的检索选择](outputs/retrieval_trace.jsonl) · [复核实现](diagnostics.py)
