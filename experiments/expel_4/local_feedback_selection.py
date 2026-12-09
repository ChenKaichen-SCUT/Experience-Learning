"""Phase B split-isolated predictions on the complete E2 matrix, followed by separate scoring."""
from collections import defaultdict
from statistics import mean
import random
from shared4 import OUT,THREE,csvout,fh,fix,get,gz,jl,put,seed,ungz
from matching4 import START_METHODS,dispatch,query
from measure4 import signal,val
from abstention_audit import fixed_rate


def predict():
    v=get(THREE/"visible_tasks.json");ctx={t:{"I":q["visible_sha256"]} for t,q in v.items()}
    train=[dict(id=f["feedback_id"],t=f["target"],h=f["content_id"],slot=f["slot"],comp=f["companion_sha256"],label=f["outcome_pair"]) for f in jl(THREE/"experience_feedback.jsonl")]
    ds={"I":ungz(THREE/"context_distances.json.gz")}
    names={}
    for name,j in get(THREE/"split_manifest.json")["jobs"].items():
        qs=[query(t,s,v[t],ctx[t]) for t in j["test_games"] for s in (1,2)]
        data=dispatch(train,j["train_games"],qs,ctx,ds,START_METHODS)
        p=OUT/"local_predictions"/(name+".json.gz");gz(p,data);names[name]=fh(p)
    fix(OUT/"local_prediction_freeze.json",names)


def score():
    fs={(f["target"],f["slot"],f["content_id"]):f for f in jl(THREE/"experience_feedback.jsonl")}
    from shared4 import TWO
    base={g["target_task_id"]:int(g["arms"]["E2-P1"]["success"]) for g in jl(TWO/"experience_target_catalog.jsonl")}
    buckets=defaultdict(list); rows=[]
    for name,h in get(OUT/"local_prediction_freeze.json").items():
        path=OUT/"local_predictions"/(name+".json.gz");assert fh(path)==h
        for q in ungz(path)["predictions"]:
            for view in ([name,"cross262"] if name in ("A","B") else ["CV_"+name[0],"cv262"]):
                buckets[view,q["slot"]].append(q)
    res={}
    for (view,slot),qs in buckets.items():
        out={}
        for m,*_ in START_METHODS:
            groups=[];cells=[]
            for q in qs:
                t=q["t"];z=q["methods"][m];b=base[t]
                for s in z["scores"]:cells.append((t,s,fs[t,slot,s["h"]]["outcome_pair"]))
                item=dict(t=t,b=b)
                for k in ("F","R"):
                    h,why=z[k];item[k]=int(fs[t,slot,h]["intervention_success"]) if h else b
                    item[k+"h"]=h;item[k+"r"]=why
                groups.append(item)
            arms={}
            for k in ("F","R"):
                gains=sum(r[k]>r["b"] for r in groups);loss=sum(r[k]<r["b"] for r in groups)
                arms[k]=dict(n=len(qs),wins=sum(r[k] for r in groups),static_wins=sum(r["b"] for r in groups),gain=gains,loss=loss,
                    used=sum(r[k+"h"] is not None for r in groups),refused=sum(r[k+"r"] in ("nonpositive","unknown") for r in groups))
            live=sorted([r for r in groups if r["Fh"]],key=lambda r:r["t"])
            good=sum(r["F"]>r["b"] for r in live);bad=sum(r["F"]<r["b"] for r in live);k=arms["R"]["refused"]
            chosen=set(random.Random(seed(42,"local-mask",view,slot)).sample([r["t"] for r in live],k))
            rand=fixed_rate(good,bad,len(live)-good-bad,k,arms["R"]["wins"]-arms["F"]["wins"])
            rand.update(expected_wins=arms["F"]["wins"]+rand["random_withholding_expected_extra_wins"],
                seeded_wins=sum(r["b"] if r["t"] in chosen else r["F"] for r in groups),seeded_refused=sorted(chosen))
            out[m]=dict(arms=arms,matched=rand,diagnostics=signal(cells))
            if view in ("A","B","CV_U","CV_V"):
                rows.extend(dict(study=view,slot=slot,method=m,target=r["t"],static=r["b"],forced_content=r["Fh"] or "",forced=r["F"],
                    optional_content=r["Rh"] or "",optional=r["R"],optional_reason=r["Rr"],matched_random=r["b"] if r["t"] in chosen else r["F"]) for r in groups)
        res.setdefault(view,{})[slot]=out
    csvout(OUT/"local_matching_results.csv",rows);put(OUT/"local_matching_analysis.json",res)
    print("Completed five local/global/kernel policies, fixed positions and all frozen validation splits.",flush=True)


if __name__=="__main__":
    predict()
    score()
