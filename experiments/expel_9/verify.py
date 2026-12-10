"""Independent raw/numeric/statistical verification of the published archive."""
import argparse,gzip,subprocess,tempfile
from collections import defaultdict
import numpy as np
from threadpoolctl import threadpool_limits
from common9 import *

def boundary(s,kind,mode):
    from learning9 import guard
    guard(s,kind,mode)
    denied=[OUT/n for n in ("progress_graph.jsonl.gz","state_distance_labels.jsonl.gz","transition_progress_labels.jsonl.gz",
        "witness_paths.jsonl.gz","progress_candidate_pairs.jsonl.gz","metrics_summary.json","progress_label_stability.json")]
    denied.extend([E8/"value_dataset.jsonl.gz",E8/"joint_predictions.jsonl.gz",E7/"transition_dataset.jsonl.gz",E7/"source_episode_index.jsonl.gz"])
    denied.append(OUT/"training"/s/(("progress" if kind=="state" else "state")+".jsonl.gz"))
    if mode=="predict":denied.append(OUT/"training"/s/(kind+".jsonl.gz"))
    if kind=="progress":denied.extend([OUT/"state_features"/(s.split("_")[1]+".jsonl.gz"),OUT/"embedding/manifest.json",OUT/"state_distance_predictions.jsonl.gz"])
    else:denied.append(E7/"features"/(s.split("_")[1]+".jsonl.gz"))
    for p in denied:
        try:p.read_bytes()
        except PermissionError:continue
        raise AssertionError(str(p))
    assert get(OUT/"progress_split_manifest.json")["plans"][s]

def git_history():
    def g(*a):return subprocess.check_output(["git",*a],cwd=ROOT).decode().strip()
    assert g("rev-parse",TAG+"^{commit}")==OLD
    for n in range(9):
        path=":experiments/expel_"+str(n);assert g("rev-parse","HEAD"+path)==g("rev-parse",BASE+path)
    parent=BASE
    for r in get(OUT/"publication_stages.json"):
        assert g("rev-parse",r["commit"]+"^")==parent
        assert not g("diff","--name-only",r["commit"],"HEAD","--",*r["files"]);parent=r["commit"]

def numeric():
    from learning9 import action_map,state_matrix,state_refs
    from effect_predictor import mapping
    a=get(OUT/"algorithm_freeze.json");cp=get(OUT/"checkpoint_manifest.json");sp=get(OUT/"progress_split_manifest.json")["plans"]
    res={}
    with threadpool_limits(4):
        for s in SPLITS:
            folder=OUT/"models"/s;cs=sp[s]["train_cohorts"]
            ts=lines(OUT/"training"/s/"state.jsonl.gz");ref=state_refs(cs,a);rs=[ref[r["state_id"]] for r in ts]
            with np.load(folder/"state.npz",allow_pickle=False) as b:
                X=state_matrix(rs,cp,a,float(b["scale_mean"]),float(b["scale_std"]))[0]
                assert np.array_equal(X[b["landmark_indices"]],b["centers"])
                z=mapping(X,b["centers"],b["normalization"],float(b["gamma"]));y=np.array([r["distance"] for r in ts])
                gs=defaultdict(list)
                for i,r in enumerate(ts):gs[r["game_id"]].append(i)
                ws=np.zeros(len(ts))
                for g,ids in gs.items():ws[ids]=len(ts)/len(gs)/len(ids)
                e=ws*(z@b["coef"]+float(b["intercept"])-y)
                assert np.max(abs(z.T@e+b["coef"]))<3e-7 and abs(sum(e))<3e-7
                assert abs(np.average(y,weights=ws)-float(b["depth_global"]))<1e-11
            tp=lines(OUT/"training"/s/"progress.jsonl.gz");ids=sorted({r[k] for r in tp for k in ("a","b")});ix={k:i for i,k in enumerate(ids)}
            z=action_map(s,cs,cp,ids)[2];X=np.stack([z[ix[r["a"]]]-z[ix[r["b"]]] for r in tp])
            with np.load(folder/"progress.npz",allow_pickle=False) as b:w=b["coef"];assert b.files==["coef"]
            hs=defaultdict(lambda:defaultdict(list))
            for i,r in enumerate(tp):hs[r["game_id"]][r["parent"]].append(i)
            ws=np.zeros(len(tp))
            for g,ss in hs.items():
                for ixlist in ss.values():ws[ixlist]=len(tp)/len(hs)/len(ss)/len(ixlist)
            e=ws*(X@w-np.array([r["gap"] for r in tp]));assert np.max(abs(X.T@e+w))<3e-7
            assert np.allclose((-X)@w,-(X@w),atol=1e-12)
            res[s]=dict(state_equations=True,antisymmetric_action_equations=True,state_training_rows=len(ts),pair_training_rows=len(tp))
    return res

def independent_statistics():
    mat=get(OUT/"metrics_summary.json")["directions"];pairs=csvrows(OUT/"candidate_progress_comparison.csv")
    dp=lines(OUT/"state_depth_comparisons.jsonl.gz")
    def verify(rows,names,target):
        sums=defaultdict(list)
        for g,values in rows:sums[g].append(values)
        v=np.array([np.mean(sums[g],axis=0) for g in sorted(sums)])
        if not len(v):assert target["games"]==0;return
        ix=np.random.default_rng(42).choice(len(v),size=(10000,len(v)),replace=True)
        for i,m in enumerate(names):
            a=v[:,i];q=target["methods"][m]["game_equal"]
            np.testing.assert_allclose([q["mean"],*q["ci95"]],[a.mean(),*np.percentile(a[ix].mean(1),[2.5,97.5])],rtol=0,atol=1e-12)
        for key,q in target["differences"].items():
            a,b=key.split("-");x=v[:,names.index(a)]-v[:,names.index(b)]
            np.testing.assert_allclose([q["mean"],*q["ci95"]],[x.mean(),*np.percentile(x[ix].mean(1),[2.5,97.5])],rtol=0,atol=1e-12)
    for s in SPLITS:
        for k,t in mat[s]["progress"]["ranking"].items():
            vals=[]
            for r in pairs:
                if r["split"]!=s or k!="all" and k!=r["feedback_stratum"] or not r["A_D"] or not r["B_D"]:continue
                da,db=int(r["A_D"]),int(r["B_D"])
                if da==db:continue
                def score(m):
                    best,worst=("AB" if da<db else "BA");p,q=(float(r[c+"_"+m]) for c in (best,worst));return (int(p>=q)+int(p>q))/2
                vals.append((r["game_id"],[score(m) for m in ("E","J","P")]))
            verify(vals,["E","J","P"],t)
        for k,t in mat[s]["state"]["ranking"].items():
            v=[]
            for r in dp:
                if r["split"]!=s or "nonterminal" in k and not r["nonterminal"] or "siblings" in k and not r["siblings"]:continue
                d=(r["A_hat"]-r["B_hat"])*(r["A_D"]-r["B_D"]);v.append((r["game_id"],[.5,(int(d>0)+int(d>=0))/2]))
            verify(v,["depth","D_hat"],t)

def verify(full=False,record=False):
    cp=get(OUT/"checkpoint_manifest.json");check(E7,cp["E7"]);check(E8,cp["E8"]);check(ROOT,cp["other"]);git_history()
    a=get(OUT/"algorithm_freeze.json");check(HERE,a["code"]);check(OUT,a["features"]);check(OUT,a["labels"])
    assert a["splits"]==fh(OUT/"progress_split_manifest.json") and a["embedding"]==fh(OUT/"embedding/manifest.json")
    for stem,p in get(OUT/"embedding/manifest.json")["parts"].items():
        check(OUT/"embedding",{stem+".json":p["metadata"],stem+".f32.gz":p["vectors"]})
    pr=get(OUT/"prediction_freeze.json");check(OUT,pr["models"]);check(OUT,pr["predictions"])
    ev=get(OUT/"evaluation_freeze.json");assert ev["prediction_freeze"]==fh(OUT/"prediction_freeze.json");check(OUT,ev["outputs"])
    for s in SPLITS:
        check(OUT/"forecasts"/s,pr["parts"][s])
        for k,n in (("state","state_distance"),("progress","relative_progress")):
            m=get(OUT/(n+"_model_manifest.json"));assert m["algorithm"]==fh(OUT/"algorithm_freeze.json")
            h=m["models"][s];check(OUT/"models"/s,{k+".npz":h["parameters"],k+"_fit.json":h["receipt"],k+"_audit.json":h["audit"]})
            for mode,base in (("fit","models"),("predict","forecasts")):
                l=get(OUT/base/s/(k+"_audit.json"))["opened"]
                assert [p for p in l if "/training/" in p]==(["E9/training/"+s+"/"+k+".jsonl.gz"] if mode=="fit" else [])
                assert not any("labels" in p or "witness" in p or "progress_graph" in p or "terminal_association" in p for p in l)
                subprocess.run([sys.executable,"-E",str(HERE/"verify.py"),"--guard",s,k,mode],check=True)
    independent_statistics()
    if (OUT/"target_overlap.json").exists():
        from target_overlap import run as overlap
        assert overlap(False)==get(OUT/"target_overlap.json")
    if (OUT/"release_manifest.json").exists():check(HERE,get(OUT/"release_manifest.json")["files"])
    if full:
        import verify_sources,run
        proof=verify_sources.verify();assert proof==get(OUT/"raw_witness_verification.json");opt=numeric()
        with tempfile.TemporaryDirectory(prefix="expel9-verify-") as d:files=run.replay(Path(d)/"rebuild")
        result=dict(originals=proof,numeric=opt,replayed_byte_identical=files,
            label_access_probes=12,paired_bootstrap_replications=10000,ranking_directions=3,
            native_token_and_vector_receipt=get(OUT/"native_verification.json"),new_online_tasks=0)
        if record:put(OUT/"verification.json",result)
        else:assert result==get(OUT/"verification.json")
    print("PASS. Exact prefix and stage integrity, data boundaries and game-paired ranks."+
          (" Original receipts, six fitted models, all forecasts and full result replay passed." if full else ""),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--guard",nargs=3);p.add_argument("--full",action="store_true");p.add_argument("--record",action="store_true")
    a=p.parse_args()
    if a.guard:boundary(*a.guard)
    else:verify(a.full,a.record)
