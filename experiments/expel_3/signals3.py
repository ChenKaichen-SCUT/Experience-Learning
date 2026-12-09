"""Candidate prediction diagnostics, with a separate within-game ranking for each fixed slot."""
from collections import Counter, defaultdict
from itertools import combinations
from math import sqrt
from statistics import mean, median

from io3 import OUT, put
from evaluate_offline import STUDIES,targets_for


def avg(xs):
    return mean(xs) if xs else None


def corr(x,y):
    a,b=mean(x),mean(y)
    v=sum((i-a)**2 for i in x)*sum((j-b)**2 for j in y)
    return sum((i-a)*(j-b) for i,j in zip(x,y,strict=True))/sqrt(v) if v>1e-24 else None


def ranks(x):
    return [1+sum(y<z for y in x)+(sum(y==z for y in x)-1)/2 for z in x]


def quality(scored):
    """One game/slot. Missing candidates are excluded and counted by coverage."""
    x=[v for v,_ in scored]
    y=[v for _,v in scored]
    concord=[]
    for (a,u),(b,v) in combinations(scored,2):
        if u!=v:
            concord.append((int((a-b)*(u-v)>0)+0.5*int(a==b)))
    return (avg(concord),corr(ranks(x),ranks(y)) if x else None,avg([(a-b)**2 for a,b in scored]))


def diagnostics(truth,pred):
    result={}
    for study in STUDIES:
        local=[p for p in pred if study in targets_for(p["split"])]
        result[study]={}
        for mode in ("1","2"):
            seen=[p for p in local if p["mode"]==mode]
            modes={}
            for field,arm in (("g","G3"),("k","G4")):
                scored=[]
                stats=[]
                nearest=[]
                bins=defaultdict(list)
                for p in seen:
                    t=p["t"]
                    items=[]
                    for z in p["scores"]:
                        if z[field] is None:
                            continue
                        f=truth.fi[t,z["h"],z["s"]]
                        items.append((z[field],f["delta"]))
                        scored.append(z)
                        sign="positive" if z[field]>0 else "negative" if z[field]<0 else "zero"
                        bins[sign].append((z[field],f["delta"],t))
                        near=truth.fid[z["nearest_id"]]
                        assert near["content_id"]==z["h"] and near["slot"]==z["s"] and near["companion_sha256"]==f["companion_sha256"]
                        nearest.append((f["delta"],near["delta"]))
                    stats.append(quality(items))
                total=sum(len(p["scores"]) for p in seen)
                ans=dict(total_candidates=total,supported=len(scored),missing_rate=1-len(scored)/total,
                    support_count=dict(min=min(z["n"] for z in scored),median=median(z["n"] for z in scored),mean=mean(z["n"] for z in scored),max=max(z["n"] for z in scored)),
                    mean_ess_fraction=mean(z["ess"]/z["n"] for z in scored) if arm=="G4" else 1.,
                    game_macro_concordance=avg([v[0] for v in stats if v[0] is not None]),orderable_games=sum(v[0] is not None for v in stats),
                    game_macro_spearman=avg([v[1] for v in stats if v[1] is not None]),spearman_games=sum(v[1] is not None for v in stats),
                    game_macro_mse=avg([v[2] for v in stats if v[2] is not None]),
                    calibration={k:dict(cells=len(a),games=len({t for _,_,t in a}),mean_pred=mean(z for z,_,_ in a),mean_delta=mean(y for _,y,_ in a),
                        gains=sum(y==1 for _,y,_ in a),losses=sum(y==-1 for _,y,_ in a)) for k,a in bins.items()},
                    nearest_delta_match=mean(a==b for a,b in nearest),nearest_opposite_sign=sum(a*b<0 for a,b in nearest),
                    nearest_delta_contingency=dict(Counter(f"{a},{b}" for a,b in nearest)))
                modes[arm]=ans
            acts={}
            for arm in ("G3","G4"):
                tally=Counter()
                for p in seen:
                    t=p["t"]
                    forced=p["actions"][arm+"F"]
                    opt=p["actions"][arm+"R"]
                    if opt[2] in ("nonpositive","unsupported"):
                        d=truth.fi[t,forced[0],forced[1]]["delta"]
                        tally[{-1:"harm_prevented",0:"unchanged",1:"benefit_missed"}[d]]+=1
                acts[arm]=dict(tally)
            differences=Counter()
            for p in seen:
                t=p["t"]
                g,k=(p["actions"][x+"F"] for x in ("G3","G4"))
                if g[:2]!=k[:2]:
                    a,b=(truth.actual(t,z[0],z[1])["success"] for z in (g,k))
                    differences["changes"]+=1
                    differences[{1:"gain",-1:"loss",0:"unchanged"}[int(b)-int(a)]]+=1
            result[study][mode]=dict(**modes,refusal_breakdown=acts,forced_identity_changes=dict(differences))
    groups=defaultdict(list)
    for f in truth.f:
        groups[f["cohort"],f["visible_sha256"],f["content_id"],f["slot"],f["companion_sha256"]].append(f)
    identical={}
    for c in ("U","V"):
        repeated=[g for k,g in groups.items() if k[0]==c and len(g)>1]
        different=[g for g in repeated if len({f["delta"] for f in g})>1]
        identical[c]=dict(repeated_groups=len(repeated),differing_delta_groups=len(different),
              groups_with_both_gain_and_loss=sum({1,-1}<={f["delta"] for f in g} for g in repeated),
              games_in_differing_groups=len({f["target"] for g in different for f in g}),
              examples=[[dict(target=f["target"],feedback_id=f["feedback_id"],delta=f["delta"]) for f in g] for g in different[:3]])
    put(OUT/"prediction_analysis.json",dict(studies=result,identical_visible_condition=identical,notes="Calibration counts distinct target-condition cells descriptively; ranking and MSE first computed per game. Same visible input can refer to distinct verified games."))
    return result
