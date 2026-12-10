"""Action scores before execution. Antisymmetric differences, no intercept, real witnessed targets."""
import time
import numpy as np
from sklearn.linear_model import Ridge
from threadpoolctl import threadpool_limits
from common9 import *
from learning9 import context,weights,action_map,save_npz

def fit(s):
    tic=time.perf_counter();seen,f,cp,p=context(s,"progress","fit")
    path=OUT/"training"/s/"progress.jsonl.gz";assert fh(path)==p["training"]["progress"];tr=lines(path)
    ids=sorted({r[k] for r in tr for k in ("a","b")}); ix={k:i for i,k in enumerate(ids)}
    assert len({r["pair_id"] for r in tr})==len(tr)
    with threadpool_limits(4):
        _,rs,Z=action_map(s,p["train_cohorts"],cp,ids)
        assert {r["game_id"] for r in rs}<=set(p["train_games"])
        X=np.stack([Z[ix[r["a"]]]-Z[ix[r["b"]]] for r in tr]);y=np.array([r["gap"] for r in tr]);w=weights(tr,True)
        model=Ridge(alpha=1,fit_intercept=False,solver="cholesky").fit(X,y,sample_weight=w)
        assert model.intercept_==0 and np.allclose((-X)@model.coef_,-(X@model.coef_))
    dest=OUT/"models"/s;save_npz(dest/"progress.npz",coef=model.coef_)
    put(dest/"progress_fit.json",dict(split=s,pairs=len(tr),zero_gap_pairs=int(sum(y==0)),parents=len({r["parent"] for r in tr}),
        games=len({r["game_id"] for r in tr}),weight_mean=float(w.mean()),parameters=fh(dest/"progress.npz"),
        source_M2=cp["E7"]["models/"+s+"/M2/parameters.npz"],training_packet=fh(path),intercept=False,alpha=1,seconds=time.perf_counter()-tic))
    put(dest/"progress_audit.json",dict(opened=sorted(seen)));print("Relative fit",s,len(tr),flush=True)

def predict(s):
    tic=time.perf_counter();seen,f,cp,p=context(s,"progress","predict")
    mp=OUT/"models"/s/"progress.npz";m=get(OUT/"relative_progress_model_manifest.json")
    assert fh(mp)==m["models"][s]["parameters"]
    with np.load(mp,allow_pickle=False) as q:w=q["coef"]
    with threadpool_limits(4):
        ids,rs,z=action_map(s,[p["test_cohort"]],cp);score=z@w
    assert len(ids)==p["test_all_action_inputs"] and {r["game_id"] for r in rs}==set(p["test_games"])
    dest=OUT/"forecasts"/s
    gzrows(dest/"progress.jsonl.gz",(dict(input_id=k,split=s,P=float(v),model_sha256=m["models"][s]["parameters"])
        for k,v in zip(ids,score,strict=True)))
    put(dest/"progress_cost.json",dict(count=len(ids),seconds=time.perf_counter()-tic))
    put(dest/"progress_audit.json",dict(opened=sorted(seen)));print("Action predictions",s,len(ids),flush=True)
if __name__=="__main__":{"fit":fit,"predict":predict}[sys.argv[1]](sys.argv[2])
