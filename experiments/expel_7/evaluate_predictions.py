"""Independent outcome reader. No labels are opened until every forecast is sealed."""
from collections import defaultdict
from functools import lru_cache
import numpy as np
from common7 import *
from state_action_encoder import vectors_from,MODES
DIRS=("UV_N","U_V","V_U")
def checkfreeze():
    f=get(OUT/"prediction_freeze.json");assert f["models"]==fh(OUT/"trained_predictor_manifest.json") and f["combined_forecasts"]==fh(OUT/"effect_predictions.jsonl.gz")
    assert all(fh(OUT/k)==v for k,v in f["archive"].items())
def normalize(v):
    z=np.linalg.norm(v,axis=-1,keepdims=True);return v/np.where(z>0,z,1.)
def signhalf(x):return 1. if x>0 else 0. if x<0 else .5
@lru_cache(None)
def draws(n):
    a=np.random.default_rng(42).integers(n,size=(10000,n));counts=np.zeros((10000,n),np.float64);np.add.at(counts,(np.arange(10000)[:,None],a),1/n);return counts
def estimate(d):
    arr=np.array([d[g] for g in sorted(d) if d[g] is not None],np.float64)
    if not len(arr):return dict(games=0,mean=None,ci95=[None,None])
    return dict(games=len(arr),mean=float(arr.mean()),ci95=list(np.percentile(draws(len(arr))@arr,[2.5,97.5])))
def paired(a,b):return estimate({g:a[g]-b[g] for g in set(a)&set(b) if a[g] is not None and b[g] is not None})
def auc(y,p):
    pos=p[y==1];neg=np.sort(p[y==0])
    if not len(pos) or not len(neg):return None
    return float(((np.searchsorted(neg,pos,side="left")+np.searchsorted(neg,pos,side="right"))*.5).mean()/len(neg))
def scores(y,p,c,e):
    pred=p>=.5;both=y.min()!=y.max();r=dict(brier=float(np.mean((p-y)**2)),auc=auc(y,p),balanced_accuracy=float(.5*(pred[y==1].mean()+(~pred[y==0]).mean())) if both else None)
    if c is not None:
        r.update(cosine=float(c.mean()),squared_l2=float(e.mean()),mse_per_dimension=float(e.mean()/768),other_feedback_cosine=float(c[y==0].mean()) if np.any(y==0) else None,other_feedback_squared_l2=float(e[y==0].mean()) if np.any(y==0) else None)
    return r
def load(n):
    plan=get(OUT/"split_manifest.json")["plans"][n];test=plan["test_cohort"];ys=lines(OUT/"labels"/(test+".jsonl.gz"))
    bank=vectors_from({"U":"fit_U_V","V":"fit_V_U","N":"N_feedback"}[test]);targets=np.stack([bank[th(z["visible"])] for z in ys]).astype(np.float64)
    pp=OUT/"predictions"/n;pred=lines(pp/"forecasts.jsonl.gz");forecasts={};meta={}
    for m in MODES:
        deps=[q for q in pred if q["mode"]==m];cache={};by={}
        for q in deps:
            k=q["vector_shard"]
            if k not in cache:cache[k]=np.frombuffer(gzip.decompress((pp/k).read_bytes()),dtype="<f4").reshape(-1,768)
            vec=cache[k][q["vector_row"]];assert sha(vec.tobytes())==q["vector_sha256"];by[q["input_id"]]=(q["p_no_effect"],vec)
        P=np.array([by[z["input_id"]][0] for z in ys]);V=np.stack([by[z["input_id"]][1] for z in ys]).astype(np.float64)
        C=np.einsum("ij,ij->i",normalize(V),normalize(targets));err=np.einsum("ij,ij->i",V-targets,V-targets)
        forecasts[m]=(P,V,C,err)
    return ys,targets,forecasts
def summarize(n,ys,Y,F):
    labels=np.array([z["y"] for z in ys]);groups=defaultdict(list)
    for i,q in enumerate(ys):groups[q["game_id"]].append(i)
    base=get(OUT/"models"/n/"M0/fit.json")["prevalence"];A={"frequency":(np.full(len(ys),base),None,None,None),**F}
    results={};game_rows=[];lookup={}
    for m,(p,_,c,e) in A.items():
        allscores=scores(labels,p,c,e);by={k:{} for k in allscores}
        for g,li in groups.items():
            ix=np.array(li);stat=scores(labels[ix],p[ix],None if c is None else c[ix],None if e is None else e[ix])
            for k,v in stat.items():by[k][g]=v
            game_rows.append(dict(split=n,mode=m,game_id=g,n=len(ix),positive=int(labels[ix].sum()),**{k:stat.get(k) for k in ("brier","auc","balanced_accuracy","cosine","squared_l2","mse_per_dimension","other_feedback_cosine","other_feedback_squared_l2")}))
        lookup[m]=by;results[m]=dict(all=allscores,game_equal={k:estimate(d) for k,d in by.items()})
    dif={}
    for new,old in (("M2","M0"),("M1","M0"),("M2","M1"),("M2","frequency"),("M0","frequency")):
        x=lookup[new];z=lookup[old];dif[new+"-"+old]={k:(paired(z[k],x[k]) if k in ("brier","squared_l2","mse_per_dimension","other_feedback_squared_l2") else paired(x[k],z[k])) for k in set(x)&set(z)}
    return dict(rows=len(ys),games=len(groups),positive=int(labels.sum()),train_prevalence=base,methods=results,gains=dif),game_rows
def cases(n,ys,Y,F,trans):
    P,V,C,err=F["M2"];base=F["M0"];M1=F["M1"];labels=np.array([q["y"] for q in ys]);correct=(P>=.5)==labels;conf=np.maximum(P,1-P)
    examples=[]
    for title,v,mask in [("confident_correct",-conf,correct),("confident_wrong",-conf,~correct),("closest_observation",-C,np.ones(len(ys),bool)),("least_similar_observation",C,np.ones(len(ys),bool))]:
        pool=np.flatnonzero(mask)
        if not len(pool):continue
        i=min(pool,key=lambda i:(v[i],tag([42,ys[i]["transition_id"]])));y=ys[i];r=trans[y["transition_id"]]
        examples.append(dict(case=title,transition_id=y["transition_id"],game=r["t"],before=r["before"],action=r["action"],actual=y["visible"],raw=r["after"]["raw_environment_observation"],y=int(labels[i]),probability={m:float(F[m][0][i]) for m in MODES},cosine={m:float(F[m][2][i]) for m in MODES},M2_squared_l2=float(err[i])))
    # Post-hoc illustration from the eligible training feedback, never a forecast input or current fact.
    train=lines(OUT/"training"/(n+".jsonl.gz"));w=vectors_from("fit_"+n);first={}
    for q in train:first.setdefault(th(q["visible"]),q)
    keys=sorted(first);vec=normalize(np.stack([w[k] for k in keys]).astype(np.float64));pos={q["transition_id"]:i for i,q in enumerate(ys)}
    for r in examples:
        i=pos[r["transition_id"]];sim=vec@normalize(V[i]);j=int(np.argmax(sim));q=first[keys[j]];r["nearest_eligible_training_feedback"]=dict(text=q["visible"],transition_id=q["transition_id"],cosine=float(sim[j]))
    return examples
