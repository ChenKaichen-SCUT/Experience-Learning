"""Translate the exhaustive paired case audit into a short, reproducible reading guide."""
from shared4 import HERE,OUT,get
from report4 import table,write,num

def render():
    f=get(OUT/"failure_evidence.json");s=f["formal_decisions"];m=get(OUT/"metrics_summary.json")
    di=get(OUT/"state_diagnostics.json");rr=get(OUT/"matched_random_abstention.json")
    notes=(HERE/"discussion.zh.md").read_text(encoding="utf8").split("<!-- NEXT -->")[0].strip()
    r=["# ExpeL-4 真实缺陷调查",notes,
       "## 相同可见状态可以对应不同经验增量",
       "开发集中有 69 对游戏的初始文本相同，其中 60 对到第三步时出现过不同动作或可见回执。这使选择器能区分一些原先重合的输入，但不保证区别与经验收益有关。限定相同初始输入、同一经验与同一伴随示例，19 组有重复观测，其中 4 组增量不同。在 3 组中观察也不同，仅凭此关联不能认定观察解释了收益差异。",
       "U005 与 U108 是仍不可区分的一组。两题使用相同的 B13-r1 和同伴，第三步前的可见轨迹也相同。此次干预在 U005 是双方成功，在 U108 是原静态失败、干预成功。另一个例子是 U028 与 U091。两题初态相同，三步过程可区分，同一 B05-r2 分别产生负迁移和双方失败。前者说明可见状态并不充分，后者说明观测确实可能区分不同执行。两组都不代表已学会预测这种差异。",
       "下面逐组核对 ExpeL-3 的全部初始可见信息相同而第零步经验收益符号相反的案例。最后一列仅列第三步实际测过相同内容、相同位置的状态反馈。第二位置没有在本轮中途探索。即使第三步能区分游戏，也不能将旧标签搬到第三步。",
       table(["旧游戏","旧内容与位置","到达后不同可见过程数","第三步直接核验相同用法"],
        [[", ".join(x["target"] for x in z["old_cases"]),f"{z['old_cases'][0]['content']} / {z['old_cases'][0]['slot']}",z["distinct_step3_visible_contexts"],
          ", ".join(z["actual_same_usage_state_feedback"]) or "未实测"] for z in di["previous_opposite_sign_groups"]]),
       "## 稀疏反馈留下哪些判断空白",
       f"开发库有 {f['learning']['observed_uses']} 条反馈，覆盖 {f['learning']['distinct_observed_contents']} 份内容、{f['learning']['observed_usage_keys']} 种具体用法。每题只有一个真实替换结果。U 学习、V 验证时，动态 Local-5 强制版在 65 题选择了未实测内容，反方向为 59 题。这些位置没有可用于检验选择对错的状态标签。跨集合中选择器能找到同用法历史，也仍可能面对未测的目标候选。",
       f"正式决策的 {s['candidate_cells_at_reached_states']} 个合格候选中，{s['with_support']} 个有同用法反馈、{s['unknown']} 个未知。有支持的候选中 {s['under_five_observations']} 个不满 5 条，{s['exactly_zero_expected_utility']} 个预测净收益恰为零，{s['uncertain_events_max_four_class_probability_le_half']} 个的四类结果均未取得过半预测概率。所有支持候选的中位历史条数为 {num(s['median_support'],1)}，动态有效反馈数中位数为 {num(s['median_effective_feedback'],1)}。有 {s['equal_best_games']} 个游戏的最高收益出现并列，按封存规则处理。上述计数包含最终未被使用的合格候选。",
       f"改用动态距离之后，{s['nearest_set_changed_games']} 个游戏、{s['nearest_set_changed_cells']} 个候选的入选邻居集合发生变化。邻居的顺序改变而集合不变时，Local-5 的估计不变。最终的强制内容在 {m['changes_I_to_D']['n']} 题改选，转胜 {m['changes_I_to_D']['gain']} 题、转败 {m['changes_I_to_D']['loss']} 题。距离或邻居变化不能代替终局检验。",
       "## 正式分支在哪些游戏改变了胜负",
       "下表覆盖七项主对照。转胜和转败按左侧相对右侧定义。每种方向只展示编号最小的一个例子，完整名单以及首个不同行为和可见反馈在[逐例证据](failure_evidence.json)中。两条分支具有相同的游戏和初始状态。比较两个第三步策略时，前三个动作及环境回执一致。",
       ]
    items=[]
    for compare,z in f["registered_game_contrasts"].items():
        for sign in ("gain","loss"):
            case=z["first_discordant_in_id_order"].get(sign)
            items.append([compare,"转胜" if sign=="gain" else "转败",len(z["outcomes"][sign]),case["t"] if case else "—",
                          f"[左]({case['left']['file']}) / [右]({case['right']['file']})" if case else "—",
                          case["common_dispatched_and_feedback_steps"] if case else "—",
                          case["left"]["ending"]+" / "+case["right"]["ending"] if case else "—"])
    r+=[table(["同题对照","方向","全部游戏数","首例","原始回执","相同动作及反馈步数","停止原因（左 / 右）"],items),
       "N002 和 N052 说明了预测风险与真实终局之间的差距。动态策略在两题都选用 B27-r2，五个邻居中有四个相同，预测帮助概率均为 0.2、损害概率均为 0。N002 的两条路径前七步相同，随后历史分支在第十二步获胜，静态分支因重复动作停止。N052 的两条路径前八步相同，历史分支到第二十步仍未获胜，静态分支已完成任务。[N002 历史](formal_episodes/N002/H-B27-r2.json.gz) · [N002 静态](formal_episodes/N002/static.json.gz) · [N052 历史](formal_episodes/N052/H-B27-r2.json.gz) · [N052 静态](formal_episodes/N052/static.json.gz)。",
       "N117 和 N039 是强制动态与初始 Local-5 改选后全部两次不同胜负。在 N117，动态选 B22-r2、初始选 B22-r1，前七步的动作与反馈相同，此后动态分支在第十八步获胜，初始分支因连续重复动作停止。在 N039，动态选 B01-r3、初始选 B02-r1，两条路径在第四步就分叉，动态分支的第七与第八步得到相同的无效果反馈并停止，初始分支获胜。这两题的动态最高预测收益均为零，可拒绝版均保留了静态示例。",
       "## 同使用率拒绝与原生容量",
       f"动态可拒绝策略与匹配随机策略都在 {rr['supported']} 个有支持并到达决策点的游戏中使用 {rr['learned_uses']} 次历史，并沿用每题相同的强制候选。动态策略有 {rr['learned_wins']} 胜，固定种子随机名单有 {rr['fixed_seed_wins']} 胜。固定使用数的所有等概率名单平均 {rr['expected_matched_wins']:.2f} 胜，精确条件双侧 p 为 {num(rr.get('conditional_two_sided_probability'),4)}。固定随机名单只有一次实现，解释时应同时看期望与不确定性。",
       "学习干预中的 U038、V066、V121 有真实的原生上下文耗尽回包，三题均为双方失败。开发历史分支共 70 题因连续重复动作停止，22 题达到原 20 步上限。重复动作可能是失败过程的一部分，仅凭结束原因不能认定是哪条示例造成的。推理窗口与停止条件在所有组中相同，未按结果截断或重试。[学习配对](state_feedback.jsonl)列出每份完整回执。",
       "正式测试中，N030 与 N059 的静态路径、N101 与 N122 的完整 ExpeL-P1 路径均有真实的窗口耗尽回包，共四个不同执行条件。N059 没有候选，多个策略复用同一条静态路径，所以统计实际耗尽次数时只计一次。未到达决策点的 N034 与 N116 都在第三个动作后因重复停止。以上游戏均计入 128 题。",
       "## 结论边界",
       "独立游戏只覆盖本次筛选的 valid_train。额外观察、整段示例、第一示例位置、第三步与等权距离一起构成当前受检机制。没有新测时机和内容粒度，因此当前数据无法确定最佳注入步数，或认定拆分经验会改善成绩。冻结模型之外的推广也没有在本轮实测。对未来机制的建议仅用于下一轮设计，未将这些案例写入经验库。",
       "[主报告与十项研究判断](EXPEL_4_REPORT.md) · [正式配对统计](metrics_summary.json) · [稀疏状态诊断](state_diagnostics.json) · [原始执行索引](dynamic_evaluation_episodes.jsonl)"]
    write("EXPEL_4_FAILURE_INVESTIGATION.md",r)
if __name__=="__main__":render()
