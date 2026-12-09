"""Replay the frozen partial-feedback choices and charge only distinct original executions."""
from collections import defaultdict
from statistics import mean, stdev

from evaluate_offline import COST, bundles
from io3 import OUT, csvout, ungz
from signals3 import avg, quality


def efficiency(truth):
    sims=ungz(OUT/"training_samples.json.gz")["scenarios"]
    cache={}
    for key,plan,bundle in bundles():
        if plan["split"] not in ("A","B"):
            continue
        ts=plan["train_games"]
        receipts={truth.base[t] for t in ts}
        ints={truth.fid[i]["intervention"]["execution_id"] for i in plan["feedback_ids"]}
        assert len(receipts)==len(ts) and len(ints)==len(plan["feedback_ids"]) and not receipts&ints
        cost=dict(train_games=len(ts),eligible_train_games=sum(bool(truth.v[t]["candidates"]) for t in ts),
                  distinct_train_visible_texts=len({truth.v[t]["visible_sha256"] for t in ts}),
                  static_attempts=len(receipts),history_attempts=len(ints),distinct_attempts=len(receipts|ints),
                  **{k:sum(truth.ep[i][k] for i in sorted(receipts|ints)) for k in COST})
        sums=[]
        for slot in ("1","2"):
            ps=[p for p in bundle["predictions"] if p["mode"]==slot]
            for scope in ("all","eligible"):
                pp=[p for p in ps if scope=="all" or p["scores"]]
                for a,field in (("G3","g"),("G4","k")):
                    ranks=[]
                    support=[]
                    for p in pp:
                        scored=[]
                        for z in p["scores"]:
                            support.append(z["n"])
                            if z[field] is not None:
                                scored.append((z[field],truth.fi[p["t"],z["h"],z["s"]]["delta"]))
                        ranks.append(quality(scored))
                    for suffix in ("F","R"):
                        arm=a+suffix
                        outcomes=[]
                        for p in pp:
                            h,s,why=p["actions"][arm]
                            t=p["t"]
                            y=int(truth.actual(t,h,s)["success"])
                            b=int(truth.actual(t,None,None)["success"])
                            outcomes.append((y,y-b,int(h is not None),int(why in ("nonpositive","unsupported")),int(why=="unknown_g1")))
                        sums.append(dict(slot=slot,scope=scope,policy=arm,test_games=len(pp),wins=sum(y[0] for y in outcomes),success_rate=mean(y[0] for y in outcomes),
                            gains=sum(y[1]==1 for y in outcomes),losses=sum(y[1]==-1 for y in outcomes),net_vs_static=sum(y[1] for y in outcomes),
                            uses=sum(y[2] for y in outcomes),refused=sum(y[3] for y in outcomes),unknown_g1=sum(y[4] for y in outcomes),
                            candidate_missing_rate=mean(n==0 for n in support),mean_support_rows=mean(support),
                            macro_concordance=avg([x[0] for x in ranks if x[0] is not None]),orderable_games=sum(x[0] is not None for x in ranks),
                            macro_mse=avg([x[2] for x in ranks if x[2] is not None])))
        cache[key]=cost,sums
    costs=[]
    results=[]
    for setting,spec in sorted(sims.items()):
        if setting.endswith("-main"):
            continue
        key=spec["plan"]
        cost,ss=cache[key]
        ident=dict(setting=setting,split=spec["split"],fraction=spec["fraction"],depth=spec["depth"],seed=spec["seed"],plan=key)
        costs.append(dict(**ident,**cost))
        results.extend(dict(**ident,train_games=cost["train_games"],distinct_attempts=cost["distinct_attempts"],**r) for r in ss)
    csvout(OUT/"feedback_collection_cost.csv",costs)
    csvout(OUT/"feedback_efficiency.csv",results)
    dims=("split","fraction","depth","slot","scope","policy")
    grouped=defaultdict(list)
    for r in results:
        grouped[tuple(r[k] for k in dims)].append(r)
    summary=[]
    for k,rs in sorted(grouped.items()):
        row=dict(zip(dims,k,strict=True),seeds=len(rs))
        for field in ("success_rate","wins","gains","losses","net_vs_static","refused","distinct_attempts","train_games","candidate_missing_rate","mean_support_rows","macro_concordance","macro_mse","orderable_games"):
            xs=[r[field] for r in rs if r[field] is not None]
            row.update({field+e:v for e,v in (("_mean",mean(xs) if xs else None),("_sd",stdev(xs) if len(xs)>1 else None),("_min",min(xs) if xs else None),("_max",max(xs) if xs else None))})
        summary.append(row)
    csvout(OUT/"efficiency_summary.csv",summary)
