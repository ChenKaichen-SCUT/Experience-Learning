# ExpeL-0 真实缺陷调查

以下证据来自已完成的四组主实验。每题的动作、模型原始输入输出、环境成败及终止原因可按相同题号复查。[逐题四组结果](task_comparison.csv) · [逐题对照证据](investigation_evidence.json)

最清楚的提炼损失发生在写入规则表之前。18 次同题成败比较中，16 次回复没有一项操作被官方解析器识别。执行端也看到一种可以复现的失败：召回组会连续两次发送能正常返回描述的 `look`，触发上游的重复动作终止。两个现象发生在不同环节，可以分别检验。[学习日志](learning_trace.jsonl) · [代表题复跑](diagnostics/episode_repeats.jsonl)

## 提炼过程与规则

| 阶段 | 调用 | 上游识别操作 | parser 未识别行 | 更新器拒绝项 | 更新前后完全相同的调用 |
| --- | --- | --- | --- | --- | --- |
| compare | 18 | ADD 4, AGREE 1, EDIT 2, REMOVE 1 | 54 | 2 | L002, L003, L004, L005, L006, L008, L009, L010, L011, L012, L013, L014, L015, L016, L017, L018 |
| success | 2 | ADD 2, AGREE 2, EDIT 2, REMOVE 2 | 0 | 2 | — |

| 规则 | 重要性计数 | 首次出现 | 最后一次变更 | 原文 |
| --- | --- | --- | --- | --- |
| 1 | 4 | L001 | L019 | `<NEW RULE 2>: If an object is not found in the expected location, systematically search all possible locations in the environment.` |
| 2 | 3 | L001 | L019 | `<NEW RULE 4>: If an object is not immediately available, consider that it may be in a different location or requires additional steps to access.` |
| 3 | 2 | L019 | L019 | `<NEW RULE 6>: Always verify that you are in the correct location before attempting to interact with an object.` |
| 4 | 2 | L020 | L020 | `When interacting with objects, ensure that you are in the correct location before attempting to examine or manipulate them.` |
| 5 | 2 | L020 | L020 | `Always check the contents of a container before attempting to interact with its contents.` |
| 6 | 1 | L007 | L019 | `<NEW RULE 5>: If an object is not immediately available, consider that it may be in a different location or requires additional steps to access, and prioritize checking all relevant locations before giving up.` |

## 执行端实测

| 观察 | E0 | E1 | E2 | E3 |
| --- | --- | --- | --- | --- |
| 环境确认获胜 | 78 | 64 | 60 | 61 |
| 连续相同动作终止 | 32 | 54 | 53 | 60 |
| 20 步用尽 | 24 | 16 | 19 | 12 |
| 本机真实上下文耗尽 | 0 | 0 | 2 | 1 |
| 终止于重复动作且末次环境拒绝 | 32 | 31 | 53 | 43 |
| 至少一次连续思考后派发 N/A | 7 | 10 | 15 | 4 |

“环境拒绝”按原始环境反馈 Nothing happens. 计数。具体在哪一步失去有效进展，需要与同题其他组的动作和回包一起查看。[E0 完整轨迹](eval_no_learning.jsonl) · [E1 完整轨迹](eval_retrieve_only.jsonl) · [E2 完整轨迹](eval_insights_only.jsonl) · [E3 完整轨迹](eval_full_expel.jsonl)

## 同题独立复核

| 选择依据 | 游戏 | 组 | 原始胜 | 复核胜 | 动作序列相同 | 解析消息相同 |
| --- | --- | --- | --- | --- | --- | --- |
| E0 败、E3 胜 | U002 | E0 | 0 | 0 | True | True |
| E0 败、E3 胜 | U002 | E3 | 1 | 1 | True | True |
| E0 胜、E3 败 | U005 | E0 | 1 | 1 | True | True |
| E0 胜、E3 败 | U005 | E3 | 0 | 0 | True | True |
| 双方均败 | U001 | E0 | 0 | 0 | True | True |
| 双方均败 | U001 | E3 | 0 | 0 | True | True |

复核从冻结开局重新运行模型并派发动作，使用相同贪心参数。另一个提炼种子只重排最后两个成功组，复用同一末次成败比较状态。[复核结论](diagnostics/summary.json) · [复核执行日志](diagnostics/episode_repeats.jsonl) · [换序提炼](diagnostics/learning_seed_43.jsonl)

## 六条最终规则逐条核对

下表的 R1–R6 按冻结规则表的最终顺序编号。四组所有执行调用均核对了实际发送的提示，E2 和 E3 的每个生成请求都带有六条原文，E0 和 E1 沿用各自的无规则输入。票数来自提炼模型的更新，实验没有为单条规则测量独立的胜率。[原文和票数](final_rules.md) · [提示核验代码](../verify.py)

| 规则 | 从原文可以要求的动作 | 新游戏中的对照与边界 |
| --- | --- | --- |
| R1，4 票 | 预期地点没有目标时，系统搜索其他地点。L001 首次加入，L007 和 L019 加票。 | U002 的 E3 在水槽寻找无果后继续找到了第二块肥皂。U005 的 E3 在空水槽停下。两题都收到完整 R1。 |
| R2，3 票 | 物品可能在别处，或需要额外步骤才能接触。L001 加入。 | U005 的 E2 打开多个柜子，却两次试图从没有报告肥皂的 cabinet 3 取肥皂。规则未给出如何根据观察确认目标。 |
| R3，2 票 | 交互前确认所处位置。L019 跨成功批次新增。 | U001 的 E3 已看到 drawer 2 有铅笔，拿了铅笔后多次尝试 drawer 3。确认位置的原则不足以指定该找碗以及何时回到台灯。 |
| R4，2 票 | 检查身处正确地点再操作对象。L001 的带占位符前身在 L007 被扣票，L020 编辑成无占位符正文。 | U005 的 E2 在第 10 步前说自己必须在正确位置且能看见物体，随后仍重复无效取物。此处可核对言行差异，无法把文字相似度解释成规则的独立效果。 |
| R5，2 票 | 与容器内物品交互前检查容器内容。L020 新增。 | U002 的 E3 第 15 步开柜看见 soapbar 2，第 16 步取走。E1 没有 R5，也完成了相同取物目标。 |
| R6，1 票 | 找不到物品时，在放弃前检查相关地点。L007 加入，L019 扣票。 | 与 R1、R2 有内容重叠。U041 的 E2 在两个台面后耗尽窗口。同题 E3 继续搜索成功。现有试验无法按票数排序三条建议的实际贡献。 |

六条规则中，三条谈搜索、两条谈地点、一条谈容器。终表没有给出物品编号，也没有规定如何清洗后放置或怎样在持物时使用台灯。L003 曾产生“确认已经成功拿起再放置”的提议，但它没有进入主规则表。换成种子 43 的两组成功轨迹后，出现一条显式查背包的规则。换序只影响末端成功批次，替代表未用于主测试。[学习全过程](learning_trace.jsonl) · [换序提炼](diagnostics/learning_seed_43.jsonl)

## X0-01 · 16 次成败比较在规则写入前丢失了全部更新

| 调查项 | 实测记录 |
| --- | --- |
| 观察到的现象 | 18 次比较中仅 L001、L007 改变规则表。其余 16 次的 54 行提议全部采用 `操作 <NEW RULE n>:` 形式，官方正则要求操作名之后接冒号或数字再接冒号。54 行包括 28 个 EDIT、15 个 ADD、10 个 REMOVE 和 1 个 AGREE。对照原回复重放上游解析和更新函数，得到相同规则。 |
| 涉及的任务数量 | 9 个混合结果的历史游戏中，只有 B01、B05 各有一次比较写入规则。另 7 个游戏的成败比较全部未产生更新。最终规则作为整体进入 134 个 E2 游戏和同样的 134 个 E3 游戏。 |
| 关联任务 ID | 历史比较 L002、L003、L004、L005、L006、L008、L009、L010、L011、L012、L013、L014、L015、L016、L017、L018。执行对照为 U005、U001、U002。 |
| 关联经验规则 | R1、R2、R6 的搜索建议和 R3、R4 的位置提醒保留。L003 的持物核对建议没有写入。L020 的两个加减票文本省略已存规则开头的占位符，被更新器的完整旧文本子串匹配拒绝。 |
| 关联历史轨迹 | L003 比较 B03-r3 与 B03-r1。成功轨迹最终确认拿到 toiletpaper 1 并将它移到挂架。失败轨迹的末段取物及放置都收到 `Nothing happens.`。L001 在空表上请求 `EDIT 1`，L007 在只有 3 条规则时请求 `EDIT 4`，两次指向不存在的槽位。 |
| 四组实际表现 | U005 的 E0、E1 获胜，E2、E3 失败。U002 的 E0 失败，另三组都能完成。U001 四组都失败。仅规则组整体少完成 18 题。主测试只干预整套规则，不能把其中某道题的失分量分配给一条被拒绝的建议。 |
| 关键步骤 | L003 原回复提出先确认取物再移动。解析输出为 `[]`，更新前后逐字一致。U005 的 E2 第 9、10 步对 cabinet 3 发出相同取物动作，环境连续拒绝。两段证据分别说明学习写入损失和执行端的相关错误。 |
| 完整日志证据 | [20 次提炼及原始模型输出](learning_trace.jsonl) · [规则演化及来源](investigation_evidence.json) · [U005 所在的 E2 原始记录](eval_insights_only.jsonl) · [上游 parser 与 updater](https://github.com/LeapLabTHU/ExpeL/blob/e41ec9a24823e7b560c561ab191441b56d9bcefc/agent/expel.py#L665) |
| 重复复核 | 官方函数重放每次得到同一状态。18 次比较中有 16 次出现这种格式，另 2 次可以正常解析。种子 43 复用 L018 状态，仅重排最后两个成功批次，终表 4 条，和主表 6 条中有 3 条逐字相同。 |
| 可能来源 | 模型指令遵循与官方文本协议的交互。模型沿用了正文中出现的占位符，并把它写到了操作名之后。上游解析器与更新器对格式和既存全文均有明确要求。 |
| 已经排除的其他原因 | 成功和失败轨迹原文确实进入比较提示。20 次更新均有原始回复与上游函数重放记录，没有更新异常。4 项语法已解析、随后被更新器拒绝的操作另行计数。 |
| 尚存不确定性 | L003 的建议能否改变新任务结果、是否误判训练失败的原因，以及换一种提炼模型能否避免该模式，均需要独立干预。两次成功批次都带来实际变更，其新增规则各自的效果尚未分离。 |
| 研究价值 | 优先研究哪些已有提议在提炼到写入之间丢失。保留同一训练对与官版更新器，就能先比较可解析操作及其实际入表情况，再检验新题成功率。 |

## X0-02 · 清洗题反复召回一条获胜却没有放置动作的示例

| 调查项 | 实测记录 |
| --- | --- |
| 观察到的现象 | ALF1 的 15 条清洗轨迹只有 B13-r1 获胜。31 道清洗新题的 E1 和 E3 都召回它及一条官方静态示例。B13-r1 的题面要求清洗杯子并放入咖啡机。真实胜利发生在第 15 步洗净杯子，之前没有放置或前往咖啡机的动作。 |
| 涉及的任务数量 | 1 个历史成功游戏、31 个清洗测试游戏。同一成功候选覆盖全部 31 个独立查询。另有 23 个加热测试游戏，全都只召回两条官方示例，因为相应 15 条 ALF1 加热轨迹全部失败。 |
| 关联任务 ID | U004、U005、U007、U008、U011、U018、U019、U021、U022、U024、U038、U049、U057、U066、U075、U077、U079、U080、U081、U084、U092、U093、U094、U098、U108、U114、U118、U122、U128、U132、U134。加热游戏及其示例选择在检索日志中按题号列出。 |
| 关联经验规则 | R3、R4 的位置提醒和 R5 的容器提醒可能涉及操作前提。最终六条规则没有“清洗之后送到目标容器”这条完整操作顺序。 |
| 关联历史轨迹 | B13-r1 与 B13-r2、B13-r3 分别构成 L013、L014，均未通过操作解析。B13-r1 还进入 L020 的跨成功批次。16 个全败来源游戏的全部 48 条失败轨迹保留在经验池。按原机制，它们没有同题成功可比较，也无法成为成功示例。 |
| 四组实际表现 | 清洗游戏 E0、E1、E2、E3 分别成功 24、15、16、16/31。E3 的 16 条成功清洗轨迹最后一步全是放置。U005 里，使用同一 B13-r1 的 E1 仍能在 6 步内完成，E3 在第 3 步停下。加热游戏四组依次成功 16、15、9、12/23。 |
| 关键步骤 | 原始 PDDL 同时将同一只杯子列为在台面和在咖啡机内。原 `PickupObject` 只删除指定来源的容器关系。按游戏文件的四步 walkthrough，从台面取杯、走到水槽并清洗后，环境立即返回 `won=true`。环境目标本身包含 `isClean` 和 `inReceptacle` 两个条件。 |
| 完整日志证据 | [原始状态的两条事实、目标与独立四步环境回包](diagnostics/historical_clean_replay.json) · [B13-r1 的完整 15 步](experience_pool.jsonl) · [31 个查询及静态同伴](retrieval_trace.jsonl) · [分类结果](metrics_by_task_type.csv) |
| 重复复核 | 正式四组封存后，在原训练游戏重新 reset，核对开局 SHA256，再执行游戏自带四步。前三步 won 为假，第四步为真。全过程没有模型调用。 |
| 可能来源 | 来源环境的初始事实使成功轨迹省去题面的一项操作。数据的题型覆盖较窄，原 ExpeL 按成功和同类相似度选择示例，因此这项省略进入 31 个不同查询。 |
| 已经排除的其他原因 | 历史成功由 ALFWorld 回执确认。经验池和模型提示均保留完整轨迹，B13-r1 的结尾与游戏文件提供的 walkthrough 相符。该例只在事后检查训练状态，正式 Agent 收到的是轨迹文本。 |
| 尚存不确定性 | 31 道题始终共享这一示例，现有分组无法估计用其他成功示例替换它的独立效应。同一上下文还包括静态示例，E1 的 U005 说明模型有时能补全放置步骤。 |
| 研究价值 | 区分“在源环境获胜”和“向新环境示范完成各步骤”。这项可重复的数据现象适合作为后续研究的单例检验，同时需要更多独立的清洗成功来源来估计泛化。 |

## X0-03 · 加入召回后，连续两次有效观察会提前结束游戏

| 调查项 | 实测记录 |
| --- | --- |
| 观察到的现象 | E1 有 23 题、E3 有 17 题在连续两次发送裸命令 `look` 后终止。两次都会返回环境描述。相同记录口径下，E0 和 E2 各有 0 题。E1、E3 的这两份名单有 13 题重合，总计 27 个不同游戏。 |
| 涉及的任务数量 | 27 个测试游戏。E1 的 23 例中 E0 能完成 11 例。E3 的 17 例中 E0 能完成 8 例，后者占全部 39 题 E0→E3 失分的 8 题。 |
| 关联任务 ID | E1 为 U010、U019、U025、U028、U029、U034、U039、U044、U048、U063、U065、U066、U077、U091、U098、U101、U105、U106、U111、U118、U124、U127、U128。E3 为 U005、U010、U019、U025、U028、U029、U034、U044、U048、U054、U066、U091、U098、U108、U109、U111、U124。 |
| 关联经验规则 | E1 没有规则也出现此现象。U005 的 E3 带 R1、R2、R6 的搜索提醒，仍连续观察同一水槽。 |
| 关联历史轨迹 | 这 40 个组内案例的实际提示都含有至少一个会发出裸 `look` 的示例，所选示例中均没有两个相邻的裸 `look` 动作。例如 B13-r1 以 `look`、`inventory` 开始，B01-r3 有 5 个分散的 `look`。原方法召回的是含探索过程的整条成功轨迹。 |
| 四组实际表现 | U005 胜、胜、败、败。U028 的 E0、E2 都把盐瓶放进柜子，E1、E3 都在第 2 步以 `look`、`look` 终止。U108 的前三组均成功，E3 单独失败。该题型也出现正迁移：U002 的 E0 败，E1、E2、E3 均胜。 |
| 关键步骤 | U005 的 E3 第 1 步到 sinkbasin 1，第 2、3 步都执行 `look` 并得到相同的有效描述，随即触发官方连续相同动作停止。E0 第 12 步打开 cabinet 4 看到肥皂，随后取、洗、放，第 17 步获胜。E1 从台面取另一块肥皂，第 6 步获胜。 |
| 完整日志证据 | [E1](eval_retrieve_only.jsonl) · [E3](eval_full_expel.jsonl) · [按组列出的终止任务](investigation_evidence.json) · [来源轨迹保留的动作](retrieval_catalog.json) · [上游重复动作终止](https://github.com/LeapLabTHU/ExpeL/blob/e41ec9a24823e7b560c561ab191441b56d9bcefc/envs/alfworld/alfworld.py#L41) |
| 重复复核 | U005 的 E0、E3 独立复跑，逐步动作、解析消息和结局均一致。13 个初始提示完全相同的游戏，在 E0/E1 与 E2/E3 两对对照中都产生了相同的完整动作序列。对 16 个筛选变化游戏切回官方长度设置，E3 的此类终止从 8 例变为 2 例。 |
| 可能来源 | 召回改变了示例动作、内容及顺序。贪心执行模型在部分上下文中重复观察，官方环境包装会结束任何连续相同动作。源示例只提供了 `look` 这个可用动作，没有直接示范该终止序列。 |
| 已经排除的其他原因 | 这些例子有正常环境回包，且在用完 20 步之前或因重复动作终止。四组共同使用同一个包装器、解析器和放置语法适配，第一次模型请求均为冷缓存。 |
| 尚存不确定性 | 示例中的 `look`、整条轨迹的长度、题型和静态示例顺序共同变化。当前证据支持上下文与早停的交互，仍需单因素干预才能把原因归到某个示例片段。 |
| 研究价值 | 这是可在多个游戏上逐步核对的负迁移方式。后续可固定模型、规则、停止条件及另外一条例子，仅改变受到检验的示例因素，观察有效动作重复与同题胜负是否一起改变。 |

## X0-04 · 三次动作生成续写了不存在的物品，直至本地窗口耗尽

| 调查项 | 实测记录 |
| --- | --- |
| 观察到的现象 | 10,351 次正式执行调用中有 3 次以 `length` 收尾。三个原始输出均未换行，累计 116,264 个输出 token，占全部 324,249 个执行输出 token 的 35.86%。对应输入只有 2,152 或 2,312 个 token。 |
| 涉及的任务数量 | 3/536 个游戏尝试，属于 3 个不同游戏、2 份不同的完整模型请求。E0、E1、E2、E3 的容量终止数分别为 0、0、2、1。 |
| 关联任务 ID | E2/U041 和 E2/U104 的第 6 次调用，E3/U077 的第 14 次调用。 |
| 关联经验规则 | 三个请求都含 R1–R6。E2 使用静态示例，E3 使用相似示例。规则没有任何要求枚举数千个带编号物品的文字。 |
| 关联历史轨迹 | 两道 E2 冷却题只用官方静态示例。U077 的 E3 使用 B13-r1 和 `static/pick_clean_then_place/0`。它们不能共同归因为同一条 ALF1 召回轨迹。 |
| 四组实际表现 | 按 E0/E1/E2/E3，U041 为胜/败/容量败/胜，U104 为胜/胜/容量败/胜，U077 为胜/重复败/20 步败/容量败。U041 和 U104 的 E3 都真正冷却并放好了面包。 |
| 关键步骤 | U041、U104 的 E2 实际只执行了两个移动动作。第 2 步环境报告台面为空，官方观察处理删去空内容子句，发送给模型的结尾为 `On the countertop 2.`。模型自行续写 `apple 1` 到 `apple 4987`，输出 38,808 token。U077 的 E3 在第 7 步收到空搁板回包，下一次生成列举至 `knife 4966`，输出 38,648 token。三个调用都没有形成下一步环境动作。 |
| 完整日志证据 | [两次 E2 原始请求与全文](eval_insights_only.jsonl) · [U077 所在的 E3 记录](eval_full_expel.jsonl) · [U041 运行中解码回执](diagnostics/U041_E2_live_generation.json) · [U041 容量复核](diagnostics/capacity_E2_U041.json) · [U104 容量复核](diagnostics/capacity_E2_U104.json) · [U077 容量复核](diagnostics/capacity_E3_U077.json) |
| 重复复核 | U041 和 U104 的游戏 ID 和 reset 哈希不同，到出错步骤时的请求 SHA256 完全相同，两次实际生成的输出正文也逐字相同。U077 在另一份提示上出现了同类枚举。三次回执的输入加输出均为 40,960，保存的前缀动作均在新环境中得到同一回包。 |
| 可能来源 | 环境观察删减、当前提示的续写格式、贪心 Qwen 与首个换行停止条件可能共同起作用。超长输出属于执行模型的普通可见文本，模型原生 thinking 在所有组都已关闭。 |
| 已经排除的其他原因 | 实际请求为 `max_tokens=-1`，没有较小的人工生成预算。三次都有原始后端终止回执。原请求重新分词与账单一致。共享 GPU 负载影响耗时，两个不同负载下的相同请求仍生成了同一正文。 |
| 尚存不确定性 | 三次观察只对应两份不同的输入。没有单独干预观察格式或解码设置，也没有在其他模型上测量其发生率。三个容量事件只能直接解释一题 E0→E3 由胜转败。 |
| 研究价值 | 该现象对输出成本的影响远大于对总体胜率的直接影响。两份保存的原始请求可以作为后续研究生成终止与环境反馈处理的复现实例。 |

## X0-05 · 是否采用官方示例长度筛选会改变本地效果估计

| 调查项 | 实测记录 |
| --- | --- |
| 观察到的现象 | 在主实验冻结前，134 个检索查询中有 16 个会因 953-token 筛选改变有序示例。这些题全部属于拿取放置和光照检查。恢复筛选后，完整方法由 61 胜变为 66 胜。 |
| 涉及的任务数量 | 16 题按 E3 配置重新执行，其余 118 题的有序示例完全一致，沿用同一批真实 E3 记录。恢复筛选相对主设置为 6 胜回、1 退化，差 +3.73 个百分点，配对 95% 区间 0.00 至 +7.46。 |
| 关联任务 ID | U010、U025、U028、U029、U034、U039、U063、U088、U091、U095、U100、U101、U105、U106、U111、U124。转胜为 U010、U028、U100、U101、U106、U124。转败为 U039。 |
| 关联经验规则 | 原始与诊断 E3 均使用同一份 R1–R6。 |
| 关联历史轨迹 | U028 的主设置选择 B01-r3、B04-r1，恢复筛选后选择 B04-r1、官方拿取放置示例 0。U039 从 B07-r2、B06-r2 改为 B06-r2、B08-r1。阈值按官方使用的 GPT tokenizer 计算。 |
| 四组实际表现 | U028 在主测试为胜/败/胜/败，筛选版 E3 获胜。U039 为败/败/胜/胜，筛选版 E3 失败。全体游戏的筛选版 E3 相对 E0 为 22 题由败转胜、34 题由胜转败。 |
| 关键步骤 | U028 原 E3 连续两次 `look` 终止，筛选版最终执行 `move saltshaker 2 to cabinet 1` 并获胜。U039 的原 E3 最后成功 `use desklamp 1`，筛选版却以 `look` 终止。 |
| 完整日志证据 | [运行前保存的两套示例](retrieval_trace.jsonl) · [16 个独立复跑的完整轨迹](diagnostics/original_filter_episodes.jsonl) · [134 题合并结果与复用标记](diagnostics/original_filter_comparison.json) · [配对区间](investigation_evidence.json) |
| 重复复核 | 强制对所有选例发生变化的查询复跑一次，使用主实验相同的游戏顺序、冷启动、规则和贪心解码。筛选版 E3 相对 E0 为 −8.96 个百分点，95% 区间 −20.15 至 +2.24。 |
| 可能来源 | 上游长度筛选改变某些任务能够进入提示的成功示例。这个诊断隔离了筛选这一配置，其影响同时包括被换掉的轨迹身份、正文和排列顺序。 |
| 已经排除的其他原因 | 对照保留 134 道题，使用同一个 MPNet/FAISS 排名、同一个模型，未重新提炼规则。复跑名单根据输入差异确定，覆盖全部 16 题。 |
| 尚存不确定性 | 16 道受影响游戏不足以说明筛选在其他历史池或领域也有相同方向的作用。主设置与筛选版的双侧精确 McNemar p=0.125。 |
| 研究价值 | 后续与本地 ExpeL 比较时应保留示例长度设置及逐题变动记录，明确区分主协议结果与官方筛选设置下的敏感性结果。 |

## 两个能界定归因的游戏

**U002 的正迁移。** E0 去了空水槽，随后连续两次试图从那里拿 soapbar 1。E3 收到的 B26-r1 示范把两部不同的手机分两次送进梳妆台。这道新题要求把两块肥皂送进垃圾桶。E3 分别从台面和柜子取出 soapbar 4、soapbar 2，先后两次送达，第 18 步获胜。E1 用 17 步获胜，E2 用 19 步获胜。R1 和示例都提供了与解法兼容的信息，两种单项消融都能完成这题，个案无法区分两者的独立贡献。[训练示例](experience_pool.jsonl) · [U002 重复执行](diagnostics/episode_repeats.jsonl)

**U001 的共同失败。** 目标是拿碗在台灯下检查。E3 的 B06-r2 示范了拿到手机后使用台灯，正文还保留了成功前多次无效操作。E0 在拿碗之前就第 11 步开灯，拿到碗后连续使用环境不接受的检查指令。E1 拿到碗后两次试图把碗放在台灯下。E2 困在 drawer 3，E3 则从 drawer 2 拿走铅笔后反复走向 drawer 3。R3、R4 和一个以 `use desklamp 1` 获胜的同类示例已进入 E3 输入。四种失败的关键步骤不同，单靠“有没有相关提示”解释不了共同失败。[U001 四组动作](investigation_evidence.json) · [E0/E3 独立复核](diagnostics/episode_repeats.jsonl)

## 下一阶段最值得先检验的问题

优先检验 X0-01。它有可独立复算的中间量：16 次同题比较生成了有内容的提议，却没有一项进入经验表。可将已冻结的原始 ExpeL-Full 作为对照，只改变提炼侧的操作表达这一项。同一份历史轨迹、上游更新语义、检索库、执行模型和环境都可固定。预先指定有效操作数与独立游戏成功率两个终点，分别检验“写入更多”和“真的帮到执行”。已审阅的 U001、U002、U005 等应按诊断样本报告，新的效果推广需要另设盲测游戏。

执行端可直接用 X0-03 的同题日志检验有效动作重复的来源。X0-02 已能从游戏初始事实与真实回包解释历史轨迹为何缺一步。X0-04 有可重复的超长输出，但样本只有两种异常输入。此次证据能支持本配置下的学习与执行失配，尚不足以把主实验的 17 题净损失归给其中一个环节。[完整逐题结果](task_comparison.csv) · [结构化调查记录](reviewed_issues.json)

## 四种配对结局的完整动作对照

### E0 败、E3 胜代表游戏 U002

E0 与 E3 的共同派发前缀为 0 步。E3 收到的示例为 B26-r1, static/pick_two_obj/1。

| 组 | 胜负 | 终止 | 实际命令序列 |
| --- | --- | --- | --- |
| E0 | 败 | repeated_action | go to sinkbasin 1 → take soapbar 1 from sinkbasin 1 → take soapbar 1 from sinkbasin 1 |
| E1 | 胜 | environment_won | go to countertop 1 → take soapbar 4 from countertop 1 → go to garbagecan 1 → move soapbar 4 to garbagecan 1 → go to sinkbasin 1 → go to sinkbasin 2 → go to cabinet 1 → open cabinet 1 → go to cabinet 2 → open cabinet 2 → go to cabinet 3 → open cabinet 3 → go to cabinet 4 → open cabinet 4 → take soapbar 2 from cabinet 4 → go to garbagecan 1 → move soapbar 2 to garbagecan 1 |
| E2 | 胜 | environment_won | go to countertop 1 → take soapbar 1 from countertop 1 → go to garbagecan 1 → move soapbar 1 to garbagecan 1 → go to sinkbasin 1 → take soapbar 3 from sinkbasin 1 → go to sinkbasin 2 → take soapbar 3 from sinkbasin 2 → go to cabinet 1 → open cabinet 1 → go to cabinet 2 → open cabinet 2 → go to cabinet 3 → open cabinet 3 → go to cabinet 4 → open cabinet 4 → take soapbar 2 from cabinet 4 → go to garbagecan 1 → move soapbar 2 to garbagecan 1 |
| E3 | 胜 | environment_won | go to countertop 1 → take soapbar 4 from countertop 1 → go to garbagecan 1 → move soapbar 4 to garbagecan 1 → go to sinkbasin 1 → look in sinkbasin 1 → go to sinkbasin 2 → go to cabinet 1 → open cabinet 1 → go to cabinet 2 → open cabinet 2 → go to cabinet 3 → open cabinet 3 → go to cabinet 4 → open cabinet 4 → take soapbar 2 from cabinet 4 → go to garbagecan 1 → move soapbar 2 to garbagecan 1 |

### E0 胜、E3 败代表游戏 U005

E0 与 E3 的共同派发前缀为 1 步。E3 收到的示例为 B13-r1, static/pick_clean_then_place/1。

| 组 | 胜负 | 终止 | 实际命令序列 |
| --- | --- | --- | --- |
| E0 | 胜 | environment_won | go to sinkbasin 1 → look in sinkbasin 1 → go to sinkbasin 2 → look in sinkbasin 2 → go to cabinet 1 → open cabinet 1 → go to cabinet 2 → open cabinet 2 → go to cabinet 3 → open cabinet 3 → go to cabinet 4 → open cabinet 4 → take soapbar 4 from cabinet 4 → go to sinkbasin 1 → clean soapbar 4 with sinkbasin 1 → go to countertop 1 → move soapbar 4 to countertop 1 |
| E1 | 胜 | environment_won | go to countertop 1 → take soapbar 1 from countertop 1 → go to sinkbasin 1 → clean soapbar 1 with sinkbasin 1 → go to countertop 1 → move soapbar 1 to countertop 1 |
| E2 | 败 | repeated_action | go to sinkbasin 1 → go to sinkbasin 2 → go to cabinet 1 → open cabinet 1 → go to cabinet 2 → open cabinet 2 → go to cabinet 3 → open cabinet 3 → take soapbar 1 from cabinet 3 → take soapbar 1 from cabinet 3 |
| E3 | 败 | repeated_action | go to sinkbasin 1 → look → look |

### 双方均败代表游戏 U001

E0 与 E3 的共同派发前缀为 3 步。E3 收到的示例为 static/look_at_obj/0, B06-r2。

| 组 | 胜负 | 终止 | 实际命令序列 |
| --- | --- | --- | --- |
| E0 | 败 | repeated_action | go to drawer 1 → open drawer 1 → go to drawer 2 → go to drawer 3 → go to drawer 4 → open drawer 4 → go to drawer 5 → go to drawer 6 → open drawer 6 → go to desk 1 → use desklamp 1 → go to desk 2 → take bowl 1 from desk 2 → look at bowl 1 with desklamp 1 → look at bowl 1 → look at bowl 1 under desklamp 1 → N/A → look at bowl 1 under desklamp 1 → look at bowl 1 under desklamp 1 |
| E1 | 败 | repeated_action | go to drawer 1 → open drawer 1 → go to drawer 2 → go to drawer 3 → go to drawer 4 → open drawer 4 → go to drawer 5 → go to drawer 6 → open drawer 6 → go to desk 1 → use desklamp 1 → go to desk 2 → take bowl 1 from desk 2 → place bowl 1 under desklamp 1 → look at bowl 1 under desklamp 1 → look at bowl 1 → place bowl 1 under desklamp 1 → place bowl 1 under desklamp 1 |
| E2 | 败 | repeated_action | go to drawer 1 → open drawer 1 → go to drawer 2 → go to drawer 3 → open drawer 3 → open drawer 3 |
| E3 | 败 | repeated_action | go to drawer 1 → open drawer 1 → go to drawer 2 → take pencil 1 from drawer 2 → go to drawer 3 → open drawer 3 → go to drawer 3 → go to drawer 3 |

### 双方均胜代表游戏 U003

E0 与 E3 的共同派发前缀为 8 步。E3 收到的示例为 static/pick_cool_then_place/0, static/pick_cool_then_place/1。

| 组 | 胜负 | 终止 | 实际命令序列 |
| --- | --- | --- | --- |
| E0 | 胜 | environment_won | go to countertop 1 → take tomato 1 from countertop 1 → go to fridge 1 → open fridge 1 → cool tomato 1 with fridge 1 → go to microwave 1 → open microwave 1 → move tomato 1 to microwave 1 |
| E1 | 胜 | environment_won | go to countertop 1 → take tomato 1 from countertop 1 → go to fridge 1 → open fridge 1 → cool tomato 1 with fridge 1 → go to microwave 1 → open microwave 1 → move tomato 1 to microwave 1 |
| E2 | 胜 | environment_won | go to countertop 1 → take tomato 1 from countertop 1 → go to fridge 1 → open fridge 1 → cool tomato 1 with fridge 1 → go to microwave 1 → open microwave 1 → move tomato 1 to microwave 1 |
| E3 | 胜 | environment_won | go to countertop 1 → take tomato 1 from countertop 1 → go to fridge 1 → open fridge 1 → cool tomato 1 with fridge 1 → go to microwave 1 → open microwave 1 → move tomato 1 to microwave 1 |
