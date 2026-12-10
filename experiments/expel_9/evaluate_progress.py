"""Independent outcome join. The state model and pre-action model are already frozen here."""
from collections import Counter,defaultdict
from itertools import combinations
import numpy as np
from common9 import *
from metrics9 import ci,credit,difference,group,ranks

METHODS=("E","J","P");GAINS=(("P","E"),("P","J"))
def state_evaluation(ns,ds,graph,s):
    finite=[r for r in ns if r["distance"] is not None];by=defaultdict(list);comparisons=[];pairs_tied=Counter()
    mae={}
    for name,rows in (("all",finite),("nonterminal",[r for r in finite if not r["environment_terminal"]]),
            ("terminal",[r for r in finite if r["environment_terminal"]])):
        m={}
        for k in ("D_hat","depth_reference"):
            m[k]=group(rows,lambda r:abs(ds[r["state_id"]][k]-r["distance"]))
        mae[name]=dict(states=len(rows),games=len(m["D_hat"]),methods={k:ci(v) for k,v in m.items()},
            improvement_vs_depth=difference(m["depth_reference"],m["D_hat"]))
    for r in finite:by[r["game_id"],r["depth"]].append(r)
    for (g,dep),rows in sorted(by.items()):
        for a,b in combinations(sorted(rows,key=lambda r:r["state_id"]),2):
            aid,bid=a["state_id"],b["state_id"]; actual=b["distance"]-a["distance"]
            nt=not(a["environment_terminal"] or b["environment_terminal"]);sib=graph[aid]["parent_state_id"]==graph[bid]["parent_state_id"]
            if not actual:
                pairs_tied["same_depth_all"]+=1;pairs_tied["same_depth_nonterminal"]+=int(nt)
                pairs_tied["siblings_all"]+=int(sib);pairs_tied["siblings_nonterminal"]+=int(nt and sib);continue
            approx=ds[bid]["D_hat"]-ds[aid]["D_hat"]
            assert ds[aid]["depth_reference"]==ds[bid]["depth_reference"]
            comparisons.append(dict(split=s,game_id=g,t=a["t"],depth=dep,A_state=aid,B_state=bid,A_D=a["distance"],B_D=b["distance"],
                A_hat=ds[aid]["D_hat"],B_hat=ds[bid]["D_hat"],nonterminal=nt,siblings=sib,D_hat_credit=credit(actual*approx),depth_credit=.5))
    ranking={}
    for name,rs in (("same_depth_all",comparisons),("same_depth_nonterminal",[r for r in comparisons if r["nonterminal"]]),
            ("siblings_all",[r for r in comparisons if r["siblings"]]),
            ("siblings_nonterminal",[r for r in comparisons if r["siblings"] and r["nonterminal"]])):
        ranking[name]=dict(**ranks(rs,("depth","D_hat"),(("D_hat","depth"),)),equal_distance_pairs=pairs_tied[name],
            distinct_states=len({r[k] for r in rs for k in ("A_state","B_state")}))
    return dict(forecast_states=len(ns),unknown=len(ns)-len(finite),mae=mae,ranking=ranking),comparisons

def progress_evaluation(ps,forecast):
    out=[]
    for r in ps:
        gap=r["relative_progress_A_B"];a,b=r["A"],r["B"];sa,sb=forecast[a["input_id"]],forecast[b["input_id"]]
        item=dict(split=r["split"],pair_id=r["pair_id"],parent=r["parent"],t=r["t"],game_id=r["game_id"],
            depth=r["depth"],feedback_stratum=r["feedback_stratum"],A_child=a["child"],B_child=b["child"],A_input=a["input_id"],B_input=b["input_id"],
            A_action=a["action"],B_action=b["action"],A_D=a["D"],B_D=b["D"],A_witnesses=len(a["success_witnesses"]),
            B_witnesses=len(b["success_witnesses"]),actual_gap=gap,predicted_gap=sa["P"]-sb["P"])
        for m in METHODS:
            item["A_"+m]=sa[m];item["B_"+m]=sb[m]
            item[m+"_credit"]=credit(gap*(sa[m]-sb[m])) if gap else None
        out.append(item)
    finite=[r for r in out if r["actual_gap"] is not None];dif=[r for r in finite if r["actual_gap"]]
    ranking={}
    for k,x in (("all",dif),*[(k,[r for r in dif if r["feedback_stratum"]==k]) for k in ("both_other","both_no_effect","different")]):
        ranking[k]=dict(**ranks(x,METHODS,GAINS),parents=len({r["parent"] for r in x}))
    errs={}
    for k,rr in (("all_both_witnessed_including_ties",finite),("unequal",dif)):
        errs[k]=dict(pairs=len(rr),mae=ci(group(rr,lambda r:abs(r["predicted_gap"]-r["actual_gap"]))),
            mean_signed_error=ci(group(rr,lambda r:r["predicted_gap"]-r["actual_gap"])),
            zero_gap_reference_mae=ci(group(rr,lambda r:abs(r["actual_gap"]))))
    return dict(all_executed_pairs=len(out),unknown=len(out)-len(finite),finite=len(finite),equal=len(finite)-len(dif),ranking=ranking,gap_error=errs),out

def terminal_association(forecasts,edges):
    rows=[];results={};idx={r["transition_id"]:r["input_id"] for r in edges}
    for r in csvrows(E8/"candidate_value_comparison.csv"):
        sign=int(r["truth_order_A_minus_B"])
        if not sign:continue
        g=r["game_id"];s=r["split"];p=forecasts[s]; a,b=r["A_input_id"],r["B_input_id"]
        row=dict(kind="E8_unequal_fraction",id=r["pair_id"],t=r["t"],split=s,game_id=g,a=a,b=b,truth_sign=sign)
        for m in METHODS:
            row[m+"_credit"]=credit((p[a][m]-p[b][m])*sign)
            if m!="P":assert row[m+"_credit"]==float(r[m+"_credit"])
        rows.append(row)
    for s in SPLITS:results[s]=ranks([r for r in rows if r["split"]==s],METHODS,GAINS)
    old=[]
    for r in lines(E8/"terminal_contrast_results.jsonl.gz"):
        s=r["split"];p=forecasts[s];a,b=idx[r["success_transition"]],idx[r["failure_transition"]]
        row=dict(kind="old_chosen_terminal",id=r["contrast_id"],t=r["t"],game_id=r["game_id"],split=s,a=a,b=b,truth_sign=1)
        for m in METHODS:
            row[m+"_credit"]=credit(p[a][m]-p[b][m])
            if m!="P":assert row[m+"_credit"]==r[m+"_credit"]
        old.append(row)
    assert len(old)==424 and sum(r["E_credit"] for r in old)==224 and sum(r["J_credit"] for r in old)==247
    return dict(unequal_fraction=results,old_424=ranks(old,METHODS,GAINS)),rows+old

def difficult(data):
    old={}
    for r in lines(ROOT/"experiments/expel_2/outputs/experience_target_catalog.jsonl"):
        old[r["target_task_id"]]=(r["target_game_id"],bool(r["arms"]["E2-P1"]["success"]))
    for r in csvrows(ROOT/"experiments/expel_4/outputs/task_comparison.csv"):
        win=r["static_win"].lower();assert win in ("true","1","false","0")
        v=(r["game_id"],win in ("true","1"));assert old.setdefault(r["t"],v)==v
    assert set(old)==set(data["by_game"])
    out={}
    for c in "UVN":
        out[c]={}
        for flag in (False,True):
            gs=[v for t,v in data["by_game"].items() if t[0]==c and old[t][1]==flag]
            out[c]["static_success" if flag else "static_failure"]=dict(games=len(gs),with_any_success=sum(v["games_with_finite"] for v in gs),
                states=sum(v["states"] for v in gs),finite_states=sum(v["states_finite"] for v in gs),unknown_states=sum(v["states_unknown"] for v in gs),
                unequal_pairs=sum(v["unequal"] for v in gs),games_unequal=sum(v["games_unequal"] for v in gs),
                games_both_other_unequal=sum(v["strata"]["both_other"]["unequal_games"] for v in gs))
    return out

def evaluate():
    freeze=get(OUT/"prediction_freeze.json");check(OUT,freeze["predictions"])
    alg=get(OUT/"algorithm_freeze.json");check(OUT,alg["labels"]);cp=get(OUT/"checkpoint_manifest.json")
    for name in ("joint_predictions.jsonl.gz","terminal_contrast_results.jsonl.gz","candidate_value_comparison.csv"):
        assert fh(E8/name)==cp["E8"][name]
    check(ROOT,cp["other"])
    graph=unique_dict(lines(OUT/"progress_graph.jsonl.gz"),"state_id");ns=lines(OUT/"state_distance_labels.jsonl.gz")
    es=lines(OUT/"transition_progress_labels.jsonl.gz");ps=lines(OUT/"progress_candidate_pairs.jsonl.gz")
    jf=lines(E8/"joint_predictions.jsonl.gz");dr=lines(OUT/"state_distance_predictions.jsonl.gz");ar=lines(OUT/"action_progress_predictions.jsonl.gz")
    plans=get(OUT/"progress_split_manifest.json")["plans"]; forecasts={};state_predictions={};result={};pairs=[];state_pairs=[]
    for s in SPLITS:
        test=set(plans[s]["test_games"]);sr=[r for r in ns if r["game_id"] in test];pr=[r for r in ps if r["game_id"] in test]
        fp="predictions/"+s+"/forecasts.jsonl.gz";assert fh(E7/fp)==cp["E7"][fp]
        baseline={r["input_id"]:1-r["p_no_effect"] for r in lines(E7/fp) if r["mode"]=="M2"}
        a=unique_dict([r for r in ar if r["split"]==s],"input_id");jd=unique_dict([r for r in jf if r["split"]==s],"input_id")
        assert set(a)==set(baseline)==set(jd) and all(e==jd[k]["E"] for k,e in baseline.items())
        forecasts[s]={k:dict(E=baseline[k],J=jd[k]["J"],P=v["P"]) for k,v in a.items()}
        d=unique_dict([r for r in dr if r["split"]==s],"state_id");assert set(d)=={r["state_id"] for r in sr}
        state_predictions.update(d);sm,ss=state_evaluation(sr,d,graph,s);pm,pp=progress_evaluation(pr,forecasts[s])
        result[s]=dict(state=sm,progress=pm);pairs+=pp;state_pairs+=ss
    association,terms=terminal_association(forecasts,es)
    audit=get(OUT/"progress_dataset_summary.json");from analyze_results import gates,failures
    metrics=dict(directions=result,terminal_association=association,difficulty=difficult(audit),gates=gates(result,audit))
    put(OUT/"metrics_summary.json",metrics);csvout(OUT/"candidate_progress_comparison.csv",pairs)
    gzrows(OUT/"state_depth_comparisons.jsonl.gz",state_pairs);gzrows(OUT/"terminal_association.jsonl.gz",terms)
    put(OUT/"failure_evidence.json",failures(graph,ns,es,ps,pairs,state_pairs,state_predictions))
    return metrics
if __name__=="__main__":evaluate()
