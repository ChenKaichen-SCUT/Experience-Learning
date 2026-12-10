"""Independent state-only geometry for observed remaining success distance."""
import time
import numpy as np
from sklearn.linear_model import Ridge
from threadpoolctl import threadpool_limits
from common9 import *
from learning9 import context,weights,state_refs,state_matrix,save_npz
from effect_predictor import width,distances,mapping

def fit(s):
    tic=time.perf_counter();seen,f,cp,p=context(s,"state","fit")
    path=OUT/"training"/s/"state.jsonl.gz";assert fh(path)==p["training"]["state"]
    tr=lines(path);ref=state_refs(p["train_cohorts"],f);rs=[ref[r["state_id"]] for r in tr]
    assert {r["game_id"] for r in rs}<=set(p["train_games"]) and all(r["game_id"]==x["game_id"] for r,x in zip(rs,tr,strict=True))
    with threadpool_limits(4):
        X,mu,sd=state_matrix(rs,cp,f); y=np.array([r["distance"] for r in tr]); w=weights(tr)
        gamma,positive=width(X);lm=np.random.default_rng(42).choice(len(X),min(512,len(X)),replace=False)
        C=X[lm].copy();K=np.exp(-gamma*distances(C,C));e,v=np.linalg.eigh((K+K.T)*.5);N=(v*(1/np.sqrt(np.maximum(e,1e-12))))@v.T
        Z=mapping(X,C,N,gamma);head=Ridge(alpha=1,fit_intercept=True,solver="cholesky").fit(Z,y,sample_weight=w)
        depths=np.array([r["depth"] for r in rs]); d=np.unique(depths)
        means=np.array([np.average(y[depths==k],weights=w[depths==k]) for k in d]);base=np.average(y,weights=w)
    dest=OUT/"models"/s;save_npz(dest/"state.npz",centers=C,normalization=N,scale_mean=np.array(mu),scale_std=np.array(sd),
        gamma=np.array(gamma),landmark_indices=lm,coef=head.coef_,intercept=np.array(head.intercept_),depth_keys=d,depth_means=means,depth_global=np.array(base))
    put(dest/"state_fit.json",dict(split=s,training_states=len(tr),training_games=len({r["game_id"] for r in tr}),features=X.shape[1],
        gamma=float(gamma),nonzero_width_pairs=positive,landmarks=len(lm),landmark_state_ids=[tr[i]["state_id"] for i in lm],
        mean_weight=float(w.mean()),alpha=1,training_packet=fh(path),parameters=fh(dest/"state.npz"),seconds=time.perf_counter()-tic))
    put(dest/"state_audit.json",dict(opened=sorted(seen)));print("State fit",s,len(tr),flush=True)

def predict(s):
    tic=time.perf_counter();seen,f,cp,p=context(s,"state","predict")
    m=get(OUT/"state_distance_model_manifest.json");mp=OUT/"models"/s/"state.npz";assert fh(mp)==m["models"][s]["parameters"]
    ref=state_refs([p["test_cohort"]],f);rs=[ref[k] for k in sorted(ref)]
    assert len(rs)==p["test_all_state_inputs"] and {r["game_id"] for r in rs}==set(p["test_games"])
    with np.load(mp,allow_pickle=False) as q:par={k:q[k] for k in q.files}
    with threadpool_limits(4):
        X=state_matrix(rs,cp,f,float(par["scale_mean"]),float(par["scale_std"]))[0]
        Z=mapping(X,par["centers"],par["normalization"],float(par["gamma"]));pred=Z@par["coef"]+float(par["intercept"])
    depth=dict(zip(par["depth_keys"],par["depth_means"]));dest=OUT/"forecasts"/s
    gzrows(dest/"state.jsonl.gz",(dict(state_id=r["state_id"],split=s,D_hat=float(v),Phi=-float(v),
        depth_reference=float(depth.get(r["depth"],par["depth_global"])),model_sha256=m["models"][s]["parameters"])
        for r,v in zip(rs,pred,strict=True)))
    put(dest/"state_cost.json",dict(count=len(rs),seconds=time.perf_counter()-tic))
    put(dest/"state_audit.json",dict(opened=sorted(seen)));print("State predictions",s,len(rs),flush=True)
if __name__=="__main__":{"fit":fit,"predict":predict}[sys.argv[1]](sys.argv[2])
