"""Render the archived pilot, paired outcomes and post-outcome grounding audit."""
from collections import Counter
from common5 import *
def table(head,rows):return "\n".join("| "+" | ".join(str(v) for v in row)+" |" for row in (head,["---"]*len(head),*rows))
def save(name,parts):raw(OUT/name,("\n\n".join(parts)+"\n").encode())
def render():
    m=get(OUT/"metrics_summary.json");cost=get(OUT/"cost_summary.json");ro=get(OUT/"pilot_manifest.json");st=get(OUT/"publication_stages.json")
    rows=csvrows(OUT/"task_comparison.csv");by={r["t"]:r for r in rows};p=m["patterns"];s=m["extraction_status"];rel=m["relevance"]
    audit=get(HERE/"grounding_review.json")["pilot"];assert set(audit)=={r["t"] for r in rows if r["status"]=="partial"}
    ac=Counter(v["assessment"] for v in audit.values());assert sum(ac.values())==rel["partial"]
    url=lambda x:f"[{x['commit'][:8]}](https://github.com/ChenKaichen-SCUT/Experience-Learning/commit/{x['commit']})"
    names={"A":"A · P1 与原静态示例","B":"B · 第三步引入完整历史","C":"C · 第三步引入提取结果"}
    def nums(x):return f"{x:,}"
    a=m["arms"];pri=m["paired"]
    main=["# ExpeL-5 · 局部历史经验能否帮助当前决策",
        table(["方法","成功数","成功率"],[[names[k],f"{a[k]['wins']} / {a[k]['n']}",f"{100*a[k]['rate']:.2f}%"] for k in ("A","B","C")]),
        "**局部经验完成 29 题，比完整历史多 1 题，比静态对照少 1 题。没有一道题在 A、B 均失败时被 C 解决。** 三组保留全部 48 个登记游戏。相对 B 的唯一转胜是 N092，A 原本也能完成这题。预先规定的两个净增至少 5 题的条件均未达到，剩余 63 题没有启动，也没有启动新独立游戏。",
        "## 同题比较",
        table(["比较（C 减对照）","败转胜","胜转败","双方成功","双方失败","净胜数","成功率差 pp","配对 95% 区间 pp","精确 p"],
          [[k,z["more_successful_games"],z["less_successful_games"],z["both_win"],z["both_fail"],f"{z['net']:+d}",f"{z['difference_pp']:+.2f}",
            f"[{z['game95_pp'][0]:+.2f}, {z['game95_pp'][1]:+.2f}]",f"{z['mcnemar_exact']:.3f}"] for k,z in pri.items()]),
        "区间按游戏配对重采样 10,000 次，固定种子 42。p 为双侧精确 McNemar。C 对 B 只有一对胜负不同，百分位区间的下界为零，不能据此确立可靠提升。A 胜而 B 败的 4 题中，C 恢复 1 题。A、B 同胜而 C 失败为 0 题。A、B 同败的 16 题仍全部失败。[逐题结果](task_comparison.csv)包含所有八种三组组合的原始归属，含空类别的汇总见[统计](metrics_summary.json)。",
        "## 实验如何做到只改变第一份示例",
        f"从 ExpeL-4 固定提交重新核验 629 个真实执行条件。128 个游戏中，126 个到达决策点，113 个有历史候选，128 个有静态回执，111 个同时具有可核验的静态／完整历史共同前缀。以种子 42 和游戏身份的 SHA-256 排序，前 48 题进入诊断。样本、来源、执行协议和提取输入先封存于 {url(st[0])}，48 个实际生成结果和完整 C 请求再封存于 {url(st[1])}。游戏来自先前研究过的 valid_train，这次没有新的独立测试集。",
        "A、B 直接复用同题的 B1、D4F。C 的提取器接收原始可见开局、前三步思考、动作与可见反馈，以及 A 在第四步实际派发前生成的提议。48 题都有动作提议，没有读取提议执行后的观察。历史来自 B 的同一份 ALF1 成功轨迹，提取器只指定一个连续范围。执行器拿到原开局、原步骤和必要的中性省略标记，不接收模型的理由。完整 P1、第二条示例、演员历史、剩余 17 步、原生窗口和贪心解码保持一致。",
        "旧的 128 题上，静态对照的 50 次失败中有 12 题曾由某个已测历史分支完成，32 题测试过历史但全部失败，6 题没有测试历史。已测路径事后取并集为 90/128。该数字只描述既有分支，不能当作局部内容或其他机制的上限。",
        "## 自动选择的内容与当前决策",
        f"48 次生成中，{s['partial']} 次选出严格子片段，{s['whole']} 次明确选择全段，{s['uncertain']} 次返回不确定并按协议保留原完整示例。没有解析失败、越界或提取容量耗尽。后两类共 {m['unchanged_bytes']} 题，逐字比较与 B 相同，未重新执行。原示例平均 {m['lengths']['source_steps']['mean']:.1f} 步、{m['lengths']['full_tokens']['mean']:.1f} token，实际注入平均 {m['lengths']['delivered_steps']['mean']:.1f} 步、{m['lengths']['delivered_tokens']['mean']:.1f} token。这些长度包含全部回退。",
        f"真正改变正文的 20 题中，{rel['changed_fourth_replies']} 题的第四步模型回复序列改变，只有 {rel['changed_fourth_dispatch']} 题改变实际派发的动作。按原动作文字精确匹配，20 题中有 {rel['full_contains_exact_proposal']} 题的源轨迹包含当前提议，实际片段仍含该动作的有 {rel['span_contains_exact_proposal']} 题。此计数不合并动作别名，不能衡量程序意义上的相关性。",
        f"事后逐一核对 20 个片段与模型给出的选择理由。{ac['supported']} 个能在所选区间查到理由所指主要操作与对象，{ac['partial']} 个只能支持部分说法，{ac['unsupported']} 个没有呈现所声称的关键过程。这是知晓结果后的单次文本核对，不提供独立的语义相关性真值。N080 确实选到了类同的两次取放过程，但三组都成功。N092 的理由描述了选段里不存在的操作，C 却恢复了 A 原本就会采取的成功动作。[失败调查与原始证据](EXPEL_5_FAILURE_INVESTIGATION.md)。",
        "## 研究开销与单路径部署",
        table(["48 题的计算口径","模型请求","输入 token","输出 token"],[[label,*[nums(z[k]) for k in ("requests","input_tokens","output_tokens")]] for label,key in
            (("本轮新增提取","extraction"),("本轮新增 C 续程","new_C_actor"),("本轮新增合计","new_research_total"),("静态动作提议的部署等价开销，研究中复用","archived_proposal_equivalent"),
             ("部署 A 的整条路径","deployment_A"),("部署 B 的整条路径","deployment_B"),("部署 C，含前三步、提议和提取","deployment_C_including_proposal_and_extract")) for z in [cost[key]]]),
        f"新增从头完整环境尝试为 0，新增真实 C 续程 {cost['new_C_continuations']} 次、重置 {cost['real_resets']} 次，重放 {cost['prefix_replay_actions']} 个前三步动作，再执行 {cost['new_suffix_actions']} 个后续环境动作。提取生成回执累计 {cost['extraction_response_seconds']:.2f} 秒，新续程演员生成回执累计 {cost['new_C_actor_response_seconds']:.2f} 秒。新续程连同重置、重放和环境交互累计 {cost['new_C_branch_seconds_including_reset_replay_and_actor']:.2f} 秒。提议的原归档生成耗时 {cost['archived_proposal_response_seconds']:.2f} 秒。25 种不同的示例正文另做原模型分词计数，分词不计为生成调用。所有新增请求均有真实回执。[成本明细](cost_summary.json)。",
        "## 是否继续",
        "本轮不支持把当前单段提取器推广到剩余游戏，也不宜据此推算能接近 100+/128。仅有一次消除了相对静态对照的退化。若继续设计通用利用机制，值得检验的具体问题是模型给出的历史证据能否支撑其对当前决策的判断。该问题仍需独立数据和真实终局验证。本轮没有据此调整提示词、重选片段、人工补条经验或启动额外实验组。",
        "[逐题反馈](local_experience_feedback.jsonl) · [提取器输入](extraction_requests.jsonl) · [输出与原回执](extraction_results.jsonl) · [逐字片段](local_experiences.jsonl) · [执行与核验](../run_commands.md)"]
    save("EXPEL_5_REPORT.md",main)
    failure=["# ExpeL-5 · 局部经验的真实缺陷调查",
        "本轮验证了两个不同问题。程序能否复制模型点名的原始证据，可以逐字核对。该证据能否解决当前决策，则需要查看提取前已知的信息、实际动作和同题终局。20 个严格片段均通过来源核验，终局相对完整历史仅变化一次。",
        "## 唯一转胜 N092",
        "任务要求把手巾放入柜子。第三步后，Agent 已经在柜子前，静态分支拟执行放入手巾。完整历史 B01-r3 有 38 步。提取器称第 1 至 3 步演示了找到、拿起手巾的过程。真实记录依次为查看、检查物品栏和前往台面，最后的观察只有一支蜡烛。这三步没有示范所声称的操作。",
        "A 在第四步直接放置手巾并获胜。B 改为开柜，两次收到无效果反馈后停止。C 只接收经复制的三步，第四步恢复为静态分支原有的放置动作并获胜。这个配对支持此次缩短示例消除了干扰的解释，无法证明 Agent 从这三步学会了放置手巾。所选片段与选择理由始终分开，理由没有送入执行器。",
        "[N092 静态回执](../../expel_4/outputs/formal_episodes/N092/static.json.gz) · [完整历史回执](../../expel_4/outputs/formal_episodes/N092/H-B01-r3.json.gz) · [局部历史回执](local_episodes/N092.json.gz)。",
        "## 有来源支持的过程也可能没有新增收益",
        "N080 在拿起第一个枕头后拟前往脚凳。选出的 B27-r2 第 3 至 10 步确实记录了两次取 CD 并送到同一张书桌，保留了两次取放的先后关系。三个分支均获胜。N099 选择的 B13-r1 第 11 至 15 步有从台面取杯、走向水槽和清洗的回执，三个分支也均获胜。两例说明提取器有时能够找到可复核的相似过程，缺乏本次成功由该过程带来的证据。",
        "相反，N098 的当前提议是从冰箱取生菜。选择理由称源记录展示了走到并打开冰箱，实际选中的是检查物品栏和走到水槽。N098 的 A、B、C 都成功。终局成功本身不能确认选择理由有历史依据。[逐题理由、范围与端点](decision_relevance_evidence.jsonl)。",
        "## 原本双败的题得到多少真正不同的干预",
        "A 和 B 都失败的 16 题中，12 题返回不确定，3 题明确选择全段，只有 N040 收到严格不同的正文。N040 使用 B27-r2 第 5 至 10 步，保留了放置第一张 CD 以及取放第二张的操作。当前提议是前往第二个抽屉。B 和 C 随后均尝试从第一个抽屉取手机，均未获胜。因此可确定现有整套策略没有救回这些题，不能据此判定其余 15 题若尝试其他片段也必然失败。",
        "在 A 原本成功而 B 失败的其余三题 N039、N082、N103 中，C 都因“不确定”复用了 B 并失败。A 失败但 B 成功的 N013、N060 在 C 也成功。没有 A、B 均成功而 C 失败的游戏。覆盖全部 48 题的八类结果见[配对明细](metrics_summary.json)。",
        "## 选择理由与原文的核对口径",
        f"逐一对照 20 个模型自行选出的严格片段，按理由声称的关键历史动作、对象与观察是否出现在范围内记录为支持 {ac['supported']}、部分支持 {ac['partial']}、未呈现 {ac['unsupported']}。区间确实出现相似操作但对象不同，或缺少所称的前置或末步，归入部分支持。只有通用查看或走动而无所称关键过程，归入未呈现。[全部 20 条依据](../grounding_review.json)与[原始选段](local_experiences.jsonl)均可复查。此项分析是在全部终局封存后进行的单次人工判读，没有进入提取器、选择名单或反馈标签。",
        "该设计没有独立的人类最优片段或反事实语义相关性标签。真实胜负可以比较固定来源下两种呈现的差别，不能单凭一次生成理由证明某段在语义上最优，也不能区分成功是由局部内容提供线索还是由删去其余内容减少干扰。没有基于这些判断重跑任何目标游戏。"]
    save("EXPEL_5_FAILURE_INVESTIGATION.md",failure)
if __name__=="__main__":render()
