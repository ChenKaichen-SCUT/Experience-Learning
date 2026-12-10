"""Soft-label, hierarchically weighted logistic heads on the archived M2 map."""
from collections import Counter, defaultdict
import time
import numpy as np
from scipy.special import expit
from scipy.optimize import minimize
from threadpoolctl import threadpool_limits
from common8 import *
from effect_predictor import features, feature_refs, scoped_inputs, distances, save_npz

def hierarchy(rows):
    pergame=defaultdict(Counter)
    for r in rows: pergame[r["game_id"]][r["state"]]+=1
    return np.array([1/(len(pergame)*len(pergame[r["game_id"]])*pergame[r["game_id"]][r["state"]])
                     for r in rows],np.float64)*len(rows)

def map_inputs(s, cohorts, input_ids, cp):
    h=cp["referenced_files"]; params="models/"+s+"/M2/parameters.npz"
    validate(OLDOUT,{k:h[k] for k in [params,"embeddings/inputs/manifest.json",
                                       *["features/"+v+".jsonl.gz" for v in cohorts]]})
    lookup=feature_refs(cohorts)
    refs=[lookup[k] for k in input_ids]
    with np.load(OLDOUT/params,allow_pickle=False) as f:
        mu,sd,cent,norm,gamma=(f[k] for k in ("scale_mean","scale_std","centers","normalization","gamma"))
    bank=scoped_inputs(refs)
    kernels=[]
    for j in range(0,len(refs),512):
        x,_,_=features(refs[j:j+512],"M2",bank,(mu,sd))
        kernels.append(np.exp(-float(gamma)*distances(x,cent)))
    return refs,np.concatenate([k@norm for k in kernels]),np.concatenate(kernels)

def head_mask(rows, head):
    return np.array([head=="V" or r["no_effect"]==int(head=="V_no_effect") for r in rows])

def objective(par,Z,q,w):
    b=par[:-1]; s=Z@b+par[-1]; r=w*(expit(s)-q); mass=w.sum()
    # Algebraically identical to splitting each row into q and 1-q weighted Bernoulli rows.
    val=(np.sum(w*(np.logaddexp(0,s)-q*s))+.5*(b@b))/mass
    grad=np.r_[Z.T@r+b,r.sum()]/mass
    return val,grad

def fitted(Z,rows):
    w=hierarchy(rows)
    q=np.array([r["success"]/(r["success"]+r["failure"]) for r in rows])
    assert np.isclose(w.mean(),1) and q.min()<q.max()
    opt=minimize(objective,np.zeros(Z.shape[1]+1),args=(Z,q,w),jac=True,method="L-BFGS-B",
                 options=dict(maxiter=1000,gtol=1e-6,ftol=64*np.finfo(float).eps,maxls=50))
    assert opt.success and np.max(np.abs(opt.jac))<1e-5, opt.message
    stat=dict(conditions=len(rows),games=len({r["game_id"] for r in rows}),states=len({r["state"] for r in rows}),
        successful_tails=sum(r["success"] for r in rows),failed_tails=sum(r["failure"] for r in rows),
        mixed_conditions=sum(bool(r["success"] and r["failure"]) for r in rows),
        train_frequency=float(w@q/w.sum()),weight_mass=float(w.sum()),mean_condition_weight=float(w.mean()),
        active_binary_terms=int(np.count_nonzero(q)+np.count_nonzero(1-q)),regularization="0.5 * ||coef||^2 in summed weighted likelihood; intercept unpenalized",
        iterations=int(opt.nit),objective=float(opt.fun),gradient_inf=float(abs(opt.jac).max()))
    return opt.x,stat

def describe(vec):
    return dict(zip(("min","p05","median","p95","max"),np.quantile(vec,[0,.05,.5,.95,1]).tolist()))

def support_tables(s,rows,refs,K,cp):
    fn="models/"+s+"/M2/fit.json"; assert fh(OLDOUT/fn)==cp["referenced_files"][fn]
    live={r["transition_id"]:(r["game_id"],r["no_effect"]) for r in rows}
    lm=[live[k] for k in get(OLDOUT/fn)["landmark_transition_ids"]]
    out={}
    for head,e in (("V_no_effect",1),("V_other",0)):
        cmds=defaultdict(lambda:[0,set()]); gi=defaultdict(list)
        for i,(r,f) in enumerate(zip(rows,refs,strict=True)):
            if r["no_effect"]!=e:continue
            v=cmds[f["text"]["candidate"]];v[0]+=1;v[1].add(r["game_id"]);gi[r["game_id"]].append(i)
        ids=[i for i,(_,k) in enumerate(lm) if k==e]; vals=[]
        for g,ix in gi.items():
            other=[j for j in ids if lm[j][0]!=g]
            assert other
            vals.extend(K[np.ix_(ix,other)].max(axis=1))
        out[head]=dict(landmark_indices=ids,landmark_games=len({lm[j][0] for j in ids}),
            train_cross_game_similarity=describe(vals),commands={k:[v[0],len(v[1])] for k,v in sorted(cmds.items())})
    return out

def fit(s):
    seen=guard(s,"fit");tic=time.perf_counter(); cp=get(OUT/"checkpoint_manifest.json")
    freeze=get(OUT/"training_freeze.json"); validate(HERE,freeze["code"])
    path=OUT/"training"/(s+".jsonl.gz")
    assert fh(path)==freeze["training_packets"][s]
    plan=get(OUT/"value_split_manifest.json")["plans"][s]; assert plan["train_packet_sha256"]==fh(path)
    rows=lines(path); assert {r["game_id"] for r in rows}==set(plan["train_games"])
    assert set(plan["train_games"]).isdisjoint(plan["test_games"])
    with threadpool_limits(4):
        refs,Z,K=map_inputs(s,plan["train_cohorts"],[r["input_id"] for r in rows],cp)
        assert all(r["game_id"]==f["game_id"] for r,f in zip(rows,refs,strict=True))
        supports=support_tables(s,rows,refs,K,cp); stats={}; pars=[]
        project_seconds=time.perf_counter()-tic
        for head in HEADS:
            start=time.perf_counter(); mask=head_mask(rows,head)
            p,stat=fitted(Z[mask],[r for r,b in zip(rows,mask) if b]); stats[head]=stat; pars.append(p)
            stat["optimization_seconds"]=time.perf_counter()-start
    folder=OUT/"models"/s; mp=folder/"parameters.npz"; pars=np.asarray(pars)
    save_npz(mp,coef=pars[:,:-1],intercept=pars[:,-1])
    put(folder/"support.json",supports)
    put(folder/"fit.json",dict(split=s,heads=stats,head_order=list(HEADS),new_parameters=pars.size,
        archived_M2=cp["all_nine_model_hashes"][s]["M2"],training_packet=fh(path),parameter_sha256=fh(mp),
        frozen_map_and_support_seconds=project_seconds,total_seconds=time.perf_counter()-tic))
    put(folder/"read_audit.json",dict(operation="fit",split=s,opened=sorted(seen)))
    print("Fitted three value heads",s,len(rows),flush=True)

if __name__=="__main__": fit(sys.argv[1])
