"""Render the scientific readouts from the published intervention and comparison tables."""
from statistics import mean
from shared4 import OUT,csvrows,get,jl,raw
def table(head,rows):
    return "\n".join("| "+" | ".join(map(str,r))+" |" for r in [head,["---"]*len(head),*rows])
def write(name,sections):
    raw(OUT/name,("\n\n".join(s.strip() for s in sections)+"\n").encode())
def num(x,n=3):
    return f"{x:.{n}f}" if x is not None else "未定义"
def pre():
    data=get(OUT/"transfer_commonality_statistics.json")["groups"];loc=get(OUT/"local_matching_analysis.json")
    sections=["# 正负迁移共性调查",
        "覆盖 1,604 个规范化的真实使用条件。每个条件保留相同游戏的静态对照与历史干预两份回执。粗略的关联可能来自候选池、位置或游戏构成。以下不会把事后出现的行为作为预测特征。"]
    names={"all":"全部","G4F":"ExpeL-3 强制 G4，第一位置","avoided":"拒绝所避免","missed":"拒绝所错过"}
    labs={"gain":"败转胜","loss":"胜转败","both_fail":"双方失败","both_win":"双方成功"}
    out=[]
    for view in names:
        for k in labs:
            if k not in data[view]:continue
            z=data[view][k];beh=z["mean_history_minus_static"]
            out.append([names[view],labs[k],z["n"],z["first_action_changed"],num(z["mean_first_divergence"],2),num(beh["duplicate_actions"],2),
                        num(beh["literal_no_effect"],2),num(z["mean_source_steps"],1),num(z["mean_source_distance"],3)])
    sections.extend([table(["范围","配对结局","条件数","首动作改变","首次分叉平均步","重复动作差","无效果回包差","来源步数均值","来源距离均值"],out),
        "行为差值均为历史分支减静态分支。首次分叉按环境动作或可见回包首次不同计算，仅在发生分叉的轨迹上取平均。原始思考是否改变另列在逐案证据。无效果回包按归档中的字面反馈统计，只用于事后解释。相同的静态回执在不同候选间共享，表中条件不是独立游戏。",
        "在强制 G4 的 19 次转胜中，11 次改变了首个环境动作。51 次转败中为 30 次。改变首动作本身不能区分好坏。转败时首次行为分叉平均更早。在全部条件上，负迁移伴随更多无效果回包，正迁移伴随更少无效果回包。这些是执行后现象，不能作为任务开始前的因果判据。19 份历史内容都在不同目标上产生过两种方向的变化，没有据此改写或剔除任何一份经验。",
        "## 决策前风险与同题排序",
        "每个候选的预测先从获准的历史反馈估计败转胜、胜转败、双方胜、双方败四类概率，预测增量为前两者之差。表中的 AUC 对所有可评分候选作描述，0.5 为随机区分水平。同题一致率先在实际收益不同的候选对之间比较，再按游戏等权平均。精确同使用率参照只改变是否注入同一强制候选。"])
    out=[]
    for direction in ("A","B"):
        for slot in ("1","2"):
            for method in ("Global","Original-Kernel","Local-5"):
                v=loc[direction][slot][method];d=v["diagnostics"];r=v["matched"]
                out.append([direction,slot,method,num(d["risk"]["gain"]["auc"]),num(d["risk"]["loss"]["auc"]),num(d["within_game_concordance"]),
                    f"{100*d['effective_fraction']:.1f}%",v["arms"]["R"]["wins"],num(r["expected_wins"],1),num(r["conditional_two_sided_probability"])])
    sections.extend([table(["方向","位置","方法","正迁移 AUC","负迁移 AUC","同题一致率","有效反馈占比","允许拒绝胜数","同使用率随机期望胜数","条件双侧 p"],out),
        "方向 A 在 U 学习、V 测试，方向 B 对调。完整表还包含两组分组五折、Local-1、Local-3、距离与误差、四类概率的校准分箱，以及每个方法强制使用和允许拒绝的真实结果。Local-5 为事前主局部设置，未按任一表中的最佳值调参。",
        "## 信息边界",
        "决策前能取得来源轨迹内容、长度、重复操作和观察、目标的完整初始可见文本、候选与来源的冻结距离、位置、同伴及学习侧历史反馈的数量、分歧、最近邻结果。目标静态胜负、替换后的首动作、两条轨迹的分叉时点、后续无效尝试和最终增量均只能在事后检查。较长来源在某些负迁移组中更常见，不能据此认定长度导致失败。",
        "[逐案双侧回执与特征](transfer_case_evidence.jsonl) · [完整计数](transfer_commonality_statistics.json) · [逐游戏匹配结果](local_matching_results.csv) · [校准、排序和随机拒绝](local_matching_analysis.json)"])
    write("positive_negative_transfer_analysis.md",sections)

if __name__=="__main__": pre()
