"""Create a feature-only test packet and an admitted training-feedback packet, then run the worker."""
import subprocess
import sys
import time

from io3 import HERE, OUT, WORK, dumpjl, fh, get, gz, jl, pack, put, tag, ungz
from feedback_efficiency import settings, training_sample

LOCKFILES=("design.json","PROTOCOL.zh.md","prepare_feedback.py","embeddings.py","split_feedback.py","policy3.py","feedback_efficiency.py","predict.py","io3.py")
FEATURES=("visible_tasks.json","embedding_manifest.json","context_vectors.f32.gz","context_distances.json.gz","split_manifest.json","feedback_dataset_summary.json")


def spec_lock():
    return dict(code={k:fh(HERE/k) for k in LOCKFILES},data={k:fh(OUT/k) for k in FEATURES})


def public_queries(visible,ids):
    return {t:dict(v=visible[t]["visible_sha256"],candidates=visible[t]["candidates"],
                   companions=visible[t]["static_hashes"][::-1]) for t in ids}


def packet(train,allowed,queries,vis,D):
    ctx={t:vis[t]["visible_sha256"] for t in allowed}
    learn=set(ctx.values())
    query={q["v"] for q in queries.values()}
    assert learn.isdisjoint(query) and set(allowed).isdisjoint(queries)
    return dict(train=train,learn_context=ctx,queries=queries,
                distance={k:{j:D[k][j] for j in sorted(learn)} for k in sorted(learn|query)})


def isolated(pkt):
    p=subprocess.run([sys.executable,"-I","-S",str(HERE/"policy3.py")],input=pack(pkt),capture_output=True)
    if p.returncode:
        raise RuntimeError(p.stderr.decode(errors="replace"))
    import json
    return json.loads(p.stdout)


def predict():
    start=time.perf_counter()
    design=get(HERE/"design.json")
    splits=get(OUT/"split_manifest.json")["jobs"]
    vis=get(OUT/"visible_tasks.json")
    D=ungz(OUT/"context_distances.json.gz")
    lock=get(OUT/"design_freeze.json")
    assert lock==spec_lock()
    scenarios,plans,times={},{},{}
    primary=[]
    main_support={}
    for name,j in splits.items():
        path=WORK/"shards"/(name+".jsonl")
        assert fh(path)==j["training_shard_sha256"]
        rr=jl(path)
        assert all(r["t"] in j["train_games"] for r in rr)
        metadata=[{k:r[k] for k in ("t","h","s","id")} for r in rr]
        lookup={r["id"]:r for r in rr}
        queries=public_queries(vis,j["test_games"])
        for setting,frac,depth,seed in settings(design["efficiency"],name):
            scenario=name+"-"+setting
            allowed,ids=training_sample(name,j["train_games"],metadata,frac,depth,seed)
            key=tag([name,allowed,ids])[:24]
            scenarios[scenario]=dict(split=name,fraction=frac,depth=depth,seed=seed,plan=key)
            if key in plans:
                continue
            pkt=packet([lookup[i] for i in ids],allowed,queries,vis,D)
            tic=time.perf_counter()
            ans=isolated(pkt)
            times[key]=time.perf_counter()-tic
            ismain=setting=="main"
            if ismain:
                primary.extend(dict(split=name,**r) for r in ans["predictions"])
                main_support[name]={k:v for k,v in ans.items() if k!="predictions"}
            else:
                gz(OUT/"efficiency_predictions"/(key+".json.gz"),ans)
            plans[key]=dict(split=name,main=ismain,train_games=allowed,feedback_ids=ids,packet_sha256=tag(pkt),
                            prediction_sha256=tag(ans),bandwidth=ans["bandwidth"])
        print(name,len(queries),"queries; all choices frozen",flush=True)
    dumpjl(OUT/"selection_predictions.jsonl",primary)
    gz(OUT/"prediction_support.json.gz",main_support)
    gz(OUT/"training_samples.json.gz",dict(scenarios=scenarios,plans=plans))
    put(OUT/"prediction_timing.json",dict(wall_seconds=time.perf_counter()-start,worker_seconds_by_distinct_plan=times,
            worker_timing_includes_process_start_and_transport=True))
    files=["selection_predictions.jsonl","prediction_support.json.gz","training_samples.json.gz"]
    files.extend(p.relative_to(OUT).as_posix() for p in sorted((OUT/"efficiency_predictions").glob("*.gz")))
    put(OUT/"prediction_freeze.json",dict(design_sha256=fh(OUT/"design_freeze.json"),files={f:fh(OUT/f) for f in files},
                                         scenarios=len(scenarios),distinct_plans=len(plans)))


def check_freeze():
    freeze=get(OUT/"prediction_freeze.json")
    assert get(OUT/"design_freeze.json")==spec_lock() and freeze["design_sha256"]==fh(OUT/"design_freeze.json")
    assert all(fh(OUT/k)==v for k,v in freeze["files"].items())


if __name__=="__main__":
    if sys.argv[1:]==["freeze"]:
        put(OUT/"design_freeze.json",spec_lock())
    else:
        predict()
