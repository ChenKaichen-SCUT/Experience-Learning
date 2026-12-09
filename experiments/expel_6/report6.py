"""Render the quantitative report from sealed A/B/C receipts and their game-level comparisons."""
from common6 import *
from collections import Counter
def pct(x):return f"{x:.3f}".rstrip("0").rstrip(".")
def delta(n):return f"{n:+d}" if n else "0"
def pp(x):return ("+" if x>0 else "")+pct(x)
def render():
    m=get(OUT/"metrics_summary.json");c=get(OUT/"cost_summary.json");learn=get(OUT/"learning_manifest.json");pilot=get(OUT/"pilot_manifest.json");rawrows=csvrows(OUT/"task_comparison.csv")
    a,b,h=(m["arms"][q] for q in "ABC");p=m["paired"];pat=m["patterns"];n=m["n"];assert n==32==len(rawrows)
    result=["# ExpeL-6 · 真实成败对照能否改善下一步决策", "| 方法 | 成功数 | 成功率 |\n|---|---:|---:|\n"+"\n".join(f"| {name} | {q['wins']}/{q['n']} | {pct(100*q['rate'])}% |" for name,q in zip(("A 原静态 P1","B 每步增加决策分析","C 在相同分析中加入自主学习的经验"),(a,b,h)))]
    rescue=len(pat["001"]);lost=len(pat["110"]);net=p["C-B"]["net"];overall=p["C-A"]["net"]
    outcome="达到" if m["advance"] else "未达到"
    result.append(f"**C 相对 B 净变化 {delta(net)} 题，相对 A 净变化 {delta(overall)} 题。** A、B 均失败的 {len(pat['000'])+rescue} 题中，C 解决 {rescue} 题。A、B 均成功时，C 有 {lost} 题转为失败。本轮{outcome}事前推进门槛。")
    crossed=sum(lo<=0<=hi for lo,hi in (p[k]["game95_pp"] for k in ("C-B","C-A")))
    result.append(f"双败题获救数{'达到' if rescue>=2 else '未达到'}单项门槛。两个净胜指标中有 {sum(v>=4 for v in (net,overall))} 项达到门槛，有 {crossed} 个配对区间包含零。"+("在这批游戏中，尚未显示出超越额外推理及原 P1 的整体解题收益。" if net<=0 and overall<=0 else "结果仅支持本批游戏内的比较。"))
    result.append("## 同一游戏的三组配对")
    tbl=["| 比较 | 转胜 | 转败 | 均胜 | 均败 | 净胜数 | 成功率差（百分点） | 配对 95% 区间（百分点） | 双侧精确 McNemar p |","|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for k in ("B-A","C-B","C-A"):
        v=p[k];lo,hi=v["game95_pp"];tbl.append(f"| {k} | {v['more_successful_games']} | {v['less_successful_games']} | {v['both_win']} | {v['both_fail']} | {delta(v['net'])} | {pp(v['difference_pp'])} | [{pp(lo)}, {pp(hi)}] | {v['mcnemar_exact']:.4f} |")
    result.append("\n".join(tbl));result.append("转胜和转败以前一方法减后一方法的方向计。例如 C-B 的转胜表示 B 失败而 C 成功。每个真实游戏是一对；对完整的 32 对游戏使用同一组 10,000 次有放回重采样，种子为 42。推进门槛与统计显著性分别判断。")
    result.append("## 哪些游戏的能力发生变化")
    tbl=["| A | B | C | 游戏数 | 游戏编号 |","|---:|---:|---:|---:|---|"]
    for k in ("001","110","011","101","010","100","000","111"):
        tbl.append(f"| {k[0]} | {k[1]} | {k[2]} | {len(pat[k])} | {', '.join(pat[k]) or '无'} |")
    result.append("\n".join(tbl));result.append("1 表示正式环境确认成功，0 表示该组按原停止条件结束时没有成功。三项推进条件为 C 相对 A、B 分别至少净增 4 胜，并且至少解决 2 道 A、B 均失败的游戏。已按原协议结束本轮，未运行剩余 48 题及新的 128 题。")
    result.append("## 执行动作前发生了什么")
    v=m["review_usage"];fd=m["first_divergences"];q=fd["kinds"].get("different_dispatch",0);z=c["arms"]["C"];nz=c["arms"]["B"]
    result.append(f"B 共审核 {nz['steps']} 次实际决策，C 共审核 {z['steps']} 次。C 在每次派发前看到按当前决策检索的三条不同历史证据，共召回 {m['distinct_retrieved']} 条不同经验，报告引用过 {m['distinct_cited']} 条。C 在 {v.get('cites_and_keeps',0)} 步引用经验后保留了原实际动作，在 {v.get('cites_and_changes',0)} 步引用后改变了实际动作，另有 {v.get('changes_without_citation',0)} 步改变动作却没有有效引用。引用是模型自述。")
    result.append(f"{m['games_with_C_changed']} 题出现 C 对自身原提议的实际修改，其中 {m['games_with_C_changed_and_same_BC']} 题的 B、C 终局相同。按步骤计，修改有 {v.get('changed_on_C_win',0)} 次发生在 C 最终成功的游戏，{v.get('changed_on_C_loss',0)} 次发生在 C 最终失败的游戏。一个游戏可能含多次修改，这些数字不能解释为某一步挽救或导致的胜负。")
    result.append(f"B、C 有 {q} 题出现可以核对的首次不同实际动作。其中 {fd['same_proposed']} 题在该步的基础提议派发拼写相同，{fd['identical_non_evidence_inputs']} 题连同可见历史、思考、提议和静态材料在内的完整分析输入在去除经验后完全相同。首次分叉中 C 有 {fd['C_changed']} 次改变了自己的提议，有 {fd['C_cited']} 次引用经验。[首次分叉和经验原文](first_decision_evidence.jsonl)逐题列出已知条件、模型理由和真实反馈；[失败调查](EXPEL_6_FAILURE_INVESTIGATION.md)解释其中最能区分几种解释的实例。")
    result.append("## 证据从哪里来")
    result.append(f"学习只使用 U/V。ExpeL-2 的 {learn['source_feedback']['E2']:,} 个规范化使用条件有 {learn['discordant']['E2']} 个成败不同，ExpeL-4 的 {learn['source_feedback']['E4']} 个已验证第三步配对有 {learn['discordant']['E4']} 个成败不同。逐个比对相同游戏、原始重置、此前全部实际动作和环境回执，得到 {learn['distinct_contrasts']} 个不同对照，涉及 {learn['unique_games']} 个游戏。未通过核对的来源为 {len(learn['invalid'])} 个。按固定规则学习了全部 {learn['selected_E4']} 个不同 ExpeL-4 对照和另外 {learn['extra_E2_games']} 个游戏的 ExpeL-2 对照。83 次单次生成中有 {m['learning_status'].get('abstracted',0)} 条通过结构和引用核验。核验能证明绑定的动作、反馈和终局来自历史记录，无法证明抽象的条件及其因果解释正确。")
    result.append("从旧 N 组 128 个身份剔除 ExpeL-5 已用的 48 题，按种子 42 和真实游戏身份的哈希顺序取 32/80。A 独立复用并核验旧 B1。B、C 从同一初态分别单路径执行，模型、静态示例、17 条 P1、每步分析协议、原生解析、20 步上限和原生上下文均固定。程序写入下一步历史的是最终动作及实际反馈。第三次思考形成的原生 N/A 提议也只审核一次。两组均不能看到目标的归档轨迹或未来反馈，分析理由不会作为后续规则。")
    audit=get(OUT/"posthoc_audit.json");nphr=audit["distinct_experiences_with_explicit_phrases"];nfields=len(audit["fields_with_explicit_branch_phrases"])
    result.append(f"索引使用经验的问题、可见条件和按字面排序的两个历史操作。查询使用当前目标、最新可见反馈、已经产生的基础思考和原提议。冻结 MPNet 对全部内容分段编码，按距离选择三个不同 ID。程序没有拼接终局字段。事后词面核对在 {nphr} 条经验的 {nfields} 个索引字段条目中发现明确的成败分支字样。自由文本的条件是否真的事前可见，仍需回看原始轨迹。这些文字来自旧 U/V 的学习回复，测试时未改动条目。[逐项原文](posthoc_audit.json)和[固定索引](decision_index.json.gz)均已保留。")
    result.append("## 新增开销")
    rows=["| 本地 Qwen 用途 | 请求 | 完整或有 usage 的回复 | 输入 token | 输出 token | 请求耗时（秒） |","|---|---:|---:|---:|---:|---:|"]
    def row(label,x,sec):return f"| {label} | {x['requests']:,} | {x['responses']:,} | {x['input_tokens']:,} | {x['output_tokens']:,} | {sec:,.1f} |"
    rows.append(row("离线学习",c["learning"],c["learning_response_seconds"]))
    for k in ("B","C"):
        arm=c["arms"][k];rows.extend([row(k+" 基础提议与思考",arm["actor"],arm["as_sec"]),row(k+" 执行前分析",arm["review"],arm["rs_sec"])])
    tot=c["new_research_total"];rows.append(row("合计",tot,c["learning_response_seconds"]+sum(y["as_sec"]+y["rs_sec"] for y in c["arms"].values())))
    result.append("\n".join(rows));result.append("请求耗时来自本地服务调用，与整条路径耗时有重叠。输入和输出按服务端 usage 计。A 复用 32 条旧回执，没有产生新调用。额外单列的拒绝输入为 "+f"{tot['refused_input_tokens']:,} token。")
    tbl=["| 组别 | 新路径 | 正式环境动作 | 重置 | 恢复时重放动作 | 环境调用耗时（秒） | 路径累计耗时（秒） |","|---|---:|---:|---:|---:|---:|---:|"]
    for k in ("B","C"):
        e=c["arms"][k];ph=e["physical_events"];tbl.append(f"| {k} | {e['new_paths']} | {ph.get('actual_action',0)} | {ph.get('reset',0)} | {ph.get('restore_action',0)} | {e['environment_seconds']:,.1f} | {e['wall']:,.1f} |")
    result.append("\n".join(tbl));result.append(f"离线学习新增环境动作为 0。建库及索引编码 {c['index_encoding_seconds']:.2f} 秒，{c['index_segmented']} 条索引文本需要分段。C 查询首次编码累计 {z['query_encoding']:.2f} 秒，距离排序 {z['rank_sec']:.2f} 秒，完整检索 {z['retrieve_sec']:.2f} 秒，命中完全相同查询的缓存 {z['cache_hits']} 次。B、C 具有相同的单步分析机会；两条路径的步数及提示长度可不同，实际 token 和运行时间分别记账。")
    result.append("## 结论适用范围")
    result.append("这 32 题与学习经验的源游戏身份分离，却已用于此前研究，因此是同一冻结模型下的配对诊断。它没有估计新环境、其他模型或全新 128 题的正式表现，也不能换算为能否达到 100/128。对照两侧的首次不同操作与终局之间可能还有多项后续差异。对推断的事后分析没有回写经验库。")
    result.append("[逐题胜负](task_comparison.csv) · [全部决策](decision_review_trace.jsonl) · [成本明细](cost_summary.json) · [两次冻结提交](publication_stages.json) · [复现与核验](../run_commands.md)")
    return "\n\n".join(result)+"\n"
if __name__=="__main__":raw(OUT/"EXPEL_6_REPORT.md",render().encode())
