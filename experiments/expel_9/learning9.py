"""Strict data boundaries, covariates and weights shared by the two separate learners."""
from collections import Counter,defaultdict
import gzip
import numpy as np
from common9 import *
from effect_predictor import scoped_inputs,feature_refs,features,mapping,save_npz

def guard(s,kind,mode):
    assert s in SPLITS and kind in ("state","progress") and mode in ("fit","predict")
    train,test=s.split("_");cs=list(train) if mode=="fit" else [test]
    own=["checkpoint_manifest.json","algorithm_freeze.json","progress_split_manifest.json"]
    old=["embeddings/inputs/"]
    par="models/"+s+"/"+kind
    if mode=="fit":
        own+=["training/"+s+"/"+kind+".jsonl.gz",par+".npz",par+"_fit.json",par+"_audit.json"]
    else:
        own+=[("state_distance" if kind=="state" else "relative_progress")+"_model_manifest.json",par+".npz",
              "forecasts/"+s+"/"+kind+".jsonl.gz","forecasts/"+s+"/"+kind+"_audit.json","forecasts/"+s+"/"+kind+"_cost.json"]
    if kind=="state":own+=["embedding/manifest.json",*["state_features/"+c+".jsonl.gz" for c in cs]]
    else:old+=["models/"+s+"/M2/parameters.npz",*["features/"+c+".jsonl.gz" for c in cs]]
    opened=set()
    def audit(event,args):
        if event!="open" or not isinstance(args[0],(str,bytes)):return
        p=Path(os.path.abspath(os.fsdecode(args[0])))
        for folder,allowed,prefix in ((OUT,own,"E9/"),(E7,old,"E7/")):
            if p.is_relative_to(folder):
                name=p.relative_to(folder).as_posix();target=name.removesuffix(".tmp")
                permitted=any(target.startswith(a) if a.endswith("/") else target==a for a in allowed)
                if kind=="state" and folder==OUT and target.startswith("embedding/part-") and target.endswith((".json",".f32.gz")):permitted=True
                if not permitted:raise PermissionError(f"{kind} {mode} denied {prefix}{name}")
                opened.add(prefix+name);return
        if p.is_relative_to(ROOT) and any(m in p.relative_to(ROOT).parts for m in ("outputs",".git",".local")):raise PermissionError(f"denied {p}")
    sys.addaudithook(audit);return opened

def context(s,kind,stage):
    seen=guard(s,kind,stage);f=get(OUT/"algorithm_freeze.json");check(HERE,f["code"])
    assert fh(OUT/"checkpoint_manifest.json")==f["checkpoint"] and fh(OUT/"progress_split_manifest.json")==f["splits"]
    return seen,f,get(OUT/"checkpoint_manifest.json"),get(OUT/"progress_split_manifest.json")["plans"][s]

def weights(rows,pairs=False):
    g=defaultdict(Counter)
    for r in rows:g[r["game_id"]][r["parent"] if pairs else r["state_id"]]+=1
    return np.array([len(rows)/(len(g)*len(g[r["game_id"]])*g[r["game_id"]][r["parent"] if pairs else r["state_id"]]) for r in rows])

def state_refs(cs,f):
    out={}
    for c in cs:
        name="state_features/"+c+".jsonl.gz";assert fh(OUT/name)==f["features"][name]
        out.update(unique_dict(lines(OUT/name),"state_id"))
    return out

def state_matrix(refs,cp,f,mu=None,sd=None):
    from state_texts import FIELDS
    assert fh(OUT/"embedding/manifest.json")==f["embedding"]
    assert fh(E7/"embeddings/inputs/manifest.json")==cp["E7"]["embeddings/inputs/manifest.json"]
    need={k for r in refs for k in r["text"].values() if k};bank={};man=get(OUT/"embedding/manifest.json")
    for stem,h in man["parts"].items():
        j=OUT/"embedding"/(stem+".json");assert fh(j)==h["metadata"];meta=get(j)
        ix=[(i,k) for i,k in enumerate(meta["keys"]) if k in need]
        if ix:
            p=OUT/"embedding"/(stem+".f32.gz");assert fh(p)==h["vectors"]
            v=np.frombuffer(gzip.decompress(p.read_bytes()),dtype="<f4").reshape(-1,768)
            for i,k in ix:bank[k]=v[i]
    missing=need-bank.keys()
    if missing:bank.update(scoped_inputs([{"text":{"key":k}} for k in sorted(missing)]))
    depth=np.array([r["depth"] for r in refs],dtype=np.float64)
    if mu is None:mu=float(depth.mean());sd=float(depth.std()) or 1.
    X=np.empty((len(refs),3073),dtype=np.float64);zero=np.zeros(768)
    for i,k in enumerate(FIELDS):X[:,i*768:(i+1)*768]=np.stack([bank[r["text"][k]] if r["text"][k] else zero for r in refs])
    X[:,-1]=(depth-mu)/sd
    return X,mu,sd

def action_map(s,cs,cp,ids=None):
    p="models/"+s+"/M2/parameters.npz";keys=[p,"embeddings/inputs/manifest.json",*["features/"+c+".jsonl.gz" for c in cs]]
    check(E7,{k:cp["E7"][k] for k in keys})
    ref=feature_refs(cs);ids=sorted(ref) if ids is None else ids
    rs=[ref[k] for k in ids];bank=scoped_inputs(rs);zs=[]
    with np.load(E7/p,allow_pickle=False) as par:
        mu,sd,C,N,gamma=(par[k] for k in ("scale_mean","scale_std","centers","normalization","gamma"))
    for i in range(0,len(rs),512):
        x=features(rs[i:i+512],"M2",bank,(mu,sd))[0];zs.append(mapping(x,C,N,float(gamma)))
    return ids,rs,np.vstack(zs)
