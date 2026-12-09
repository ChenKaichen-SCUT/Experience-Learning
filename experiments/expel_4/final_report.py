"""Report formal game results and the evidence limits of partially observed development interventions."""
from collections import Counter
from shared4 import HERE,OUT,THREE,csvrows,get,jl,ungz
from report4 import num,table,write

LABELS={"B0":"无学习","B1":"P1 与原静态示例","B2":"完整 ExpeL-P1","D1":"第 3 步原相似度","D2F":"全局，强制","D2R":"全局，可拒绝",
        "D3F":"初始 Local-5，强制","D3R":"初始 Local-5，可拒绝","D4F":"动态 Local-5，强制","D4R":"动态 Local-5，可拒绝","D5":"随机内容",
        "I-KernelF":"初始核，强制","I-KernelR":"初始核，可拒绝","D-KernelF":"动态核，强制","D-KernelR":"动态核，可拒绝","Matched-R":"同使用率随机拒绝"}
def render():
    m=get(OUT/"metrics_summary.json");diag=get(OUT/"state_diagnostics.json");loc=get(OUT/"local_matching_analysis.json")
    cs=m["collection_cost"];fc=m["formal_cost"];rand=get(OUT/"matched_random_abstention.json");arms=m["arms"];tim=m["timing"]
    disc=(HERE/"discussion.zh.md").read_text(encoding="utf8")
    stages=get(OUT/"publication_stages.json")
    def link(r):return f"[{r['commit'][:8]}](https://github.com/ChenKaichen-SCUT/Experience-Learning/commit/{r['commit']})"
    r=[ "# ExpeL-4 动态经验选择研究报告",disc.split("<!-- NEXT -->")[0].strip(),
        "## 方法与实验边界",
        f"研究从已发布的 ExpeL-3 开始。先用旧环境回执研究任务开始时的风险，随后在 262 个已知游戏的第三步构造新配对，最后在 128 个独立游戏上进行真实执行。设计与游戏名单 {link(stages[0])}、反馈库与正式算法 {link(stages[1])}、完整选择与随机拒绝名单 {link(stages[2])} 分别封存。第三个环境动作结束时若仍可继续，只作一次决定。使用历史时替换第一份静态示例，并保持至终局。没有修改 Qwen、P1 规则、经验文本或原停止条件。",
        "## 旧矩阵上的正负迁移与局部匹配",
        "旧矩阵中完整调查了 1,604 个不同使用条件，也逐案追到 ExpeL-3 强制 G4 的 19 次正迁移、51 次负迁移，以及拒绝避免的 37 次负迁移和错过的 11 次正迁移。初始实际决策和后续无效果回包用于事后对照，不进入选择器。[逐案证据与风险校准](positive_negative_transfer_analysis.md)。",
        "以下为旧数据的离线回放。A 在 U 学习、V 测试，分母 128。B 相反，分母 134。表中每格依次为强制使用、允许拒绝的胜数。五折、四类概率、最近邻距离和同使用率参照在[完整结果](local_matching_analysis.json)中。"]
    methods=("Global","Original-Kernel","Local-1","Local-3","Local-5")
    r.append(table(["方向","位置",*methods],[[d,s,*[f"{loc[d][s][n]['arms']['F']['wins']} / {loc[d][s][n]['arms']['R']['wins']}" for n in methods]] for d in ("A","B") for s in ("1","2")]))
    r+=["第一位置，Local-5 的有效反馈占比分别为 24.6% 和 25.5%，原核为 94.4% 和 95.2%。更集中确实改变了匹配。在 A，强制版比原核多 5 胜。在 B 少 1 胜。第二位置分别少 3 胜和多 1 胜，尚不能据此认定局部匹配普遍更好。",
        "## 第三步配对反馈与新增观察",
        f"开发游戏中 259 题到达决策点，221 题同时有候选。实际取得 {cs['valid_feedback']} 条有效配对反馈，核验不一致 {cs['invalid_prefix']} 题。败转胜 {cs['categories'].get('gain',0)} 次，胜转败 {cs['categories'].get('loss',0)} 次，双方成功 {cs['categories'].get('both_win',0)} 次，双方失败 {cs['categories'].get('both_fail',0)} 次。静态结果取自已核验的真实原轨迹，历史分支从相同状态实际继续执行。原矩阵的第零步增量没有被用作第三步标签。",
        f"到达决策点的旧游戏有 {diag['repeated_initial_groups']} 个重复初始文本组，共 {diag['repeated_initial_game_pairs']} 对游戏。第三步后，{diag['changed_progress_groups']} 组、{diag['different_progress_pairs']} 对出现不同的可见执行过程。限定本轮实际探索过的相同内容、位置和同伴，有 {diag['same_initial_and_explored_usage_repeated_groups']} 个重复组，其中 {diag['different_state_delta_groups']} 组收益不一致。其中 {diag['distinguishable_by_progress']} 组的动作或反馈提供了区分信息。",
        "下表只评估每个学习游戏实际探索过的候选。误差是以目标游戏为单位的预测收益均方误差。每题只探索一份内容，因此无法据此给出完整选择策略的任务成功率。"]
    r.append(table(["开发验证","方法","可评分 / 实测","收益均方误差","正迁移 AUC","负迁移 AUC","改选未测内容题数（强制）"],
             [[d,n,f"{x['directly_observed_predictions']['scored']} / {x['directly_observed_predictions']['cells']}",num(x['directly_observed_predictions']['game_macro_mse']),
               num(x['directly_observed_predictions']['risk']['gain']['auc']),num(x['directly_observed_predictions']['risk']['loss']['auc']),
               x['policy_outcome_coverage']['F'].get('history_unobserved',0)] for d in ("A","B","CV_U","CV_V") for n in ("Global","I-Kernel","D-Kernel","I-Local5","D-Local5") for x in [diag["studies"][d][n]]]))
    r+=["## 全新游戏的真实任务成功率",
        f"正式集合全部来自发行包的 valid_train。以固定种子筛查 147 个候选后纳入 128 个，已有研究使用的可见文本、游戏及初始事实与目标指纹均排除。正式游戏有 {m['reached']} 题到达第三步，{m['no_candidate']} 题原检索没有合格历史，{m['live_no_candidate']} 题既到达第三步又无候选，{m['supported_live']} 题到达后至少有一个候选有反馈支持。所有 128 题均计入每组分母。B2 使用原 ExpeL 的两示例选择，其历史使用次数指实际出现历史的游戏数。"]
    r.append(table(["实验组","经验使用方式","成功 / 128","成功率","对静态转胜","对静态转败","使用历史（占全部）","主动拒绝","原生窗口耗尽"],
        [[a,LABELS[a],z["wins"],f"{100*z['rate']:.1f}%",z["gains"],z["losses"],f"{z['used']}（{100*z['used_rate']:.1f}%）",z["refusals"],z["endings"].get("native_context_exhausted",0)] for a in LABELS for z in [arms[a]]]))
    r.append("预先规定的主要比较均以同题配对。差值是成功率百分点，区间按游戏重采样，双侧精确 McNemar 未多重校正。新集合没有重复完整可见文本，另行计算的文本簇敏感性区间也保存在[完整统计](metrics_summary.json)。")
    r.append(table(["配对（前者减后者）","净差 pp","配对 95% 区间 pp","转胜 / 转败","精确 p"],[[k,f"{z['difference_pp']:+.2f}",f"[{z['game95_pp'][0]:+.2f}, {z['game95_pp'][1]:+.2f}]",
        f"{z['more_successful_games']} / {z['less_successful_games']}",num(z["mcnemar_exact"],4)] for k in ("D4F-D3F","D4F-D1","D4F-D5","D4R-D4F","D4R-Matched-R","D4R-B1","D4R-B2","D4F-D2F","D4F-D-KernelF") for z in [m["paired"][k]]]))
    r.append("![独立游戏主要比较的配对差值与区间](formal_paired_comparisons.png)")
    r.append("在正式集合中，可逐候选评分的只有真正执行过的不同历史分支。下表以这些分支的匹配静态结果判定四类结局，不能代表未执行的候选。Brier 分数越低越好，AUC 与同题排序一致率的随机参照为 0.5。排序先在每题比较实际收益不同的候选对，再对可排序游戏等权平均。")
    r.append(table(["正式已测候选","可评分 / 实测","正迁移 AUC / Brier","负迁移 AUC / Brier","同题排序一致率","可排序游戏"],
        [[k,f"{z['scored']} / {z['cells']}",f"{num(z['risk']['gain']['auc'])} / {num(z['risk']['gain']['brier'])}",f"{num(z['risk']['loss']['auc'])} / {num(z['risk']['loss']['brier'])}",
          num(z["within_game_concordance"]),z["orderable_games"]] for k in ("Global","I-Kernel","D-Kernel","I-Local5","D-Local5") for z in [m["observed_candidate_diagnostics"][k]]]))
    if m["d4_use_subset"]:
        r.append("为单独检查候选选择，以下只在 D4R 实际使用历史的游戏中比较不同策略的强制候选。子集由冻结预测确定。")
        r.append(table(["同一批使用游戏","游戏数","成功率差 pp","转胜 / 转败"],[[k,z["n"],f"{z['difference_pp']:+.2f}",f"{z['more_successful_games']} / {z['less_successful_games']}"] for k,z in m["d4_use_subset"].items()]))
    cc=m["changes_I_to_D"]; ref=m["refusal"]
    r += [f"把初始 Local-5 换成动态 Local-5 后，强制选择在 {cc['n']} 题改变了内容，{cc['gain']} 题转胜、{cc['loss']} 题转败。允许动态拒绝后避免 {ref['harm_prevented']} 次负迁移，也错过 {ref['benefit_missed']} 次正迁移。D4R 使用 {len(get(OUT/'matched_random_mask.json')['use'])} 次历史。匹配随机组在完全相同的支持范围使用相同次数，保留每题 D4F 的内容。固定随机掩码有 {rand['fixed_seed_wins']} 胜，所有同规模随机掩码的精确期望为 {rand['expected_matched_wins']:.2f} 胜。D4R 有 {rand['learned_wins']} 胜，围绕随机期望的双侧条件概率为 {num(rand.get('conditional_two_sided_probability'),4)}。[掩码](matched_random_mask.json)与[条件随机化结果](matched_random_abstention.json)可分别核对。",
        "## 采集成本与部署路径",
        f"学习阶段复用原静态对照，新增 {cs['continuations']} 次真实历史续程、{cs['actual_replayed_actions']} 个前缀重放动作，另执行 {cs['new_branch_actions']} 个后续环境动作。可核验的模型请求共 {cs['branch_cost']['requests']:,} 次，包括 {cs['branch_cost']['responses']:,} 个生成回包，输入 {cs['branch_cost']['input_tokens']:,}、输出 {cs['branch_cost']['output_tokens']:,} token。每条有效反馈平均 {cs['per_valid_feedback']['requests']:.1f} 次有回执的请求，输入 {cs['per_valid_feedback']['input_tokens']:,.0f}、输出 {cs['per_valid_feedback']['output_tokens']:,.0f} token。V125 在第一次续程请求写入后中断，未留下该次调用的返回值和 token 用量。恢复时核对请求字节并重复了 3 个前缀动作，已计入重放数。无法确认的额外推理开销没有按零估算。[中断记录](interruption_audit.json)。",
        f"正式阶段真实运行 {fc['prefix_sessions']} 个共享前缀。按逻辑完整基线路径计有 {fc['completed_independent_baseline_paths']} 个不同的完整基线，含拆为前后两段的 B1。按不经分支直接执行至终局的尝试计为 {fc['full_runs_without_split']} 次。另有 {fc['static_continuations']} 次静态续程和 {fc['historical_continuations']} 次历史续程。环境重放前缀动作 {fc['actual_replay_actions']} 次。{len(LABELS)*m['n']:,} 个逻辑组别结果对应 {fc['unique_real_conditions']} 个不同终局条件。正式新增模型请求 {fc['formal_actor_cost']['requests']:,} 次，响应 {fc['formal_actor_cost']['responses']:,} 个，输入 {fc['formal_actor_cost']['input_tokens']:,}、输出 {fc['formal_actor_cost']['output_tokens']:,} token。不同组的部署成本包括同一条路径的前三步，不能相加当作研究总开销。",
        table(["单一策略部署在全部 128 题","请求","输入 token","输出 token","环境步"],[[a,*[f"{arms[a]['deployment_cost'][k]:,}" for k in ("requests","input_tokens","output_tokens","env_steps")]] for a in ("B0","B1","B2","D3F","D4F","D4R","Matched-R")]),
        f"学习与正式情境编码分别用时 {tim['learning_encoder']:.2f} 和 {tim['test_encoder']:.2f} 秒。正式选择含进程启动与传输用时 {get(OUT/'formal_selection_timing.json')['isolated_policy_seconds']:.3f} 秒，加上封存、请求构造和掩码共 {tim['formal_selection']:.2f} 秒。核验过 MPNet 的原生容量为 384 token。学习、新测试输入分别有 {get(OUT/'learning_encoding.json')['chunked_texts']} 和 {get(OUT/'test_encoding.json')['chunked_texts']} 份需要原生分段，分段和聚合保留全部内容 token。",
        "## 研究判断与下一步",disc.split("<!-- NEXT -->")[1].strip(),
        "[真实失败调查](EXPEL_4_FAILURE_INVESTIGATION.md) · [开发状态诊断](state_diagnostics.json) · [逐题比较](task_comparison.csv) · [完整真实执行索引](dynamic_evaluation_episodes.jsonl) · [运行与核验](../run_commands.md)"]
    write("EXPEL_4_REPORT.md",r)
if __name__=="__main__":render()
