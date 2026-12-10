"""Readable tables generated directly from sealed scientific artifacts."""
from common9 import *

def agreement(q):
    if q["mean"] is None:return "—"
    return f'{q["mean"]*100:.2f}%（{q["ci95"][0]*100:.2f}–{q["ci95"][1]*100:.2f}）'
def gap(q):
    if q["mean"] is None:return "—"
    return f'{q["mean"]*100:+.2f}（{q["ci95"][0]*100:+.2f} 至 {q["ci95"][1]*100:+.2f}）'
def steps(q):
    if q["mean"] is None:return "—"
    return f'{q["mean"]:.3f}（{q["ci95"][0]:.3f} 至 {q["ci95"][1]:.3f}）'
def table(out,headers,rows):
    out.append("| "+" | ".join(headers)+" |");out.append("|"+"|".join(["---"]*len(headers))+"|")
    out.extend("| "+" | ".join(map(str,r))+" |" for r in rows);out.append("")
def make():
    m=get(OUT/"metrics_summary.json");d=get(OUT/"progress_dataset_summary.json");st=get(OUT/"progress_label_stability.json")
    out=["# ExpeL-9　分组统计明细","","括号给出 10,000 次游戏级重采样的 95% 区间。排序结果按游戏等权，差值按同一游戏配对，单位为百分点。","",
        "## 标签覆盖",""]
    table(out,["集合","游戏","有限 / 全部状态","正 / 零 / 负边","无标签边","候选总对","双方有见证","距离不同 / 游戏","均其他反馈且距离不同 / 游戏"],
        [(c,x["games"],f'{x["states_finite"]} / {x["states"]}',f'{x["positive"]} / {x["zero"]} / {x["negative"]}',x["actions_unknown"],x["candidate_pairs"],
          x["both_witnessed"],f'{x["unequal"]} / {x["games_unequal"]}',f'{x["strata"]["both_other"]["unequal"]} / {x["strata"]["both_other"]["unequal_games"]}')
         for c,x in [(c,d["cohorts"][c]) for c in "UVN"]+[("全库",d["all"])]])
    out+=["## 标签稳定性","","以下分母均为原先有严格距离差的候选对。分别删除两侧各一条最短见证，若单侧删空便记为未知。哈希拆分始终按完整路径身份进行。",""]
    table(out,["集合","原先不等","两侧都有多条","两侧各删一条后同向 / 并列 / 反转 / 未知","哈希分半后严格同向 / 一半并列 / 反转 / 未知","两侧长度范围严格分离"],
        [(c,z["pairs"],z["both_repeated"]," / ".join(str(z["removal"]["remove_both"].get(k,0)) for k in ("same","became_tie","reversed","unknown")),
          " / ".join(str(z["split_halves"].get(k,0)) for k in ("strict_agreement","one_tie","reversed","unknown")),z["strictly_disjoint_ranges"])
         for c,p in [(k,st["cohorts"][k]) for k in "UVN"]+[("全库",st["all"])] for z in [p["original_unequal"]]])
    for s in SPLITS:
        z=m["directions"][s];out+=["## "+s,"","### 状态距离估计","","误差单位为剩余环境动作数。",""]
        table(out,["状态","条数 / 游戏","按步数 MAE","D̂ MAE","MAE 降低"],[
            (k,f'{y["states"]} / {y["games"]}',steps(y["methods"]["depth_reference"]),steps(y["methods"]["D_hat"]),steps(y["improvement_vs_depth"]))
            for k,y in z["state"]["mae"].items()])
        table(out,["同深度范围","不等对 / 游戏","同距对","D̂ 排对 / 并列","D̂ 游戏等权","仅步数"],[
            (k,f'{y["pairs"]} / {y["games"]}',y["equal_distance_pairs"],f'{y["methods"]["D_hat"]["correct"]} / {y["methods"]["D_hat"]["ties"]}',
            agreement(y["methods"]["D_hat"]["game_equal"]),agreement(y["methods"]["depth"]["game_equal"])) for k,y in z["state"]["ranking"].items()])
        out+=["### 动作执行前的进展排序",""]
        table(out,["范围","对 / 父状态 / 游戏","E","J","P","E / J / P 排对数","P−E","P−J"],[
            (k,f'{y["pairs"]} / {y["parents"]} / {y["games"]}',*[agreement(y["methods"][v]["game_equal"]) for v in ("E","J","P")],
             " / ".join(str(y["methods"][v]["correct"]) for v in ("E","J","P")),gap(y["differences"]["P-E"]),gap(y["differences"]["P-J"]))
            for k,y in z["progress"]["ranking"].items()])
        table(out,["距离差样本","对数","P 距离差 MAE","平均有符号误差","恒报零差的 MAE"],[
            (k,y["pairs"],steps(y["mae"]),steps(y["mean_signed_error"]),steps(y["zero_gap_reference_mae"])) for k,y in z["progress"]["gap_error"].items()])
    out+=["## 冻结静态对照的任务难度分层","","静态成败仅在评价阶段接入。表中“有见证”包括任何已归档策略的成功。",""]
    table(out,["集合 / 静态结果","游戏 / 有成功见证","有限 / 全部状态","距离不同对 / 游戏","均其他反馈且不同的游戏"],[
        (c+" / "+("成功" if k=="static_success" else "失败"),f'{q["games"]} / {q["with_any_success"]}',f'{q["finite_states"]} / {q["states"]}',
         f'{q["unequal_pairs"]} / {q["games_unequal"]}',q["games_both_other_unequal"]) for c in "UVN" for k,q in m["difficulty"][c].items()])
    out+=["## 终局关联","","这张表的标签和进展表不同。原 424 对仅评价已选出的实际成功分支。",""]
    t=m["terminal_association"];table(out,["集合","对 / 游戏","E","J","P","排对数 E / J / P","P−E","P−J"],[
        (k,f'{q["pairs"]} / {q["games"]}',*[agreement(q["methods"][v]["game_equal"]) for v in ("E","J","P")],
         " / ".join(str(q["methods"][v]["correct"]) for v in ("E","J","P")),gap(q["differences"]["P-E"]),gap(q["differences"]["P-J"]))
        for k,q in [(s,t["unequal_fraction"][s]) for s in SPLITS]+[("旧 424",t["old_424"])]])
    raw(OUT/"STATISTICAL_TABLES.zh.md",("\n".join(out).rstrip()+"\n").encode())
if __name__=="__main__":make()
