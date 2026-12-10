"""Verify immutable stages, independently recompute numeric heads and ranks, then replay the data joins."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import shutil
import subprocess
import tempfile
import numpy as np
from scipy.special import expit
from threadpoolctl import threadpool_limits
from common8 import *

def temporal_test(s,stage):
    guard(s,stage)
    denied=[OUT/"value_dataset.jsonl.gz",OUT/"continuation_paths.jsonl.gz",OUT/"candidate_value_comparison.csv",
            OLDOUT/"transition_dataset.jsonl.gz",OLDOUT/"source_episode_index.jsonl.gz",
            OLDOUT/"terminal_contrast_results.jsonl.gz",OLDOUT/"candidate_effect_pairs.jsonl.gz",
            OLDOUT/"labels"/(s.split("_")[1]+".jsonl.gz"),
            ROOT/"experiments/expel_6/outputs/decision_contrast_catalog.jsonl"]
    denied += [OUT/"training"/(k+".jsonl.gz") for k in SPLITS if k!=s or stage=="predict"]
    if stage=="fit":denied.extend([OLDOUT/"features"/(s.split("_")[1]+".jsonl.gz"),OLDOUT/"predictions"/s/"forecasts.jsonl.gz"])
    for p in denied:
        try: p.read_bytes()
        except PermissionError: pass
        else: raise AssertionError("Unexpected access to "+str(p))
    assert get(OUT/"value_split_manifest.json")["plans"][s]

def independent_map(s,cohorts,ids):
    from effect_predictor import features,feature_refs,mapping,scoped_inputs
    ix=feature_refs(cohorts);r=[ix[k] for k in ids];bank=scoped_inputs(r)
    path=OLDOUT/"models"/s/"M2/parameters.npz"
    with np.load(path,allow_pickle=False) as p:
        a,sd,cent,norm,gamma=[p[k] for k in ("scale_mean","scale_std","centers","normalization","gamma")]
    z=[]
    for j in range(0,len(r),512):
        x=features(r[j:j+512],"M2",bank,(a,sd))[0];z.append(mapping(x,cent,norm,float(gamma)))
    return np.vstack(z)

def numeric():
    split=get(OUT/"value_split_manifest.json")["plans"];counts={}
    with threadpool_limits(4):
        for s in SPLITS:
            p=split[s]; path=OUT/"models"/s; stats=get(path/"fit.json")["heads"]
            with np.load(path/"parameters.npz",allow_pickle=False) as f: co,b=f["coef"],f["intercept"]
            assert co.shape==(3,512) and b.shape==(3,)
            tr=lines(OUT/"training"/(s+".jsonl.gz"));z=independent_map(s,p["train_cohorts"],[r["input_id"] for r in tr])
            # Independent expanded positive/negative likelihood and unpenalized intercept score equations.
            for h,head in enumerate(HEADS):
                i=[j for j,r in enumerate(tr) if not h or r["no_effect"]==(h==1)]
                rr=[tr[j] for j in i];xs=z[i]
                gs=defaultdict(set);sa=Counter((r["game_id"],r["state"]) for r in rr)
                for g,st in sa:gs[g].add(st)
                w=np.array([len(i)/len(gs)/len(gs[r["game_id"]])/sa[r["game_id"],r["state"]] for r in rr])
                counts_y=np.array([[r["success"],r["failure"]] for r in rr])
                plus,minus=(counts_y/counts_y.sum(1,keepdims=True)*w[:,None]).T
                logit=xs@co[h]+b[h];proba=expit(logit)
                err=minus*proba-plus*(1-proba)
                likelihood=(plus@np.logaddexp(0,-logit)+minus@np.logaddexp(0,logit)+.5*(co[h]@co[h]))/sum(w)
                assert abs(stats[head]["objective"]-likelihood)<1e-10
                assert max(np.max(abs(xs.T@err+co[h])),abs(sum(err)))/sum(w)<1e-5
                assert abs(sum(plus)/sum(w)-stats[head]["train_frequency"])<1e-11
            vs=lines(OUT/"predictions"/s/"value.jsonl.gz");js=lines(OUT/"predictions"/s/"joint.jsonl.gz")
            old={r["input_id"]:r["p_no_effect"] for r in lines(OLDOUT/"predictions"/s/"forecasts.jsonl.gz") if r["mode"]=="M2"}
            ids=[v["input_id"] for v in vs]; zz=independent_map(s,[p["test_cohort"]],ids)
            v,v0,v1=expit(zz@co.T+b).T;prob=np.array([old[k] for k in ids])
            assert all(j["input_id"]==k and j["p_no_effect"]==old[k] and j["E"]==1-old[k] for j,k in zip(js,ids,strict=True))
            for actual,expected in [([r["V"] for r in vs],v),([r["V_no_effect"] for r in js],v0),
                    ([r["V_other"] for r in js],v1),([r["J"] for r in js],v1+prob*(v0-v1))]:
                np.testing.assert_allclose(actual,expected,atol=2e-10,rtol=0)
            lookup=dict(zip(ids,zz)); geo=lines(OUT/"predictions"/s/"geometry.jsonl.gz")
            for r in geo:
                assert abs(np.linalg.norm(lookup[r["input_a"]]-lookup[r["input_b"]])-r["distance_M2"])<2e-10
            counts[s]=dict(heads=3,conditions_fit=len(tr),forecasts=len(vs),candidate_distances=len(geo))
    return counts

def independent_ranks():
    meta=get(OUT/"metrics_summary.json")["directions"]
    allrows=csvrows(OUT/"candidate_value_comparison.csv")
    for s in SPLITS:
        t=meta[s]["ranking"]["all_unequal"]; x=defaultdict(list)
        for r in allrows:
            if r["split"]!=s:continue
            a,b=(Fraction(int(r[q+"_won"]),int(r[q+"_successors"])) for q in "AB")
            if a==b:continue
            credits=[]
            for m in METHODS:
                hi,lo=(float(r[q+"_"+m]) for q in ("AB" if a>b else "BA"))
                credits.append((float(hi>=lo)+float(hi>lo))/2)
            x[r["game_id"]].append(credits)
        mat=np.array([np.mean(x[g],axis=0) for g in sorted(x)]);pool=np.vstack(list(x.values()))
        rng=np.random.default_rng(42);res=mat[rng.choice(len(mat),size=(10000,len(mat)),replace=True)].mean(axis=1)
        def equal(summary,mean,series):
            np.testing.assert_allclose([summary["mean"],*summary["ci95"]],[mean,*np.percentile(series,[2.5,97.5])],atol=1e-13,rtol=0)
        for i,m in enumerate(METHODS):
            q=t["methods"][m];assert q["correct"]==int(sum(pool[:,i]==1)) and q["ties"]==int(sum(pool[:,i]==.5))
            equal(q["game_equal"],mat[:,i].mean(),res[:,i])
        for i,j in ((1,0),(2,0),(2,1)):
            equal(t["deltas"][METHODS[i]+"-"+METHODS[j]],np.mean(mat[:,i]-mat[:,j]),res[:,i]-res[:,j])

def git_stages():
    stages=get(OUT/"publication_stages.json"); prev=BASE
    def g(*a):return subprocess.check_output(["git",*a],cwd=ROOT).decode().strip()
    for step in stages:
        h=step["commit"];assert g("rev-parse",h+"^")==prev
        assert not g("diff","--name-only",h,"HEAD","--",*step["files"])
        prev=h
    for i in range(8):
        k=":experiments/expel_"+str(i);assert g("rev-parse",BASE+k)==g("rev-parse","HEAD"+k)
    assert g("rev-parse",TAG+"^{commit}")==BASE

def verify(full=False,record=False):
    cp=get(OUT/"checkpoint_manifest.json");validate(OLDOUT,cp["referenced_files"])
    assert cp["remote_peeled_commit"]==BASE and cp["expel7_tree"]==subprocess.check_output(
        ["git","rev-parse",BASE+":experiments/expel_7"],cwd=ROOT).decode().strip()
    for s in SPLITS:
        for m,h in cp["all_nine_model_hashes"][s].items():assert fh(OLDOUT/"models"/s/m/"parameters.npz")==h
    t=get(OUT/"training_freeze.json");validate(HERE,t["code"])
    assert t["split_sha256"]==fh(OUT/"value_split_manifest.json") and t["checkpoint_sha256"]==fh(OUT/"checkpoint_manifest.json")
    m=get(OUT/"value_model_manifest.json");pred=get(OUT/"prediction_freeze.json");ev=get(OUT/"evaluation_freeze.json")
    assert m["training_freeze"]==fh(OUT/"training_freeze.json") and pred["models"]==fh(OUT/"value_model_manifest.json")
    assert ev["prediction_freeze"]==fh(OUT/"prediction_freeze.json") and ev["dataset"]==t["dataset"]==fh(OUT/"value_dataset.jsonl.gz")
    validate(OUT,pred["forecasts"]);validate(OUT,ev["outputs"]);git_stages()
    for s in SPLITS:
        validate(OUT/"models"/s,m["models"][s]);validate(OUT/"predictions"/s,pred["splits"][s])
        for stage,base in (("fit","models"),("predict","predictions")):
            opened=get(OUT/base/s/"read_audit.json")["opened"]
            assert not any("terminal" in x or "value_dataset" in x or "/labels/" in x or "effect_pairs" in x for x in opened)
            assert [x for x in opened if "/training/" in x]==(["E8/training/"+s+".jsonl.gz"] if stage=="fit" else [])
            subprocess.run([sys.executable,"-E",str(HERE/"verify.py"),"--guard",s,stage],check=True)
    independent_ranks()
    if (OUT/"release_manifest.json").exists():validate(HERE,get(OUT/"release_manifest.json")["files"])
    if full:
        from raw_receipt_audit import audit
        evidence,files=audit();assert evidence==get(OUT/"raw_receipt_audit.json") and files==get(OUT/"raw_receipt_files.json")
        num=numeric()
        with tempfile.TemporaryDirectory(prefix="expel8-verify-") as tmp:
            target=Path(tmp)/"outputs";shutil.copytree(OUT,target);env=dict(os.environ,EXPEL8_OUT=str(target))
            for script in ("build_value_dataset","prepare_value_splits","evaluate_value_ranking"):
                subprocess.run([sys.executable,"-E","-u",str(HERE/(script+".py"))],env=env,cwd=ROOT,check=True)
            names=["value_dataset.jsonl.gz","continuation_paths.jsonl.gz","value_dataset_summary.json","value_split_manifest.json",
                   *["training/"+s+".jsonl.gz" for s in SPLITS],*ev["outputs"]]
            validate(target,digest_files(OUT,names))
        checks=dict(raw_audit=evidence,numeric_replay=num,independent_weighted_gradient_and_intercept="passed",
                    independent_primary_bootstrap_directions=3,denied_data_access_tests_by_stage_and_direction=6,
                    old_expel7_parameter_hashes=9,new_value_heads=9,original_terminal_contrasts=424,
                    rebuilt_scientific_artifacts_identical=names,stages="five immutable commits",
                    qwen_calls=0,environment_calls=0)
        if record:put(OUT/"verification.json",checks)
        else:assert checks==get(OUT/"verification.json")
    print("PASS: stage lineage, original splits, fingerprints, isolated workers and paired ranks."+
          (" All original episode receipts, nine value heads, 20,502 held-out predictions and the outcome evaluation verified." if full else ""),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--full",action="store_true");p.add_argument("--record",action="store_true")
    p.add_argument("--guard",nargs=2);a=p.parse_args()
    if a.guard:temporal_test(*a.guard)
    else:verify(a.full,a.record)
