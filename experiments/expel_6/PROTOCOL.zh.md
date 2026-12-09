# ExpeL-6：基于真实成败对照的决策经验学习

## 1. 研究目标与实验起点

项目仓库：

https://github.com/ChenKaichen-SCUT/Experience-Learning

固定起点：

`ab31057bdf3ebbd4778e9555a2b371200d16601c`

严格遵守仓库根目录 `AGENTS.md`。

本项目的最终目标是：

**在基础大语言模型参数冻结、不人工注入经验的条件下，使 Agent 自主学习和正确利用历史经验，实质性提高完成新任务的能力。**

研究者期望最终能够达到100+/128的任务成功数量，而不是长期在70至80题之间波动。

本轮不要求直接达到该目标，但必须以实际任务成功率提升作为主要研究依据。

### 1.1 已有研究结果

- ExpeL-1：解决经验写入协议问题。
- ExpeL-2：发现同一历史经验可以产生正迁移和负迁移。
- ExpeL-3：基于经验使用反馈预测经验价值，未能可靠选择正确经验。
- ExpeL-4：加入执行过程中获得的新观察，仍没有提高成功率。
- ExpeL-5：自动提取局部历史轨迹，未提高成功率。

ExpeL-5 的主要结果：

- 静态 P1：30/48。
- 完整历史：28/48。
- 局部历史：29/48。
- A、B 均失败的16题，没有任何一道被 C 解决。
- 20个实际提取片段中，只有6个能够支持模型声称的主要过程，8个没有展示模型声称的关键过程。
- 16道双败任务中，只有1道真正获得了不同于完整轨迹的局部经验。

不再扩大 ExpeL-5，也不继续修改其提取提示词。

### 1.2 本轮新的研究思想

此前主要研究：

> 当前任务应该参考哪条历史成功轨迹？

本轮改为研究：

> 从历史任务的真实成败决策对照中，可以学习到什么能够指导未来决策的经验？

这意味着将经验学习对象从完整任务轨迹，转向具体的决策问题、可见条件、可选操作及实际反馈。

原版 ExpeL 已经使用成败轨迹进行经验提炼，因此不能将比较成功与失败本身作为创新点。

本轮检验的具体区别是：

**从同一历史任务的共同执行状态及不同后续行为中，学习与具体决策相关的条件性经验，并在新任务实际执行动作之前利用它。**

---

## 2. 本轮实验约束

继续保持：

- Qwen3-8B-Q4_K_M 冻结模型。
- 原 ALFWorld 环境配置。
- 原17条 P1 经验规则。
- 原静态示例。
- 原20个环境步上限。
- 原40,960 token 原生上下文窗口。
- 原贪心解码及随机种子。
- 原动作解析、动作语法转换、环境成功判定与停止条件。

不设置额外 token 预算。

严格禁止：

- 人工编写任何具体决策经验。
- 人工提供领域知识、正确操作和解题技巧。
- 人工选择认为有价值的历史案例。
- 硬编码 ALFWorld 特有的任务类型、物品、家具或动作知识。
- 使用测试任务的未来观察、真实答案及最终结果进行决策。
- 根据测试结果修改经验内容或挑选经验。
- 训练或修改基础大语言模型参数。
- 通过失败后重置环境、反复尝试不同动作来提高正式成功率。

允许人工设计通用数据结构、学习协议、检索算法及经验使用机制。

---

## 3. Phase A：从已有真实数据中构建决策对照

本阶段不新增环境执行。

### 3.1 数据来源

优先读取：

`experiments/expel_2/outputs/transfer_matrix.csv`

`experiments/expel_2/outputs/intervention_episodes.jsonl`

`experiments/expel_3/outputs/experience_feedback.jsonl`

`experiments/expel_4/outputs/state_feedback.jsonl`

`experiments/expel_4/outputs/prefix_verification.jsonl`

以及这些索引指向的真实完整执行回执。

已有数据中：

- ExpeL-2 有1,604个规范化使用条件，其中203个败转胜、283个胜转败。
- ExpeL-4 有221个第三步配对，其中13个败转胜、22个胜转败。

本轮优先处理这些成功与失败不同的配对。

只使用 U、V 两批旧开发游戏及其对应的真实历史执行数据进行新经验学习。

不使用 ExpeL-4 的128个 N 组游戏的结果进行决策经验提炼。

不使用 ExpeL-5 的48题结果进行学习。

### 3.2 为什么需要找到共同执行状态？

假设同一个历史任务有两条执行路径：

```text
共同执行前缀
    ↓
同一决策状态
    ├─ 执行方式 A → 后续实际反馈 → 最终成功
    └─ 执行方式 B → 后续实际反馈 → 最终失败
```

与直接比较两份完整轨迹相比，这种数据更加容易定位具体的决策差异。

但是必须注意：

最终成功与失败不同，不代表第一个不同动作就是造成最终结果差异的唯一原因。

本轮将这些记录视为具有实际结果的决策对照证据，而不是绝对正确或错误的动作标签。

### 3.3 自动定位第一个不同的实际环境动作

对每对历史成败轨迹：

1. 核验两侧真实游戏身份和初始化状态。
2. 从开局开始比较实际派发的环境动作及对应可见回执。
3. 定位两侧第一次采取不同环境动作的位置。
4. 保存该动作发生前的共同可见执行历史。
5. 保存两侧不同动作、即时反馈、后续过程和最终结果。

优先使用 ExpeL-4 已验证共同前三步状态的配对。

ExpeL-2 中两侧初始提示包含不同示例，因此即使环境执行前缀相同，也不能声称模型内部提示完全相同。

这一差异应如实记录。

### 3.4 有效决策对照的核验

需要确认：

- 两侧属于同一个真实游戏和相同初态。
- 分叉前的实际环境动作一致。
- 分叉前的环境回执及可见观察一致。
- 分叉位置具有两侧真实执行的不同动作。

如果两侧在相同动作下已经出现不同回执，或者一侧终止而没有可比较的下一步操作，则记录原因，不将其错误地解释为同状态下的动作选择对照。

程序只检查数据一致性，不判断哪条具体经验应该保留。

### 3.5 决策对照记录格式

```text
contrast_id

source_game_id
source_episode_refs

task_description
initial_visible_observation

shared_execution_history
decision_step
decision_visible_state

branch_success:
    first_different_action
    immediate_environment_feedback
    subsequent_actions_and_feedback
    terminal_outcome

branch_failure:
    first_different_action
    immediate_environment_feedback
    subsequent_actions_and_feedback
    terminal_outcome

prefix_verification
source_receipt_hashes
```

这里的成功分支和失败分支只表示实际最终结果。

禁止将其中第一个动作直接定义为必然正确或必然错误。

### 3.6 去重与学习规模

优先自动构建全部符合条件的决策对照记录。

保留所有原始来源关系。

相同游戏、相同可见决策前缀、相同实际分叉动作及相同执行证据的重复记录，不重复作为独立学习样本。

为控制本轮研究开销：

- 使用 ExpeL-4 的全部有效非重复成败决策对照。
- 从 ExpeL-2 中额外选取最多48个不同游戏的有效决策对照，每个游戏选取一个。
- 优先使用尚未被前一批覆盖的游戏。
- 采用固定种子42及身份哈希排序进行自动选择。

选择过程可以使用学习侧的真实成败标签，但不能由人工判断哪些具体案例有价值。

完整原始数据仍然保留。

本轮只从上述代表性学习数据提炼经验，不启动大规模新环境实验。

---

## 4. Phase B：自动学习具有适用条件的决策经验

这是本轮第一个核心机制。

此前 ExpeL-5 只是选择历史原文片段。

本轮允许冻结模型从真实成败决策对照中提炼新的、具有适用条件的经验。

所有具体内容必须由模型自主获得。

### 4.1 决策经验需要包含什么？

每条经验应尝试回答：

1. 当时 Agent 正在解决什么具体决策问题？
2. 在作出决策之前，能够观察到哪些条件？
3. 两条分支分别作出了什么决策？
4. 实际观察到的即时后果是什么？
5. 从这些证据可以得到什么可能有用的决策经验？
6. 这条经验的适用条件及不确定性是什么？

将这种结构化经验暂时称为 Decision Experience，即决策经验。

### 4.2 经验数据结构

```json
{
  "experience_id": "...",
  "decision_problem": "...",
  "observable_conditions": ["..."],
  "decision_lesson": "...",
  "applicability_limits": ["..."],
  "uncertainties": ["..."],
  "evidence_refs": ["..."]
}
```

其中：

- `decision_problem`：需要解决的具体决策问题。
- `observable_conditions`：作出决策之前可获得的条件。
- `decision_lesson`：从历史成败对照中学习到的候选经验。
- `applicability_limits`：什么情况下不能直接照搬。
- `uncertainties`：历史数据不能证明的内容。
- `evidence_refs`：对应真实历史记录的位置。

每条经验另外绑定由程序直接复制的真实对照证据，包括实际分叉动作、即时反馈和最终结果。

不能让模型自由改写这些事实字段。

### 4.3 推荐学习提示词

以下是通用经验学习协议，不包含任何具体环境的解题知识。

```text
Learn a conditional decision lesson from two
actual execution branches of the same historical task.

You are given:

- The task goal.
- The shared visible history before a decision.
- Two different actions taken at that point.
- Their actual immediate observations.
- Their subsequent execution records.
- Their actual terminal outcomes.

Identify the concrete decision problem and
the conditions that were observable before
the different actions were executed.

Learn a potentially transferable lesson
that could help an agent make a similar
decision in another task.

Distinguish observed facts from inferences.

A successful terminal outcome does not prove
that the first different action alone caused
the success.

Do not invent missing observations, actions,
preconditions, or hidden environment states.

Do not turn future observations into conditions
that were supposedly known before the decision.

Explain when the lesson may not apply.
If the evidence is insufficient, preserve
that uncertainty rather than inventing a rule.

Return a JSON object containing:

{
  "decision_problem": "...",
  "observable_conditions": ["..."],
  "decision_lesson": "...",
  "applicability_limits": ["..."],
  "uncertainties": ["..."],
  "evidence_refs": ["..."]
}
```

### 4.4 如何避免再次出现 ExpeL-5 的证据错配？

采用以下简单机制。

模型负责生成：

- 决策问题。
- 可能的适用条件。
- 学习得到的决策经验。
- 不确定性。

程序负责提供：

- 原始历史动作。
- 原始环境反馈。
- 原始成功与失败结果。
- 对应历史证据身份。

事实记录和模型推断必须明确分开。

模型不能通过生成文字替换历史事实。

核验程序检查引用编号是否存在、事实字段是否与原记录一致。

不宣称引用正确就代表经验推断一定正确。

不再增加一个大模型审核器。

不建立多轮复杂语义质量准入机制。

如果学习输出无法解析，或者不能提供有效的历史引用，则保留程序构造的原始决策对照记录，并标记没有成功获得抽象经验。

不要无限重试，也不要由人工补写经验。

### 4.5 冻结经验库

在任何测试任务执行之前，保存并冻结：

- 原始决策对照库。
- 模型学习请求与完整回复。
- 自动生成的决策经验。
- 每条经验绑定的实际历史证据。
- 经验库完整哈希。
- 学习提示词和算法配置。

测试期间不得更新这些经验。

---

## 5. Phase C：根据当前决策寻找相关经验

这是本轮第二个核心机制。

不再以整个任务的相似程度作为主要匹配依据。

### 5.1 当前决策输入

每次 Agent 准备执行一个环境动作时，获取：

```text
current_task

initial_visible_observation

executed_actions
observed_feedback
current_visible_state

current_reasoning
proposed_action

remaining_environment_steps
```

其中 `proposed_action` 是原基础 Agent 在尚未执行环境动作时生成的动作提议。

该动作可能正确，也可能错误。

不应假设 Agent 当前提议必然正确。

### 5.2 经验匹配对象

决策经验库中的索引文本，由以下字段构造：

```text
decision_problem
observable_conditions
historical_decision_alternatives
```

不使用历史任务最终胜负作为文本相似度特征。

但实际结果必须保留在经验正文的证据部分，供决策分析时参考。

当前查询主要使用：

```text
current_task
latest_visible_observation
proposed_action
```

以及当前决策前已经产生的相关思考。

完整可见执行历史仍提供给后续决策分析器。

继续复用现有冻结 MPNet 编码器。

第一版自动选择最相似的3条不同决策经验。

这是为了让分析器看到多个历史决策对照，而不是固定依赖某条完整历史轨迹。

不再比较 Local-1、Local-3、Local-5 等参数。

不根据测试结果调整邻居数量。

不使用人为指定的领域相关词或任务类别过滤。

如果编码输入超过模型真实容量，沿用已实现的可核验分段编码机制。

### 5.3 经验检索的边界

匹配程度高不代表经验一定适用。

本轮匹配只是为决策分析提供候选历史证据，不直接强制 Agent 使用其中的操作。

后续决策分析器需要结合当前可见条件判断是否利用这些经验。

---

## 6. Phase D：执行动作前利用经验进行决策分析

这是本轮最重要的经验使用机制。

### 6.1 不再固定第三步

ExpeL-4、ExpeL-5 都在完成第三个动作后引入经验。

这可能错过 Agent 真正需要帮助的时刻。

本轮采用统一流程：

```text
Agent 生成下一步操作提议
             ↓
在执行该操作之前进行一次决策分析
             ↓
保留或者修改操作提议
             ↓
只执行最终确定的操作
             ↓
获得新的真实环境反馈
```

每个环境决策只进行一次额外分析。

不提前执行原提议来判断是否错误。

不通过环境分支尝试两个动作。

不反复修改直到取得成功。

这个机制能够在不同决策阶段利用经验，同时保持单路径任务执行。

### 6.2 三个实验组

#### A：原 P1 Agent

使用原静态示例和17条 P1 规则。

不增加新经验。

不增加额外决策分析。

优先复用 ExpeL-4 的 B1 真实执行结果。

#### B：仅决策分析

使用与 A 相同的基础 Agent。

每次准备执行环境动作前，增加一次冻结模型决策分析。

分析器获得：

- 当前任务目标。
- 当前完整可见执行历史。
- 当前观察。
- 原 Agent 的动作提议。
- 原有 P1 规则和静态示例。

不提供新的历史决策经验。

B 用于排除额外推理机会本身带来的收益。

#### C：经验辅助决策分析

使用与 B 完全相同的基础流程。

唯一主要区别是，分析器还获得 Phase B 自动学习、Phase C 自动选择的历史决策经验及其真实证据。

不要求 Agent 必须采纳经验。

Agent 可以保留原动作，也可以根据当前证据提出更合适的动作。

### 6.3 B、C 使用相同的分析协议

推荐提示词：

```text
Review the agent's proposed next action before
it is executed.

Use the current task goal, visible observations,
and execution history.

Determine whether the proposed action is
appropriate given the information available now.

Historical decision evidence may be provided.
If provided, consider its observable conditions,
actual outcomes, and limitations.

Do not assume a historical action is valid
in the current environment merely because
its original execution succeeded.

Do not invent observations or hidden states.

You may retain the proposed action or replace
it with a better action grounded in the current
visible information.

Return one JSON object:

{
  "decision": "keep" or "replace",
  "action": "...",
  "used_experience_ids": ["..."],
  "reason": "..."
}
```

B 的新历史决策经验区为空。

C 的经验区包含自动召回的决策经验及其真实对照证据。

除此之外，提示协议和模型配置保持一致。

### 6.4 实际执行规则

保留原动作语法和解析机制。

只执行最终选定的动作。

分析器输出的理由不追加为新的经验规则，也不写入后续执行提示，避免额外形成未经验证的记忆。

执行历史必须如实记录最终实际派发的动作及其反馈。

如果分析器保留原动作，直接执行原动作。

如果分析器替换动作，通过原执行器进行解析和语法适配。

不要新增领域专用动作合法性判断器。

如果分析器无法给出可解析决定、发生格式错误或无法完成生成，则保留原提议，并记录原因。

原 Agent 已经到达真实终止条件时，不允许通过分析器恢复任务。

原生 ReAct 思考流程保持不变；对于尚未派发的原生 N/A 回退动作，可以按与普通提议相同的协议进行一次分析，B、C 处理一致。

最终实际执行的动作仍受到原重复动作停止条件及环境步数限制。

### 6.5 公平性与成本

B、C 在每次实际决策中都具有相同的额外分析机会。

不能仅给 C 提供额外重新规划机会。

B、C 的完整轨迹在第一次不同动作之后可能自然分叉，因此两组最终模型调用数量不一定相等。

应分别报告真实成本。

本轮排除的是“额外增加一次决策分析机会”的影响，而不是声称两组 token 消耗完全相同。

---

## 7. Phase E：小规模真实任务验证

### 7.1 测试任务来源

优先使用 ExpeL-4 的128个 N 组游戏中，没有进入 ExpeL-5 的80个游戏。

这些游戏已经具有静态 P1 真实执行结果。

因此本轮可以复用 A。

这些任务虽然没有进入本轮决策经验学习，但已经参与此前研究，所以本轮仍然属于诊断验证，不称为新的独立盲测。

### 7.2 第一阶段规模

从80个游戏中，按固定种子42及真实游戏身份哈希顺序选取32题。

不得依据：

- 原静态成功或失败。
- ExpeL-4 是否产生正迁移。
- 已知哪些任务容易提高。
- 人工判断哪些任务需要经验。

进行选择。

不要求任务到达第三步。

不要求任务具有原 ALF1 同类历史候选。

本轮新经验来自决策对照库，不再沿用固定的历史轨迹候选限制。

冻结32题清单后，开始执行。

### 7.3 执行方式

| 组别 | 执行方式 |
|---|---|
| A | 核验并复用原 B1 真实回执 |
| B | 每题一次完整的单路径执行 |
| C | 每题一次完整的单路径执行 |

B、C 从任务开始执行，因为第一步就可能存在需要经验帮助的决策。

原则上最多新增64条完整任务执行路径。

不得因某组失败而重新尝试。

只有确认属于工程中断、尚未取得有效执行回执时，才允许使用相同输入恢复。

### 7.4 结果隔离

学习程序只能读取允许的 U、V 历史数据。

测试执行程序只能访问：

- 冻结的决策经验库。
- 当前游戏适配器提供的可见信息。
- 当前实际执行历史。

不能访问目标游戏归档中的 A、B、C 未来轨迹或胜负。

A 的历史成绩由独立评估程序读取。

不向 B、C 的运行过程提供任何目标游戏的历史结果。

---

## 8. Phase F：主要评价指标

### 8.1 首先报告实际成功率

只需要首先提供下面这张核心表。

| 方法 | 成功数 | 成功率 |
|---|---:|---:|
| A：原 P1 Agent | | |
| B：仅增加决策分析 | | |
| C：利用自主学习的决策经验 | | |

主要比较：

```text
B - A：额外决策分析本身的收益。

C - B：加入真实历史决策经验的额外收益。

C - A：整个新经验利用机制的实际收益。
```

C 相对 B 的结果尤其重要。

如果 C 仅超过 A，却没有超过 B，不能认定历史经验学习机制有效。

### 8.2 重点研究原本无法完成的任务

必须报告：

1. A、B 都失败，但 C 成功的任务数量。
2. A、B 都成功，但 C 失败的任务数量。
3. A 失败、B 成功、C 也成功的数量。
4. A 成功、B 失败、C 恢复成功的数量。
5. C 相对 A、B 的实际净增胜数。

第一项是特别值得关注的研究指标。

我们希望经验能够赋予 Agent 新的解决能力，而不仅仅是减少额外干扰。

### 8.3 决策经验是否产生了实际作用？

记录每一次经验辅助决策：

```text
decision_state
proposed_action

retrieved_experience_ids
retrieved_evidence

review_response
final_action

changed_action
cited_experience_ids

actual_environment_feedback
```

只对已经改变实际决策的关键案例进行必要分析。

重点区分：

- 模型认为经验有用，但没有改变实际操作。
- 经验使模型改变操作，但没有改变终局。
- 经验使模型改变操作，且对应任务最终成功。
- 经验使模型改变操作，且对应任务最终失败。

对于 B、C 轨迹不同的任务，优先定位第一次出现不同实际动作的时刻。

如果此前可见执行前缀一致，可以对照当时已经获得的信息、提供的历史经验及双方决策。

不能把首次不同动作直接认定为成功或失败的唯一原因。

### 8.4 禁止以事后现象代替研究成果

不需要再次大量统计：

- 失败任务有多少重复操作。
- 成功任务有多少有效操作。
- 经验文本有多短。
- 经验检索数量是否减少。

这些不是本轮核心问题。

需要重点解释：

**在真正执行动作之前，Agent 获得了什么历史决策经验，这条经验提出了什么判断，是否帮助 Agent 作出了不同且有效的决策？**

所有最终评价以真实任务成功率为主。

### 8.5 统计方法

继续使用：

- 逐题配对成功率比较。
- 败转胜和胜转败数量。
- 游戏级配对95%置信区间。
- 双侧精确 McNemar 检验。

不增加大量无关统计和敏感性分析。

小样本试验的结果不能直接外推为大规模正式算法成绩。

---

## 9. Phase G：是否值得继续推进

本轮先完成32题小规模诊断。

建议事前规定：

- C 相对 A 至少净多成功4题。
- C 相对 B 至少净多成功4题。
- 至少2道 A、B 都失败的任务被 C 成功解决。

前两项相当于至少12.5个百分点的净提升。

这些是研究推进标准，不是统计显著性判据，也不是针对单条经验的质量准入条件。

### 情况一：C 明显优于 A、B

说明基于历史成败对照学习的决策经验，可能确实能够提供额外的决策能力。

下一轮冻结算法，在此前未参与研究的新游戏上开展独立验证。

届时再与原完整 ExpeL 进行正式比较。

### 情况二：B 明显优于 A，但 C 与 B 持平

说明额外决策分析有效，但本轮历史经验机制没有提供额外收益。

不要将 B 的提升归功于经验学习。

后续重点调查为什么学习到的决策经验没有提供新的有效信息。

### 情况三：C 优于 B，但没有超过 A

说明经验可能减轻了额外分析产生的问题，但整体机制仍没有提高基础 Agent 的能力。

不宜立即扩大实验规模。

### 情况四：C 没有明显提升

根据已有记录，简洁调查：

- 学到的决策经验是否提供了可操作的新信息。
- 经验是否缺乏当前情境所需要的条件。
- 经验是否被匹配到了不相关的决策。
- 基础 Agent 是否无法根据经验形成有效动作。

只提出有真实证据支持的问题。

不自动增加审核器，不反复修改提示词，不重新启动大量对照。

本轮完成后先提交结果，不自动扩大至剩余游戏或新128题测试。

---

## 10. 研究开销控制

本轮分成两个主要部分。

### 离线学习

- 复用已有真实成败轨迹。
- 自动构建决策对照。
- 对选定的少量真实对照进行一次经验提炼。
- 不新增学习环境执行。

### 实际验证

- 32个目标任务。
- A 使用已有真实回执。
- B、C 各一次单路径任务执行。
- 每次环境决策增加一次分析调用。
- 不增加额外实验组。
- 不重复尝试不同的经验参数。
- 不执行大规模迁移矩阵。

由于本轮在每次实际决策前进行分析，模型调用量可能高于 ExpeL-5。

但这种计算用于验证新的经验利用机制，而不是用于大量重复对照。

分别记录：

- 经验学习调用。
- 基础动作提议调用。
- 决策分析调用。
- 环境执行步数。
- 实际输入、输出 token。
- 经验编码、检索及实际运行耗时。

不通过人为 token 限制减少开销。

---

## 11. 工程实现建议

建立独立目录：

```text
experiments/
  expel_6/
    README.md
    PROTOCOL.zh.md
    design.json

    prepare_decision_contrasts.py
    learn_decision_experiences.py
    decision_memory.py
    review_action.py
    evaluate_decisions.py
    analyze_results.py
    verify.py
    run.py

    outputs/
```

优先复用既有模型接口、环境执行器、动作解析和统计功能。

参考：

`experiments/expel_0/evaluate.py`

`experiments/expel_0/upstream.py`

`experiments/expel_4/branch4.py`

`experiments/expel_5/prepare_pilot.py`

不要覆盖此前实验代码和结果。

新增的动作分析模块应位于实际环境动作派发之前。

实现时特别核验：

- 原提议没有被提前发送给环境。
- 每个决策只执行一次最终动作。
- 提示历史记录的是最终真实执行的动作。
- 原提议及分析器回复单独归档。
- B、C 除新历史经验输入外使用相同的分析协议。
- 原环境步数、动作转换和停止条件保持一致。

支持断点续跑及真实执行回执核验。

---

## 12. 实验交付

至少提供：

```text
EXPEL_6_REPORT.md
EXPEL_6_FAILURE_INVESTIGATION.md

decision_contrast_catalog.jsonl
learning_manifest.json
decision_learning_trace.jsonl
decision_experience_bank.jsonl

pilot_manifest.json
decision_review_trace.jsonl
evaluation_episodes.jsonl
task_comparison.csv

metrics_summary.json
cost_summary.json
resolved_config.yaml
run_commands.md
```

报告重点回答以下问题：

1. 自动学习的决策经验是否能够指导实际决策？
2. C 是否明显优于仅增加推理的 B？
3. C 是否明显优于原 P1 Agent？
4. 经验能否帮助完成 A、B 均无法完成的任务？
5. 哪些决策前已经可见的信息真正参与了经验利用？
6. 如果没有提升，当前机制的具体失败环节是什么？
7. 本轮实际新增研究成本是多少？

完成后推送 GitHub，提供固定提交，并从全新远端检出核验。

本轮不要求设计最终完整的经验学习系统。

**首先验证：从真实历史成败决策中自主学习的经验，能否为 Agent 提供超越额外推理本身的任务解决能力。**
