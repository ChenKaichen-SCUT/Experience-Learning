"""Quantitative summary rebuilt solely from released tables, paired game statistics and run receipts."""
from common7 import *
def num(x,n=4):return "—" if x is None else f"{x:.{n}f}"
def ci(d,n=4):
    lo,hi=d["ci95"];return f"{num(d['mean'],n)} [{num(lo,n)}, {num(hi,n)}]"
def rate(v):return "—" if v is None else f"{100*v:.2f}%"
def rateci(v):return rate(v["mean"])+" ["+", ".join(rate(x) for x in v["ci95"])+"]"
def ppci(v):
    f=lambda x:"—" if x is None else f"{100*x:+.2f}"
    return f(v["mean"])+" ["+", ".join(f(x) for x in v["ci95"])+"] 个百分点"
def render():
    m=get(OUT/"metrics_summary.json");N=m["splits"]["UV_N"];sa=m["same_action"];ca=m["candidates"];summary=get(OUT/"transition_dataset_summary.json");split=get(OUT/"split_manifest.json")["plans"];term=m["terminal"];cost=get(OUT/"cost_summary.json");gate=m["gates"];modes=("M0","M1","M2")
    sections=["# ExpeL-7 · 能否从真实回执预测行动效果","## N 组的跨游戏预测"]
    tbl=["| 输入 | Brier ↓ | ROC-AUC ↑ | 平衡准确率 ↑ | 下一观察余弦 ↑ | 下一观察平方 L2 误差 ↓ |","|---|---:|---:|---:|---:|---:|"]
    for k,name in (("frequency","训练集频率"),("M0","M0 初始情境与动作"),("M1","M1 加最新观察"),("M2","M2 加完整有序历史")):
        d=N["methods"][k]["game_equal"];val=lambda x:num(d[x]["mean"]) if x in d else "—"
        tbl.append(f"| {name} | {val('brier')} | {val('auc')} | {val('balanced_accuracy')} | {val('cosine')} | {val('squared_l2')} |")
    sections.append("\n".join(tbl))
    sections.append(f"主表对 {N['games']} 个真实测试游戏等权。ROC-AUC 和平衡准确率先在同时含有两类反馈的游戏内计算，再对 {N['methods']['M0']['game_equal']['auc']['games']} 个合格游戏取均值。阈值在测试前固定为 0.5。训练集无效果比例为 {rate(N['train_prevalence'])}，N 组有 {N['positive']:,}/{N['rows']:,} 个明确无效果回执。")
    h=ca["UV_N"]["methods"]["M2"]["effect"];s=m["same_action"]["UV_N"]["methods"]["M2"]
    sections.append(f"**与 M0 相比，M2 在 N 组的游戏等权 Brier 改善为 {ci(N['gains']['M2-M0']['brier'])}。同一状态内，对效果不同的真实候选动作，M2 的排序一致率为 {rateci(h['game_equal'])}。** 方括号均为 95% 游戏级配对 bootstrap 区间。事前四项条件{'全部达到' if m['advance_to_design'] else '未全部达到'}。本轮没有用预测器控制 Agent，没有产生新的任务成功率。")
    sections.append("![N 组的无效果概率误差和同状态动作排序，误差线为游戏级 95% 区间](primary_metrics.svg)")
    sections+=["## 覆盖与隔离",f"{summary['source_locator_count']:,} 份不同的归档执行回执包含 {summary['steps_after_episode_dedup']:,} 个实际动作位置。合并复用和公共前缀后，保留 {summary['transitions']:,} 条规范状态转移，覆盖 {summary['games']} 个游戏。{summary['episodes_by_success']['True']:,} 份回执终局成功，{summary['episodes_by_success']['False']:,} 份终局失败。具体动作的监督来自该步实际反馈。{summary['terminal_memberships'].get('[False, True]',0):,} 条完全相同的转移在不同后续分支中同时通向过成功和失败。"]
    tbl=["| 方向 | 可用训练游戏 | 排除的训练游戏 | 训练转移 | 验证游戏 | 验证转移 |","|---|---:|---:|---:|---:|---:|"]
    for name in ("UV_N","U_V","V_U"):
        p=split[name];tbl.append(f"| {name.replace('_',' → ')} | {len(p['train_games'])} | {len(p['training_exclusions'])} | {p['train_transitions']:,} | {len(p['test_games'])} | {p['test_transitions']:,} |")
    sections.append("\n".join(tbl))
    sections.append(f"把任务目标与开局观察分开核对。主验证从训练侧排除 {len(split['UV_N']['training_exclusions'])} 个开局观察逐字重复的游戏。其中 {sum('game_id' in x['matches'] for x in split['UV_N']['training_exclusions'])} 个游戏身份与 N 重复，{sum('task_and_opening_sha256' in x['matches'] for x in split['UV_N']['training_exclusions'])} 个目标与开局全文均重复。排除发生在任何拟合之前。N 参与过此前研究，因此这里只能评价跨游戏的离线预测。")
    sections.append(f"源索引包含 {summary['source_alias_refs']:,} 个引用关系。若按每个别名展开，会把同一动作位置计入多次。按整条已观测的动作及回执序列比较，有 {summary['unique_observed_episode_paths']:,} 种路径。共有 {summary['raw_feedback_types']:,} 种逐字不同的原始反馈文本，{summary['no_effect']:,} 条规范转移的原始回包为明确无效果。{summary['actions_in_multiple_states']:,} 种命令在多个不同状态中真实派发。相同游戏、重置、完整可见状态和动作对应多个回执的情况有 {summary['conflicts'].get('different_receipt',0)} 组。全部来源和反馈频数见[数据汇总](transition_dataset_summary.json)。")
    sections+=["## 当前观察、执行历史与下一条观察","下表给出游戏等权改善量。Brier 和平方误差使用旧模型减新模型，余弦使用新模型减旧模型，正数均表示改善。区间对同一批游戏配对重采样 10,000 次，种子为 42。"]
    tbl=["| 验证方向 | Brier 改善 M1 对 M0 | Brier 改善 M2 对 M1 | Brier 改善 M2 对 M0 | M2 对 M0 的余弦改善 |","|---|---:|---:|---:|---:|"]
    for k,d in m["splits"].items():
        x=d["gains"];tbl.append(f"| {k.replace('_',' → ')} | {ci(x['M1-M0']['brier'])} | {ci(x['M2-M1']['brier'])} | {ci(x['M2-M0']['brier'])} | {ci(x['M2-M0']['cosine'])} |")
    sections.append("\n".join(tbl))
    tbl=["| N 组全部转移等权 | Brier | ROC-AUC | 平衡准确率 | 余弦 | 向量平方 L2 | 每维 MSE |","|---|---:|---:|---:|---:|---:|---:|"]
    for k in ("frequency",*modes):
        d=N["methods"][k]["all"];tbl.append("| "+k+" | "+" | ".join(num(d.get(v),6 if v=="mse_per_dimension" else 4) for v in ("brier","auc","balanced_accuracy","cosine","squared_l2","mse_per_dimension"))+" |")
    sections.append("\n".join(tbl))
    sections.append(f"单看没有返回明确无效果回包的转移，N 组游戏等权余弦为 M0 {num(N['methods']['M0']['game_equal']['other_feedback_cosine']['mean'])}、M1 {num(N['methods']['M1']['game_equal']['other_feedback_cosine']['mean'])}、M2 {num(N['methods']['M2']['game_equal']['other_feedback_cosine']['mean'])}。向量目标是实际 Agent 可见的下一条反馈，原生胜利提示和思考回退提示按原样保留。一个较高的余弦值不等于预测对了原文、物品清单或任务进展。")
    sections+=["## 同一命令在不同状态下是否能区分","主要配对要求同一游戏、相同规范化派发命令、不同的事前状态，一侧有明确无效果回包，另一侧收到其他反馈。两个实际标签相反时，无效果侧的预测概率越高，排序越准确。并列记半分。"]
    tbl=["| 方向 | 真实异效配对 | 游戏 | M0 一致率 | M1 一致率 | M2 一致率及 95% 区间 | M2 对 M0 的配对差 |","|---|---:|---:|---:|---:|---:|---:|"]
    for k,d in sa.items():
        t=d["methods"];v=t["M2"];tbl.append(f"| {k.replace('_',' → ')} | {v['pairs']:,} | {v['game_equal']['games']} | {rate(t['M0']['game_equal']['mean'])} | {rate(t['M1']['game_equal']['mean'])} | {rateci(v['game_equal'])} | {ppci(d['gains']['M2-M0'])} |")
    sections.append("\n".join(tbl))
    fixed=sa["UV_N"]["fixed_step_different_current_observation"];sections.append(f"在 N 组再要求决策步数相同、最新观察不同，得到 {fixed['M0']['pairs']} 对，静态模型可见输入相同。M0、M1、M2 的游戏等权排序为 "+ "、".join(rate(fixed[k]["game_equal"]["mean"]) for k in modes)+"。跨游戏同命令比较也已保存为描述性结果。主区间使用游戏内配对，避免跨游戏组合数主导估计。")
    sections+=["## 同一状态内，候选动作能否排序","两侧必须有同一真实游戏与重置、逐步相同的派发及环境回执，并且两个不同命令都执行过。无效果标签不同时才评估概率排序。可见观察文本不同时才比较两条预测与真实向量的正配和对调配对余弦之和。下表显示严格排对数、并列数及游戏等权一致率。"]
    tbl=["| N 组 | 方法 | 合格对／游戏 | 严格排对 | 并列 | 游戏等权一致率 [95% 区间] |","|---|---|---:|---:|---:|---:|"]
    for target,title in (("effect","无效果风险"),("observation","观察向量归属")):
        for k in modes:
            v=ca["UV_N"]["methods"][k][target];tbl.append(f"| {title} | {k} | {v['pairs']} / {v['game_equal']['games']} | {v['correct']} | {v['ties']} | {rateci(v['game_equal'])} |")
    sections.append("\n".join(tbl));cc=ca["UV_N"]
    sections.append(f"N 组 {cc['games_with_multiple_actions']} 个游戏中，共找到 {cc['all_pairs']:,} 对具有两份真实回执的不同动作。M2 相对 M0 的风险排序差为 {ppci(cc['gains']['M2-M0']['effect'])}。U→V 和 V→U 的相同配对差分别为 {ppci(ca['U_V']['gains']['M2-M0']['effect'])} 和 {ppci(ca['V_U']['gains']['M2-M0']['effect'])}。仅对历史策略实际尝试过的候选成立。其余动作的反事实结果未知。[所有候选逐对记录](candidate_effect_pairs.jsonl.gz) · [两个开发方向和主验证的计数](candidate_pair_results.csv)")
    sections+=["## 即时效果与终局成功"]
    cell=term["cells"];d=term["methods"]["M2"];ok=d["both_binary_predictions_correct"];bad=d["at_least_one_binary_wrong"]
    sections.append(f"在 ExpeL-6 的 {term['n']} 个真实成败分叉中，只有失败分支首次收到无效果反馈的有 {cell['failure_only_no_effect']} 对，只有成功分支收到的有 {cell['success_only_no_effect']} 对。两侧都收到的有 {cell['both_no_effect']} 对，两侧都未收到的有 {cell['neither_no_effect']} 对。因此即时二元类别本身就不能区分其中 {cell['both_no_effect']+cell['neither_no_effect']} 对的终局。")
    sections.append(f"为每个旧分叉使用来自另一开发集合训练的预测器。M2 仅按较低风险选择分支，全部对照上与终局成功分支的一致率为 {rate(d['all']['pair_rate'])}，游戏等权为 {rateci(d['all']['game_equal'])}。当两个即时标签都预测正确时，对应终局一致率为 {rate(ok['pair_rate'])}（{ok['n']} 对）。至少有一个即时标签预测错误时为 {rate(bad['pair_rate'])}（{bad['n']} 对）。这是行为轨迹中的关联，未训练任务价值函数。[424 对完整复核](terminal_contrast_results.jsonl.gz)")
    sections+=["## 是否进入下一阶段"]
    for key,title in (("N_probability_error","M2 的 N 组 Brier 改善且配对区间下界高于零"),("N_order_at_least_60_and_above_chance","M2 的 N 组同状态风险排序至少 60%，区间下界高于 50%"),("N_order_above_M0","M2 同状态风险排序点估计超过 M0"),("no_clear_development_reversal","两个开发方向的两项主要比较没有受区间支持的反向结果")):
        sections.append(f"* {'达到' if gate[key] else '未达到'} · {title}。")
    sections.append(("现有证据支持进入以即时反馈预测辅助决策的算法设计阶段。" if m["advance_to_design"] else "现有证据尚不足以按本轮门槛进入在线决策研究。")+"未观测候选缺少真值，较低无效果风险也没有定义任务价值。没有启动在线决策或新的 128 题实验。[失败与适用边界调查](EXPEL_7_FAILURE_INVESTIGATION.md)列出了自动选择的正确、错误和状态变化案例。")
    sections+=["## 工程、数据成本与复现"]
    sections.append(f"新增环境执行为 0，新增 Qwen 生成为 0。实际完成 {cost['external_fits']} 套表示与划分组合的拟合，每套各有一个逻辑回归头和一个 768 维岭回归头，冻结 {cost['stored_forecasts']:,} 条验证预测。MPNet 输入侧对 {cost['embedding_stages']['inputs']['count']:,} 个不同文本编码，{cost['embedding_stages']['inputs']['chunked']:,} 个长文本按原生容量分段。全部模型拟合累计 {sum(sum(v.values()) for v in cost['fit_seconds'].values()):.1f} 秒，封存预测累计 {sum(cost['forecast_seconds'].values()):.1f} 秒。编码、并行执行与独立核验耗时另列于[成本表](cost_summary.json)。")
    sections.append("新版解析器回放 566 份旧回复，记录全部 20 次引用异常。10 个原本有效的替换得到不同派发拼写。未实际执行这些替换。事前、实际动作、事后反馈、终局和推断分列，预测特征只来自前两部分。[工程回归](engineering_fix_report.md) · [原始协议](../PROTOCOL.zh.md) · [冻结和核验命令](../run_commands.md)")
    return "\n\n".join(sections)+"\n"
if __name__=="__main__":raw(OUT/"EXPEL_7_REPORT.md",render().encode())
