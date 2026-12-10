"""Rebuild the archive, split, features, forecasts, paired comparisons and stage witnesses offline."""
import math,subprocess
import numpy as np
from common7 import *
from state_action_encoder import MODES,inputs,targettexts,storage,vectors_from,configuration
from freezes import DIRS
def inventory():
    src={p.relative_to(HERE).as_posix():fh(p) for p in HERE.rglob("*") if p.is_file() and "outputs" not in p.relative_to(HERE).parts and "__pycache__" not in p.parts and p.suffix!=".pyc"}
    return dict(start=START,source=src,outputs={p.relative_to(OUT).as_posix():fh(p) for p in OUT.rglob("*") if p.is_file() and p!=OUT/"release_manifest.json"})
def same(a,b):
    if isinstance(a,dict):return set(a)==set(b) and all(same(a[k],b[k]) for k in a)
    if isinstance(a,(tuple,list)):return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    if isinstance(a,(float,np.floating)):return math.isclose(a,b,rel_tol=1e-8,abs_tol=1e-9)
    return a==b
def checksources():
    from engineering.test_review_parser import run
    from engineering.test_temporal_boundary import run as tr
    from build_transition_dataset import collect
    from split_transitions import build
    oldpath=list(sys.path)
    try:assert run()==get(OUT/"review_parser_regression.json") and tr()==get(OUT/"temporal_boundary_tests.json")
    finally:sys.path[:]=oldpath
    rs,es,gs,s=collect();assert rs==lines(OUT/"transition_dataset.jsonl.gz") and es==lines(OUT/"source_episode_index.jsonl.gz") and gs==get(OUT/"game_identities.json") and s==get(OUT/"transition_dataset_summary.json")
    pk,truth,plans=build(rs,gs);reg=get(OUT/"split_manifest.json")
    assert reg["source"]==fh(OUT/"transition_dataset.jsonl.gz")
    for c in "UVN":
        for p,expected,k in ((OUT/"inputs"/(c+".jsonl.gz"),pk[c],"inputs"),(OUT/"labels"/(c+".jsonl.gz"),truth[c],"labels")):assert lines(p)==expected and reg[k][c]==fh(p)
    for n,plan in plans.items():
        train=sorted((y for c in plan["train_cohorts"] for y in truth[c] if y["game_id"] in set(plan["train_games"])),key=lambda y:y["transition_id"])
        p=OUT/"training"/(n+".jsonl.gz");assert train==lines(p);plan["training_packet_sha256"]=fh(p)
    assert plans==reg["plans"]
    print("Rebuilt",len(rs),"canonical transitions from",len(es),"distinct source episode receipts; all time boundaries, retained provenance and game-level splits verified.",flush=True)
def checkemb():
    ts,rs=inputs();assert same(configuration(),get(OUT/"feature_config.json"))
    for c,arr in rs.items():assert arr==lines(OUT/"features"/(c+".jsonl.gz"))
    qa=get(OUT/"native_encoding_audit.json")
    for stage in ("inputs","fit_UV_N","fit_U_V","fit_V_U","N_feedback"):
        xx=ts if stage=="inputs" else targettexts("N") if stage=="N_feedback" else {th(y["visible"]):y["visible"] for y in lines(OUT/"training"/(stage[4:]+".jsonl.gz"))}
        p=storage(stage);meta=lines(p/"texts.jsonl.gz");m=get(p/"manifest.json");assert [r["key"] for r in meta]==sorted(xx)
        assert len(meta)==m["count"] and m["revision"]==configuration()["revision"] and fh(p/"texts.jsonl.gz")==m["metadata"]
        for r in meta:
            n=r["content_tokens"];assert r["chunk_sizes"]==([min(n-i,382) for i in range(0,n,382)] or [0]) and len(r["token_ids_sha256"])==64
        bank=vectors_from(stage);assert all(abs(float(x@x)-1)<3e-6 for x in bank.values())
        v=qa["results"][stage];assert v["tokenizations"]==len(xx) and v["max_tokens"]==max(r["content_tokens"] for r in meta)
        assert v["exact_reencoded_vectors"]==sum(min(256,len(xx)-i*256) for i in v["selected_native_batches"])
    print("Verified every published text/feature fingerprint, native segment coverage and normalized vector shard.",flush=True)
def checkmodels(full):
    from effect_predictor import feature_refs,features,width,distances,mapping,outputs,xhash,scoped_inputs
    from threadpoolctl import threadpool_limits
    seal=get(OUT/"trained_predictor_manifest.json");f=get(OUT/"feature_freeze.json");predseal=get(OUT/"prediction_freeze.json");split=get(OUT/"split_manifest.json")
    assert f["design"]==fh(HERE/"design.json") and f["split"]==fh(OUT/"split_manifest.json") and all(fh(HERE/k)==v for k,v in f["code"].items())
    assert seal["feature_freeze"]==fh(OUT/"feature_freeze.json") and predseal["models"]==fh(OUT/"trained_predictor_manifest.json")
    for q in (seal,f,predseal):assert all(fh(OUT/k)==v for k,v in q["archive"].items())
    merged=[]
    with threadpool_limits(4):
        for n in DIRS:
            pl=split["plans"][n];tp=OUT/"training"/(n+".jsonl.gz");train=lines(tp);ref=feature_refs(pl["train_cohorts"]);rr=[ref[q["input_id"]] for q in train];te=feature_refs([pl["test_cohort"]]);test=[te[k] for k in sorted(te)]
            bank=scoped_inputs(rr+test);yb=vectors_from("fit_"+n);y=np.array([q["y"] for q in train]);Y=np.stack([yb[th(q["visible"])] for q in train]).astype(np.float64)
            pp=OUT/"predictions"/n;pred=lines(pp/"forecasts.jsonl.gz");merged.extend(dict(r,vector_file="predictions/"+n+"/"+r["vector_shard"]) for r in pred)
            for op,folder in (("fit",OUT/"models"/n),("predict",pp)):
                audit=get(folder/"read_audit.json");assert audit["operation"]==op and not any(k.startswith(("labels/","transition_dataset","source_episode_index")) for k in audit["opened"])
                if op=="predict":assert not any(k.startswith(("training/","embeddings/fit_","embeddings/n_feedback/")) for k in audit["opened"])
                else:assert not any(k.startswith("training/") and k!="training/"+n.lower()+".jsonl.gz" for k in audit["opened"])
            for mode in MODES:
                path=OUT/"models"/n/mode;fit=get(path/"fit.json");assert fit==seal["models"][n][mode] and fit["parameters"]==fh(path/"parameters.npz") and fit["train_packet"]==fh(tp)
                assert fit["feature_config"]==fh(OUT/"feature_config.json") and fit["input_vectors"]==fh(OUT/"embeddings/inputs/manifest.json") and fit["train_vectors"]==fh(OUT/("embeddings/fit_"+n)/"manifest.json")
                with np.load(path/"parameters.npz",allow_pickle=False) as z:m={k:z[k] for k in z.files}
                X,mu,sd=features(rr,mode,bank);cent=m["centers"];ix=np.random.default_rng(42).choice(len(X),min(512,len(X)),replace=False)
                assert np.allclose(mu,m["scale_mean"]) and np.allclose(sd,m["scale_std"]) and np.array_equal(ix,m["landmark_indices"]) and np.allclose(X[ix],cent,rtol=1e-12,atol=1e-12)
                assert fit["landmark_transition_ids"]==[train[i]["transition_id"] for i in ix] and fit["prevalence"]==float(y.mean()) and float(m["train_prevalence"])==float(y.mean())
                gamma,count=width(X);assert math.isclose(gamma,float(m["gamma"]),rel_tol=1e-10) and count==fit["nonzero_bandwidth_pairs"]
                if full:
                    K=np.exp(-gamma*distances(cent,cent));w,v=np.linalg.eigh((K+K.T)*.5);root=(v*(1/np.sqrt(np.maximum(w,1e-12))))@v.T
                    assert np.linalg.norm(root-m["normalization"])/max(1,np.linalg.norm(root))<2e-5
                    Z=mapping(X,cent,m["normalization"],gamma);res=Z@m["ridge"]+m["ridge_bias"]-Y
                    assert np.max(np.abs(Z.T@res+m["ridge"]))/len(y)<2e-6 and max(abs(res.mean(axis=0)))<2e-6
                    resid=1/(1+np.exp(-(Z@m["logit"]+m["logit_bias"][0])))-y
                    assert max(np.max(abs(Z.T@resid+m["logit"]))/len(y),abs(resid.mean()))<1e-5
                forecasts=[q for q in pred if q["mode"]==mode];assert len(forecasts)==len(test)
                for j in range(0,len(test),512):
                    rs=test[j:j+512];x,_,_=features(rs,mode,bank,(mu,sd));p,V=outputs(x,m);r0=forecasts[j];saved=np.frombuffer(gzip.decompress((pp/r0["vector_shard"]).read_bytes()),dtype="<f4").reshape(-1,768)
                    assert np.allclose(V,saved,rtol=2e-5,atol=2e-6)
                    for i,(r,q,b) in enumerate(zip(forecasts[j:j+512],rs,p,strict=True)):
                        assert r["split"]==n and r["input_id"]==q["input_id"] and r["model_sha256"]==fit["parameters"] and r["feature_signature"]==xhash(q,mode) and abs(r["p_no_effect"]-float(b))<2e-6
                        assert r["vector_row"]==i and r["vector_shard"]==r0["vector_shard"] and r["vector_sha256"]==sha(saved[i].tobytes())
                del X
            print("Reloaded",n,"all three models; checked train-only statistics, landmarks, training objectives and held-out forecast probabilities/vectors.",flush=True)
    assert merged==lines(OUT/"effect_predictions.jsonl.gz")
def verify(full):
    assert inventory()==get(OUT/"release_manifest.json")
    checksources();checkemb();checkmodels(full)
    from archive_checks import check as archive
    from isolation_tests import check as isolation
    assert archive()==get(OUT/"archive_checks.json") and isolation()==get(OUT/"isolation_tests.json")
    from analyze_results import analyze
    from costs7 import build
    from case_witnesses import make as case_witnesses
    out,mult,tables=analyze(False)
    assert all(same(x,get(OUT/(n+".json"))) for n,x in out.items()) and all(same(x,lines(OUT/(n+".jsonl.gz"))) for n,x in mult.items())
    import tempfile
    with tempfile.TemporaryDirectory() as temp:
        for n,rs in tables.items():
            p=Path(temp)/(n+".csv");csvout(p,rs);expected=csvrows(OUT/p.name);got=csvrows(p);assert len(expected)==len(got)
            for a,b in zip(got,expected,strict=True):
                for k in a:
                    if a[k]!=b[k]:assert math.isclose(float(a[k]),float(b[k]),rel_tol=1e-8,abs_tol=1e-9)
    assert same(build(get(OUT/"timing_receipts.json")),get(OUT/"cost_summary.json"))
    assert same(case_witnesses(),get(OUT/"case_witnesses.json"))
    from report7 import render
    assert (OUT/"EXPEL_7_REPORT.md").read_bytes()==render().encode()
    from figure7 import render as chart
    assert (OUT/"primary_metrics.svg").read_bytes()==chart().encode()
    print("Recomputed all metrics, same-action and same-state paired scores, 10,000 game resamples, all 424 terminal contrasts and all four gates. No environment or Qwen calls.",flush=True)
if __name__=="__main__":
    if sys.argv[1:]==["seal"]:put(OUT/"release_manifest.json",inventory())
    else:verify("--full" in sys.argv)
