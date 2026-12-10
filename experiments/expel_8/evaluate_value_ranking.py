"""Independent scorer. All forecasts are sealed before this module joins them to outcomes."""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import combinations
import numpy as np
from common8 import *

def sign(x): return int(x>0)-int(x<0)
def credit(x): return (sign(x)+1)/2

@lru_cache(maxsize=128)
def draws(n):
    return np.random.default_rng(42).integers(n,size=(10000,n))

def estimate(by):
    a=np.array([by[g] for g in sorted(by)],dtype=float)
    if not len(a): return dict(games=0,mean=None,ci95=[None,None])
    return dict(games=len(a),mean=float(a.mean()),ci95=np.quantile(a[draws(len(a))].mean(axis=1),[.025,.975]).tolist())

def paired(a,b):
    assert set(a)==set(b)
    return estimate({g:a[g]-b[g] for g in a})

def scores(rows, game_rows=None, split=None, stratum=None):
    methods={}; by={}
    for m in METHODS:
        groups=defaultdict(list)
        for r in rows: groups[r["game_id"]].append(r[m+"_credit"])
        a={g:sum(v)/len(v) for g,v in groups.items()}; by[m]=a
        w=sum(r[m+"_credit"]==1 for r in rows); t=sum(r[m+"_credit"]==.5 for r in rows)
        methods[m]=dict(correct=w,ties=t,wrong=len(rows)-w-t,pair_agreement=(w+.5*t)/len(rows) if rows else None,
                        game_equal=estimate(a))
        if game_rows is not None:
            for g,v in sorted(groups.items()): game_rows.append(dict(split=split,stratum=stratum,method=m,game_id=g,
                pairs=len(v),correct=v.count(1.),ties=v.count(.5),agreement=a[g]))
    return dict(pairs=len(rows),states=len({r["decision_state_id"] for r in rows}),games=len({r["game_id"] for r in rows}),
                methods=methods,deltas={a+"-"+b:paired(by[a],by[b]) for a,b in (("V","E"),("J","E"),("J","V"))})

def candidates(s,rows,pred,geometry,expected):
    states=defaultdict(list); pairs=[]
    for r in rows: states[r["decision_state_id"]].append(r)
    for ds,group in sorted(states.items()):
        for a,b in combinations(sorted(group,key=lambda r:r["transition_id"]),2):
            assert all(a[k]==b[k] for k in ("game_id","reset_sha256","visible_state","verified_prefix_sha256","decision_step"))
            assert a["actual_dispatched_action"]!=b["actual_dispatched_action"]
            g=a["game_id"]; pid=tag([g,a["visible_state_id"],a["verified_prefix_sha256"],a["transition_id"],b["transition_id"]])
            na=a["observed_success_count"]+a["observed_failure_count"]; nb=b["observed_success_count"]+b["observed_failure_count"]
            truth=sign(a["observed_success_count"]*nb-b["observed_success_count"]*na)
            row=dict(split=s,pair_id=pid,game_id=g,t=a["t"],decision_state_id=ds,step=a["decision_step"],truth_order_A_minus_B=truth,
                distance_M2=geometry[tuple(sorted([a["input_id"],b["input_id"]]))])
            for k,z in (("A",a),("B",b)):
                q=pred[z["input_id"]]
                for key,val in dict(condition=z["condition_id"],input_id=z["input_id"],transition=z["transition_id"],
                    command=z["actual_dispatched_action"],no_effect=z["observed_immediate_effect"]["explicit_no_effect"],
                    successors=len(z["distinct_continuations"]),won=z["observed_success_count"],lost=z["observed_failure_count"],
                    fraction=z["observed_success_fraction"],E=q["E"],V=q["V"],J=q["J"],v_no=q["V_no_effect"],v_other=q["V_other"],
                    min_command_games=min(x["exact_command_training_games"] for x in q["support"].values()),
                    any_low_similarity=any(x["below_training_cross_game_p05"] for x in q["support"].values())).items():
                    row[k+"_"+key]=val
            row["effect_stratum"]="different" if row["A_no_effect"]!=row["B_no_effect"] else "both_no_effect" if row["A_no_effect"] else "both_other"
            row["mixed"]=any(0<r["observed_success_fraction"]<1 for r in (a,b))
            row["singleton"]=min(na,nb)==1
            for m in METHODS:
                row[m+"_credit"]=credit((row["A_"+m]-row["B_"+m])*truth) if truth else None
            pairs.append(row)
    assert len(pairs)==len(expected) and {r["pair_id"] for r in pairs}==expected
    return pairs

def strata(pairs):
    d=[r for r in pairs if r["truth_order_A_minus_B"]]
    return {"all_unequal":d,"different_immediate":[r for r in d if r["effect_stratum"]=="different"],
            "same_immediate":[r for r in d if r["effect_stratum"]!="different"],
            "both_other":[r for r in d if r["effect_stratum"]=="both_other"],
            "both_no_effect":[r for r in d if r["effect_stratum"]=="both_no_effect"],
            "pure_opposed":[r for r in d if not r["mixed"]],"at_least_one_mixed":[r for r in d if r["mixed"]],
            "at_least_one_singleton":[r for r in d if r["singleton"]],"both_repeated":[r for r in d if not r["singleton"]],
            "both_singleton":[r for r in d if r["A_successors"]==r["B_successors"]==1]}

def probability(s,rows,pred,baseline):
    gs=defaultdict(Counter)
    for r in rows: gs[r["game_id"]][r["decision_state_id"]]+=1
    losses=defaultdict(lambda:defaultdict(lambda:np.zeros(2)))
    bins={m:[[] for _ in range(10)] for m in ("V","J")}; noise=defaultdict(float)
    for r in rows:
        g=r["game_id"]; state=r["decision_state_id"]; w=1/(len(gs[g])*gs[g][state])
        q=r["observed_success_fraction"]; v=pred[r["input_id"]]; h=q*(1-q)
        noise[g]+=w*h
        for m,p in (("train_frequency",baseline),("V",v["V"]),("J",v["J"])):
            # Expected binary Brier across distinct suffix outcomes, and error to their mean.
            losses[m][g]+=w*np.array([q*(1-p)**2+(1-q)*p*p,(p-q)**2])
            if m in bins: bins[m][min(9,int(p*10))].append((g,w,p,q))
    metrics={}; deltas={}; cal=[]
    for m in losses:
        metrics[m]={}
        for j,k in enumerate(("brier","fraction_mse")):
            v={g:l[j] for g,l in losses[m].items()}; metrics[m][k]=estimate(v)
            if m!="train_frequency":
                deltas.setdefault(m,{})[k]=paired({g:l[j] for g,l in losses["train_frequency"].items()},v)
        for g,(b,mse) in losses[m].items(): assert np.isclose(b-mse,noise[g],atol=2e-14)
    for m,ls in bins.items():
        for i,group in enumerate(ls):
            h=sum(w for _,w,_,_ in group)
            cal.append(dict(split=s,method=m,low=i/10,high=(i+1)/10,conditions=len(group),
                games=len({g for g,_,_,_ in group}),weight_share=h/len(gs),
                mean_prediction=sum(w*p for _,w,p,_ in group)/h if h else None,
                observed_success_fraction=sum(w*q for _,w,_,q in group)/h if h else None))
    return dict(conditions=len(rows),states=sum(map(len,gs.values())),games=len(gs),train_frequency=baseline,methods=metrics,
                reduction_vs_train_frequency=deltas,mean_within_condition_variance=estimate(noise)),cal

def distribution(v):
    return dict(zip(("min","p05","median","p95","max"),np.quantile(v,[0,.05,.5,.95,1]).tolist()))

def support(pred,training):
    ans={}
    for head in HEADS[1:]:
        vals=[q["support"][head] for q in pred.values()];stat=training["heads"][head]
        v=[q[head] for q in pred.values()]
        ans[head]=dict(train_conditions=stat["conditions"],train_games=stat["games"],train_states=stat["states"],
            train_successful_tails=stat["successful_tails"],train_failed_tails=stat["failed_tails"],
            forecast_count=len(v),forecast_probability=distribution(v),
            zero_exact_command_conditions=sum(q["exact_command_training_conditions"]==0 for q in vals),
            at_most_one_exact_command_game=sum(q["exact_command_training_games"]<=1 for q in vals),
            below_own_cross_game_train_p05=sum(q["below_training_cross_game_p05"] for q in vals),
            max_landmark_kernel=distribution([q["max_landmark_kernel"] for q in vals]))
    return ans

def old_contrasts(by_split,paired_rows):
    old=lines(OLDOUT/"terminal_contrast_results.jsonl.gz")
    index={}
    for r in paired_rows:
        k=(r["split"],r["game_id"],frozenset((r["A_transition"],r["B_transition"])))
        assert k not in index; index[k]=r
    out=[]
    for c in old:
        s="V_U" if c["t"][0]=="U" else "U_V"; a,b=c["success_transition"],c["failure_transition"]
        r=index[s,c["game_id"],frozenset((a,b))]
        win,fail=("A","B") if a==r["A_transition"] else ("B","A")
        assert r[win+"_won"]>=1 and r[fail+"_lost"]>=1
        new=dict(contrast_id=c["contrast_id"],split=s,t=c["t"],game_id=c["game_id"],decision_state_id=r["decision_state_id"],
            step=c["step"],pair_id=r["pair_id"],success_transition=a,failure_transition=b,immediate_cell=c["cell"],
            fraction_on_success_branch=r[win+"_fraction"],fraction_on_failure_branch=r[fail+"_fraction"])
        for m in METHODS:
            pa,pb=r[win+"_"+m],r[fail+"_"+m]
            new[m+"_credit"]=credit(pa-pb);new[m+"_scores_success_failure"]=[pa,pb]
        m=c["models"]["M2"]
        assert new["E_credit"]==m["lower_predicted_risk_selects_terminal_success"]
        assert new["E_scores_success_failure"]==[1-m["p_success_branch"],1-m["p_failure_branch"]]
        out.append(new)
    assert len(out)==424 and sum(r["E_credit"] for r in out)==224
    return out

def run(write=True):
    seal=get(OUT/"prediction_freeze.json"); assert seal["models"]==fh(OUT/"value_model_manifest.json")
    validate(OUT,seal["forecasts"])
    freeze=get(OUT/"training_freeze.json"); assert fh(OUT/"value_dataset.jsonl.gz")==freeze["dataset"]
    check=get(OUT/"checkpoint_manifest.json")["referenced_files"]
    validate(OLDOUT,{k:check[k] for k in ("terminal_contrast_results.jsonl.gz","candidate_effect_pairs.jsonl.gz")})
    rows=lines(OUT/"value_dataset.jsonl.gz"); split=get(OUT/"value_split_manifest.json")["plans"]
    V=lines(OUT/"value_predictions.jsonl.gz");J=lines(OUT/"joint_predictions.jsonl.gz")
    pred={s:{} for s in SPLITS}
    for v,j in zip(V,J,strict=True):
        assert all(v[k]==j[k] for k in ("input_id","split","feature_signature","model_sha256"))
        assert j["input_id"] not in pred[j["split"]]
        pred[j["split"]][j["input_id"]]={**j,"V":v["V"]}
    expected=defaultdict(set)
    for p in lines(OLDOUT/"candidate_effect_pairs.jsonl.gz"): expected[p["split"]].add(p["pair_id"])
    compare=[]; cal=[]; game_rows=[]; summary={"directions":{}}
    for s in SPLITS:
        plan=split[s];keep=set(plan["test_games"]);data=[r for r in rows if r["game_id"] in keep]
        assert set(pred[s])=={r["input_id"] for r in data} and len(data)==plan["test_conditions"]
        geom=OUT/"predictions"/s/"geometry.jsonl.gz";assert fh(geom)==seal["splits"][s]["geometry.jsonl.gz"]
        geo={(d["input_a"],d["input_b"]):d["distance_M2"] for d in lines(geom)}
        ps=candidates(s,data,pred[s],geo,expected[s]); compare+=ps
        fit=get(OUT/"models"/s/"fit.json")
        probs,bins=probability(s,data,pred[s],fit["heads"]["V"]["train_frequency"]); cal+=bins
        summary["directions"][s]=dict(all_pairs=len(ps),all_candidate_states=len({x["decision_state_id"] for x in ps}),
            all_candidate_games=len({x["game_id"] for x in ps}),equal_fraction_pairs=sum(not x["truth_order_A_minus_B"] for x in ps),
            ranking={k:scores(z,game_rows,s,k) for k,z in strata(ps).items()},
            probability=probs,conditional_support=support(pred[s],fit))
    old=old_contrasts(pred,compare); summary["old_contrasts"]=scores(old)
    from analyze_results import gates, investigations
    summary["gates"]=gates(summary); audit=investigations(compare,rows)
    if write:
        put(OUT/"metrics_summary.json",summary);csvout(OUT/"candidate_value_comparison.csv",compare)
        csvout(OUT/"candidate_game_metrics.csv",game_rows);csvout(OUT/"calibration.csv",cal)
        gzrows(OUT/"terminal_contrast_results.jsonl.gz",old);put(OUT/"failure_evidence.json",audit)
    return summary

if __name__=="__main__": run()
