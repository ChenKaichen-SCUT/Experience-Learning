"""Release verification from a new checkout. Core verification uses Python's standard library."""
from collections import Counter, defaultdict
import gzip
import math
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from io3 import HERE,OUT,ROOT,START,csvout,fh,get,jl,pack,put,sha,tag,ungz
from embeddings import decode,geometry
from evaluate_offline import MODES,STUDIES,Truth,bundles,targets_for
from feedback_efficiency import settings,training_sample
from predict import check_freeze,isolated,packet,public_queries
from prepare_feedback import prepare
from split_feedback import project,splits


def sources():
    return {p.name:fh(p) for p in sorted(HERE.iterdir()) if p.is_file()}


def outputs():
    return {p.relative_to(OUT).as_posix():fh(p) for p in sorted(OUT.rglob("*")) if p.is_file() and p!=OUT/"release_manifest.json"}


def seal():
    put(OUT/"release_manifest.json",dict(baseline=START,source_files=sources(),files=outputs()))


def verify_packets(visible,feedback):
    design=get(HERE/"design.json")
    split_manifest=get(OUT/"split_manifest.json")
    assert split_manifest["visible_groups"]=={t:dict(game_id=v["game_id"],text=v["visible_sha256"],cohort=v["cohort"]) for t,v in visible.items()}
    jobs=splits(visible)
    rows=project(feedback)
    orig={r["id"]:r for r in rows}
    D=ungz(OUT/"context_distances.json.gz")
    e=get(OUT/"embedding_manifest.json")
    b=gzip.decompress((OUT/"context_vectors.f32.gz").read_bytes())
    keys=sorted({q["visible_sha256"] for q in visible.values()})
    assert e["unique_context_keys"]==keys and sha(b)==e["vectors_sha256"] and e["dimensions"]==768
    assert len(b)==len(keys)*768*4 and geometry(keys,decode(b,768))==D
    ix=ungz(OUT/"training_samples.json.gz")
    got=set()
    for name,job in jobs.items():
        train=set(job["train_games"])
        tmp=[r for r in rows if r["t"] in train]
        truth_free=[{k:r[k] for k in ("t","s","h","id")} for r in tmp]
        assert split_manifest["jobs"][name]==dict(**job,training_shard_sha256=sha(b"".join(pack(r)+b"\n" for r in tmp)))
        for setting,frac,depth,seed in settings(design["efficiency"],name):
            scenario=name+"-"+setting
            got.add(scenario)
            sampled,ids=training_sample(name,train,truth_free,frac,depth,seed)
            sh=tag([name,sampled,ids])[:24]
            assert ix["scenarios"][scenario]==dict(split=name,fraction=frac,depth=depth,seed=seed,plan=sh)
            plan=ix["plans"][sh]
            assert plan["train_games"]==sampled and plan["feedback_ids"]==ids
            assert len(ids)==len(set(ids)) and all(orig[i]["t"] in sampled for i in ids)
            if depth!="all":
                per=defaultdict(list)
                for i in ids:
                    per[orig[i]["t"]].append(orig[i]["h"])
                assert all(len(v)==len(set(v)) and len(v)<=dict(one=1,two=2)[depth] for v in per.values())
    assert got==set(ix["scenarios"]) and {s["plan"] for s in ix["scenarios"].values()}==set(ix["plans"])
    for key,plan,expected in bundles():
        name=plan["split"]
        games=plan["train_games"]
        test=jobs[name]["test_games"]
        assert not set(visible[t]["game_id"] for t in games)&set(visible[t]["game_id"] for t in test)
        assert not set(visible[t]["visible_sha256"] for t in games)&set(visible[t]["visible_sha256"] for t in test)
        pkt=packet([orig[i] for i in plan["feedback_ids"]],games,public_queries(visible,test),visible,D)
        # Strict schema/whitelists. No test outcome, reset metadata, episode, or original arm enters stdin.
        assert tag(pkt)==plan["packet_sha256"] and set(pkt["queries"])==set(test)
        assert all(set(q)=={"v","candidates","companions"} for q in pkt["queries"].values())
        assert all(set(r)=={"id","t","s","h","c","d"} and r["t"] not in test for r in pkt["train"])
        actual=isolated(pkt)
        assert actual==expected and tag(actual)==plan["prediction_sha256"]
        assert sorted(i for bucket in actual["support"].values() for i in bucket)==plan["feedback_ids"]
        for p in actual["predictions"]:
            for z in p.get("scores",[]):
                support=actual["support"].get(z["support"],[])
                assert len(support)==z["n"] and all((orig[i]["h"],orig[i]["s"],orig[i]["c"])==
                    (z["h"],z["s"],pkt["queries"][p["t"]]["companions"][z["s"]-1]) for i in support)
                assert (z["g"] is None)==(z["k"] is None)==(not support)
    return len(got),len(ix["plans"])


def numeric(truth,rows):
    from evaluate_offline import COST
    m=get(OUT/"metrics_summary.json")["studies"]
    for study in STUDIES:
        for scope in ("all","eligible"):
            part=[r for r in rows if study in targets_for(r["split"]) and (scope=="all" or r["eligible"])]
            for mode in MODES:
                z=m[study][scope][mode]
                arms={}
                for r in part:
                    if r["mode"]==mode:
                        arms.setdefault(r["policy"],{})[r["target"]]=r
                ids=sorted(arms["G0"])
                assert z["diagnostic_upper_bound"]==truth.oracle(ids,mode)
                for policy,rr in arms.items():
                    obj=z["arms"][policy]
                    assert obj["n"]==len(rr) and obj["used"]==sum(r["used"] for r in rr.values())
                    for k,fn in (("wins",lambda r:r["success"]),("gains",lambda r:max(r["delta"],0)),("losses",lambda r:max(-r["delta"],0))):
                        assert math.isclose(obj[k],sum(map(fn,rr.values())),abs_tol=1e-9)
                    for k in COST:
                        assert math.isclose(obj["archived_cost"][k],sum(r[k] for r in rr.values()),abs_tol=1e-8)
                for name,v in z["paired"].items():
                    a,b=name.split("-")
                    ds=[arms[a][t]["success"]-arms[b][t]["success"] for t in ids]
                    assert math.isclose(v["difference_pp"],100*sum(ds)/len(ds),abs_tol=1e-9)
                    up=sum(d>0 for d in ds)
                    dn=sum(d<0 for d in ds)
                    assert v["more_successful_games"]==up and v["less_successful_games"]==dn
                    if v["binary"]:
                        expect=min(1.,2*sum(math.comb(up+dn,k) for k in range(min(up,dn)+1))/2**(up+dn))
                        assert v["mcnemar_exact"]==expect
                    else:
                        assert v["mcnemar_exact"] is None
                    for ci in (v["game95_pp"],v["visible_cluster95_pp"]):
                        assert -100.0000001<=ci[0]<=ci[1]<=100.0000001


def verify(full_stats=False):
    release=get(OUT/"release_manifest.json")
    assert release==dict(baseline=START,source_files=sources(),files=outputs())
    subprocess.run([sys.executable,"-E",str(HERE.parent/"expel_2"/"run.py"),"verify"],cwd=ROOT,check=True)
    check_freeze()
    visible,feedback,data=prepare(save=False)
    assert visible==get(OUT/"visible_tasks.json") and feedback==jl(OUT/"experience_feedback.jsonl") and data==get(OUT/"feedback_dataset_summary.json")
    scenarios,plans=verify_packets(visible,feedback)
    print(f"Verified isolated prediction replay for {scenarios} scenarios and {plans} distinct input packets.",flush=True)
    truth=Truth()
    pred=jl(OUT/"selection_predictions.jsonl")
    rr=truth.main_rows(pred)
    numeric(truth,rr)
    from score_efficiency import efficiency
    from signals3 import diagnostics
    from abstention_audit import audit
    from condition_shift import investigate
    def check_json(path,value):
        assert value==get(path),path.name
    with tempfile.TemporaryDirectory() as tmp:
        def check_csv(path,rs):
            tmpfile=Path(tmp)/path.name
            csvout(tmpfile,rs)
            assert fh(tmpfile)==fh(path),path.name
        check_csv(OUT/"offline_task_comparison.csv",rr)
        with patch("score_efficiency.csvout",check_csv):
            efficiency(truth)
        with patch("condition_shift.csvout",check_csv),patch("condition_shift.put",check_json):
            investigate(truth)
    with patch("signals3.put",check_json),patch("abstention_audit.put",check_json):
        diagnostics(truth,pred)
        audit(truth,pred)
    if full_stats:
        from statistics3 import metrics
        # BLAS may differ in the last few binary digits across installations.
        def near(a,b):
            if isinstance(a,dict):
                return a.keys()==b.keys() and all(near(v,b[k]) for k,v in a.items())
            if isinstance(a,list):
                return len(a)==len(b) and all(near(x,y) for x,y in zip(a,b,strict=True))
            if isinstance(a,float):
                return math.isclose(a,b,abs_tol=1e-9,rel_tol=1e-10)
            return a==b
        def check_num(path,value):
            assert near(value,get(path))
        with patch("statistics3.put",check_num):
            metrics(truth,rr)
    print(f"Verified {len(visible)} games, {len(feedback)} distinct historical interventions, {len(rr)} policy-game rows, 192 sampling configurations and all cost/efficiency tables. New environment attempts: 0.",flush=True)
    if full_stats:
        print("Recomputed all paired game and visible-text bootstrap intervals.",flush=True)


if __name__=="__main__":
    if sys.argv[1:]==["seal"]:
        seal()
    else:
        verify("--full-stats" in sys.argv)
