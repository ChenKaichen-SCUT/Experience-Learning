"""Use only remaining historical N labels, then seal predictions before controlled execution."""
from collections import defaultdict,Counter
import numpy as np
from sklearn.linear_model import LogisticRegression
from threadpoolctl import threadpool_limits
from common10 import *
from joint_policy import features,decide
from online_predictor import engine
from effect_predictor import save_npz
def materialize():
    manifest=get(OUT/"controlled_state_manifest.json");selected=unz(OUT/"controlled_prefix_packets.json.gz")
    pool=get(OUT/"prospective_pool.json");validation={s["game_id"] for s in selected};openings={s["before"]["initial_observation"] for s in selected}
    newids={g for seq in pool["ordered"].values() for g in seq};assert newids.isdisjoint(validation)
    old={g["game_id"]:g for g in get(E[4]/"independent_test_manifest.json")["games"]}
    overlap={g for g,r in old.items() if r["official_task"].rpartition("\n\n")[0] in openings}
    blocked=validation|overlap|newids
    qs=[q for q in manifest["selection_and_reserves"] if q["strict"] and q["game_id"] not in blocked]
    want={(q["parent"],q[k]["command"]) for q in qs for k in ("E","P")};labels={}
    for r in stream(E[8]/"value_dataset.jsonl.gz"):
        key=(r["decision_state_id"],r["actual_dispatched_action"])
        if key not in want:continue
        cs=r["distinct_continuations"]
        signatures=[tag([(a["actual_dispatched_action"],a["visible_observation"],a["receipt_sha256"]) for a in c["actual_subsequent_actions_and_feedback"]]) for c in cs]
        assert len(set(signatures))==len(cs)
        won=sum(c["terminal_outcome"] for c in cs);frac=won/len(cs)
        assert r["observed_success_fraction"]==frac and r["observed_success_count"]==won
        labels[key]=dict(q=frac,success=won,total=len(cs),condition=r["condition_id"],continuation_ids=[c["continuation_id"] for c in cs])
    rows=[]
    for q in qs:
        s=q["parent"];a,b=q["E"],q["P"];le,lp=[labels[s,c["command"]] for c in (a,b)]
        scores=[dict(p_no_effect=c["risk"],progress_score=c["P"]) for c in (a,b)];v=features(*scores)
        assert min(v[:2])>0
        rows.append(dict(game_id=q["game_id"],parent=s,pair_id=q["pair_id"],E=le,P=lp,features=v,target=.5+.5*(lp["q"]-le["q"])))
    counts=defaultdict(Counter)
    for r in rows:counts[r["game_id"]][r["parent"]]+=1
    for r in rows:
        c=counts[r["game_id"]];r["weight"]=len(rows)/(len(counts)*len(c)*c[r["parent"]])
    return rows,dict(validation_games=sorted(validation),matching_opening_extra_games=sorted(overlap-validation),excluded_prospective_superset_count=len(newids),excluded_prospective_superset_sha256=tag(sorted(newids)))
def main():
    assert not (OUT/"controlled_execution_episodes.jsonl").exists() and not (WORK/"live").exists(),"Cannot refit after controlled execution"
    tic=time.perf_counter();rows,exclude=materialize();gzrows(OUT/"arbitration_dataset.jsonl.gz",rows)
    X=np.array([r["features"] for r in rows]);y=np.array([r["target"] for r in rows]);w=np.array([r["weight"] for r in rows]);assert np.isclose(w.mean(),1)
    mu=np.average(X,axis=0,weights=w);sd=np.sqrt(np.average((X-mu)**2,axis=0,weights=w));sd[sd==0]=1
    dirs={s:len({r["game_id"] for r in rows if np.sign(r["target"]-.5)==s}) for s in (-1,1)};nonzero=len({r["game_id"] for r in rows if r["target"]!=.5})
    supported=nonzero>=10 and min(dirs.values())>0
    Z=(X-mu)/sd
    m=LogisticRegression(C=1,solver="lbfgs",fit_intercept=True,random_state=42,tol=1e-10,max_iter=1000)
    with threadpool_limits(4):m.fit(np.vstack([Z,Z]),np.r_[np.ones(len(y)),np.zeros(len(y))],sample_weight=np.r_[w*y,w*(1-y)])
    assert m.n_iter_[0]<1000
    pars=dict(mu=mu,sd=sd,coef=m.coef_[0],bias=np.array(m.intercept_[0]));path=OUT/"arbitration_parameters.npz";save_npz(path,**pars)
    manifest=dict(training_source=rel(E[8]/"value_dataset.jsonl.gz"),training_source_sha256=fh(E[8]/"value_dataset.jsonl.gz"),excluded=exclude,rows=len(rows),games=len({r["game_id"] for r in rows}),states=len({r["parent"] for r in rows}),nonzero_gap_games=nonzero,
        progress_preference_games=dirs[1],risk_preference_games=dirs[-1],ties=int(sum(y==.5)),P_higher=int(sum(y>.5)),E_higher=int(sum(y<.5)),supports_evaluation=supported,training_sha256=fh(OUT/"arbitration_dataset.jsonl.gz"),
        parameters=fh(path),configuration=get(HERE/"design.json")["arbiter"],preflight_manifest=fh(OUT/"controlled_state_manifest.json"),new_identity_superset=fh(OUT/"prospective_pool.json"),
        coefficients=pars["coef"].tolist(),intercept=float(pars["bias"]),means=mu.tolist(),scales=sd.tolist(),fit_seconds=time.perf_counter()-tic)
    put(OUT/"arbitration_model_manifest.json",manifest)
    tic=time.perf_counter();choices=[]
    with threadpool_limits(4):
        for s in unz(OUT/"controlled_prefix_packets.json.gz"):
            aa=s["arms"];order=["E","P"];cs=[aa[k]["command"] for k in order];scores=engine().candidates(s["before"],cs)
            for k,r in zip(order,scores,strict=True):
                assert abs(r["p_no_effect"]-aa[k]["risk"])<1e-7 and abs(r["progress_score"]-aa[k]["P"])<1e-7
            d=decide(scores,pars);assert (d["E"],d["P"])==(0,1)
            choices.append(dict(t=s["t"],game_id=s["game_id"],parent=s["parent"],pair_id=s["pair_id"],scores=dict(zip(order,scores)),decision=d,joint_choice=order[d["J"]],before_sha256=tag(s["before"]),parameters=fh(path)))
    jl(OUT/"controlled_predictions.jsonl",choices);put(OUT/"controlled_prediction_cost.json",dict(seconds=time.perf_counter()-tic))
    print("Historical arbiter:",{k:manifest[k] for k in ("rows","games","nonzero_gap_games","ties","supports_evaluation")},flush=True)
if __name__=="__main__":main()

