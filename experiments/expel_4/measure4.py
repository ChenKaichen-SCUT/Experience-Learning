"""Prediction diagnostics. Cells describe calibration; ranking summaries first average within a game."""
from collections import defaultdict
from statistics import mean,median
from itertools import combinations
from math import sqrt

CATS=("gain","loss","both_win","both_fail")
def avg(xs):
    xs=list(xs)
    return mean(xs) if xs else None
def corr(x,y):
    if len(x)<2:return None
    a,b=mean(x),mean(y)
    den=sum((v-a)**2 for v in x)*sum((v-b)**2 for v in y)
    return sum((v-a)*(w-b) for v,w in zip(x,y))/sqrt(den) if den>1e-22 else None
def auc(v):
    """Average rank of positive binary examples, retaining all score ties."""
    if not v:return None
    ns=sum(y for _,y in v); neg=len(v)-ns
    if not ns or not neg:return None
    count=total=0
    buckets=defaultdict(lambda:[0,0])
    for s,y in v:buckets[s][int(y)]+=1
    for s,(b,g) in sorted(buckets.items()):
        total+=g*(count+.5*b);count+=b
    return total/(ns*neg)

def signal(cells):
    eligible=[c for c in cells if c[1]["utility"] is not None]
    grouped=defaultdict(list)
    for t,z,y in eligible:grouped[t].append((z,y))
    macro=[]
    for zs in grouped.values():
        pairs=[]
        for (a,u),(b,v) in combinations(zs,2):
            d=val(u)-val(v)
            if d: pairs.append(.5 if a["utility"]==b["utility"] else int((a["utility"]-b["utility"])*d>0))
        if pairs:macro.append(mean(pairs))
    err=[(z["utility"]-val(y))**2 for t,z,y in eligible]
    near=[z["neighbor_distances"][0] for _,z,_ in eligible]; med=median(near) if near else 0
    risk={}
    for i,k in enumerate(CATS):
        pairs=[(z["p"][i],y==k) for _,z,y in eligible]
        risk[k]=dict(observed=sum(y for _,y in pairs),mean_pred=avg(x for x,_ in pairs),brier=avg((x-y)**2 for x,y in pairs),auc=auc(pairs),
              bins=[dict(n=len(g),mean_prediction=avg(a for a,b in g),observed_rate=avg(b for a,b in g)) for g in
                    [[(a,b) for a,b in pairs if min(4,int(a*5))==i] for i in range(5)]])
    return dict(cells=len(cells),scored=len(eligible),games=len(grouped),unknown=len(cells)-len(eligible),
        uncertain=sum(max(z["p"])<=.5 for _,z,_ in eligible),zero_scores=sum(z["utility"]==0 for _,z,_ in eligible),
        effective_feedback=avg(z["ess"] for _,z,_ in eligible),effective_fraction=avg(z["ess"]/z["support_count"] for _,z,_ in eligible),
        mean_support=avg(z["support_count"] for _,z,_ in eligible),mean_used=avg(len(z["feedback_ids"]) for _,z,_ in eligible),
        ties_cut=sum(z["used_tied_at_boundary"]<z["available_tied_at_boundary"] for _,z,_ in eligible),
        candidate_utility_mse=avg(err),game_macro_mse=avg(mean((z["utility"]-val(y))**2 for z,y in vs) for vs in grouped.values()),
        within_game_concordance=avg(macro),orderable_games=len(macro),nearest_distance_median=med,nearest_vs_squared_error=corr(near,err),
        near_mse=avg(e for d,e in zip(near,err) if d<=med),far_mse=avg(e for d,e in zip(near,err) if d>med),risk=risk)
def val(y):
    return 1 if y=="gain" else -1 if y=="loss" else 0

def category(b,y):
    return CATS[0 if y and not b else 1 if b and not y else 2 if y else 3]
