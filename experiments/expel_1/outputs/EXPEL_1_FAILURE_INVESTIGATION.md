# ExpeL-1 · 经验写入与迁移失败调查

以下追踪从原始模型回复经过解析、更新和规则排序，一直连到两批新任务上的实际动作及环境回执。学习轨迹中的规则和编号均与当时模型看到的文本对应。[20 次原始重放](parser_replay.jsonl) · [20 次独立迭代提炼](learning_trace_p1.jsonl)

## 旧格式错误从哪里开始

L001 收到空规则表，输出一个 EDIT 和三个带整数前缀的 ADD。官方 parser 接受四行，updater 拒绝对空表的 EDIT，将带有字面标签的三个正文依次存入第 1、2、3 项。它们的标签整数依次为 2、3、4。这个首轮错误发生在任何旧规则进入提示词之前。

L002 读到这三项，原样输出 `EDIT <NEW RULE 3>:`。标签 3 出现在当前第 2 项，第 3 项的正文带标签 4。将它解释成第 3 项会选择不同的正文。L003 至 L018 又出现同类写法。L007 是这一段中仍产生可解析操作的例外。当轮四行在操作名后给出整数，正文继续携带旧标签。[逐行原文、当时两个编号和解析结果](parser_replay.jsonl)

| 旧提议的可观测属性 | 行数 | 判定依据 |
| --- | --- | --- |
| 带标签的操作头未通过原 parser | 54 | 同题比较中按原始行重放 |
| 有目标的 EDIT / REMOVE / AGREE | 39 | 逐行对照当时列表 |
| 标签所指正文与同号显示槽不一致 | 39 | 历史标签在另一槽位，或该整数无显示槽 |
| 整数超出当轮显示范围 | 12 | 可与上一行重叠 |
| 正文精确匹配另一个显示槽 | 7 | 剥离正文最前的历史标签后比较 |
| REMOVE 正文只有标签且缺少句号 | 2 | 同时还有正文格式和证据不足的问题 |
| ADD 操作头带历史标签 | 15 | ADD 不使用目标槽位 |
| ADD 内容剥离标签后与现有正文相同 | 2 | 内容重合 |
| 在 P0 最终表中找不到相同的提议正文 | 41 | 38 种不同措辞，忽略最前的标签 |

只对 15 条 ADD 单独使用原更新前状态，将操作头换成 ADD，15 条会写入。其余有目标的操作同时涉及引用解释，表内文字匹配也会影响实际修改位置。每个局部检验都在自己的旧状态结束，模型意图与反事实后续轨迹无法从这份旧输出恢复。[逐项分类与单行局部诊断](learning_metrics.json)

例如 L002 第一行提出的正文为 “When interacting with objects, ensure that you are in the correct location and have the object in your inventory before attempting to manipulate it.”。P0 最终表中没有这段原文。缺失按字面核对，不能据此推断该提议能提高任务分数，也不能将它补进规则表。

<details><summary>查看排除纯标签后全部 37 种原文，合计 39 次提议</summary>

| 原调用、行及操作 | 模型提出但未进入 P0 最终表的正文 |
| --- | --- |
| L002 行 1 (EDIT) | When interacting with objects, ensure that you are in the correct location and have the object in your inventory before attempting to manipulate it. |
| L002 行 2 (ADD) | If the task requires an object that is not found in the initial search, prioritize checking locations that are logically associated with the object's function. |
| L003 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment and ensure that the object is successfully picked up before attempting to move it. |
| L003 行 2 (EDIT) | When interacting with objects, ensure that you are in the correct location and that the object is in your inventory before attempting to manipulate it. |
| L003 行 3 (EDIT) | If an object is not immediately available, consider that it may be in a different location or requires additional steps to access, and verify that the object is successfully taken before attempting to use or move it. |
| L003 行 4 (ADD) | Always confirm that an object is successfully taken from its location before attempting to move or place it elsewhere. |
| L004 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment while keeping track of what has been checked to avoid redundant actions. |
| L004 行 2 (EDIT) | When interacting with objects, ensure that you are in the correct location before attempting to examine or manipulate them, and verify that the object is in your inventory before attempting to move it. |
| L004 行 3 (ADD) | If an action fails, check whether the object is in your inventory and whether you are in the correct location before retrying the action. |
| L005 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment, prioritizing common object locations such as countertops, cabinets, and drawers before proceeding to less likely locations. |
| L005 行 2 (ADD) | When searching for an object, consider the likelihood of its presence based on the object's typical usage and location, and avoid unnecessary exploration of unrelated areas. |
| L006 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment, prioritizing common object locations such as countertops, cabinets, and drawers before exploring less likely areas. |
| L006 行 2 (ADD) | When searching for an object, consider the likelihood of its presence in typical storage areas based on the object's function and common usage patterns. |
| L006 行 4 (EDIT) | If an object is not immediately available, consider that it may be in a different location or requires additional steps to access, and use logical deduction to narrow down potential locations. |
| L008 行 1 (EDIT)、L011 行 1 (EDIT) | If an object is not immediately available, consider that it may be in a different location or requires additional steps to access, and prioritize checking all relevant locations systematically before giving up. |
| L008 行 3 (EDIT) | When interacting with objects, ensure that you are in the correct location before attempting to examine or manipulate them, and systematically search all possible locations if the object is not found. |
| L008 行 4 (ADD) | If the task is not completed within the allowed number of steps, pause and reassess the strategy, ensuring that all relevant locations are checked in a structured manner. |
| L009 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment, and prioritize locations that are more likely to contain the object based on the task description. |
| L009 行 2 (EDIT) | If an object is not immediately available, consider that it may be in a different location or requires additional steps to access, and prioritize checking all relevant locations before giving up, while also ensuring that you are in the correct location before attempting to examine or manipulate objects. |
| L009 行 3 (REMOVE) | Duplicate of Rule 5. |
| L009 行 4 (ADD) | When searching for an object, use the task description to guide your search strategy and avoid redundant or inefficient actions. |
| L010 行 4 (ADD) | If an object is found but the task still cannot be completed, consider that the object may require an additional action or interaction to fulfill the task. |
| L011 行 3 (ADD) | When attempting to use an object, ensure that the object is in your inventory and that you are in the correct location before attempting to use it. |
| L011 行 4 (EDIT) | When interacting with objects, ensure that you are in the correct location and that the object is in view before attempting to examine or manipulate it. |
| L012 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment, including adjacent objects and nearby surfaces. |
| L012 行 4 (EDIT) | When interacting with objects, ensure that you are in the correct location before attempting to examine or manipulate them, and verify that the object is visible and accessible. |
| L013 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment, including checking for accessibility and correct location before attempting to interact with it. |
| L013 行 2 (REMOVE) | This rule is redundant as it duplicates the intent of Rule 4. |
| L013 行 4 (ADD) | When performing a task, maintain a clear mental map of the environment and update it dynamically as new information is gathered to avoid unnecessary exploration and wasted steps. |
| L014 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment, prioritizing areas where the object is likely to be based on the task requirements. |
| L015 行 1 (EDIT) | If an object is not immediately available, consider that it may be in a different location or requires additional steps to access, and prioritize checking all relevant locations before giving up, while also ensuring that the correct action is taken once the object is located. |
| L016 行 4 (ADD) | If an action fails repeatedly, reassess the action and consider alternative methods or objects that may be more suitable for completing the task. |
| L017 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment, including checking inventory and revisiting previously visited locations. |
| L017 行 3 (ADD) | When attempting to complete a task, prioritize identifying and locating all required objects before proceeding with any actions. |
| L017 行 4 (EDIT)、L018 行 4 (EDIT) | When interacting with objects, ensure that you are in the correct location before attempting to examine or manipulate them, and verify that the object is visible in the current location. |
| L018 行 1 (EDIT) | If an object is not found in the expected location, systematically search all possible locations in the environment and check inventory to ensure the object is not already in possession. |
| L018 行 3 (ADD) | When attempting to complete a task, ensure that all necessary objects are located and retrieved before proceeding to the final action. |

</details>

## 在同一份已污染的前状态切换提示格式

独立诊断取第一次受污染的下游比较 L002 和末次比较 L018 的 P0 规则表、相同成败轨迹及相同推理配置。分别重新生成一份只改变格式描述的回复，其后续状态止于本次诊断。主实验 P1 仍然完全以自己的实际前状态递推。[两个独立请求和原始回包](fixed_prefix_diagnostic.jsonl)

| 调用 | 冻结前状态条数 | P0 解析 | P0 实际写入 | 同状态 P1 解析 | 同状态 P1 实际写入 |
| --- | --- | --- | --- | --- | --- |
| L002 | 3 | 0 | 0 | 4 | 3 |
| L018 | 4 | 0 | 0 | 4 | 2 |

L002 的固定前状态探针将 4 行全部解析，实际写入 3 项。REMOVE 2 的编号存在，但回复省掉了旧规则正文开头的字面标签，官方正文匹配失败。L018 也解析 4 项，实际写入 2 项，AGREE 1 和 REMOVE 2 都因同一正文匹配条件被拒。两次探针表明，即使此前的表已受污染，改变提示语法仍能恢复操作头的可解析性。旧标签还会通过正文匹配影响实际更新。[同状态的请求、回复与更新事件](fixed_prefix_diagnostic.jsonl)

两条轨迹展示固定前状态时措辞变化与输出的关系。主实验同时改变了后续可见规则，不能据这两次诊断单独估计示例与既存标签各自的平均效应。

## 语法进入了更新器，正文和实际目标仍可能分离

全部 20 次提炼中，官方解析后，P0 实际写入 12/16 项，P1 为 61/72 项。P1 L001 在空表仍输出 AGREE 1、REMOVE 2、EDIT 3，书写顺序与三条语法示例相符。三个操作都缺少目标，只有 ADD 真正写入。

P1 共 16 个 EDIT 因与既有正文匹配，被官方更新器转成 AGREE。7 个有目标的操作最终修改了另一个显示编号，P0 对应为 1 和 2 个。下表是 L003 当时的四行。索引均指当轮排序前显示的列表。[全部变动、正文与票数](operation_audit.jsonl)

| P1 L003 原操作 | 实际处理 | 实际变更位置 | 原票数 | 新票数 |
| --- | --- | --- | --- | --- |
| EDIT 1 | AGREE | 3 | 2 | 3 |
| ADD | ADD | 5 | 新增 | 2 |
| EDIT 4 | AGREE | 4 | 2 | 3 |
| REMOVE 2 | REMOVE | 1 | 3 | 2 |

## 规则的来源、改写与票数

P1 在 L008 后达到 10 条，L009 起触发上游提示后缀，要求优先考虑 REMOVE、谨慎 ADD。该阈值改变提示措辞，条目仍由更新器照常写入。L018 后达到 15 条，L019 和 L020 的 REMOVE 各按上游满表逻辑扣 3 票。17 条最终规则由这个原始流程产生。

同一份 90 条历史池按原学习计划选中了 32 条不同轨迹。18 次同题比较涉及其中 27 条，两个成功批次每批各 7 条。发生实际变化的同题比较来自 2 → 9 个不同训练游戏，覆盖 4 → 27 条不同的成败轨迹。计入两个成功批次后，发生变化的调用共见到 16 → 32 条不同轨迹。一次写入与一次调用中的数据关联，无法从联合输入中给每条轨迹分配单独贡献。

P0 保留 6 条，P1 保留 17 条，两表正文逐字相同的条目有 0 条。P0 的表涉及搜索、交互位置和检查容器。P1 的第 4、5、7、11、16 项多次表达对手持物或交互位置的确认。第 2、8、9、13、15 项涉及搜索顺序。第 1 和 6 项包含冷却条件。第 14 项关于重复 LOOK 的措辞来自 L018 训练比较。此处分类只用于读表。[P0 最终原文](../../expel_0/outputs/final_rules.md) · [P1 全部正文与计数](final_rules_p1.md)

最终排在首位的条目在 L003 被加为一条关于搜索位置的规则。L004 将其改写为处理多个物体，后续多次获得加分。L014 后计数为 12。L015 在 B22-r1 与 B22-r3 的比较中，将其改为冷却条件并带入前面的计数，更新后为 13。L016 达到 14，两批成功轨迹 L019 与 L020 的 REMOVE 再扣为 11 和 8。这个 8 票包含不同措辞阶段的票数，不等于八次独立验证冷却规则成功。[逐次改写与投票来源](learning_metrics.json)

P1 格式说明里的英文 “in uppercase” 容许把大写要求读到正文。P1 最终 12/17 条正文是全大写，P0 为 0/6。官方正文匹配也区分大小写。数量、内容、排序和大小写随同一干预共同变化，当前游戏对照估计的是整套学习结果的变化。[实际提示差异](prompt_diff.patch)

| 最终显示编号 | 首次产生的调用 | 当时输入轨迹 | 最后产生现存正文的调用 | 最后修改计数或正文 | 变动事件数 | 最终计数 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | L003 | B03-r3, B03-r1 | L015 | L020 | 15 | 8 |
| 2 | L001 | B01-r3, B01-r1 | L017 | L018 | 10 | 3 |
| 3 | L002 | B01-r3, B01-r2 | L002 | L003 | 2 | 3 |
| 4 | L011 | B08-r1, B08-r2 | L011 | L015 | 2 | 3 |
| 5 | L009 | B06-r2, B06-r1 | L009 | L016 | 2 | 3 |
| 6 | L016 | B22-r2, B22-r3 | L016 | L019 | 2 | 3 |
| 7 | L005 | B04-r1, B04-r3 | L005 | L020 | 2 | 3 |
| 8 | L006 | B04-r2, B04-r3 | L006 | L018 | 5 | 2 |
| 9 | L008 | B05-r2, B05-r3 | L008 | L018 | 3 | 2 |
| 10 | L002 | B01-r3, B01-r2 | L002 | L006 | 3 | 2 |
| 11 | L007 | B05-r2, B05-r1 | L007 | L007 | 1 | 2 |
| 12 | L004 | B03-r3, B03-r2 | L004 | L012 | 3 | 2 |
| 13 | L012 | B08-r1, B08-r3 | L012 | L012 | 1 | 2 |
| 14 | L018 | B27-r3, B27-r1 | L018 | L018 | 1 | 2 |
| 15 | L019 | B06-r2, B04-r1, B28-r1, B22-r1, B03-r3, B29-r1, B26-r1 | L019 | L019 | 1 | 2 |
| 16 | L020 | B27-r2, B07-r1, B02-r1, B01-r3, B05-r2, B08-r1, B13-r1 | L020 | L020 | 1 | 2 |
| 17 | L015 | B22-r1, B22-r3 | L015 | L016 | 2 | 1 |

## 正文长度、执行终止与行为

用第一条动作请求的后端 token 回执衡量实际注入长度。同题同组 P0 和 P1 首轮完整输入经过逐字核对，只有已生成的规则表发生变化。后续动作和环境反馈会分叉，故后续输入总量同时受轨迹长度影响。[全组成本与首轮差分](metrics_summary.json)

| 集合 | 组 | P1−P0 首轮输入平均 token | 最小 | 最大 |
| --- | --- | --- | --- | --- |
| 已知诊断集 | E2 | 548.00 | 548 | 548 |
| 已知诊断集 | E3 | 548.00 | 548 | 548 |
| 独立 valid_seen 集 | E2 | 548.00 | 548 | 548 |
| 独立 valid_seen 集 | E3 | 548.00 | 548 | 548 |

| 集合 | 组 | 环境获胜 | 连续重复动作终止 | 其中重复 look | 20 步终止 | 达到真实窗口 | 其他环境终止 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 已知诊断集 | E0 | 78 | 32 | 0 | 24 | 0 | 0 |
| 已知诊断集 | E1 | 64 | 54 | 23 | 16 | 0 | 0 |
| 已知诊断集 | E2-P0 | 60 | 53 | 0 | 19 | 2 | 0 |
| 已知诊断集 | E3-P0 | 61 | 60 | 17 | 12 | 1 | 0 |
| 已知诊断集 | E2-P1 | 83 | 31 | 0 | 19 | 1 | 0 |
| 已知诊断集 | E3-P1 | 61 | 48 | 12 | 23 | 2 | 0 |
| 独立 valid_seen 集 | E0 | 73 | 32 | 0 | 23 | 0 | 0 |
| 独立 valid_seen 集 | E2-P0 | 74 | 35 | 0 | 19 | 0 | 0 |
| 独立 valid_seen 集 | E2-P1 | 79 | 33 | 0 | 16 | 0 | 0 |
| 独立 valid_seen 集 | E3-P0 | 75 | 26 | 6 | 27 | 0 | 0 |
| 独立 valid_seen 集 | E3-P1 | 72 | 41 | 11 | 14 | 1 | 0 |

重复 look 按最终实际派发的动作和原执行器的连续重复终止标记计数。原始 actor 的动作解析、步数与停机逻辑在所有组相同。各题后端容量回执和其前缀均随原始轨迹发布。

## 同一游戏处于转胜、转败或共同失败时

对两个集合的 E2 和 E3 各取清单顺序中的首个转胜、转败和共同失败游戏。缺少该类型时留空。每例保留全部实验组的动作、观察、终止、示例与首个分歧。下表的前缀长度按实际派发的环境动作计数。[完整动作与环境回执摘录](case_evidence.json) · [全体游戏胜负](task_comparison.csv)

| 游戏 | 组 | 配对结果 | 目标 | 共同前缀 | P0 下一动作 | P1 下一动作 | P0 终止 | P1 终止 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| diagnostic/U001 | E3 | 转胜 | look at bowl under the desklamp. | 3 | take pencil 1 from drawer 2 | go to drawer 3 | repeated_action | environment_won |
| diagnostic/U001 | E2 | 共同失败 | look at bowl under the desklamp. | 5 | open drawer 3 | go to drawer 4 | repeated_action | max_steps |
| diagnostic/U022 | E3 | 转败 | clean some cloth and put it in countertop. | 0 | go to cabinet 1 | go to sinkbasin 1 | environment_won | repeated_action |
| diagnostic/U005 | E3 | 共同失败 | put a clean soapbar in countertop. | 3 | 已终止 | 已终止 | repeated_action | repeated_action |
| diagnostic/U004 | E2 | 转胜 | put a clean plate in countertop. | 0 | go to fridge 1 | N/A | repeated_action | environment_won |
| diagnostic/U025 | E2 | 转败 | put some peppershaker on drawer. | 0 | go to cabinet 1 | N/A | environment_won | max_steps |
| independent/V026 | E3 | 转胜 | put a knife in sidetable. | 0 | go to drawer 1 | go to countertop 1 | max_steps | environment_won |
| independent/V014 | E3 | 转败 | put some book on sidetable. | 6 | go to diningtable 1 | go to sidetable 1 | environment_won | repeated_action |
| independent/V001 | E3 | 共同失败 | look at alarmclock under the desklamp. | 6 | look | go to sidetable 1 | max_steps | max_steps |
| independent/V001 | E2 | 转胜 | look at alarmclock under the desklamp. | 0 | go to drawer 1 | go to desk 1 | max_steps | environment_won |
| independent/V004 | E2 | 转败 | look at box under the desklamp. | 16 | use desklamp 1 | look under desklamp 1 | environment_won | repeated_action |
| independent/V002 | E2 | 共同失败 | examine the bowl with the desklamp. | 5 | go to drawer 4 | open drawer 3 | repeated_action | repeated_action |

### 动作和环境回执说明了什么

诊断游戏 U004 上，仅规则 P0 连续前往同一餐桌并提前停止。P1 的首步也得到 Nothing happens，但后来取到盘子、完成清洗，第 10 步放回台面时环境确认获胜。U025 则相反。P1 第 14 步已拿到胡椒瓶，第 16 步已打开第一个抽屉，随后继续检查另两个抽屉，直到 20 步用尽。P0 在第 17 步完成放置。这两种方向都发生在同一静态示范设置中。[U004 与 U025 的逐步回执](case_evidence.json)

诊断游戏 U022 使用同一对检索示例 B13-r1 和 static/pick_clean_then_place/1。P0 取布、清洗并在第 7 步完成放置。P1 先前往空水槽，再连续两次 look，两个回执都只描述眼前空水槽，随后终止。U005 使用同一对示例，两版都走到水槽后重复 look。P1 的第 14 条规则已由训练数据生成了关于重复 LOOK 的文字，这些回执表明文字进入提示后，关键动作仍可能缺失。[两题的全部条件](case_evidence.json) · [第 14 条原文](final_rules_p1.md)

独立游戏 V026 的完整组固定使用 static/pick_and_place/1 和 B04-r1。P0 用完 20 步，P1 在台面找到目标并经 4 步完成。V014 中 P0 取到书并放好，P1 在空边桌连续两次尝试取书，均得到 Nothing happens。相同的规则表在两题上的得失方向相反。个案重建了分歧之后发生的动作，单条规则、示例和初始观测之间各自的作用仍需另行验证。[两个独立实例的命令和环境回执](case_evidence.json)

### 执行端还保留了哪些失败

完整组在诊断集因连续重复动作停机的题从 60 降至 48，达到 20 步上限的题从 12 增至 23。独立集上这两项分别由 26 增至 41、由 27 降至 14。重复裸 look 导致终止的题数在诊断集为 17 → 12，在独立集为 6 → 11。无法把诊断集的一项行为改善外推为两批游戏共同的变化。[所有终止类型及游戏编号](metrics_summary.json)

新主实验中有 4 个真实的后端容量终止。以 U007 的仅规则 P1 为例，第 16 步环境明示柜子为空，下一次回复却自行列举柜内食物，一直编号到数千。后端记录 3,683 个输入 token 和 37,277 个输出 token，合计 40,960。它保留为未完成游戏，最后这段文字没有作为环境动作派发。诊断完整组的 U038、U067 及独立完整组的 V059 同样保留在分母中。[U007 全部原始回执](eval_insights_p1.jsonl) · [诊断完整组](eval_full_p1.jsonl) · [独立完整组](independent/E3-P1.jsonl)

这份调查只使用执行后的日志。两份规则表完整保留模型输出，经官方更新器生成并冻结。报告中的解释、个案和事后统计均不参与学习、检索或执行。
