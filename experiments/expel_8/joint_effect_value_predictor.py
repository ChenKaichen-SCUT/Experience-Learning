"""Held-out inference uses only pre-decision features, frozen predictions and training support."""
import time
from collections import defaultdict
from itertools import combinations
import numpy as np
from scipy.special import expit
from threadpoolctl import threadpool_limits
from common8 import *
from task_value_predictor import map_inputs
from effect_predictor import xhash

def mix(p,v0,v1): return p*v0+(1-p)*v1

def predict(s):
    seen=guard(s,"predict");tic=time.perf_counter();cp=get(OUT/"checkpoint_manifest.json")
    f=get(OUT/"training_freeze.json");validate(HERE,f["code"])
    m=get(OUT/"value_model_manifest.json")
    assert m["training_freeze"]==fh(OUT/"training_freeze.json")
    plan=get(OUT/"value_split_manifest.json")["plans"][s]; folder=OUT/"models"/s
    h=m["models"][s]; validate(folder,{k:h[k] for k in ("support.json","parameters.npz")})
    support=get(folder/"support.json")
    fp="predictions/"+s+"/forecasts.jsonl.gz"; assert fh(OLDOUT/fp)==cp["referenced_files"][fp]
    old={r["input_id"]:r for r in lines(OLDOUT/fp) if r["mode"]=="M2"}
    ids=sorted(old); assert len(ids)==plan["test_unique_inputs"]
    with threadpool_limits(4):
        refs,Z,K=map_inputs(s,[plan["test_cohort"]],ids,cp)
        assert {r["game_id"] for r in refs}==set(plan["test_games"])
        with np.load(folder/"parameters.npz",allow_pickle=False) as params:
            values=expit(Z@params["coef"].T+params["intercept"])
        prox={head:K[:,support[head]["landmark_indices"]].max(axis=1) for head in HEADS[1:]}
    direct=[];joint=[]
    for i,(ref,k) in enumerate(zip(refs,ids,strict=True)):
        d=old[k]; assert xhash(ref,"M2")==d["feature_signature"] and d["model_sha256"]==cp["all_nine_model_hashes"][s]["M2"]
        p=d["p_no_effect"]; v,v0,v1=map(float,values[i]); j=mix(p,v0,v1)
        meta=dict(split=s,input_id=k,feature_signature=d["feature_signature"],model_sha256=h["parameters.npz"])
        direct.append(dict(**meta,V=v))
        support_row={}
        for head in HEADS[1:]:
            z=support[head]; count,ng=z["commands"].get(ref["text"]["candidate"],[0,0]); sim=float(prox[head][i])
            support_row[head]=dict(exact_command_training_conditions=count,exact_command_training_games=ng,
                max_landmark_kernel=sim,below_training_cross_game_p05=sim<z["train_cross_game_similarity"]["p05"])
        joint.append(dict(**meta,archived_M2_sha256=d["model_sha256"],p_no_effect=p,E=1-p,V_no_effect=v0,V_other=v1,
                          J=j,support=support_row))
    visible=defaultdict(list)
    for i,r in enumerate(refs):
        visible[(r["game_id"],*(r["text"][k] for k in ("task","opening","latest","history")),r["numeric"]["step"])].append(i)
    geometry=[dict(input_a=ids[i],input_b=ids[j],distance_M2=float(np.linalg.norm(Z[i]-Z[j])))
              for group in visible.values() for i,j in combinations(group,2)]
    dest=OUT/"predictions"/s
    gzrows(dest/"geometry.jsonl.gz",geometry)
    gzrows(dest/"value.jsonl.gz",direct);gzrows(dest/"joint.jsonl.gz",joint)
    put(dest/"cost.json",dict(split=s,conditions=len(ids),seconds=time.perf_counter()-tic))
    put(dest/"read_audit.json",dict(operation="predict",split=s,opened=sorted(seen)))
    print("Predicted every registered held-out input",s,len(ids),flush=True)

if __name__=="__main__": predict(sys.argv[1])
