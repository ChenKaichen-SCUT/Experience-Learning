"""One fixed Nyström state/action learner, independent of source format and action vocabulary."""
import gc,math
import numpy as np
from common7 import *
from state_action_encoder import BLOCKS,NUM,MODES,vectors_from
DIRECTIONS=("UV_N","U_V","V_U")
def guard(n,operation):
    base=OUT.as_posix().lower()+"/";repo=ROOT.as_posix().lower()+"/";train,test=n.split("_");keys=["split_manifest.json","feature_config.json","feature_freeze.json","embeddings/inputs/","models/"+n.lower()+"/"]
    if operation=="fit":keys+=["training/"+n.lower()+".jsonl.gz","embeddings/fit_"+n.lower()+"/",*["features/"+c.lower()+".jsonl.gz" for c in train]]
    else:keys+=["trained_predictor_manifest.json","features/"+test.lower()+".jsonl.gz","predictions/"+n.lower()+"/"]
    seen=set()
    def audit(event,args):
        if event!="open" or not isinstance(args[0],(str,bytes)):return
        s=Path(os.path.abspath(os.fsdecode(args[0]))).as_posix().lower()
        if s.startswith(base):
            p=s[len(base):]
            if not any(p.startswith(k) if k.endswith("/") else p==k for k in keys):raise PermissionError("isolated worker denied "+p)
            seen.add(p)
        elif s.startswith(repo) and ("/outputs/" in s or "/.local/expel" in s):raise PermissionError("isolated worker denied historical data")
    sys.addaudithook(audit);return seen
def features(refs,mode,bank,scale=None):
    names=NUM[mode];bs=BLOCKS[mode];z=np.array([[r["numeric"][k] for k in names] for r in refs],dtype=np.float64)
    if scale is None:
        mu=z.mean(axis=0);sd=z.std(axis=0);sd[sd==0]=1.
    else:mu,sd=scale
    x=np.empty((len(refs),768*len(bs)+len(names)),np.float64)
    for i,k in enumerate(bs):
        x[:,i*768:(i+1)*768]=np.stack([bank[r["text"][k]] if r["text"][k] is not None else ZERO for r in refs])
    x[:,768*len(bs):]=(z-mu)/sd
    return x,mu,sd
ZERO=np.zeros(768,dtype="<f4")
def xhash(ref,mode):return tag([mode,[ref["text"][k] for k in BLOCKS[mode]],[ref["numeric"][k] for k in NUM[mode]]])
def distances(x,c):
    return np.maximum(np.einsum("ij,ij->i",x,x)[:,None]+np.einsum("ij,ij->i",c,c)[None,:]-2*(x@c.T),0.)
def width(x):
    r=np.random.default_rng(42);indices=r.integers(len(x),size=(20000,2));out=[]
    for i in range(0,len(indices),128):
        p,q=indices[i:i+128].T;d=x[p]-x[q];out.extend(np.einsum("ij,ij->i",d,d))
    nz=np.asarray(out);nz=nz[nz>0];assert len(nz);return .5/np.median(nz),len(nz)
def mapping(x,centers,norm,gamma):
    return np.concatenate([np.exp(-gamma*distances(x[j:j+512],centers))@norm for j in range(0,len(x),512)])
def feature_refs(cs):
    return {q["input_id"]:q for c in cs for q in lines(OUT/"features"/(c+".jsonl.gz"))}
def scoped_inputs(refs):
    needed={h for q in refs for h in q["text"].values() if h is not None};p=OUT/"embeddings/inputs"
    meta=lines(p/"texts.jsonl.gz");manifest=get(p/"manifest.json");assert fh(p/"texts.jsonl.gz")==manifest["metadata"]
    from collections import defaultdict
    groups=defaultdict(list);out={}
    for q in meta:
        if q["key"] in needed:groups[q["shard"]].append(q)
    for sh in manifest["shards"]:
        k=sh["file"]
        if k not in groups:continue
        assert fh(p/k)==sh["sha256"];buf=np.frombuffer(gzip.decompress((p/k).read_bytes()),dtype="<f4").reshape(sh["rows"],768)
        for q in groups[k]:out[q["key"]]=buf[q["row"]].copy()
    assert set(out)==needed;return out
def frozen_design(n,cs):
    f=get(OUT/"feature_freeze.json");assert all(fh(HERE/k)==v for k,v in f["code"].items()) and fh(HERE/"design.json")==f["design"] and fh(OUT/"split_manifest.json")==f["split"]
    for k in ["embeddings/inputs/manifest.json",*["features/"+c+".jsonl.gz" for c in cs]]:assert fh(OUT/k)==f["archive"][k]
    return f
def save_npz(p,**arrays):
    f=io.BytesIO();np.savez_compressed(f,**arrays);raw(p,f.getvalue())
def fit(n):
    seen=guard(n,"fit");from sklearn.linear_model import LogisticRegression,Ridge
    import scipy,sklearn
    plan=get(OUT/"split_manifest.json")["plans"][n];trainfile=OUT/"training"/(n+".jsonl.gz");assert fh(trainfile)==plan["training_packet_sha256"]
    f=frozen_design(n,plan["train_cohorts"]);k="embeddings/fit_"+n+"/manifest.json";assert f["archive"][k]==fh(OUT/k)
    train=lines(trainfile);assert len(train)==plan["train_transitions"] and {r["game_id"] for r in train}==set(plan["train_games"])
    ref=feature_refs(plan["train_cohorts"]);rr=[ref[y["input_id"]] for y in train];bank=scoped_inputs(rr);yb=vectors_from("fit_"+n);y=np.asarray([a["y"] for a in train]);Y=np.stack([yb[th(a["visible"])] for a in train]).astype(np.float64)
    assert set(y)=={0,1}
    for mode in MODES:
        tick=time.perf_counter();p=OUT/"models"/n/mode;p.mkdir(parents=True,exist_ok=True)
        x,mu,sd=features(rr,mode,bank);gamma,positive=width(x)
        ids=np.random.default_rng(42).choice(len(x),min(512,len(x)),replace=False);cent=x[ids].copy();K=np.exp(-gamma*distances(cent,cent));w,v=np.linalg.eigh((K+K.T)*.5);norm=(v*(1/np.sqrt(np.maximum(w,1e-12))))@v.T;Z=mapping(x,cent,norm,gamma)
        l=LogisticRegression(C=1,solver="lbfgs",fit_intercept=True,tol=1e-6,max_iter=1000).fit(Z,y)
        ridge=Ridge(alpha=1,fit_intercept=True,solver="cholesky").fit(Z,Y)
        assert int(l.n_iter_[0])<1000
        save_npz(p/"parameters.npz",centers=cent,normalization=norm,scale_mean=mu,scale_std=sd,gamma=np.array(gamma),logit=l.coef_[0],logit_bias=l.intercept_,ridge=ridge.coef_.T,ridge_bias=ridge.intercept_,landmark_indices=ids,train_prevalence=np.array(y.mean()))
        put(p/"fit.json",dict(split=n,mode=mode,rows=len(y),games=len(plan["train_games"]),train_packet=fh(trainfile),feature_config=fh(OUT/"feature_config.json"),input_vectors=fh(OUT/"embeddings/inputs/manifest.json"),train_vectors=fh(OUT/("embeddings/fit_"+n)/"manifest.json"),prevalence=float(y.mean()),rbf_gamma=float(gamma),nonzero_bandwidth_pairs=positive,landmarks=len(ids),landmark_transition_ids=[train[j]["transition_id"] for j in ids],parameters=fh(p/"parameters.npz"),iterations=int(l.n_iter_[0]),python=sys.version.split()[0],numpy=np.__version__,scipy=scipy.__version__,sklearn=sklearn.__version__,seconds=time.perf_counter()-tick))
        print("fit",n,mode,len(y),flush=True);del x,Z,l,ridge;gc.collect()
    put(OUT/"models"/n/"read_audit.json",dict(operation="fit",split=n,opened=sorted(seen)))
def outputs(x,model):
    z=mapping(x,model["centers"],model["normalization"],float(model["gamma"]));v=z@model["logit"]+float(model["logit_bias"][0]);P=(1/(1+np.exp(-v))).astype("<f4");V=(z@model["ridge"]+model["ridge_bias"]).astype("<f4")
    assert np.isfinite(P).all() and np.isfinite(V).all();return P,V
def predict(n):
    seen=guard(n,"predict");tick=time.perf_counter();plan=get(OUT/"split_manifest.json")["plans"][n];seal=get(OUT/"trained_predictor_manifest.json");ids=feature_refs([plan["test_cohort"]]);keys=sorted(ids);rr=[ids[k] for k in keys];assert {v["game_id"] for v in rr}==set(plan["test_games"])
    frozen_design(n,[plan["test_cohort"]]);assert seal["feature_freeze"]==fh(OUT/"feature_freeze.json")
    bank=scoped_inputs(rr);p=OUT/"predictions"/n;p.mkdir(parents=True,exist_ok=True)
    rows=[];shards=[];timings={}
    for mode in MODES:
        ti=time.perf_counter();folder=OUT/"models"/n/mode;mp=folder/"parameters.npz";assert fh(mp)==seal["models"][n][mode]["parameters"]
        with np.load(mp,allow_pickle=False) as mf:m={k:mf[k] for k in mf.files}
        for j in range(0,len(rr),512):
            batch=rr[j:j+512];x,_,_=features(batch,mode,bank,(m["scale_mean"],m["scale_std"]));P,V=outputs(x,m);fn=mode+f"-{j//512:03}.f32.gz";raw(p/fn,gzip.compress(V.tobytes(),compresslevel=4,mtime=0));shards.append(dict(file=fn,rows=len(batch),sha256=fh(p/fn)))
            for k,r in enumerate(batch):rows.append(dict(split=n,mode=mode,input_id=r["input_id"],feature_signature=xhash(r,mode),model_sha256=seal["models"][n][mode]["parameters"],p_no_effect=float(P[k]),vector_shard=fn,vector_row=k,vector_sha256=sha(V[k].tobytes())))
        timings[mode]=time.perf_counter()-ti
    gzrows(p/"forecasts.jsonl.gz",rows);put(p/"manifest.json",dict(split=n,count=len(rows),forecasts=fh(p/"forecasts.jsonl.gz"),shards=shards,seconds=time.perf_counter()-tick,seconds_by_mode=timings,feature_packet=fh(OUT/"features"/(plan["test_cohort"]+".jsonl.gz")),models=fh(OUT/"trained_predictor_manifest.json")))
    put(p/"read_audit.json",dict(operation="predict",split=n,opened=sorted(seen)));print("sealed forecasts",n,len(rows),flush=True)
if __name__=="__main__":
    from threadpoolctl import threadpool_limits
    with threadpool_limits(4):{"fit":fit,"predict":predict}[sys.argv[1]](sys.argv[2])
